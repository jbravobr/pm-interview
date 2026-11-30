"""Grava o tour do Estúdio de Requisitos: a aplicação real, dirigida no Edge, no ritmo da narração.

O script prepara a pasta de dados (dois projetos feitos antes, com o LLM de demonstração), sobe `uv run estudio`
com essa pasta e percorre a interface como as pessoas percorrem, uma cena por id do roteiro.yaml. O LLM é o da
configuração padrão da máquina, o Claude Code com o Opus; `--fake` troca pelo de demonstração, para ensaiar sem
custo. A análise, as rodadas, a alteração de resposta e a publicação acontecem durante a gravação.

A imagem vem do screencast do DevTools, a 1920x1080, de uma página com device_scale_factor 2: os quadros saem
com o texto nítido, e as fotos do manual saem da mesma página a 3840x2160. O cursor e o destaque de clique são o
cursor.js, injetado só nesta gravação, num contexto com `bypass_csp=True`; a aplicação segue com a CSP intacta.

Cada cena espera a narração terminar antes da próxima. `Ritmo.frase` segura uma ação até a frase que a descreve.
As esperas longas do modelo entram em `acelerar()`: o montar.py as encolhe e marca "acelerado Nx".

Uso:
    uv run python scripts/video/gravar.py [--fake] [--limpar] [--manual docs/manual/img]

Saída em data/video/gravacao/: quadros/, linha.json (cenas, trechos acelerados, notas e quadros), fotos.json,
servidor.log e baixados/. As fotos do manual vão para --manual (padrão: data/video/gravacao/manual).
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx
from playwright.sync_api import BrowserContext, Locator, Page, sync_playwright
from playwright.sync_api import TimeoutError as Esgotado

sys.path.insert(0, str(Path(__file__).parent))
from linha import ATRASO_FALA, MINIMO_S, Acelerado, Linha, Marca, Nota, Quadro, Relogio

RAIZ = Path(__file__).resolve().parents[2]
SAMPLES = RAIZ / "samples" / "transcricoes"
CURSOR = Path(__file__).with_name("cursor.js")
LARGURA, ALTURA = 1920, 1080
CELULAR = {"width": 390, "height": 844}
TAREFA_MAX_MS = 40 * 60 * 1000
FOLGA_FIM = 0.5  # depois do fim da narração, antes da próxima cena

PROJETO = "Capital de Giro PJ"
ENTREVISTA = "ENT-0001"
RESPOSTA_LIVRE = "Confirmo a recomendação, mas a área de crédito revisa este ponto a cada seis meses."
MOTIVO = "A área revisou a política com o comitê de crédito e mudou o critério."


# ---------------------------------------------------------------------------------------------------------------
# Dados preparados antes da gravação: dois projetos com o LLM de demonstração, para o painel não começar vazio.
# ---------------------------------------------------------------------------------------------------------------


def preparar(dados: Path) -> None:
    from estudio.connectors import ConfiguracaoConectores
    from estudio.diagrams import renderizar
    from estudio.domain.models import Entrevistado, Segmento, StatusPergunta
    from estudio.llm import ConfiguracaoLLM
    from estudio.pipeline.questionamento import fronteira
    from estudio.servicos import Arquivo, Estudio
    from estudio.web.config import USUARIOS_DEV_PADRAO, usuarios_dev

    u = usuarios_dev(USUARIOS_DEV_PADRAO)
    est = Estudio.configurado(
        dados,
        renderizar,
        dominio="bancario",
        llm=ConfiguracaoLLM(_env_file=None, provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None),
    )

    def abertas(projeto: str, ent: str):
        perguntas = fronteira(est.workspace(projeto).listar_perguntas(ent))
        return [p for p in perguntas if p.status is StatusPergunta.ABERTA]

    def arquivo(nome: str) -> list[Arquivo]:
        return [Arquivo(nome, (SAMPLES / nome).read_bytes())]

    cartoes = est.criar_projeto(
        u["ana"],
        nome="Cartões PF",
        descricao="Contestação de compras no cartão de crédito de pessoa física, do atendimento à bandeira.",
        segmento=Segmento.PF,
        produtos=["cartão de crédito"],
    )
    e = est.criar_entrevista(
        u["ana"],
        cartoes.id,
        titulo="Contestação de compra no cartão",
        area="Cartões PF",
        entrevistados=[
            Entrevistado(nome="Rodrigo Siqueira", cargo="Atendimento PF", area="Atendimento"),
            Entrevistado(nome="Camila Antunes", cargo="Especialista de cartões", area="Cartões"),
            Entrevistado(nome="Eduardo Barreto", cargo="Prevenção a fraudes", area="Fraudes"),
        ],
        produto="cartão de crédito",
        segmento=Segmento.PF,
        data="2026-11-18",
    )
    est.carregar_transcricoes(u["ana"], cartoes.id, e.id, arquivo("b-contestacao-cartao-pf.vtt"))
    est.analisar_entrevista(u["ana"], cartoes.id, e.id)
    est.iniciar_questionamento(u["ana"], cartoes.id, e.id)
    for _ in range(12):
        if not (lista := abertas(cartoes.id, e.id)):
            break
        est.responder_perguntas(u["bruno"], cartoes.id, e.id, {p.id: "sim" for p in lista})
    est.confirmar_entendimento(u["bruno"], cartoes.id, e.id)
    ws = est.workspace(cartoes.id)
    for r in est.requisitos_da_entrevista(ws, ws.ler_entrevista(e.id))[:5]:
        est.transicionar_requisito(u["ana"], cartoes.id, r.id, "enviar_revisao")
        est.transicionar_requisito(u["bruno"], cartoes.id, r.id, "validar")
        est.transicionar_requisito(u["carla"], cartoes.id, r.id, "aprovar")
    est.publicar(u["carla"], cartoes.id, e.id, chave_rastreador="CART")

    invest = est.criar_projeto(
        u["ana"],
        nome="Investimentos PF",
        descricao="Perfil de investidor (suitability) visível no CRM do gerente.",
        segmento=Segmento.PF,
        produtos=["investimentos", "CRM"],
    )
    e2 = est.criar_entrevista(
        u["ana"],
        invest.id,
        titulo="Suitability no CRM",
        area="Investimentos PF",
        entrevistados=[
            Entrevistado(nome="Beatriz Cunha", cargo="Produtos de investimento", area="Investimentos PF"),
            Entrevistado(nome="Leandro Matos", cargo="CRM", area="Tecnologia"),
        ],
        produto="investimentos",
        segmento=Segmento.PF,
        data="2026-11-21",
    )
    est.carregar_transcricoes(u["ana"], invest.id, e2.id, arquivo("c-suitability-crm-pf.txt"))
    est.analisar_entrevista(u["ana"], invest.id, e2.id)
    est.iniciar_questionamento(u["ana"], invest.id, e2.id)
    lista = abertas(invest.id, e2.id)
    if len(lista) > 1:
        est.responder_perguntas(u["bruno"], invest.id, e2.id, {lista[0].id: "sim"})


def apagar(pasta: Path) -> None:
    """Os objetos do Git ficam somente leitura no Windows; o rmtree precisa liberar cada um antes."""

    def liberar(funcao, caminho, _erro) -> None:
        os.chmod(caminho, stat.S_IWRITE)
        funcao(caminho)

    shutil.rmtree(pasta, onerror=liberar)


def transcricoes_em_partes(destino: Path) -> list[Path]:
    """A reunião de capital de giro em duas partes, como se tivesse sido gravada em dois arquivos."""
    linhas = (SAMPLES / "a-capital-giro-pj.txt").read_text(encoding="utf-8").splitlines(keepends=True)
    meio = len(linhas) // 2
    destino.mkdir(parents=True, exist_ok=True)
    partes = []
    for k, trecho in enumerate((linhas[:meio], linhas[meio:]), start=1):
        p = destino / f"capital-giro-pj-parte-{k}.txt"
        p.write_text("".join(trecho), encoding="utf-8")
        partes.append(p)
    return partes


# ---------------------------------------------------------------------------------------------------------------
# Servidor: `uv run estudio` com a pasta de dados dedicada.
# ---------------------------------------------------------------------------------------------------------------


@contextmanager
def servidor(dados: Path, porta: int, fake: bool, log: Path) -> Iterator[str]:
    env = {**os.environ, "ESTUDIO_DADOS": str(dados), "ESTUDIO_PORTA": str(porta), "PYTHONUTF8": "1"}
    if fake:
        env["ESTUDIO_LLM_PROVEDOR"] = "fake"
    base = f"http://127.0.0.1:{porta}"
    with log.open("w", encoding="utf-8") as saida:
        proc = subprocess.Popen(
            ["uv", "run", "estudio"], cwd=RAIZ, env=env, stdout=saida, stderr=subprocess.STDOUT
        )
        try:
            for _ in range(240):
                try:
                    if httpx.get(f"{base}/entrar", timeout=1).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if proc.poll() is not None:
                    raise RuntimeError(f"o servidor saiu com {proc.returncode}; veja {log}")
                time.sleep(0.5)
            else:
                raise RuntimeError(f"o servidor não respondeu em 120 s; veja {log}")
            yield base
        finally:
            encerrar(proc)


def encerrar(proc: subprocess.Popen) -> None:
    """O `uv run` sobe o estudio.exe, que sobe o Python: no Windows, só a árvore inteira solta a porta e o log."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------------------------------------------------------
# Gravador: screencast, quadros, linha do tempo e fotos do manual.
# ---------------------------------------------------------------------------------------------------------------


@dataclass
class Foto:
    arquivo: str
    mostra: str
    tela: str
    papel: str
    passo: str


class Gravador:
    def __init__(self, saida: Path, manual: Path):
        self.saida = saida
        self.manual = manual
        self.quadros_dir = saida / "quadros"
        self.quadros_dir.mkdir(parents=True, exist_ok=True)
        manual.mkdir(parents=True, exist_ok=True)
        self.linha = Linha()
        self.fotos: list[Foto] = []
        self.pausado = False
        self.acelerando = False
        self._ultimo = 0.0
        self._cdp = None
        self._fonte = ""
        self.passo = ""
        self.no_ritmo = True  # False: ensaio rápido, sem esperar a narração

    # --- screencast ---

    def ligar(self, pagina: Page, fonte: str) -> None:
        """Passa a gravar `pagina`. Só uma página grava de cada vez."""
        self.desligar()
        cdp = pagina.context.new_cdp_session(pagina)
        cdp.on("Page.screencastFrame", lambda p: self._quadro(cdp, p))
        largura, altura = (LARGURA, ALTURA) if fonte == "tela" else (LARGURA, 1000)
        cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 92, "maxWidth": largura, "maxHeight": altura, "everyNthFrame": 1},
        )
        self._cdp, self._fonte = cdp, fonte

    def desligar(self) -> None:
        if self._cdp is not None:
            with suppress(Exception):  # a página pode já ter fechado
                self._cdp.send("Page.stopScreencast")
                self._cdp.detach()
            self._cdp = None

    def _quadro(self, cdp, p: dict) -> None:
        try:
            cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]})
        except Exception:  # noqa: BLE001 - sessão encerrada entre o quadro e o ack
            return
        t = float(p["metadata"]["timestamp"])
        if self.pausado or (self.acelerando and t - self._ultimo < 0.25):
            return
        self._ultimo = t
        nome = f"{len(self.linha.quadros):06d}.jpg"
        (self.quadros_dir / nome).write_bytes(base64.b64decode(p["data"]))
        self.linha.quadros.append(Quadro(t, nome, self._fonte))

    # --- linha do tempo ---

    def relogio(self) -> Relogio:
        return Relogio(0.0, self.linha.acelerados)

    @contextmanager
    def acelerar(self) -> Iterator[None]:
        """Trecho de espera: no vídeo, ele encolhe e ganha o rótulo "acelerado Nx"."""
        inicio = time.time()
        self.acelerando = True
        try:
            yield
        finally:
            self.acelerando = False
            fim = time.time()
            if fim - inicio >= MINIMO_S:
                self.linha.acelerados.append(Acelerado(inicio, fim))
                print(f"    acelerado: {fim - inicio:.0f} s reais")

    def nota(self, texto: str, duracao: float = 4.5) -> None:
        self.linha.notas.append(Nota(time.time(), texto, duracao))

    # --- fotos do manual ---

    def foto(self, pagina: Page, slug: str, mostra: str, papel: str, *, avisos: bool = False) -> None:
        """Foto do viewport, sem o cursor e, por padrão, sem as notificações. Os quadros param durante a foto."""
        numero = len(self.fotos) + 1
        arquivo = f"{numero:02d}-{slug}.png"
        self.pausado = True
        try:
            pagina.evaluate("([a]) => window.__demo && window.__demo.ocultar(true, a)", [avisos])
            pagina.wait_for_timeout(120)
            pagina.screenshot(path=str(self.manual / arquivo))
            pagina.evaluate("() => window.__demo && window.__demo.ocultar(false, false)")
            pagina.wait_for_timeout(120)
        finally:
            self.pausado = False
        tela = pagina.url.split("://", 1)[-1].split("/", 1)[-1]
        self.fotos.append(Foto(arquivo, mostra, "/" + tela, papel, self.passo))
        print(f"    foto {arquivo}")

    def salvar(self) -> None:
        self.linha.salvar(self.saida / "linha.json")
        self.salvar_fotos()

    def salvar_fotos(self) -> None:
        (self.saida / "fotos.json").write_text(
            json.dumps([asdict(f) for f in self.fotos], ensure_ascii=False, indent=1), encoding="utf-8"
        )


# ---------------------------------------------------------------------------------------------------------------
# Ator: mouse e teclado em velocidade humana, com o cursor visível.
# ---------------------------------------------------------------------------------------------------------------


class Ator:
    def __init__(self, pagina: Page):
        self.p = pagina
        self.x, self.y = LARGURA * 0.62, ALTURA * 0.45

    def esperar(self, segundos: float) -> None:
        self.p.wait_for_timeout(int(segundos * 1000))

    def mover_para(self, x: float, y: float, duracao: float | None = None) -> None:
        distancia = math.hypot(x - self.x, y - self.y)
        if duracao is None:
            duracao = min(0.9, max(0.3, 0.25 + distancia / 1800))
        passos = max(2, int(duracao / 0.018))
        x0, y0 = self.x, self.y
        for k in range(1, passos + 1):
            f = k / passos
            f = f * f * (3 - 2 * f)  # suaviza a partida e a chegada
            self.p.mouse.move(x0 + (x - x0) * f, y0 + (y - y0) * f)
            self.p.wait_for_timeout(14)
        self.x, self.y = x, y

    def reposicionar(self) -> None:
        """Depois de uma navegação, o cursor reaparece onde estava."""
        self.p.mouse.move(self.x, self.y)

    def rolar_ate(self, alvo: Locator, bloco: str = "center") -> None:
        alvo.first.evaluate("(el, b) => el.scrollIntoView({behavior: 'smooth', block: b})", bloco)
        self.assentar()

    def rolar(self, pixels: int) -> None:
        self.p.evaluate("(y) => window.scrollBy({top: y, behavior: 'smooth'})", pixels)
        self.assentar()

    def topo(self) -> None:
        self.p.evaluate("() => window.scrollTo({top: 0, behavior: 'smooth'})")
        self.assentar()

    def assentar(self) -> None:
        anterior = None
        for _ in range(30):
            self.p.wait_for_timeout(110)
            atual = self.p.evaluate("() => window.scrollY")
            if atual == anterior:
                break
            anterior = atual
        self.esperar(0.15)

    def centro(self, alvo: Locator) -> tuple[float, float]:
        """O meio da primeira linha do elemento: um link que quebra em duas linhas não cobre o meio da caixa."""
        caixa = alvo.first.evaluate(
            """el => { const r = el.getClientRects()[0] || el.getBoundingClientRect();
                       return {x: r.left, y: r.top, width: r.width, height: r.height}; }"""
        )
        if not caixa["width"] and not caixa["height"]:
            raise RuntimeError(f"elemento sem caixa visível: {alvo}")
        return caixa["x"] + caixa["width"] / 2, caixa["y"] + min(caixa["height"] / 2, 40)

    def visivel(self, alvo: Locator) -> None:
        caixa = alvo.first.bounding_box()
        altura = self.p.viewport_size["height"] if self.p.viewport_size else ALTURA
        if caixa is None or caixa["y"] < 70 or caixa["y"] + min(caixa["height"], 120) > altura - 20:
            self.rolar_ate(alvo)

    def apontar(self, alvo: Locator, pausa: float = 0.35) -> None:
        self.visivel(alvo)
        self.mover_para(*self.centro(alvo))
        self.esperar(pausa)

    def clicar(self, alvo: Locator, pausa: float = 0.25) -> None:
        self.apontar(alvo, 0.18)
        self.p.mouse.down()
        self.p.wait_for_timeout(70)
        self.p.mouse.up()
        self.esperar(pausa)

    def digitar(self, alvo: Locator, texto: str, intervalo_ms: int = 45, limpar: bool = False) -> None:
        self.clicar(alvo, 0.15)
        if limpar:
            self.p.keyboard.press("Control+A")
            self.p.keyboard.press("Delete")
        self.p.keyboard.type(texto, delay=intervalo_ms)
        self.esperar(0.2)

    def selecionar(self, alvo: Locator, valor: str) -> None:
        """Lista nativa: o headless não desenha o menu aberto, então o cursor aponta e a opção troca."""
        self.apontar(alvo, 0.2)
        self.p.evaluate("([x, y]) => window.__demo && window.__demo.onda(x, y)", [self.x, self.y])
        alvo.first.select_option(valor)
        self.esperar(0.5)

    def tocar(self, alvo: Locator, pausa: float = 0.5) -> None:
        """Toque na tela do celular; o cursor.js desenha a onda no ponto tocado."""
        self.visivel(alvo)
        x, y = self.centro(alvo)
        self.p.touchscreen.tap(x, y)
        self.esperar(pausa)


# ---------------------------------------------------------------------------------------------------------------
# Ritmo: cada cena acompanha a narração pré-gerada.
# ---------------------------------------------------------------------------------------------------------------


class Ritmo:
    def __init__(self, gravador: Gravador, ator_ou_pagina: Callable[[], Page], cena: dict):
        self.g = gravador
        self.pagina = ator_ou_pagina
        self.cena = cena
        self.inicio = time.time()
        self.ponteiro = 0

    def decorrido(self) -> float:
        r = self.g.relogio()
        return r.saida(time.time()) - r.saida(self.inicio)

    def _ate(self, alvo: float) -> None:
        if not self.g.no_ritmo:
            return
        while self.decorrido() < alvo:
            self.pagina().wait_for_timeout(int(min(0.2, alvo - self.decorrido() + 0.01) * 1000))

    def frase(self, trecho: str) -> None:
        """Segura a ação até a narração chegar à primeira frase (daqui em diante) que contém `trecho`."""
        frases = self.cena["frases"]
        for k in range(self.ponteiro, len(frases)):
            if trecho in frases[k]["texto"]:
                self.ponteiro = k
                self._ate(ATRASO_FALA + frases[k]["inicio"])
                return
        raise KeyError(
            f"cena {self.cena['id']}: nenhuma frase com {trecho!r} a partir da frase {self.ponteiro}"
        )

    def fim(self) -> None:
        self._ate(ATRASO_FALA + self.cena["duracao"] + FOLGA_FIM)


# ---------------------------------------------------------------------------------------------------------------
# O tour.
# ---------------------------------------------------------------------------------------------------------------

CENAS: dict[str, Callable[[Tour, Ritmo], None]] = {}


def exato(rotulo: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*{re.escape(rotulo)}\s*$")


def cena(id_: str):
    def registrar(f):
        CENAS[id_] = f
        return f

    return registrar


class Tour:
    def __init__(self, base: str, dados: Path, g: Gravador, ctx: BrowserContext, ctx_cel: BrowserContext,
                 narracao: dict, partes: list[Path], saida: Path, fake: bool):  # fmt: skip
        self.base = base
        self.dados = dados
        self.g = g
        self.ctx_cel = ctx_cel
        self.p = ctx.new_page()
        self.a = Ator(self.p)
        self.narracao = {c["id"]: c for c in narracao["cenas"]}
        self.partes = partes
        self.baixados = saida / "baixados"
        self.baixados.mkdir(parents=True, exist_ok=True)
        self.fake = fake
        self.usuario = ""
        self.projeto = ""
        self.tarefa_questionamento = ""
        self.alterada = ""
        self.cel: Page | None = None
        self.aprovados: list[str] = []

    # --- caminhos e estado do workspace (só leitura) ---

    @property
    def raiz(self) -> str:
        return f"/projetos/{self.projeto}"

    @property
    def ent(self) -> str:
        return f"{self.raiz}/entrevistas/{ENTREVISTA}"

    def ws(self):
        from estudio.store.workspace import Workspace

        return Workspace(self.dados / "workspaces", self.projeto)

    def perguntas(self):
        return self.ws().listar_perguntas(ENTREVISTA)

    # --- navegação ---

    def ir(self, caminho: str) -> None:
        self.p.goto(self.base + caminho)
        self.p.wait_for_load_state("networkidle")
        self.a.reposicionar()

    def depois_de_navegar(self) -> None:
        self.p.wait_for_load_state("networkidle")
        self.a.reposicionar()
        self.a.esperar(0.4)

    def clicar_e_navegar(self, alvo: Locator, pausa: float = 0.2) -> None:
        with self.p.expect_navigation():
            self.a.clicar(alvo, pausa)
        self.depois_de_navegar()

    def no_projeto(self) -> None:
        """Do painel, entra no projeto pelo cartão; o menu lateral só lista as telas do projeto dentro dele."""
        if not self.p.locator("nav.trilho .trilho-projeto").count():
            self.clicar_e_navegar(self.p.locator(".cartao-projeto h3 a", has_text=PROJETO))

    def menu(self, rotulo: str) -> None:
        self.clicar_e_navegar(self.p.locator("nav.trilho li a").filter(has_text=exato(rotulo)))

    def aba(self, rotulo: str) -> None:
        self.clicar_e_navegar(self.p.locator("nav.abas a").filter(has_text=exato(rotulo)))

    def confirmar_dialogo(self) -> None:
        dialogo = self.p.locator("#dialogo-confirmar[open]")
        try:
            dialogo.wait_for(timeout=2500)
        except Esgotado:
            return
        self.a.esperar(0.8)
        self.clicar_e_navegar(self.p.locator("[data-dialogo-confirmar]"))

    def entrar(self, login: str) -> None:
        """Troca de usuário pela interface: Sair, escolher a pessoa, Entrar."""
        if self.usuario:
            self.clicar_e_navegar(self.p.locator("form[action='/sair'] button"))
        self.a.clicar(self.p.locator(f"label[for=login-{login}]"), 0.4)
        self.clicar_e_navegar(self.p.locator("form[action='/entrar'] button[type=submit]"))
        self.usuario = login

    def baixar(self, alvo: Locator) -> str:
        with self.p.expect_download() as info:
            self.a.clicar(alvo, 0.3)
        d = info.value
        destino = self.baixados / d.suggested_filename
        d.save_as(destino)
        self.g.nota(f"Arquivo baixado: {d.suggested_filename}")
        return d.suggested_filename

    def foto(self, slug: str, mostra: str, *, avisos: bool = False, pagina: Page | None = None) -> None:
        self.g.foto(pagina or self.p, slug, mostra, self.usuario, avisos=avisos)

    # --- tarefas em segundo plano ---

    def estado_tarefa(self, url: str) -> str:
        return self.p.request.get(f"{self.base}{url}?formato=json").json()["estado"]

    def esperar_tarefa(self, tempo_real: float = 8.0) -> None:
        """Na página da tarefa: alguns segundos em tempo real, o resto acelerado, até o fim. Falha se a tarefa
        não concluir."""
        self.p.wait_for_url(re.compile(r".*/tarefas/[0-9a-f]{32}$"))
        terminada = "[data-tarefa]:not([data-estado=na_fila]):not([data-estado=rodando])"
        try:
            self.p.wait_for_selector(terminada, timeout=int(tempo_real * 1000))
        except Esgotado:
            with self.g.acelerar():
                self.p.wait_for_selector(terminada, timeout=TAREFA_MAX_MS)
        self.a.esperar(1.0)
        estado = self.p.get_attribute("[data-tarefa]", "data-estado")
        if estado != "concluida":
            raise RuntimeError(f"tarefa terminou {estado}: {self.p.inner_text('[data-tarefa-resultado]')}")

    def ver_resultado(self) -> None:
        self.clicar_e_navegar(self.p.locator("[data-tarefa-resultado] a").first)

    def esperar_tarefa_fora(self, url: str) -> None:
        """Espera, acelerada, uma tarefa que roda enquanto a pessoa está em outra tela."""
        if self.estado_tarefa(url) in ("na_fila", "rodando"):
            with self.g.acelerar():
                while self.estado_tarefa(url) in ("na_fila", "rodando"):
                    self.p.wait_for_timeout(1500)
        if self.estado_tarefa(url) != "concluida":
            raise RuntimeError(f"tarefa {url} terminou {self.estado_tarefa(url)}")

    # --- questionamento ---

    def marcar_cartao(self, pergunta: Locator, valor: str) -> None:
        """Escolhe uma opção de resposta clicando no cartão (o rádio fica escondido sob ele)."""
        self.a.clicar(pergunta.locator(f"label.opcao-cartao:has(input[value='{valor}'])"), 0.35)

    def responder_rodada(self, rapido: bool = True) -> bool:
        """Aceita a recomendação de cada pergunta aberta e registra. Devolve False se não havia o que responder."""
        self.aba("Questionamento")
        fieldsets = self.p.locator("form[data-rascunhos] fieldset[data-rascunho]")
        if not fieldsets.count():
            return False
        for k in range(fieldsets.count()):
            fs = fieldsets.nth(k)
            if fs.locator("input[type=radio]:checked").count():
                continue
            if rapido and k >= 6:
                fs.locator("input[value=sim]").check(force=True)
            else:
                self.marcar_cartao(fs, "sim")
        self.registrar()
        return True

    def registrar(self) -> None:
        self.a.rolar_ate(self.p.locator(".barra-envio"))
        self.clicar_e_navegar_ou_dialogo(
            self.p.locator("form[data-rascunhos] .barra-envio button[type=submit]")
        )

    def clicar_e_navegar_ou_dialogo(self, alvo: Locator) -> None:
        self.a.clicar(alvo, 0.3)
        dialogo = self.p.locator("#dialogo-confirmar[open]")
        try:
            dialogo.wait_for(timeout=1500)
            self.a.esperar(0.6)
            self.clicar_e_navegar(self.p.locator("[data-dialogo-confirmar]"))
        except Esgotado:
            self.depois_de_navegar()

    def ate_fronteira_vazia(self) -> None:
        for _ in range(12):
            if not self.responder_rodada():
                return
            self.esperar_tarefa(tempo_real=4.0)
            self.ver_resultado()

    def alvo_da_alteracao(self):
        """A pergunta respondida pela área com mais dependentes e com uma opção diferente da resposta atual."""
        perguntas = self.perguntas()
        dependentes = {p.id: [q for q in perguntas if p.id in q.depende_de] for p in perguntas}
        candidatas = [p for p in perguntas if p.status.value == "respondida" and p.respondida_por]
        candidatas.sort(key=lambda p: (len(dependentes[p.id]), bool(p.opcoes)), reverse=True)
        if not candidatas:
            raise RuntimeError("nenhuma pergunta respondida para alterar")
        return candidatas[0], dependentes[candidatas[0].id]

    # --- execução ---

    def rodar(self, ids: list[str]) -> None:
        faltam = [i for i in ids if i not in CENAS]
        if faltam:
            raise RuntimeError(f"cenas sem função no gravar.py: {faltam}")
        self.p.goto(f"{self.base}/entrar")
        self.p.wait_for_load_state("networkidle")
        self.g.ligar(self.p, "tela")
        self.a.reposicionar()
        self.a.esperar(1.0)
        for id_ in ids:
            narr = self.narracao[id_]
            print(f"[{time.strftime('%H:%M:%S')}] cena {id_} ({narr['duracao']:.1f} s de fala)")
            self.g.passo = narr["titulo"]
            marca = Marca(id_, time.time())
            self.g.linha.cenas.append(marca)
            ritmo = Ritmo(
                self.g, lambda: self.cel if self.g._fonte == "celular" and self.cel else self.p, narr
            )
            CENAS[id_](self, ritmo)
            ritmo.fim()
            marca.fim = time.time()
            self.g.salvar()
        self.a.esperar(1.5)
        self.g.desligar()
        self.g.salvar()


# --- cenas --------------------------------------------------------------------------------------------------


@cena("abertura")
def _abertura(t: Tour, r: Ritmo) -> None:
    t.a.apontar(t.p.locator(".entrada-marca"), 1.0)
    r.frase("Cada requisito")
    t.a.apontar(t.p.locator(".entrada-cartao h1"), 0.5)
    t.foto("entrar", "Tela Entrar do modo de desenvolvimento, com os quatro usuários e os papéis.")


@cena("login")
def _login(t: Tour, r: Ritmo) -> None:
    for trecho, login in (
        ("Ana é", "ana"),
        ("Bruno", "bruno"),
        ("Carla", "carla"),
        ("Administração", "admin"),
    ):
        r.frase(trecho)
        t.a.apontar(t.p.locator(f"label[for=login-{login}]"), 0.3)
    r.frase("No banco")
    t.a.apontar(t.p.locator(".entrada-cartao > p.nota"), 0.5)
    r.frase("Vamos entrar")
    t.entrar("admin")


@cena("painel")
def _painel(t: Tour, r: Ritmo) -> None:
    t.foto("painel", "Painel com os indicadores, as entrevistas por etapa e os requisitos por situação.")
    r.frase("Os indicadores")
    for kpi in t.p.locator(".kpis .kpi").all()[:5]:
        t.a.apontar(kpi, 0.45)
    r.frase("Os dois projetos")
    t.a.rolar_ate(t.p.locator("#projetos"), "start")
    t.a.apontar(t.p.locator(".cartao-projeto").first, 0.6)
    t.foto("painel-projetos", "Cartões dos projetos no painel, com entrevistas, requisitos e custo do mês.")
    r.frase("Os gráficos")
    t.a.rolar_ate(t.p.locator("#t-etapas"), "start")
    t.a.apontar(t.p.locator("#t-etapas"), 0.5)
    t.a.apontar(t.p.locator("#t-situacao"), 0.5)
    r.frase("No pé do menu")
    t.a.topo()
    t.a.apontar(t.p.locator(".selo-llm"), 0.8)


@cena("config-llm")
def _config_llm(t: Tour, r: Ritmo) -> None:
    t.menu("Configurações")
    t.foto(
        "config-llm", "Configurações, aba Modelo de linguagem: o provedor em uso e de onde vem cada valor."
    )
    r.frase("Há um cartão")
    cartoes = t.p.locator(".config-lista article.config-cartao")
    for k in range(cartoes.count()):
        t.a.rolar_ate(cartoes.nth(k), "center")
        t.a.apontar(cartoes.nth(k).locator("h3"), 0.25)
    r.frase("O botão Testar conexão")
    ativo = t.p.locator("article.config-cartao.estado-ativo")
    t.a.rolar_ate(ativo, "center")
    with t.g.acelerar():
        t.a.clicar(ativo.locator("form[data-testar] button"), 0.3)
        ativo.locator(".config-resultado .resultado-teste").wait_for(timeout=180_000)
    t.a.apontar(ativo.locator(".config-resultado"), 0.8)
    t.foto("config-llm-teste", "Teste de conexão do provedor em uso: latência, tokens e custo da chamada.")


@cena("config-fontes")
def _config_fontes(t: Tour, r: Ritmo) -> None:
    t.aba("Fontes e publicação")
    t.foto(
        "config-fontes", "Aba Fontes e publicação: fontes de fatos, o Estúdio e os destinos da publicação."
    )
    r.frase("Confluence")
    cartoes = t.p.locator(".config-lista article.config-cartao")
    for k in range(cartoes.count()):
        t.a.rolar_ate(cartoes.nth(k), "center")
        t.a.apontar(cartoes.nth(k).locator("h3"), 0.35)
    r.frase("Nesta gravação")
    demo = t.p.locator("article.config-cartao:has(form[action='/configuracoes/conexoes/fake/testar'])")
    t.a.rolar_ate(demo, "center")
    r.frase("O teste de conexão")
    t.a.clicar(demo.locator("form[data-testar] button"), 0.3)
    demo.locator(".config-resultado .resultado-teste").wait_for(timeout=60_000)
    t.a.apontar(demo.locator(".config-resultado"), 0.8)
    t.foto("config-fontes-teste", "Teste de conexão da fonte de demonstração, com o resultado no cartão.")
    t.a.rolar_ate(t.p.locator("#publicacao"), "center")
    t.foto(
        "config-publicacao",
        "Destino da publicação: rastreador e wiki escolhidos entre os conectores habilitados.",
    )


@cena("config-precos")
def _config_precos(t: Tour, r: Ritmo) -> None:
    t.aba("Preços e câmbio")
    t.a.rolar_ate(t.p.locator("#precos"), "start")
    t.a.apontar(t.p.locator("#precos table"), 0.6)
    t.foto("config-precos", "Tabela de preços por milhão de tokens de cada modelo.")
    r.frase("Aqui também")
    t.a.rolar_ate(t.p.locator("#cambio"), "center")
    r.frase("Vamos definir")
    t.a.digitar(t.p.locator("#cambio-usd_brl"), "5,35", intervalo_ms=160, limpar=True)
    t.clicar_e_navegar(t.p.locator("form[action='/configuracoes/custos/taxa'] button[type=submit]"))
    t.a.rolar_ate(t.p.locator("#cambio"), "center")
    t.foto("config-cambio", "Câmbio USD para BRL salvo: a partir dele, os custos aparecem também em reais.")
    r.frase("A aba Auditoria global")
    t.aba("Auditoria global")
    t.foto(
        "auditoria-global",
        "Auditoria global: entradas, saídas, mudanças de configuração e testes de conexão.",
    )
    r.frase("Uma última nota")
    t.g.nota("ESTUDIO_AUTH=entra liga o login pelo Microsoft Entra ID", 7.0)
    t.a.apontar(t.p.locator("h1"), 0.5)


@cena("projeto")
def _projeto(t: Tour, r: Ritmo) -> None:
    t.entrar("ana")
    r.frase("Ana cria")
    t.a.clicar(t.p.locator(".cabecalho-acoes a[href='#novo-projeto']"), 0.3)
    t.a.rolar_ate(t.p.locator("#novo-projeto"), "center")
    t.a.digitar(t.p.locator("#np-nome"), PROJETO)
    t.a.selecionar(t.p.locator("#np-segmento"), "PJ")
    t.a.digitar(
        t.p.locator("#np-descricao"),
        "Renovação do limite de capital de giro para empresas, do pedido do gerente à decisão de alçada.",
        intervalo_ms=22,
    )
    t.a.digitar(t.p.locator("#np-produtos"), "capital de giro, renovação de limite", intervalo_ms=30)
    t.foto("novo-projeto", "Formulário Novo projeto preenchido: nome, segmento, descrição e produtos.")
    r.frase("Ao criar")
    t.clicar_e_navegar(t.p.locator("form[action='/projetos'] button[type=submit]"))
    t.projeto = t.p.url.rstrip("/").rsplit("/", 1)[-1]
    t.foto(
        "projeto-criado",
        "Visão geral do projeto recém-criado, com o id do repositório no cabeçalho.",
        avisos=True,
    )


@cena("entrevista")
def _entrevista(t: Tour, r: Ritmo) -> None:
    form = t.p.locator(f"form[action='{t.raiz}/entrevistas']")
    t.a.rolar_ate(form, "start")
    t.a.digitar(form.locator("[name=titulo]"), "Renovação de capital de giro")
    t.a.digitar(form.locator("[name=area]"), "Crédito PJ")
    t.a.digitar(form.locator("[name=produto]"), "capital de giro")
    t.a.selecionar(form.locator("[name=segmento]"), "PJ")
    t.a.apontar(form.locator("[name=data]"), 0.2)
    form.locator("[name=data]").fill("2026-11-24")
    r.frase("Os entrevistados")
    pessoas = [
        ("Marcelo Tavares", "Gerente PJ", "Comercial PJ", "mtavares"),
        ("Patrícia Lemos", "Analista de crédito", "Crédito PJ", ""),
        ("Fábio Nogueira", "Coordenador de crédito PJ", "Crédito PJ", "fnogueira"),
    ]
    for n, (nome, cargo, area, contato) in enumerate(pessoas, start=1):
        if n == 3:
            r.frase("O botão Adicionar")
            t.a.clicar(form.locator("[data-adicionar-entrevistado]"), 0.4)
        for campo, valor in (("nome", nome), ("cargo", cargo), ("area", area), ("contato", contato)):
            if valor:
                t.a.digitar(form.locator(f"[name='entrevistados-{n}-{campo}']"), valor, intervalo_ms=32)
    t.a.rolar_ate(form.locator("[data-entrevistados]"), "center")
    t.foto("nova-entrevista", "Formulário Nova entrevista com três entrevistados estruturados.")
    t.clicar_e_navegar(form.locator("button[type=submit]"))
    t.foto(
        "entrevista-criada",
        "Entrevista criada: próximos passos, entrevistados e a área de carregar transcrições.",
    )


@cena("upload")
def _upload(t: Tour, r: Ritmo) -> None:
    zona = t.p.locator("[data-soltar]")
    t.a.rolar_ate(zona, "center")
    r.frase("Ana arrasta")
    conteudos = [{"nome": p.name, "texto": p.read_text(encoding="utf-8")} for p in t.partes]
    t.a.mover_para(LARGURA - 30, ALTURA * 0.55, 0.6)
    t.p.evaluate("(r) => window.__demo.arrastando(r)", f"{len(conteudos)} arquivos de transcrição")
    t.a.esperar(0.4)
    disparar = """([tipo, arquivos]) => {
      const zona = document.querySelector('[data-soltar]');
      const dt = new DataTransfer();
      if (tipo === 'drop') for (const a of arquivos) dt.items.add(new File([a.texto], a.nome, {type: 'text/plain'}));
      zona.dispatchEvent(new DragEvent(tipo, {bubbles: true, cancelable: true, dataTransfer: dt}));
    }"""
    x, y = t.a.centro(zona)
    t.a.mover_para(x + 120, y - 40, 0.5)
    t.p.evaluate(disparar, ["dragenter", []])
    t.a.mover_para(x, y, 0.9)
    t.p.evaluate(disparar, ["dragover", []])
    t.a.esperar(0.8)
    t.p.evaluate(disparar, ["drop", conteudos])
    t.p.evaluate("() => window.__demo.arrastando(null)")
    t.a.apontar(t.p.locator("[data-arquivos-lista]"), 0.6)
    t.foto("upload-escolhidos", "Área de envio com os dois arquivos soltos, conferidos antes do envio.")
    r.frase("O Estúdio aceita")
    t.a.apontar(t.p.locator("#arquivos-ajuda"), 0.5)
    r.frase("Ao carregar")
    t.clicar_e_navegar(t.p.locator("button[data-upload-enviar]"))
    t.foto("transcricoes-carregadas", "Entrevista com as transcrições carregadas e o total de dados pessoais removidos.",
           avisos=True)  # fmt: skip
    t.a.apontar(t.p.locator(".kpis-entrevista .kpi").nth(1), 0.8)
    r.frase("Só o texto redigido")
    resumo = t.p.locator("details#TRN-0001 > summary")
    t.a.rolar_ate(resumo, "center")
    t.a.clicar(resumo, 0.5)
    pii = t.p.locator("details#TRN-0001 ol.segmentos li", has_text=re.compile(r"\[(CPF|CNPJ)\]")).first
    t.a.rolar_ate(pii, "center")
    t.a.apontar(pii.locator(".fala"), 0.8)
    t.foto(
        "transcricao-redigida",
        "Transcrição redigida: CPF, CNPJ, telefone, e-mail e conta viraram marcadores.",
    )
    r.frase("Cada trecho")
    t.a.apontar(pii.locator("a.ancora"), 0.8)


@cena("analise")
def _analise(t: Tour, r: Ritmo) -> None:
    t.a.topo()
    passo = t.p.locator(".passo-principal")
    t.a.apontar(passo.locator("h3"), 0.4)
    r.frase("O aviso")
    custo = passo.locator(".aviso-custo")
    if custo.count():
        t.a.apontar(custo, 0.8)
    t.foto("analisar", "Passo Analisar transcrições, com o aviso de custo do provedor em uso.")
    r.frase("A análise roda")
    t.clicar_e_navegar_ou_dialogo(t.p.locator(f"form[action='{t.ent}/analisar'] button"))
    t.a.apontar(t.p.locator("[data-tarefa-etapas]"), 0.5)
    t.p.wait_for_timeout(2500)
    t.foto(
        "analise-andamento",
        "Tarefa de análise em segundo plano: barra de progresso e uma etapa por tarefa do modelo.",
    )
    t.a.apontar(t.p.locator("[data-tarefa-barra]"), 0.3)
    t.esperar_tarefa(tempo_real=6.0)
    r.frase("Dá para sair")
    t.a.apontar(t.p.locator("[data-tarefa-resultado]"), 0.8)
    t.foto(
        "analise-concluida",
        "Análise concluída: resultado, etapas feitas e a notificação de término.",
        avisos=True,
    )


@cena("relatorio")
def _relatorio(t: Tour, r: Ritmo) -> None:
    t.ver_resultado()
    t.a.rolar_ate(t.p.locator("#relatorio"), "start")
    t.foto(
        "relatorio", "Relatório da análise: requisitos, diagramas, perguntas, descartes e falhas do modelo."
    )
    for kpi in t.p.locator(".kpis-analise .kpi").all():
        t.a.apontar(kpi, 0.35)
    r.frase("O Estúdio confere")
    completo = t.p.locator("details.relatorio-completo > summary")
    t.a.rolar_ate(completo, "center")
    t.a.clicar(completo, 0.6)
    t.a.rolar(420)
    t.foto("relatorio-completo", "Relatório completo, como está no repositório, com os descartes e o motivo.")
    r.frase("Em seguida")
    t.a.topo()
    t.clicar_e_navegar_ou_dialogo(t.p.locator(f"form[action='{t.ent}/questionamento/iniciar'] button"))
    t.tarefa_questionamento = t.p.url.removeprefix(t.base)
    t.a.apontar(t.p.locator("[data-tarefa-etapas]"), 0.6)
    t.foto(
        "iniciar-questionamento",
        "Tarefa Iniciar questionamento: busca dos fatos nas fontes antes da rodada 1.",
    )


@cena("requisitos")
def _requisitos(t: Tour, r: Ritmo) -> None:
    t.menu("Requisitos")
    t.foto("requisitos", "Lista de requisitos com a situação de todos e os filtros.")
    t.a.apontar(t.p.locator("section:has(#t-situacao)"), 0.4)
    t.a.selecionar(t.p.locator("#f-tipo"), "funcional")
    t.clicar_e_navegar(t.p.locator("form.filtros-requisitos button[type=submit]"))
    t.foto("requisitos-filtro", "Requisitos filtrados por tipo funcional.")
    r.frase("No detalhe")
    alvo = escolher_requisito(t)
    t.clicar_e_navegar(t.p.locator(f"a.requisito-link[href$='/requisitos/{alvo}']"))
    t.foto("requisito", "Detalhe do requisito: descrição, dados, situação e ações do papel logado.")
    t.a.rolar_ate(t.p.locator("#criterios"), "start")
    t.a.apontar(t.p.locator("#criterios .lista-ancorada li").first, 0.6)
    t.foto("requisito-gherkin", "Critérios de aceite em Gherkin: dado, quando, então.")
    r.frase("Em Fontes")
    link = t.p.locator("#fontes figcaption a").first
    t.a.rolar_ate(t.p.locator("#fontes"), "start")
    t.a.apontar(t.p.locator("#fontes blockquote").first, 0.5)
    t.clicar_e_navegar(link)
    t.a.esperar(0.8)
    t.foto("fonte-no-trecho", "O link da fonte abre a transcrição no trecho citado, destacado.")
    t.a.mover_para(LARGURA * 0.55, ALTURA * 0.5)
    t.p.go_back()
    t.depois_de_navegar()
    r.frase("Mais abaixo")
    t.a.rolar_ate(t.p.locator("#decisoes"), "start")
    t.a.apontar(t.p.locator("#conflitos"), 0.8)
    t.foto("requisito-conflitos", "Decisões ligadas e possíveis conflitos do requisito.")


def escolher_requisito(t: Tour) -> str:
    """Um requisito funcional com fonte; de preferência com conflito apontado, para a cena mostrar os dois."""
    reqs = [q for q in t.ws().listar_requisitos() if q.tipo.value == "funcional" and q.fontes]
    reqs.sort(key=lambda q: (not q.conflitos, len(q.criterios_aceite) < 2, q.id))
    return reqs[0].id


@cena("nao-funcionais")
def _nao_funcionais(t: Tour, r: Ritmo) -> None:
    t.menu("Não funcionais")
    t.foto("nao-funcionais", "Requisitos não funcionais agrupados por categoria, com e sem métrica.")
    for kpi in t.p.locator(".kpis .kpi").all()[:3]:
        t.a.apontar(kpi, 0.3)
    r.frase("Cada um")
    categorias = t.p.locator("section.categoria-rnf")
    for k in range(min(categorias.count(), 3)):
        t.a.rolar_ate(categorias.nth(k), "start")
        t.a.apontar(categorias.nth(k).locator("h2"), 0.6)
    sem = t.p.locator(".selo", has_text="Sem métrica")
    if sem.count():
        r.frase("Os que chegaram")
        t.a.rolar_ate(sem, "center")
        t.a.apontar(sem, 0.8)


@cena("diagramas")
def _diagramas(t: Tour, r: Ritmo) -> None:
    t.menu("Diagramas")
    t.foto("diagramas", "Diagramas do projeto por tipo: processo, sequência, workflow e jornada.")
    for item in t.p.locator(".resumo-tipos li").all():
        t.a.apontar(item, 0.3)
    abrir_diagrama(t, "PRC-")
    t.foto("diagrama-bpmn", "Processo em BPMN no visor, com zoom e a explicação numerada.")
    r.frase("O visor")
    for botao in ("mais", "mais", "menos", "ajustar"):
        t.a.clicar(t.p.locator(f"[data-zoom={botao}]"), 0.5)
    t.a.rolar_ate(t.p.locator("#explicacao"), "start")
    t.a.apontar(t.p.locator("#explicacao li").first, 0.5)
    t.foto("diagrama-explicacao", "Explicação numerada do diagrama, com a mesma numeração do desenho.")
    t.a.topo()
    t.baixar(t.p.locator(".barra-baixar a[download]").first)
    r.frase("Uma sequência longa")
    sequencia = sequencia_em_partes(t)
    t.menu("Diagramas")
    if not abrir_diagrama(t, sequencia):
        return
    t.a.clicar(t.p.locator("[data-zoom=ajustar]"), 0.4)
    t.foto("diagrama-sequencia", "Diagrama de sequência desenhado no navegador.")
    menu = t.p.locator("details.menu-baixar > summary")
    if menu.count():
        t.a.clicar(menu, 0.6)
        t.foto(
            "sequencia-partes",
            "Menu Baixar fonte de uma sequência longa: arquivo completo, cada parte ou o zip.",
        )
        r.frase("E o botão Baixar fonte")
        t.baixar(t.p.locator(".menu-baixar-lista a[href*='formato=zip']"))
    else:
        r.frase("E o botão Baixar fonte")
        t.baixar(t.p.locator(".barra-baixar a[download]").first)
    for prefixo, slug, mostra in (
        ("WFL-", "diagrama-workflow", "Workflow de estados do processo."),
        ("JOR-", "diagrama-jornada", "Jornada do cliente."),
    ):
        t.menu("Diagramas")
        if abrir_diagrama(t, prefixo):
            t.foto(slug, mostra)


def abrir_diagrama(t: Tour, prefixo: str) -> bool:
    link = t.p.locator(f".cartoes-diagrama a[href*='/diagramas/{prefixo}']").first
    if not link.count():
        return False
    t.a.rolar_ate(link, "center")
    t.clicar_e_navegar(link)
    t.p.wait_for_selector("#visor svg", timeout=60_000)
    t.a.esperar(0.8)
    return True


def sequencia_em_partes(t: Tour) -> str:
    """O id da sequência que sai em partes, se houver; senão, a primeira. Lê as páginas sem navegar."""
    ids = sorted(p.stem for p in (t.dados / "workspaces" / t.projeto / "sequencias").glob("SEQ-*.json"))
    for sid in ids:
        if "menu-baixar" in t.p.request.get(f"{t.base}{t.raiz}/diagramas/{sid}").text():
            return sid
    return ids[0] if ids else "SEQ-"


@cena("questionamento")
def _questionamento(t: Tour, r: Ritmo) -> None:
    t.esperar_tarefa_fora(t.tarefa_questionamento)
    t.entrar("bruno")
    t.no_projeto()
    t.clicar_e_navegar(t.p.locator(".cartoes-entrevista h3 a").first)
    r.frase("Na aba Questionamento")
    t.aba("Questionamento")
    t.a.rolar_ate(t.p.locator("#t-rodada"), "start")
    t.foto("questionamento", "Questionamento: andamento das perguntas e a rodada atual.")
    r.frase("Cada pergunta")
    primeira = t.p.locator("form[data-rascunhos] li.pergunta-cartao").first
    t.a.rolar_ate(primeira, "start")
    t.a.apontar(primeira.locator(".pergunta-corpo"), 0.5)
    if primeira.locator(".afeta").count():
        t.a.apontar(primeira.locator(".afeta"), 0.4)
    t.a.apontar(primeira.locator(".recomendacao"), 0.6)
    t.foto("pergunta", "Uma pergunta da rodada: contexto, itens afetados, recomendação e opções de resposta.")
    r.frase("Bruno pode")
    t.marcar_cartao(primeira, "sim")
    segunda = t.p.locator("form[data-rascunhos] li.pergunta-cartao").nth(1)
    if segunda.count():
        t.a.rolar_ate(segunda, "start")
        tem_opcao = segunda.locator("input[value='1']").count() > 0
        t.marcar_cartao(segunda, "1" if tem_opcao else "sim")


@cena("rascunho")
def _rascunho(t: Tour, r: Ritmo) -> None:
    cartoes = t.p.locator("form[data-rascunhos] li.pergunta-cartao")
    terceira = cartoes.nth(2) if cartoes.count() > 2 else cartoes.last
    t.a.rolar_ate(terceira, "start")
    t.marcar_cartao(terceira, "outra")
    t.a.digitar(terceira.locator("textarea"), RESPOSTA_LIVRE, intervalo_ms=38)
    estado = terceira.locator("[data-rascunho-estado]")
    estado.filter(has_text=re.compile("salvo", re.IGNORECASE)).wait_for(timeout=20_000)
    t.a.apontar(estado, 0.8)
    t.foto("rascunho-salvo", "Resposta em texto livre salva como rascunho, sem registrar.")
    r.frase("Ele pode sair")
    t.menu("Painel")
    continuar = t.p.locator("section:has(#t-continuar)")
    t.a.rolar_ate(continuar, "center")
    r.frase("No painel")
    t.a.apontar(continuar.locator(".retomada-destaque"), 0.8)
    t.foto("continuar", "Painel: Continuar de onde parou, com o último rascunho da pessoa logada.")
    r.frase("Um clique")
    t.clicar_e_navegar(continuar.locator(".retomada-destaque a"))
    t.a.esperar(0.6)
    alvo = t.p.locator("form[data-rascunhos] textarea", has_text=RESPOSTA_LIVRE)
    t.a.rolar_ate(alvo, "center")
    t.a.apontar(alvo, 0.8)
    t.foto("rascunho-retomado", "De volta ao questionamento: as escolhas e o texto do rascunho voltaram.")


@cena("fatos-exportar")
def _fatos(t: Tour, r: Ritmo) -> None:
    fatos = t.p.locator("section:has(#t-fatos)")
    t.a.rolar_ate(fatos, "start")
    link = fatos.locator(".fato-evidencia a[href*='/evidencias']").first
    if link.count():
        t.foto("fatos", "Fatos resolvidos pelas fontes, com a evidência de cada um.")
    else:
        t.foto(
            "fatos",
            "Seção Fatos resolvidos pelas fontes vazia: nenhuma fonte respondeu às perguntas de fato.",
        )
    if link.count():
        t.a.apontar(fatos.locator("blockquote").first, 0.6)
        r.frase("Quando uma fonte responde")
        t.clicar_e_navegar(link)
        t.foto("evidencia", "Evidência de um fato: o documento da fonte que respondeu à pergunta.")
        t.a.apontar(t.p.locator("main h1"), 0.6)
        t.p.go_back()
        t.depois_de_navegar()
    r.frase("Para quem responde")
    exportar = t.p.locator("a[href*='/questionamento/rodadas/']")
    if exportar.count():
        t.a.rolar_ate(exportar, "center")
        t.baixar(exportar)


@cena("registrar")
def _registrar(t: Tour, r: Ritmo) -> None:
    fieldsets = t.p.locator("form[data-rascunhos] fieldset[data-rascunho]")
    for k in range(fieldsets.count()):
        fs = fieldsets.nth(k)
        if not fs.locator("input[type=radio]:checked").count():
            t.a.rolar_ate(fs, "center")
            t.marcar_cartao(fs, "sim")
    barra = t.p.locator(".barra-envio")
    t.a.rolar_ate(barra, "center")
    r.frase("O aviso mostra")
    t.a.apontar(barra.locator(".aviso-custo, .nota").last, 0.8)
    t.foto("registrar", "Envio das respostas, com o aviso de quanto a entrevista custou até agora.")
    r.frase("Cada resposta vira")
    t.clicar_e_navegar_ou_dialogo(barra.locator("button[type=submit]"))
    tarefa = t.p.url.removeprefix(t.base)
    t.a.apontar(t.p.locator("[data-tarefa-etapas]"), 0.5)
    t.foto(
        "rodada-andamento", "Tarefa Registrar respostas: cada resposta vira decisão e nova versão dos itens."
    )
    r.frase("Bruno não precisa")
    if t.estado_tarefa(tarefa) in ("na_fila", "rodando"):
        t.menu("Painel")
        selo = t.p.locator("[data-tarefas-ativas] a")
        try:
            selo.wait_for(timeout=6000)
            t.a.apontar(selo, 0.8)
            t.foto(
                "tarefa-no-topo", "Selo no topo: a tarefa em andamento acompanha a pessoa em outras telas."
            )
        except Esgotado:
            pass
        toast = t.p.locator("#toasts .toast", has_text="concluída")
        with t.g.acelerar():
            toast.wait_for(timeout=TAREFA_MAX_MS)
        if t.estado_tarefa(tarefa) != "concluida":
            raise RuntimeError(f"rodada terminou {t.estado_tarefa(tarefa)}")
        t.a.apontar(toast, 0.8)
        t.foto("notificacao", "Notificação de término da tarefa, com o link para o resultado.", avisos=True)
        t.clicar_e_navegar(toast.locator("a"))
    else:
        t.esperar_tarefa(tempo_real=2.0)
        t.ver_resultado()
    r.frase("As rodadas seguintes")
    t.ate_fronteira_vazia()


@cena("arvore")
def _arvore(t: Tour, r: Ritmo) -> None:
    alvo, _ = t.alvo_da_alteracao()
    t.alterada = alvo.id
    t.aba("Árvore de decisão")
    t.foto("arvore", "Árvore de decisão: cada pergunta abaixo da pergunta de que depende, por rodada.")
    for no in t.p.locator("li.no .no-cartao").all()[:4]:
        t.a.apontar(no, 0.3)
    r.frase("Ao selecionar")
    t.clicar_e_navegar(t.p.locator(f"#no-{alvo.id} > .no-cartao a").first)
    t.a.rolar_ate(t.p.locator("#painel"), "start")
    t.foto("arvore-no", "Nó selecionado: resposta vigente, histórico, decisões e itens afetados.")
    for titulo in ("Resposta vigente", "Histórico de respostas", "Decisões", "Itens afetados"):
        h = t.p.locator("#painel h3", has_text=titulo)
        if h.count():
            t.a.apontar(h, 0.5)


@cena("alterar")
def _alterar(t: Tour, r: Ritmo) -> None:
    alvo = next(p for p in t.perguntas() if p.id == t.alterada)
    t.a.rolar_ate(t.p.locator("#painel a", has_text="Alterar esta resposta"), "center")
    t.clicar_e_navegar(t.p.locator("#painel a", has_text="Alterar esta resposta"))
    r.frase("Ele escolhe")
    form = t.p.locator("form.form-alterar")
    opcoes = [k for k, o in enumerate(alvo.opcoes, start=1) if o.strip() != (alvo.resposta or "").strip()]
    if opcoes:
        t.marcar_cartao(form, str(opcoes[-1]))
    else:
        t.marcar_cartao(form, "outra")
        t.a.digitar(form.locator("textarea[name^=texto]"), "A área decidiu pelo critério mais conservador.")
    t.a.digitar(form.locator("#motivo"), MOTIVO, intervalo_ms=30)
    t.foto("alterar", "Alterar uma resposta: nova resposta e motivo, antes de avaliar o impacto.")
    r.frase("Antes de gravar")
    t.clicar_e_navegar(form.locator("button[type=submit]"))
    t.esperar_tarefa(tempo_real=5.0)
    t.ver_resultado()
    previa = t.p.locator("section.impacto")
    t.a.rolar_ate(previa, "start")
    r.frase("A prévia mostra")
    t.foto(
        "alterar-previa",
        "Prévia do impacto avaliada pelo modelo: reabertas, mantidas, suspensas e requisitos.",
    )
    for kpi in previa.locator(".kpi").all():
        t.a.apontar(kpi, 0.35)
    t.a.rolar_ate(previa.locator(".impacto-listas"), "start")
    t.a.apontar(previa.locator(".impacto-listas"), 0.6)
    r.frase("Só depois")
    botao = previa.locator("form[action$='/alterar/confirmar'] button")
    t.a.rolar_ate(botao, "center")
    t.a.clicar(botao, 0.4)
    t.p.locator("#dialogo-confirmar[open]").wait_for(timeout=3000)
    t.a.esperar(1.0)
    t.foto("alterar-confirmar", "Diálogo de confirmação da alteração, com o que muda.")
    t.clicar_e_navegar(t.p.locator("[data-dialogo-confirmar]"))
    t.esperar_tarefa(tempo_real=5.0)
    t.ver_resultado()


@cena("rodadas-anteriores")
def _rodadas_anteriores(t: Tour, r: Ritmo) -> None:
    t.aba("Questionamento")
    reaberta = t.p.locator("li.pergunta-cartao:has(.aviso-alerta)").first
    if reaberta.count():
        t.a.rolar_ate(reaberta, "start")
        t.a.apontar(reaberta.locator(".aviso-alerta"), 0.8)
        t.foto("pergunta-reaberta", "Pergunta reaberta pela alteração, com a resposta anterior e o motivo.")
    r.frase("e Bruno responde")
    t.ate_fronteira_vazia()
    r.frase("A aba Rodadas anteriores")
    t.aba("Questionamento")
    t.clicar_e_navegar(t.p.locator("nav.abas-secundarias a", has_text="Rodadas anteriores"))
    t.foto("rodadas-anteriores", "Rodadas anteriores: cada rodada fechada com a resposta vigente e o autor.")
    t.a.apontar(t.p.locator("table.tabela-cartoes tbody tr").first, 0.6)
    r.frase("Dali também")
    t.a.apontar(t.p.locator("table a", has_text="alterar").first, 0.8)


@cena("glossario-decisoes")
def _glossario(t: Tour, r: Ritmo) -> None:
    decisao = next((p.decisao_id for p in t.perguntas() if p.id == t.alterada and p.decisao_id), None)
    t.menu("Glossário e decisões")
    t.a.rolar_ate(t.p.locator("#glossario"), "start")
    r.frase("Cada resposta")
    t.a.rolar_ate(t.p.locator("#decisoes"), "start")
    t.foto("decisoes", "Lista de decisões do projeto, com as substituídas marcadas.")
    link = t.p.locator(f"#decisoes a[href$='/decisoes/{decisao}']").first if decisao else None
    if link is None or not link.count():
        link = t.p.locator("#decisoes .lista-decisoes a").first
    t.clicar_e_navegar(link)
    t.foto("decisao", "Uma decisão no formato ADR: contexto, decisão, consequências e itens afetados.")
    r.frase("A visão geral")
    t.menu("Glossário e decisões")
    t.a.rolar_ate(t.p.locator("#glossario"), "start")
    t.a.apontar(t.p.locator("#glossario .termo").first, 0.6)
    t.foto("glossario", "Glossário do projeto: termos preferidos, definições e sinônimos a evitar.")
    r.frase("No requisito")
    req = requisito_com_decisao(t)
    if req:
        t.ir(f"{t.raiz}/requisitos/{req}")
        t.a.rolar_ate(t.p.locator("#decisoes"), "start")
        t.a.apontar(t.p.locator("#decisoes li").first, 0.6)
        t.a.rolar_ate(t.p.locator("#versoes"), "start")
        diff = t.p.locator("#versoes a", has_text=re.compile("diferen", re.IGNORECASE)).first
        if diff.count():
            t.clicar_e_navegar(diff)
            t.a.rolar_ate(t.p.locator("#versoes"), "start")
        t.foto("requisito-versoes", "Requisito com as decisões ligadas e a diferença entre duas versões.")


def requisito_com_decisao(t: Tour) -> str | None:
    import yaml

    for arquivo in sorted((t.dados / "workspaces" / t.projeto / "requisitos").glob("*.md")):
        texto = arquivo.read_text(encoding="utf-8")
        frente = yaml.safe_load(texto.split("---", 2)[1]) if texto.startswith("---") else {}
        if frente.get("decisoes"):
            return arquivo.stem
    return None


@cena("confirmar")
def _confirmar(t: Tour, r: Ritmo) -> None:
    t.ir(f"{t.ent}/questionamento")
    portao = t.p.locator("section.portao")
    t.a.rolar_ate(portao, "center")
    vazia = t.p.locator(".aviso-sucesso", has_text="Fronteira vazia")
    if vazia.count():
        t.a.apontar(vazia, 0.6)
    t.foto("portao", "Portão de confirmação liberado: fronteira vazia, sem pergunta aberta nem suspensa.")
    r.frase("Bruno confirma")
    t.clicar_e_navegar(portao.locator("button[type=submit]"))
    t.a.topo()
    t.foto(
        "entendimento-confirmado",
        "Entrevista com o entendimento confirmado: segue para aprovação.",
        avisos=True,
    )


def requisitos_para_aprovar(t: Tour, n: int = 3) -> list[str]:
    reqs = [q for q in t.ws().listar_requisitos() if q.status.value == "rascunho" and q.fontes]
    reqs.sort(key=lambda q: (q.tipo.value != "funcional", q.id))
    return [q.id for q in reqs[:n]]


def transicionar(t: Tour, rid: str, evento: str, primeiro: bool) -> None:
    if primeiro:
        t.menu("Requisitos")
        t.clicar_e_navegar(t.p.locator(f"a.requisito-link[href$='/requisitos/{rid}']"))
    else:
        t.ir(f"{t.raiz}/requisitos/{rid}")
    botao = t.p.locator(f"form[action$='/transicoes']:has(input[name=evento][value={evento}]) button")
    t.a.apontar(t.p.locator("#t-acoes"), 0.3)
    t.clicar_e_navegar(botao)


@cena("aprovacao")
def _aprovacao(t: Tour, r: Ritmo) -> None:
    alvos = requisitos_para_aprovar(t)
    t.aprovados = alvos
    for login, evento, trecho, slug, mostra in (
        ("ana", "enviar_revisao", "Ana, a analista", "requisito-em-revisao", "Requisito enviado para revisão pela analista."),
        ("bruno", "validar", "Bruno, da área", "requisito-validado", "Requisito validado pela área de negócio."),
        ("carla", "aprovar", "Carla, a aprovadora", "requisito-aprovado", "Requisito aprovado pela aprovadora."),
    ):  # fmt: skip
        r.frase(trecho)
        t.entrar(login)
        t.no_projeto()
        for k, rid in enumerate(alvos):
            transicionar(t, rid, evento, k == 0)
            if k == 0:
                t.foto(slug, mostra, avisos=True)


@cena("publicar")
def _publicar(t: Tour, r: Ritmo) -> None:
    t.menu("Visão geral")
    t.clicar_e_navegar(t.p.locator(".cartoes-entrevista h3 a").first)
    t.aba("Publicação")
    t.foto("publicacao", "Aba Publicação: destinos, requisitos aprovados e os que ainda estão em aprovação.")
    r.frase("Ela vê")
    t.a.apontar(t.p.locator(".destinos"), 0.6)
    t.a.rolar_ate(t.p.locator("#t-publicar"), "start")
    r.frase("A publicação cria")
    chave = t.p.locator("#chave_rastreador")
    t.a.digitar(chave, "CGPJ", intervalo_ms=120, limpar=True)
    t.a.clicar(t.p.locator(f"form[action='{t.ent}/publicar'] button[type=submit]"), 0.4)
    t.p.locator("#dialogo-confirmar[open]").wait_for(timeout=3000)
    t.a.esperar(1.0)
    t.foto(
        "publicar-confirmar", "Confirmação da publicação: o envio não pode ser cancelado depois de começar."
    )
    t.clicar_e_navegar(t.p.locator("[data-dialogo-confirmar]"))
    t.esperar_tarefa(tempo_real=6.0)
    t.ver_resultado()
    r.frase("Aqui os destinos")
    publicados = t.p.locator("#t-publicados")
    if publicados.count():
        t.a.rolar_ate(publicados, "start")
        t.a.apontar(t.p.locator("td.link-externo").first, 0.6)
    t.foto("publicados", "Requisitos publicados, com os links do rastreador e da wiki.")
    r.frase("Cada requisito publicado")
    t.ir(f"{t.raiz}/requisitos/{t.aprovados[0]}")
    t.a.apontar(t.p.locator("#publicacoes"), 0.8)
    t.foto("requisito-publicado", "Requisito publicado com os links guardados em Publicações.")


@cena("auditoria")
def _auditoria(t: Tour, r: Ritmo) -> None:
    t.menu("Auditoria")
    t.foto("auditoria", "Auditoria do projeto: selo de integridade da cadeia, indicadores e linha do tempo.")
    r.frase("Os eventos formam")
    t.a.apontar(t.p.locator("#t-integridade"), 0.8)
    r.frase("Os filtros")
    t.a.selecionar(t.p.locator("#f-usuario"), "bruno")
    t.clicar_e_navegar(t.p.locator("form.aud-filtros button[type=submit]"))
    t.a.rolar_ate(t.p.locator("#t-linha"), "start")
    t.foto("auditoria-filtro", "Auditoria filtrada por pessoa, com a linha do tempo dos eventos.")
    t.a.topo()
    t.baixar(t.p.locator("a[href*='auditoria.csv']").first)
    r.frase("Na entrevista")
    t.ir(t.ent)
    t.aba("Perguntas e respostas")
    t.foto("perguntas-e-respostas", "Aba Perguntas e respostas: cada resposta como a auditoria guardou.")
    t.a.rolar(400)


@cena("custo")
def _custo(t: Tour, r: Ritmo) -> None:
    t.aba("Custo")
    t.foto("custo-entrevista", "Custo da entrevista: total informado pelo provedor, por tarefa e por modelo.")
    r.frase("Ela separa")
    for h in ("#t-tokens", "#t-tarefas", "#t-modelos"):
        if t.p.locator(h).count():
            t.a.rolar_ate(t.p.locator(h), "start")
            t.a.apontar(t.p.locator(h), 0.5)
    t.foto("custo-tarefas", "Custo da entrevista por tarefa e por modelo, em dólar e em reais.")
    r.frase("A tela do projeto")
    t.menu("Custo")
    t.foto("custo-projeto", "Custo do projeto: a soma de todas as entrevistas.")


@cena("historico")
def _historico(t: Tour, r: Ritmo) -> None:
    t.menu("Histórico")
    t.foto("historico", "Histórico Git do projeto: commits por dia, com autor e operação.")
    r.frase("Ao abrir")
    commit = t.p.locator(
        ".linha-commits a", has_text=re.compile("alterar|responder|requisito", re.IGNORECASE)
    ).first
    if not commit.count():
        commit = t.p.locator(".linha-commits a").first
    t.clicar_e_navegar(commit)
    t.foto("commit", "Um commit: arquivos criados, alterados e removidos.")
    diff = t.p.locator(".links-arquivo a", has_text="Diferença").first
    if diff.count():
        t.clicar_e_navegar(diff)
        t.foto("diff", "Diferença linha a linha de um arquivo entre duas versões.")


@cena("agentes")
def _agentes(t: Tour, r: Ritmo) -> None:
    t.ir(f"{t.raiz}/arquivo?caminho=AGENTS.md")
    t.foto("agents-md", "AGENTS.md do workspace: estrutura, convenções e índice para agentes.")
    r.frase("ele explica")
    t.a.apontar(t.p.locator("pre.arquivo"), 0.3)
    for _ in range(3):
        t.a.rolar(520)
        t.a.esperar(0.6)
    r.frase("O CLAUDE.md")
    t.ir(f"{t.raiz}/arquivo?caminho=CLAUDE.md")
    t.a.apontar(t.p.locator("pre.arquivo"), 0.6)
    t.foto("claude-md", "CLAUDE.md: uma linha, @AGENTS.md, que o Claude Code importa.")
    r.frase("Assim, basta")
    t.g.nota(f"No terminal: cd data/workspaces/{t.projeto} && claude", 7.0)


@cena("tema-escuro")
def _tema_escuro(t: Tour, r: Ritmo) -> None:
    t.p.emulate_media(color_scheme="dark")
    t.g.nota("Sistema operacional no tema escuro", 4.0)
    t.menu("Visão geral")
    t.foto("projeto-escuro", "Visão geral do projeto no tema escuro.")
    r.frase("Com o sistema")
    t.menu("Requisitos")
    t.foto("requisitos-escuro", "Requisitos no tema escuro.")
    t.menu("Diagramas")
    abrir_diagrama(t, "PRC-")
    t.foto("diagrama-escuro", "Diagrama BPMN no tema escuro.")
    t.ir(f"{t.ent}/arvore?no={t.alterada}#painel")
    t.foto("arvore-escuro", "Árvore de decisão no tema escuro.")
    t.menu("Painel")
    t.foto("painel-escuro", "Painel no tema escuro.")


@cena("celular")
def _celular(t: Tour, r: Ritmo) -> None:
    cel = t.cel
    assert cel is not None
    a = Ator(cel)
    cel.goto(
        f"{t.base}/projetos"
    )  # recarrega fora do vídeo: a página do celular abriu antes do projeto existir
    cel.wait_for_load_state("networkidle")
    t.g.ligar(cel, "celular")
    cel.wait_for_timeout(600)
    t.g.foto(cel, "painel-celular", "Painel no celular, a 390 px.", "ana")
    a.p.evaluate("() => window.scrollBy({top: 700, behavior: 'smooth'})")
    a.esperar(1.2)
    with cel.expect_navigation():
        a.tocar(cel.locator(".cartao-projeto h3 a", has_text=PROJETO), 0.2)
    cel.wait_for_load_state("networkidle")
    a.esperar(0.6)
    r.frase("O menu lateral")
    a.tocar(cel.locator("[data-gaveta]"), 0.9)
    t.g.foto(cel, "gaveta-celular", "Gaveta de navegação aberta no celular.", "ana")
    with cel.expect_navigation():
        a.tocar(cel.locator("nav.trilho li a").filter(has_text=exato("Requisitos")), 0.2)
    cel.wait_for_load_state("networkidle")
    a.esperar(0.6)
    r.frase("As tabelas viram")
    for _ in range(2):
        a.p.evaluate("() => window.scrollBy({top: 600, behavior: 'smooth'})")
        a.esperar(1.0)
    t.g.foto(cel, "requisitos-celular", "Requisitos no celular: a tabela vira cartões.", "ana")
    cel.goto(f"{t.base}{t.ent}/questionamento?aba=anteriores")
    cel.wait_for_load_state("networkidle")
    a.esperar(0.6)
    t.g.foto(cel, "questionamento-celular", "Rodadas anteriores do questionamento no celular.", "ana")
    cel.goto(f"{t.base}{t.ent}/arvore?no={t.alterada}#painel")
    cel.wait_for_load_state("networkidle")
    a.esperar(1.0)
    t.g.foto(cel, "arvore-celular", "Árvore de decisão no celular.", "ana")
    cel.emulate_media(color_scheme="dark")
    cel.goto(f"{t.base}/projetos")
    cel.wait_for_load_state("networkidle")
    a.esperar(1.0)
    t.g.foto(cel, "painel-celular-escuro", "Painel no celular, no tema escuro.", "ana")
    t.p.emulate_media(color_scheme="light")
    t.g.ligar(t.p, "tela")


@cena("encerramento")
def _encerramento(t: Tour, r: Ritmo) -> None:
    t.ir("/projetos")
    t.a.rolar_ate(t.p.locator("#custo-mes"), "center")
    t.a.apontar(t.p.locator("#custo-mes .custo-valor"), 0.8)
    t.foto("painel-final", "Painel ao fim do percurso: o custo do mês em dólar e em reais.")
    r.frase("Tudo fica")
    t.a.topo()
    t.a.apontar(t.p.locator(".kpis .kpi").nth(2), 0.8)


def fotos_extras(t: Tour) -> None:
    """Fotos do manual fora do vídeo. Se nenhuma fonte respondeu às perguntas de fato da entrevista gravada, o
    manual ainda precisa mostrar um fato resolvido: as fotos saem do projeto Investimentos PF, preparado antes com
    o LLM de demonstração. O screencast está desligado, então nada disso entra no vídeo."""
    if any(p.status.value == "resolvida_por_fonte" for p in t.perguntas()):
        return
    t.g.passo = (
        "Fatos das fontes e exportação (projeto Investimentos PF, preparado com o LLM de demonstração)"
    )
    t.usuario = "ana"
    t.ir("/projetos/investimentos-pf/entrevistas/ENT-0001/questionamento")
    fatos = t.p.locator("section:has(#t-fatos)")
    t.p.evaluate("() => document.querySelector('#t-fatos').scrollIntoView({block: 'start'})")
    t.p.wait_for_timeout(500)
    t.foto("fatos-resolvidos", "Fatos resolvidos pelas fontes, com a evidência, no projeto de exemplo.")
    link = fatos.locator(".fato-evidencia a[href*='/evidencias']").first
    if link.count():
        t.ir(link.get_attribute("href"))
        t.foto("evidencia", "Evidência de um fato: o documento da fonte que respondeu à pergunta.")


# ---------------------------------------------------------------------------------------------------------------


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # o progresso aparece no log enquanto grava
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--dados", type=Path, default=RAIZ / "data" / "demo-video")
    args.add_argument("--saida", type=Path, default=RAIZ / "data" / "video" / "gravacao")
    args.add_argument("--manual", type=Path, help="pasta das fotos do manual (padrão: <saida>/manual)")
    args.add_argument("--narracao", type=Path, help="narracao.json (padrão: o da voz do roteiro)")
    args.add_argument("--porta", type=int, default=8010)
    args.add_argument("--fake", action="store_true", help="LLM de demonstração, sem custo, para ensaiar")
    args.add_argument(
        "--limpar", action="store_true", help="apaga a pasta de dados e a saída se já existirem"
    )
    args.add_argument("--cenas", help="só estas cenas, separadas por vírgula (para depurar)")
    args.add_argument("--sem-ritmo", action="store_true", help="não espera a narração (ensaio rápido)")
    args.add_argument(
        "--so-extras", action="store_true", help="só as fotos extras, sobre uma gravação pronta"
    )
    o = args.parse_args()

    import yaml

    roteiro = yaml.safe_load((Path(__file__).with_name("roteiro.yaml")).read_text(encoding="utf-8"))
    narr_json = o.narracao or RAIZ / "data" / "video" / "narracao" / roteiro["voz"] / "narracao.json"
    narracao = json.loads(narr_json.read_text(encoding="utf-8"))
    ids = [c["id"] for c in roteiro["cenas"]]
    if [c["id"] for c in narracao["cenas"]] != ids:
        raise SystemExit(f"{narr_json} não corresponde ao roteiro.yaml: rode o narrar.py de novo")
    if o.cenas:
        ids = [i for i in ids if i in o.cenas.split(",")]

    manual = o.manual or o.saida / "manual"
    if not o.so_extras:
        for pasta in (o.dados, o.saida):
            if pasta.exists():
                if not o.limpar:
                    raise SystemExit(f"{pasta} já existe; use --limpar para recomeçar do zero")
                apagar(pasta)
        if manual.exists():
            for f in manual.glob("*.png"):
                f.unlink()
        o.saida.mkdir(parents=True)
        print("Preparando os projetos de exemplo com o LLM de demonstração...")
        preparar(o.dados)
    partes = transcricoes_em_partes(o.saida / "arquivos")

    g = Gravador(o.saida, manual)
    if o.so_extras:
        g.fotos = [Foto(**f) for f in json.loads((o.saida / "fotos.json").read_text(encoding="utf-8"))]
    g.no_ritmo = not o.sem_ritmo
    with servidor(o.dados, o.porta, o.fake, o.saida / "servidor.log") as base, sync_playwright() as pw:
        # --lang: os textos do próprio navegador, como o botão do campo de arquivo, saem em português.
        nav = pw.chromium.launch(channel="msedge", headless=True, args=["--lang=pt-BR"])
        ctx = nav.new_context(
            viewport={"width": LARGURA, "height": ALTURA},
            device_scale_factor=2,
            bypass_csp=True,
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            color_scheme="light",
            accept_downloads=True,
        )
        ctx.add_init_script(path=str(CURSOR))
        ctx_cel = nav.new_context(
            viewport=CELULAR,
            device_scale_factor=3,
            is_mobile=True,
            has_touch=True,
            bypass_csp=True,
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
            color_scheme="light",
        )
        ctx_cel.add_init_script(path=str(CURSOR))
        t = Tour(base, o.dados, g, ctx, ctx_cel, narracao, partes, o.saida, o.fake)
        t.cel = ctx_cel.new_page()
        t.cel.goto(f"{base}/entrar")
        t.cel.check("#login-ana", force=True)
        t.cel.click("form[action='/entrar'] button[type=submit]")
        t.cel.wait_for_load_state("networkidle")
        inicio = time.time()
        if o.so_extras:
            t.projeto = "capital-de-giro-pj"
            t.p.goto(f"{base}/entrar")
            t.entrar("ana")
            fotos_extras(t)
            g.salvar_fotos()
            nav.close()
            return 0
        try:
            t.rodar(ids)
            fotos_extras(t)
        finally:
            g.salvar()
            print(f"Gravação: {(time.time() - inicio) / 60:.1f} min reais, {len(g.linha.quadros)} quadros, "
                  f"{len(g.fotos)} fotos")  # fmt: skip
            nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
