"""Bateria visual: desenha cada diagrama no Edge, como a tela do Estúdio desenha, e mede a leitura limpa.

A página de teste reproduz a estrutura da tela de diagrama (barra de zoom, visor, CSS da aplicação) e carrega
as bibliotecas vendorizadas e o `diagrama.js` real. Nada sai para a rede: `page.route` serve a página, a fonte
gerada e os estáticos do repositório numa origem fictícia, com a mesma CSP da aplicação.

Para cada caso: desenha, põe o SVG em tamanho natural (Mermaid: + e − no zoom; BPMN: janela do tamanho do
layout, então o "ajustar" do bpmn-js fica em 100%), aumenta a janela até o SVG inteiro caber no visor sem
rolagem (o hit-test só vale dentro da janela) e roda `medicao.js`. A coluna da página perde a largura máxima
para o visor crescer com a janela; isso muda só o tamanho do visor, não o desenho. Falha vira screenshot do
visor em `data/visual/<tipo>/<caso>.png`.
"""

from __future__ import annotations

import json
import math
import mimetypes
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Self
from urllib.parse import urlparse

from diagrams.gerador import gerar_jornada, gerar_processo, gerar_sequencia, gerar_workflow
from playwright.sync_api import Browser, Error, Page, Playwright, Route, sync_playwright

from estudio.diagrams import Diagrama, bpmn, exemplos, mermaid, renderizar
from estudio.domain.models import DiagramaSequencia, ProcessoBPMN
from estudio.web.seguranca import CSP

RAIZ = Path(__file__).resolve().parents[2]
ESTATICOS = RAIZ / "src" / "estudio" / "web" / "static"
SAIDA = RAIZ / "data" / "visual"
ORIGEM = "http://estudio.visual"
# Os comentários do topo do arquivo ficam fora: o Playwright recebe só a função.
_JS = Path(__file__).with_name("medicao.js").read_text(encoding="utf-8").splitlines()
MEDICAO = "\n".join(linha for linha in _JS if not linha.startswith("//"))
JANELA = {"width": 1440, "height": 900}
VISOR_VH = 0.72  # .visor { height: 72vh }
# Parte de sequência com até 12 mensagens: no máximo cerca de 3 alturas do visor de 1440x900 (648 px).
ALTURA_MAXIMA_PARTE = 2000


class Tipo(Enum):
    SEQUENCIA = "sequencia"
    WORKFLOW = "workflow"
    JORNADA = "jornada"
    BPMN = "bpmn"


@dataclass(frozen=True)
class Caso:
    tipo: Tipo
    nome: str
    modelo: Diagrama

    @property
    def rotulo(self) -> str:
        return f"{self.tipo.value}-{self.nome}"


# Quantidade mínima por tipo pedida para a bateria; os exemplos bancários entram além das sementes.
SEMENTES = {Tipo.SEQUENCIA: range(30), Tipo.WORKFLOW: range(20), Tipo.JORNADA: range(15)}
BPMN_QUANTIDADE = 15
BPMN_CANDIDATOS = range(250)
_GERADORES = {Tipo.SEQUENCIA: gerar_sequencia, Tipo.WORKFLOW: gerar_workflow, Tipo.JORNADA: gerar_jornada}
_EXEMPLOS = {
    Tipo.SEQUENCIA: (exemplos.sequencia_kyc_pj,),
    Tipo.WORKFLOW: (exemplos.workflow_proposta_credito,),
    Tipo.JORNADA: (exemplos.jornada_contestacao,),
    Tipo.BPMN: exemplos.PROCESSOS,
}


def _bpmn_maiores() -> list[int]:
    """As sementes de BPMN com mais nós e fluxos: as mais densas das 250 do teste de propriedade."""

    def tamanho(s: int) -> tuple[int, int]:
        p = gerar_processo(s)
        return (len(p.nos) + len(p.fluxos), -s)

    return sorted(BPMN_CANDIDATOS, key=tamanho, reverse=True)[:BPMN_QUANTIDADE]


def casos() -> list[Caso]:
    lista: list[Caso] = []
    for tipo in Tipo:
        lista += [Caso(tipo, f"exemplo-{f().id}", f()) for f in _EXEMPLOS[tipo]]
        if tipo is Tipo.BPMN:
            lista += [Caso(tipo, f"semente-{s}", gerar_processo(s)) for s in _bpmn_maiores()]
        else:
            lista += [Caso(tipo, f"semente-{s}", _GERADORES[tipo](s)) for s in SEMENTES[tipo]]
    return lista


@dataclass
class Medicao:
    caso: Caso
    svgs: list[dict] = field(default_factory=list)
    console: list[str] = field(default_factory=list)
    avisos_console: list[str] = field(default_factory=list)
    erro_visor: str = ""
    avisos_verificador: list[str] = field(default_factory=list)
    partes: list[str] = field(default_factory=list)
    screenshot: Path | None = None

    @property
    def violacoes(self) -> list[str]:
        v = [f"console: {c}" for c in self.console]
        if self.erro_visor:
            v.append(f"visor: {self.erro_visor}")
        if not self.svgs and not self.erro_visor:
            v.append("nenhum SVG desenhado")
        v += [f"partes: {p}" for p in self.partes]
        for k, s in enumerate(self.svgs, start=1):
            parte = f"svg {k}: " if len(self.svgs) > 1 else ""
            v += [
                f"{parte}linha sobre texto: {r['traco']} cruza '{r['texto']}' em {r['expostos']}/{r['pontos']} "
                f"pontos (perto de x={r['x']}, y={r['y']})"
                for r in s["linha_sobre_texto"]
            ]
            v += [f"{parte}texto sobre texto: {p}" for p in s["texto_x_texto"]]
            v += [f"{parte}fundo cobre texto: {t}" for t in s["fundo_cobre_texto"]]
            v += [f"{parte}texto na borda ou fora da caixa: {t}" for t in s["texto_na_borda"]]
            v += [f"{parte}texto sobre figura: {t}" for t in s["texto_sobre_figura"]]
            v += [f"{parte}texto cortado: {t}" for t in s["texto_cortado"]]
            v += [f"{parte}{t}" for t in s["aresta_sob_rotulo_alheio"]]
        return v

    @property
    def ok(self) -> bool:
        return not self.violacoes

    @property
    def tamanho(self) -> str:
        return " + ".join(f"{s['largura']}x{s['altura']}" for s in self.svgs) or "—"

    def mensagem(self) -> str:
        linhas = [f"{self.caso.rotulo}: {len(self.violacoes)} violações; screenshot: {self.screenshot}"]
        linhas += [f"  - {v}" for v in self.violacoes[:25]]
        if len(self.violacoes) > 25:
            linhas.append(f"  ... e mais {len(self.violacoes) - 25}")
        return "\n".join(linhas)


def conferir_partes(d: DiagramaSequencia, svgs: list[dict]) -> list[str]:
    """Um SVG por parte, numeração contínua entre as partes e parte de até 12 mensagens sem altura excessiva."""
    partes = mermaid._partes(d.passos)
    erros = [f"{len(svgs)} SVGs para {len(partes)} partes"] if len(svgs) != len(partes) else []
    inicio = 1
    for k, (passos, s) in enumerate(zip(partes, svgs), start=1):
        n = mermaid._contar(passos)
        if sorted(s["numeracao"]) != list(range(inicio, inicio + n)):
            erros.append(f"parte {k}: numeração {s['numeracao']} em vez de {inicio} a {inicio + n - 1}")
        if n <= mermaid.MENSAGENS_POR_PARTE and s["altura"] > ALTURA_MAXIMA_PARTE:
            erros.append(f"parte {k}: {s['altura']} px de altura com {n} mensagens")
        inicio += n
    return erros


class EdgeAusente(RuntimeError):
    pass


_PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{titulo}</title>
<link rel="stylesheet" href="/static/css/estudio.css">
<link rel="stylesheet" href="/static/css/telas-projeto.css">{css}
</head><body>
<div class="app"><nav class="trilho"></nav><div class="app-principal"><main id="conteudo" style="max-width: none">
<div class="barra-diagrama">
  <div class="barra-grupo" role="group" aria-label="Zoom do diagrama">
    <button class="botao secundario pequeno" type="button" data-zoom="mais">Aproximar</button>
    <button class="botao secundario pequeno" type="button" data-zoom="menos">Afastar</button>
    <button class="botao secundario pequeno" type="button" data-zoom="ajustar">Ajustar à tela</button>
  </div>
</div>
<div class="diagrama-empilhado">
  <figure class="visor-moldura">
    <div id="visor" class="visor visor-{notacao}" data-notacao="{notacao}" data-fonte="/fonte/{rotulo}"
      data-id="{id}" role="img"><p class="nota" data-carregando>Carregando o diagrama…</p></div>
    <p class="erro-visor" id="erro-visor" role="alert" hidden></p>
  </figure>
</div>
</main></div></div>
<script src="/static/vendor/{biblioteca}"></script>
<script src="/static/js/diagrama.js"></script>
</body></html>
"""
_CSS_BPMN = """
<link rel="stylesheet" href="/static/vendor/bpmn-js/diagram-js.css">
<link rel="stylesheet" href="/static/vendor/bpmn-js/bpmn-js.css">"""


def _pagina(caso: Caso) -> str:
    e_bpmn = caso.tipo is Tipo.BPMN
    return _PAGINA.format(
        titulo=caso.rotulo,
        css=_CSS_BPMN if e_bpmn else "",
        notacao="bpmn" if e_bpmn else "mmd",
        rotulo=caso.rotulo,
        id=caso.modelo.id,
        biblioteca="bpmn-js/bpmn-navigated-viewer.production.min.js" if e_bpmn else "mermaid/mermaid.min.js",
    )


_DESENHADO = """() => !document.querySelector('#visor [data-carregando]')
  || !document.getElementById('erro-visor').hidden"""
_CONTEUDO = """() => {
  const v = document.getElementById('visor'), b = v.getBoundingClientRect();
  return {esquerda: b.left, topo: b.top, largura: v.scrollWidth, altura: v.scrollHeight,
          cabe: v.scrollWidth <= v.clientWidth + 1 && v.scrollHeight <= v.clientHeight + 1};
}"""


class Bancada:
    """Edge headless com a página de teste servida por rota. Use como gerenciador de contexto."""

    def __init__(self, saida: Path = SAIDA, guardar_todas: bool = False) -> None:
        self.saida = saida
        self.guardar_todas = guardar_todas
        self._fontes: dict[str, str] = {}
        self._paginas: dict[str, str] = {}
        self._pw: Playwright | None = None
        self._navegador: Browser | None = None

    def __enter__(self) -> Self:
        self._pw = sync_playwright().start()
        try:
            self._navegador = self._pw.chromium.launch(channel="msedge", headless=True)
        except Error as e:
            self._pw.stop()
            raise EdgeAusente(f"Microsoft Edge não encontrado para o Playwright (channel=msedge): {e}") from e
        return self

    def __exit__(self, *_: object) -> None:
        if self._navegador:
            self._navegador.close()
        if self._pw:
            self._pw.stop()

    def _servir(self, route: Route) -> None:
        caminho = urlparse(route.request.url).path
        if caminho.startswith("/pagina/"):
            corpo = self._paginas[caminho.removeprefix("/pagina/")]
            route.fulfill(
                body=corpo, content_type="text/html; charset=utf-8", headers={"content-security-policy": CSP}
            )
        elif caminho.startswith("/fonte/"):
            route.fulfill(
                body=self._fontes[caminho.removeprefix("/fonte/")], content_type="text/plain; charset=utf-8"
            )
        elif caminho.startswith("/static/"):
            arquivo = (ESTATICOS / caminho.removeprefix("/static/")).resolve()
            if ESTATICOS in arquivo.parents and arquivo.is_file():
                tipo = mimetypes.guess_type(arquivo.name)[0] or "application/octet-stream"
                route.fulfill(body=arquivo.read_bytes(), content_type=tipo)
            else:
                route.fulfill(status=404)
        else:
            route.fulfill(status=404)

    def _janela_bpmn(self, p: ProcessoBPMN) -> dict[str, int]:
        """Janela em que o visor comporta o layout inteiro: o "ajustar" do bpmn-js nunca amplia além de 100%."""
        c = bpmn.layout(p).participante
        largura = max(JANELA["width"], c.x2 + 600)
        altura = max(JANELA["height"], math.ceil((c.y2 + 200) / VISOR_VH) + 200)
        return {"width": largura, "height": altura}

    def medir(self, caso: Caso, sem_fundos: bool = False) -> Medicao:
        """`sem_fundos` tira os fundos opacos do diagrama.js antes de medir: é o controle negativo do detector."""
        assert self._navegador is not None, "use a Bancada dentro de um with"
        artefatos = renderizar(caso.modelo)
        assert artefatos.fonte, f"{caso.rotulo}: modelo inválido: {artefatos.erros}"
        medicao = Medicao(caso, avisos_verificador=list(artefatos.erros))
        self._fontes[caso.rotulo] = artefatos.fonte
        self._paginas[caso.rotulo] = _pagina(caso)
        e_bpmn = isinstance(caso.modelo, ProcessoBPMN)
        janela = self._janela_bpmn(caso.modelo) if e_bpmn else JANELA
        pagina = self._navegador.new_page(viewport=janela, locale="pt-BR")
        try:
            self._desenhar(pagina, caso, medicao, e_bpmn, sem_fundos)
        finally:
            pagina.close()
        return medicao

    def _desenhar(self, pagina: Page, caso: Caso, medicao: Medicao, e_bpmn: bool, sem_fundos: bool) -> None:
        def no_console(m) -> None:
            if m.type == "error":
                medicao.console.append(m.text)
            elif m.type == "warning":
                medicao.avisos_console.append(m.text)

        pagina.on("console", no_console)
        pagina.on("pageerror", lambda e: medicao.console.append(f"pageerror: {e}"))
        pagina.route(f"{ORIGEM}/**", self._servir)
        pagina.goto(f"{ORIGEM}/pagina/{caso.rotulo}")
        pagina.wait_for_function(_DESENHADO, timeout=60_000)
        pagina.evaluate("document.fonts.ready")
        erro = pagina.locator("#erro-visor")
        if erro.is_visible():
            medicao.erro_visor = erro.inner_text()
        else:
            if not e_bpmn:
                pagina.click("button[data-zoom='mais']")
                pagina.click("button[data-zoom='menos']")
            conteudo = pagina.evaluate(_CONTEUDO)
            if not conteudo["cabe"]:
                pagina.set_viewport_size(
                    {
                        "width": max(
                            JANELA["width"], math.ceil(conteudo["esquerda"] + conteudo["largura"] + 80)
                        ),
                        "height": max(JANELA["height"], math.ceil((conteudo["altura"] + 40) / VISOR_VH) + 40),
                    }
                )
                conteudo = pagina.evaluate(_CONTEUDO)
            assert conteudo["cabe"], f"{caso.rotulo}: o SVG não coube no visor: {conteudo}"
            if sem_fundos:
                pagina.evaluate("document.querySelectorAll('.fundo-rotulo').forEach(r => r.remove())")
            svgs = pagina.locator("#visor svg:not(svg svg):not(.bjs-powered-by svg)")
            medicao.svgs = [svgs.nth(k).evaluate(MEDICAO) for k in range(svgs.count())]
            if isinstance(caso.modelo, DiagramaSequencia):
                medicao.partes = conferir_partes(caso.modelo, medicao.svgs)
        if not medicao.ok or self.guardar_todas:
            destino = self.saida / caso.tipo.value / f"{caso.nome}{'-sem-fundos' if sem_fundos else ''}.png"
            destino.parent.mkdir(parents=True, exist_ok=True)
            pagina.locator(".visor-moldura").screenshot(path=str(destino))
            medicao.screenshot = destino


def rodar(lista: list[Caso], **opcoes: object) -> Iterator[Medicao]:
    with Bancada(**opcoes) as bancada:  # type: ignore[arg-type]
        for caso in lista:
            yield bancada.medir(caso)


def relatorio_json(medicoes: list[Medicao]) -> str:
    return json.dumps(
        [
            {
                "caso": m.caso.rotulo,
                "ok": m.ok,
                "tamanho": m.tamanho,
                "violacoes": m.violacoes,
                "avisos_console": m.avisos_console,
                "avisos_verificador": m.avisos_verificador,
                "screenshot": str(m.screenshot) if m.screenshot else None,
            }
            for m in medicoes
        ],
        ensure_ascii=False,
        indent=1,
    )
