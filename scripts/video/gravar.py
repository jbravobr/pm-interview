"""Grava a sessão completa do Estúdio de Requisitos: a aplicação real, dirigida no Edge, no ritmo da narração.

O script sobe `uv run estudio` com uma pasta de dados vazia e percorre a interface como uma pessoa percorre, uma
cena por id do roteiro.yaml. O LLM é o Claude Code com o Opus; `--fake` troca pelo de demonstração, só para ensaiar
a mecânica sem custo. As conversas, as análises, as rodadas, a alteração de resposta e a conclusão chamam o modelo
durante a gravação. Quem responde como Ana é o pessoa.py.

A imagem vem do screencast do DevTools, a 1920x1080, de uma página com device_scale_factor 2: os quadros saem
com o texto nítido. O cursor, a máscara que escurece a tela em volta do elemento citado e o destaque de clique são o
cursor.js, injetado só nesta gravação, num contexto com `bypass_csp=True`; a aplicação segue com a CSP intacta.

Cada cena espera a narração terminar antes da próxima. `Ritmo.sincronizar` junta uma ação e a frase que a descreve:
a ação adiantada espera a frase, e a ação atrasada adia essa frase e as seguintes. O linha.json guarda onde cada
frase começa.
As esperas longas do modelo entram em `acelerar()`: o montar.py as encolhe e marca "acelerado Nx".

Uso:
    uv run python scripts/video/gravar.py [--fake] [--limpar]

Saída em data/video/gravacao/: quadros/, linha.json (cenas, trechos acelerados, notas e quadros), custo.json (o
custo do LLM somado das auditorias e o de quem responde como Ana), servidor.log e baixados/. As imagens do manual
saem de outro script, o scripts/capturar_manual.py.
"""

from __future__ import annotations

import argparse
import ast
import base64
import inspect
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
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path

import httpx
from playwright.sync_api import BrowserContext, Locator, Page, sync_playwright
from playwright.sync_api import TimeoutError as Esgotado

sys.path.insert(0, str(Path(__file__).parent))
from linha import ATRASO_FALA, MINIMO_S, Acelerado, Linha, Marca, Nota, Quadro, Relogio, inicio_natural
from pessoa import Ana

RAIZ = Path(__file__).resolve().parents[2]
SAMPLES = RAIZ / "samples" / "transcricoes"
CURSOR = Path(__file__).with_name("cursor.js")
LARGURA, ALTURA = 1920, 1080
CELULAR = {"width": 390, "height": 844}
ENVIAR_FALA = "form.compor .compor-acoes button[type=submit]:not([form])"
TAREFA_MAX_MS = 40 * 60 * 1000
FOLGA_FIM = 0.5  # depois do fim da narração, antes da próxima cena

PROJETO = "Capital de Giro PJ"
PESSOAS = "ana=Ana Souza"
VERDADES = (
    "Toda contratação de crédito PJ exige a assinatura digital de todos os sócios.",
    "Cliente com restrição cadastral nunca contrata crédito sem passar por um analista.",
    "O aplicativo decide sozinho até R$ 500 mil de exposição total do grupo econômico.",
)
SKILL = "Garantias de capital de giro"
SOBRE_A_SKILL = (
    "Quero ensinar como funcionam as garantias do capital de giro PJ: quais aceitamos, quanto cada uma precisa cobrir, "
    "o que conferimos e o que nunca aceitamos."
)
INTENCAO = (
    "Quero que a empresa renove o capital de giro sozinha, no aplicativo PJ, sem depender do gerente. Hoje leva dias, "
    "e o contrato vence no meio do caminho."
)
VAGA = (
    "responda de forma vaga, em no máximo 35 palavras: diga só que hoje demora muito, que o gerente faz tudo à mão e que "
    "você quer algo rápido e simples para o cliente. Não dê nenhum número, limite nem exemplo."
)
ENCERRA = (
    "responda ao que foi perguntado em poucas palavras, diga que não sabe o que faltar e que, por você, a conversa já "
    "pode ser encerrada."
)
INTENCAO_CICLO = (
    "O Banco Central pediu mais cuidado com a renovação automática: o limite que o aplicativo decide sozinho baixa de "
    "R$ 500 mil para R$ 300 mil a partir de 1º de março."
)
NO_CICLO = (
    "o único assunto é este: o limite da decisão automática baixa de R$ 500 mil para R$ 300 mil em 1º de março; pedido "
    "já iniciado segue a regra antiga; acima de R$ 300 mil vai para o analista até R$ 500 mil e para o comitê depois. "
    "O resto continua como está. Diga que pode encerrar."
)
MOTIVO = "A área revisou este ponto com o comitê de crédito e mudou o critério."


def custo_llm(dados: Path) -> float:
    total = 0.0
    for arquivo in dados.glob("**/auditoria/*.jsonl"):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if linha.strip() and (uso := json.loads(linha).get("uso_llm")):
                total += uso["custo_usd"]
    return round(total, 2)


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
    herdado = {k: v for k, v in os.environ.items() if not k.upper().startswith("ESTUDIO_")}
    env = {
        **herdado,
        "ESTUDIO_DADOS": str(dados),
        "ESTUDIO_PORTA": str(porta),
        "ESTUDIO_USUARIOS_DEV": PESSOAS,
        "ESTUDIO_LLM_PROVEDOR": "fake" if fake else "claude_code",
        "PYTHONUTF8": "1",
    }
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


class Gravador:
    def __init__(self, saida: Path):
        self.saida = saida
        self.quadros_dir = saida / "quadros"
        self.quadros_dir.mkdir(parents=True, exist_ok=True)
        self.linha = Linha()
        self.pausado = False
        self.acelerando = False
        self._ultimo = 0.0
        self._cdp = None
        self._fonte = ""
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
        if self.acelerando:
            yield
            return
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

    def salvar(self) -> None:
        self.linha.salvar(self.saida / "linha.json")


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
        self.sem_foco()
        alvo.first.evaluate("(el, b) => el.scrollIntoView({behavior: 'smooth', block: b})", bloco)
        self.assentar()

    def rolar(self, pixels: int) -> None:
        self.sem_foco()
        self.p.evaluate("(y) => window.scrollBy({top: y, behavior: 'smooth'})", pixels)
        self.assentar()

    def topo(self) -> None:
        self.sem_foco()
        self.p.evaluate("() => window.scrollTo({top: 0, behavior: 'smooth'})")
        self.assentar()

    def focar(self, *alvos: Locator) -> None:
        """Escurece a tela em volta dos alvos. O recorte desliza do alvo anterior até o novo."""
        pecas = [a.first.element_handle(timeout=5000) for a in alvos]
        self.p.evaluate("(els) => window.__demo && window.__demo.foco(els)", pecas)

    def sem_foco(self) -> None:
        self.p.evaluate("() => window.__demo && window.__demo.semFoco()")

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

    def apontar(self, alvo: Locator, pausa: float = 0.9) -> None:
        """Realça o alvo e põe o cursor no canto dele, para não cobrir o texto."""
        self.visivel(alvo)
        self.focar(alvo)
        c = alvo.first.bounding_box()
        if c is None:
            raise RuntimeError(f"elemento sem caixa visível: {alvo}")
        x = min(LARGURA - 30, c["x"] + c["width"] - 4)
        self.mover_para(x, min(ALTURA - 40, max(20, c["y"] + c["height"] - 4)))
        self.esperar(max(0.8, pausa))

    def clicar(self, alvo: Locator, pausa: float = 0.25) -> None:
        self.visivel(alvo)
        self.focar(alvo)
        self.mover_para(*self.centro(alvo))
        self.esperar(0.35)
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
        self.natural = inicio_natural(cena["frases"])
        self.inicio_das_frases = list(self.natural)

    def decorrido(self) -> float:
        r = self.g.relogio()
        return r.saida(time.time()) - r.saida(self.inicio)

    def _ate(self, alvo: float) -> None:
        if not self.g.no_ritmo:
            return
        while self.decorrido() < alvo:
            self.pagina().wait_for_timeout(int(min(0.2, alvo - self.decorrido() + 0.01) * 1000))

    def sincronizar(self, trecho: str) -> None:
        k = frase_da_ancora(self.cena, trecho, self.ponteiro)
        self.ponteiro = k
        self._adiar_frases_desde(k)
        self._ate(self.inicio_das_frases[k])

    def _adiar_frases_desde(self, k: int) -> None:
        atraso = self.decorrido() - self.inicio_das_frases[k]
        if atraso > 0:
            self.inicio_das_frases[k:] = [t + atraso for t in self.inicio_das_frases[k:]]

    def espera_da_fala(self) -> float:
        return self.inicio_das_frases[-1] - self.natural[-1]

    def fim(self) -> None:
        self._ate(ATRASO_FALA + self.cena["duracao"] + self.espera_da_fala() + FOLGA_FIM)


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


def ancoras(funcao: Callable) -> list[str]:
    trechos: list[str] = []

    def ligados_pelo_for(no: ast.For) -> dict[str, list]:
        try:
            itens = ast.literal_eval(no.iter)
        except ValueError:
            return {}
        if isinstance(no.target, ast.Name):
            return {no.target.id: list(itens)}
        if not isinstance(no.target, ast.Tuple):
            return {}
        return {
            n.id: [item[i] for item in itens] for i, n in enumerate(no.target.elts) if isinstance(n, ast.Name)
        }

    def visitar(no: ast.AST, ligados: dict[str, list]) -> None:
        if isinstance(no, ast.For):
            ligados = ligados | ligados_pelo_for(no)
        if (
            isinstance(no, ast.Call)
            and isinstance(no.func, ast.Attribute)
            and no.func.attr == "sincronizar"
            and isinstance(no.func.value, ast.Name)
            and no.func.value.id == "r"
        ):
            arg = no.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                trechos.append(arg.value)
            elif isinstance(arg, ast.Name) and arg.id in ligados:
                trechos.extend(ligados[arg.id])
            else:
                raise SystemExit(f"{funcao.__name__}: âncora que a checagem não sabe ler: {ast.unparse(arg)}")
        for filho in ast.iter_child_nodes(no):
            visitar(filho, ligados)

    visitar(ast.parse(inspect.getsource(funcao)), {})
    return trechos


def frase_da_ancora(cena: dict, trecho: str, desde: int) -> int:
    frases = cena["frases"]
    k = next((k for k in range(desde, len(frases)) if trecho in frases[k]["texto"]), None)
    if k is None:
        raise ValueError(f"cena {cena['id']}: nenhuma frase com {trecho!r} a partir da frase {desde}")
    return k


def ancoras_sem_frase(narracao: dict, ids: list[str]) -> list[str]:
    cenas = {c["id"]: c for c in narracao["cenas"]}
    erros = []
    for id_ in ids:
        if id_ not in CENAS:
            continue
        k = 0
        for trecho in ancoras(CENAS[id_]):
            try:
                k = frase_da_ancora(cenas[id_], trecho, k)
            except ValueError as erro:
                erros.append(str(erro))
    return erros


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
        self.ana = Ana(fake)
        self.projeto = ""
        self.principal = ""
        self.tarefa_questionamento = ""
        self.alterada = ""
        self.cel: Page | None = None
        self.ciclo = ""

    # --- caminhos e estado do workspace (só leitura) ---

    @property
    def raiz(self) -> str:
        return f"/projetos/{self.projeto}"

    @property
    def ent(self) -> str:
        return self.url_entrevista(self.principal)

    def url_entrevista(self, entrevista: str) -> str:
        return f"{self.raiz}/entrevistas/{entrevista}"

    def ws(self):
        from estudio.store.workspace import Workspace

        return Workspace(self.dados / "workspaces", self.projeto)

    def perguntas(self, entrevista: str = ""):
        return self.ws().listar_perguntas(entrevista or self.principal)

    def so_sugeridas(self, entrevista: str) -> bool:
        from estudio.pipeline.questionamento import fronteira

        abertas = [p for p in fronteira(self.perguntas(entrevista)) if p.status.value == "aberta"]
        return bool(abertas) and all(p.rnf_sugerido for p in abertas)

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

    def menu(self, rotulo: str) -> None:
        self.clicar_e_navegar(self.p.locator("nav.trilho li a").filter(has_text=exato(rotulo)))

    def aba(self, rotulo: str) -> None:
        self.clicar_e_navegar(self.p.locator("nav.abas a").filter(has_text=exato(rotulo)))

    def confirmar_dialogo(self, prazo_ms: int = 3000) -> None:
        """Realça o diálogo que o último clique abriu e o confirma. `Esgotado` se ele não abriu."""
        dialogo = self.p.locator("#dialogo-confirmar[open]")
        dialogo.wait_for(timeout=prazo_ms)
        self.a.focar(dialogo)
        self.a.esperar(1.5)
        self.clicar_e_navegar(self.p.locator("[data-dialogo-confirmar]"))

    def exibir(self, layout: str, tema: str = "") -> None:
        """Troca o layout e o tema pelo menu Exibir, como a pessoa troca."""
        self.a.clicar(self.p.locator("[data-exibir]"), 0.5)
        for valor in (layout, tema):
            if valor:
                self.a.clicar(self.p.locator(f"#exibir-painel label:has(input[value={valor}])"), 0.9)
        self.a.sem_foco()
        self.p.keyboard.press("Escape")
        self.a.esperar(0.6)

    def abrir(self, detalhes: Locator) -> None:
        self.a.rolar_ate(detalhes, "center")
        if detalhes.get_attribute("open") is None:
            self.a.clicar(detalhes.locator("> summary"), 0.5)
            self.a.rolar_ate(detalhes, "center")

    def tecla(self, tecla: str) -> None:
        """Aperta uma tecla de função do TUI, com o botão dela realçado na barra de baixo."""
        self.a.focar(self.p.locator(f"[data-teclas] [data-tecla={tecla}]"))
        self.a.esperar(0.9)
        self.p.keyboard.press(tecla)
        self.a.esperar(0.5)

    def baixar(self, alvo: Locator) -> str:
        with self.p.expect_download() as info:
            self.a.clicar(alvo, 0.3)
        d = info.value
        destino = self.baixados / d.suggested_filename
        d.save_as(destino)
        self.g.nota(f"Arquivo baixado: {d.suggested_filename}")
        return d.suggested_filename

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
            self.a.sem_foco()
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

    def responder_rodada(self, entrevista: str = "", parar_no_rnf: bool = False, rapido: bool = True) -> bool:
        if parar_no_rnf and self.so_sugeridas(entrevista):
            return False
        self.aba("Questionamento")
        return self.responder_aqui(rapido)

    def responder_aqui(self, rapido: bool = True) -> bool:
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
        try:
            self.confirmar_dialogo(1500)
        except Esgotado:
            self.depois_de_navegar()

    def ate_fronteira_vazia(self, entrevista: str = "", parar_no_rnf: bool = False) -> None:
        for _ in range(15):
            if not self.responder_rodada(entrevista, parar_no_rnf):
                return
            self.esperar_tarefa(tempo_real=4.0)
            self.ver_resultado()

    def esperar_entrevistador(self, conversa: str) -> None:
        for _ in range(3):
            if self.p.request.get(f"{self.base}{conversa}?formato=json").json()["esperando"]:
                with self.g.acelerar():
                    while self.p.request.get(f"{self.base}{conversa}?formato=json").json()["esperando"]:
                        self.p.wait_for_timeout(1000)
            try:
                self.p.wait_for_selector("[data-conversa]:not([data-esperando])", timeout=8000)
            except Esgotado:
                self.p.reload()
            self.depois_de_navegar()
            de_novo = self.p.locator(f"form[action='{conversa}/responder'] button")
            if not de_novo.count():
                return
            self.clicar_e_navegar(de_novo)
        raise RuntimeError("o entrevistador não respondeu depois de três tentativas")

    def pensar(self, pedido: str) -> str:
        """A próxima fala de Ana. Roda em outra thread, para a gravação seguir enquanto o modelo escreve."""
        falas = self.p.locator("ol.falas > li.fala").evaluate_all(
            "ls => ls.map(l => (l.classList.contains('fala-pessoa') ? 'Ana: ' : 'Entrevistador: ') + l.innerText)"
        )
        with ThreadPoolExecutor(1) as fila:
            resposta = fila.submit(self.ana.responder, falas, pedido)
            while not resposta.done():
                self.p.wait_for_timeout(200)
        return resposta.result()

    def falar(self, conversa: str, pedido: str = "", tui: bool = False) -> None:
        self.a.sem_foco()
        with self.g.acelerar():
            texto = self.pensar(pedido)
        if tui:
            self.tecla("F2")
        self.a.digitar(self.p.locator("#texto"), texto, intervalo_ms=9)
        if tui:
            self.a.focar(self.p.locator("[data-teclas] [data-tecla=F9]"))
            self.a.esperar(0.8)
            with self.p.expect_navigation():
                self.p.keyboard.press("F9")
            self.depois_de_navegar()
        else:
            self.clicar_e_navegar(self.p.locator(ENVIAR_FALA))
        self.esperar_entrevistador(conversa)

    def ate_propor_encerrar(self, conversa: str, pedido: str = "", livres: int = 10) -> None:
        """Responde até o entrevistador propor o fim. Depois de `livres` turnos, Ana pede para encerrar."""
        for k in range(livres + 6):
            if self.p.locator(".conversa-encerrar").count():
                return
            self.falar(conversa, pedido if k < livres else ENCERRA)
        raise RuntimeError("o entrevistador não propôs encerrar a conversa")

    def encerrar_conversa(self) -> None:
        caixa = self.p.locator(".conversa-encerrar")
        self.a.apontar(caixa, 1.2)
        self.clicar_e_navegar(caixa.locator("button[type=submit]"))

    def confirmar_enquadramento(self) -> None:
        form = self.p.locator("form[action$='/enquadramento']")
        if form.count():
            self.clicar_e_navegar(form.locator("button[type=submit]"))
            self.esperar_entrevistador(self.p.url.removeprefix(self.base).split("?")[0].split("#")[0])

    def ilustrar(self, conversa: str) -> bool:
        botao = self.p.locator("button[form='pedir-diagrama'], form#pedir-diagrama button")
        if not botao.count():
            return False
        self.a.rolar_ate(botao, "center")
        self.clicar_e_navegar(botao)
        self.esperar_entrevistador(conversa)
        link = self.p.locator("ol.falas a", has_text="Ver o diagrama").last
        if not link.count():
            return False
        self.a.rolar_ate(link, "center")
        self.clicar_e_navegar(link)
        self.p.wait_for_selector("#visor svg", timeout=60_000)
        self.a.rolar_ate(self.p.locator("#ilustracao"), "start")
        self.a.esperar(0.8)
        return True

    def resolver_bloqueios(self, entrevista: str) -> list[str]:
        rejeitados = []
        for _ in range(20):
            self.ir(f"{self.url_entrevista(entrevista)}/questionamento")
            bloqueio = (
                self.p.locator("ul.bloqueios li")
                .filter(has_text=re.compile("Requisitos em conflito|Requisito funcional sem critério"))
                .first
            )
            if not bloqueio.count():
                return rejeitados
            ids = [i.strip() for i in bloqueio.locator("a").all_inner_texts()]
            rascunho = [i for i in ids if self.ws().ler_requisito(i).status.value == "rascunho"]
            if not rascunho:
                raise RuntimeError(f"bloqueio sem requisito em rascunho para rejeitar: {ids}")
            alvo = max(rascunho)
            print(f"    rejeitando {alvo} ({' '.join(ids)})")
            self.a.rolar_ate(bloqueio, "center")
            self.a.apontar(bloqueio, 0.5)
            self.clicar_e_navegar(bloqueio.locator("a", has_text=alvo))
            botao = self.p.locator(
                "form[action$='/transicoes']:has(input[name=evento][value=rejeitar]) button"
            )
            self.a.rolar_ate(botao, "center")
            self.a.clicar(botao, 0.3)
            self.confirmar_dialogo()
            rejeitados.append(alvo)
        raise RuntimeError("conflitos demais no portão")

    def concluir(self, entrevista: str) -> None:
        base = self.url_entrevista(entrevista)
        self.a.clicar(self.p.locator(f"form[action='{base}/aceitar'] button[type=submit]"), 0.4)
        self.confirmar_dialogo()
        self.esperar_tarefa(tempo_real=3.0)

    def alvo_da_alteracao(self):
        """A pergunta respondida por Ana com mais dependentes e com uma opção diferente da resposta atual."""
        perguntas = self.perguntas()
        dependentes = {p.id: [q for q in perguntas if p.id in q.depende_de] for p in perguntas}
        candidatas = [p for p in perguntas if p.status.value == "respondida" and p.respondida_por == "ana"]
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
            marca = Marca(id_, time.time())
            self.g.linha.cenas.append(marca)
            ritmo = Ritmo(
                self.g, lambda: self.cel if self.g._fonte == "celular" and self.cel else self.p, narr
            )
            CENAS[id_](self, ritmo)
            ritmo.fim()
            marca.fim = time.time()
            marca.inicio_das_frases = [round(t, 3) for t in ritmo.inicio_das_frases]
            if ritmo.espera_da_fala() >= 1:
                print(f"    a fala esperou as ações: {ritmo.espera_da_fala():.0f} s de vídeo")
            self.g.salvar()
        self.a.esperar(1.5)
        self.g.desligar()
        self.g.salvar()


# --- cenas --------------------------------------------------------------------------------------------------


@cena("abertura")
def _abertura(t: Tour, r: Ritmo) -> None:
    t.a.apontar(t.p.locator(".entrada-marca"), 1.5)
    r.sincronizar("Nesta sessão")
    t.a.sem_foco()
    r.sincronizar("Ana coordena")
    t.a.apontar(t.p.locator("label[for=login-ana]"), 1.0)
    r.sincronizar("Vamos entrar")
    t.clicar_e_navegar(t.p.locator("form[action='/entrar'] button[type=submit]"))


@cena("exibir")
def _exibir(t: Tour, r: Ritmo) -> None:
    t.a.apontar(t.p.locator("main h1"), 1.0)
    r.sincronizar("No menu Exibir")
    t.a.clicar(t.p.locator("[data-exibir]"), 0.5)
    t.a.focar(t.p.locator("#exibir-painel"))
    r.sincronizar("Este é o Cabine")
    t.a.clicar(t.p.locator("#exibir-painel label:has(input[value=claro])"), 0.6)
    r.sincronizar("Ele também tem")
    t.a.clicar(t.p.locator("#exibir-painel label:has(input[value=escuro])"), 1.5)
    r.sincronizar("E este é o TUI")
    t.a.clicar(t.p.locator("#exibir-painel label:has(input[value=tui])"), 1.0)
    t.a.apontar(t.p.locator("[data-teclas]"), 2.0)
    r.sincronizar("Voltamos")
    t.a.sem_foco()
    t.p.keyboard.press("Escape")
    t.exibir("cabine", "claro")


@cena("config-llm")
def _config_llm(t: Tour, r: Ritmo) -> None:
    t.menu("Configurações")
    if not t.p.url.endswith("/llm"):
        t.aba("Modelo de linguagem")
    r.sincronizar("Há um cartão")
    cartoes = t.p.locator(".config-lista article.config-cartao")
    for k in range(cartoes.count()):
        t.a.apontar(cartoes.nth(k).locator(".config-cabeca"), 0.8)
    r.sincronizar("O botão Testar conexão")
    ativo = t.p.locator("article.config-cartao.estado-ativo")
    t.a.rolar_ate(ativo, "center")
    t.a.clicar(ativo.locator("form[data-testar] button"), 0.6)
    t.a.sem_foco()
    with t.g.acelerar():
        ativo.locator(".config-resultado .resultado-teste").wait_for(timeout=180_000)
    t.a.apontar(ativo.locator(".config-resultado"), 1.5)


@cena("config-fontes")
def _config_fontes(t: Tour, r: Ritmo) -> None:
    t.aba("Fontes e publicação")
    cartoes = t.p.locator(".config-lista article.config-cartao")
    for k in range(min(cartoes.count(), 5)):
        t.a.apontar(cartoes.nth(k).locator(".config-cabeca"), 0.8)
    r.sincronizar("Nesta gravação")
    demo = t.p.locator("article.config-cartao:has(form[action='/configuracoes/conexoes/fake/testar'])")
    t.a.rolar_ate(demo, "center")
    t.a.clicar(demo.locator("form[data-testar] button"), 0.3)
    demo.locator(".config-resultado .resultado-teste").wait_for(timeout=60_000)
    t.a.apontar(demo, 1.5)
    r.sincronizar("A aba Repositório")
    t.aba("Repositório Git")
    t.a.apontar(t.p.locator("h2#t-configurar"), 1.0)
    r.sincronizar("A aba Preços")
    t.aba("Preços e câmbio")
    t.a.apontar(t.p.locator("#precos"), 1.2)
    r.sincronizar("Vamos informar")
    t.a.digitar(t.p.locator("#cambio-usd_brl"), "5,35", intervalo_ms=160, limpar=True)
    t.clicar_e_navegar(t.p.locator("form[action='/configuracoes/custos/taxa'] button[type=submit]"))
    r.sincronizar("E a Auditoria global")
    t.aba("Auditoria global")
    t.a.apontar(t.p.locator("main h1"), 1.0)


@cena("projeto")
def _projeto(t: Tour, r: Ritmo) -> None:
    t.menu("Painel")
    t.a.clicar(t.p.locator(".cabecalho-acoes a[href='#novo-projeto']"), 0.3)
    r.sincronizar("Bastam o nome")
    t.a.digitar(t.p.locator("#np-nome"), PROJETO)
    t.a.selecionar(t.p.locator("#np-segmento"), "PJ")
    t.a.digitar(
        t.p.locator("#np-descricao"),
        "Renovação do capital de giro de empresas, do aviso de vencimento ao contrato novo.",
        intervalo_ms=18,
    )
    t.a.digitar(t.p.locator("#np-produtos"), "capital de giro", intervalo_ms=30)
    r.sincronizar("Cada projeto tem")
    t.clicar_e_navegar(t.p.locator("form[action='/projetos'] button[type=submit]"))
    t.projeto = t.p.url.split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    t.a.apontar(t.p.locator(".cabecalho-texto"), 1.2)


def cadastrar_verdade(t: Tour, texto: str) -> None:
    t.abrir(t.p.locator("details#nova-verdade"))
    t.a.digitar(t.p.locator("#nv-texto"), texto, intervalo_ms=20)
    t.clicar_e_navegar(t.p.locator("#nova-verdade button[type=submit]"))


@cena("verdades")
def _verdades(t: Tour, r: Ritmo) -> None:
    t.a.rolar_ate(t.p.locator("#verdades"), "start")
    t.a.apontar(t.p.locator("#verdades > .nota").first, 1.0)
    r.sincronizar("A primeira diz")
    cadastrar_verdade(t, VERDADES[0])
    r.sincronizar("A segunda protege")
    cadastrar_verdade(t, VERDADES[1])
    r.sincronizar("A terceira fixa")
    cadastrar_verdade(t, VERDADES[2])
    r.sincronizar("O entrevistador parte")
    t.a.apontar(t.p.locator("ul.lista-verdades"), 2.0)
    r.sincronizar("Em Mudar")
    primeira = t.p.locator("ul.lista-verdades li").first
    t.a.clicar(primeira.locator("details > summary"), 0.5)
    t.a.apontar(primeira.locator("details"), 1.5)
    r.sincronizar("E, se preferir")
    t.a.clicar(primeira.locator("details > summary"), 0.3)
    t.a.apontar(t.p.locator("#nova-fundacao > summary"), 1.5)


@cena("glossario")
def _glossario(t: Tour, r: Ritmo) -> None:
    t.a.rolar_ate(t.p.locator("#glossario"), "center")
    r.sincronizar("Ana cadastra")
    t.abrir(t.p.locator("details#novo-termo"))
    t.a.digitar(t.p.locator("#ng-termo"), "Alçada")
    t.a.digitar(t.p.locator("#ng-evitar"), "teto")
    t.a.digitar(
        t.p.locator("#ng-definicao"), "Limite de valor que cada cargo pode aprovar sozinho.", intervalo_ms=24
    )
    t.clicar_e_navegar(t.p.locator("#novo-termo button[type=submit]"))
    r.sincronizar("O entrevistador passa")
    t.a.apontar(t.p.locator("#glossario .termo").first, 1.5)


@cena("skill-entrevista")
def _skill_entrevista(t: Tour, r: Ritmo) -> None:
    t.a.rolar_ate(t.p.locator("#skills"), "center")
    t.a.apontar(t.p.locator("#skills > .nota"), 1.0)
    r.sincronizar("Para criá-la")
    t.abrir(t.p.locator("details#nova-skill"))
    t.a.digitar(t.p.locator("#ns-nome"), SKILL)
    t.clicar_e_navegar(t.p.locator("#nova-skill button[type=submit]"))
    if not t.p.url.split("#")[0].endswith("/conversa"):
        t.aba("Conversa")
    conversa = t.p.url.removeprefix(t.base).split("#")[0]
    t.a.digitar(t.p.locator("#intencao"), SOBRE_A_SKILL, intervalo_ms=14)
    t.clicar_e_navegar(t.p.locator("form[action$='/iniciar'] button[type=submit]"))
    t.esperar_entrevistador(conversa)
    t.confirmar_enquadramento()
    r.sincronizar("Ela conta o que sabe")
    t.a.apontar(t.p.locator("#pergunta-aberta"), 1.5)
    t.falar(conversa, "conte os fatos sobre garantias, respondendo ao que foi perguntado.")
    t.ate_propor_encerrar(conversa, livres=3)
    r.sincronizar("Quando o assunto")
    t.encerrar_conversa()
    t.esperar_tarefa(tempo_real=3.0)


@cena("skill-adotar")
def _skill_adotar(t: Tour, r: Ritmo) -> None:
    t.ver_resultado()
    t.a.rolar_ate(t.p.locator("section#skill"), "start")
    r.sincronizar("Os termos")
    for h in t.p.locator("section#skill h3.subtitulo").all()[:4]:
        t.a.apontar(h, 0.8)
    r.sincronizar("Cada item")
    t.a.apontar(t.p.locator("section#skill ul.lista-simples li").first, 2.0)
    r.sincronizar("Nada vale")
    t.clicar_e_navegar_ou_dialogo(t.p.locator("form[action$='/skill/aceitar'] button").first)
    if "/tarefas/" in t.p.url:
        t.esperar_tarefa(tempo_real=3.0)
    r.sincronizar("Depois de adotada")
    t.ir(t.raiz)
    t.a.apontar(t.p.locator("#skills ul.lista-itens li").first, 2.0)


@cena("chat-abrir")
def _chat_abrir(t: Tour, r: Ritmo) -> None:
    t.a.topo()
    t.a.clicar(t.p.locator(".cabecalho-acoes a[href='#nova-conversa']"), 0.5)
    t.abrir(t.p.locator("details#nova-conversa"))
    r.sincronizar("Ana escreve")
    t.a.digitar(t.p.locator("#nc-intencao"), INTENCAO, intervalo_ms=26)
    r.sincronizar("Em Skills")
    grupos = t.p.locator("#nova-conversa fieldset.skills")
    t.a.apontar(grupos.locator("[role=radiogroup]"), 1.5)
    t.a.apontar(grupos.locator("[role=group]"), 1.5)
    r.sincronizar("Ana marca")
    t.a.clicar(grupos.locator("[role=group] label", has_text=SKILL), 0.8)
    t.clicar_e_navegar(t.p.locator("#nova-conversa button[type=submit]"))
    achado = re.search(r"/entrevistas/(ENT-\d{4})/conversa", t.p.url)
    if achado is None:
        raise RuntimeError(f"a entrevista não abriu a conversa: {t.p.url}")
    t.principal = achado.group(1)
    t.esperar_entrevistador(f"{t.ent}/conversa")


@cena("enquadramento")
def _enquadramento(t: Tour, r: Ritmo) -> None:
    form = t.p.locator("form[action$='/enquadramento']")
    r.sincronizar("Ele propõe o título")
    for campo in ("#eq-titulo", "#eq-area", "#eq-produto", "#eq-segmento"):
        t.a.apontar(form.locator(f".campo:has({campo})"), 0.8)
    r.sincronizar("E propõe o que")
    t.a.apontar(form.locator(".campo:has(#eq-temas)"), 3.0)
    r.sincronizar("Ana pode tirar")
    t.a.apontar(form.locator("#eq-temas-ajuda"), 1.5)
    t.confirmar_enquadramento()


@cena("fatos")
def _fatos(t: Tour, r: Ritmo) -> None:
    sabe = t.p.locator("section[aria-labelledby=t-sabe]")
    r.sincronizar("Este quadro")
    t.a.apontar(sabe, 1.5)
    r.sincronizar("As verdades, os termos")
    t.a.apontar(sabe.locator("> .nota").first, 1.2)
    if sabe.locator("ul.fatos-consultados li").count():
        t.a.apontar(sabe.locator("ul.fatos-consultados li").first, 1.5)
    r.sincronizar("Logo abaixo")
    t.a.apontar(t.p.locator("section[aria-labelledby=t-temas]"), 2.0)
    r.sincronizar("E a primeira pergunta")
    t.a.apontar(t.p.locator("#pergunta-aberta"), 2.5)


@cena("pressao")
def _pressao(t: Tour, r: Ritmo) -> None:
    t.falar(f"{t.ent}/conversa", VAGA)
    r.sincronizar("O entrevistador não aceita")
    t.a.apontar(t.p.locator("#pergunta-aberta"), 3.0)
    r.sincronizar("Embaixo")
    base = t.p.locator("#pergunta-aberta .base-recomendacao")
    if base.count():
        t.a.rolar_ate(base, "center")
        t.a.apontar(base, 2.0)


@cena("contradicao")
def _contradicao(t: Tour, r: Ritmo) -> None:
    t.falar(f"{t.ent}/conversa")
    r.sincronizar("Ana decide")
    t.a.apontar(t.p.locator("#pergunta-aberta"), 4.0)
    r.sincronizar("É assim que")
    t.falar(f"{t.ent}/conversa")


@cena("diagrama-conversa")
def _diagrama_conversa(t: Tour, r: Ritmo) -> None:
    conversa = f"{t.ent}/conversa"
    if not t.ilustrar(conversa):
        t.falar(conversa, "descreva em ordem os passos da renovação, quem faz cada um e onde ela pode parar.")
        if not t.ilustrar(conversa):
            raise RuntimeError("a conversa não trouxe o diagrama pedido")
    r.sincronizar("O desenho sai")
    t.a.apontar(t.p.locator("#ilustracao figure"), 2.5)
    r.sincronizar("Ele serve de apoio")
    t.a.apontar(t.p.locator("#ilustracao .secao-cabeca"), 1.5)


@cena("ate-o-fim")
def _ate_o_fim(t: Tour, r: Ritmo) -> None:
    t.a.topo()
    conversa = f"{t.ent}/conversa"
    t.falar(conversa)
    r.sincronizar("O quadro de temas")
    t.a.apontar(t.p.locator("section[aria-labelledby=t-temas]"), 2.0)
    r.sincronizar("Não saber também")
    t.ate_propor_encerrar(conversa, livres=9)
    r.sincronizar("Ao lado, o resumo")
    t.a.apontar(t.p.locator("section[aria-labelledby=t-levantado]"), 2.0)
    r.sincronizar("Quando não falta")
    t.encerrar_conversa()
    t.a.apontar(t.p.locator("[data-tarefa-etapas]"), 1.0)
    t.esperar_tarefa(tempo_real=5.0)


@cena("relatorio")
def _relatorio(t: Tour, r: Ritmo) -> None:
    t.a.apontar(t.p.locator("[data-tarefa-resultado]"), 1.0)
    r.sincronizar("Agora no layout TUI")
    t.exibir("tui")
    t.ver_resultado()
    t.a.rolar_ate(t.p.locator("#relatorio"), "start")
    for kpi in t.p.locator(".kpis-analise .kpi").all():
        t.a.apontar(kpi, 0.8)
    r.sincronizar("O Estúdio confere")
    t.a.clicar(t.p.locator("details.relatorio-completo > summary"), 0.6)
    t.a.rolar(420)
    r.sincronizar("Com a análise pronta")
    t.a.topo()
    t.clicar_e_navegar_ou_dialogo(t.p.locator(f"form[action='{t.ent}/questionamento/iniciar'] button"))
    t.tarefa_questionamento = t.p.url.removeprefix(t.base)


@cena("requisitos")
def _requisitos(t: Tour, r: Ritmo) -> None:
    t.menu("Requisitos")
    t.a.apontar(t.p.locator("section:has(#t-situacao)"), 1.0)
    t.a.selecionar(t.p.locator("#f-tipo"), "funcional")
    t.clicar_e_navegar(t.p.locator("form.filtros-requisitos button[type=submit]"))
    r.sincronizar("No detalhe")
    alvo = escolher_requisito(t)
    t.clicar_e_navegar(t.p.locator(f"a.requisito-link[href$='/requisitos/{alvo}']"))
    t.a.rolar_ate(t.p.locator("#criterios"), "start")
    t.a.apontar(t.p.locator("#criterios .lista-ancorada li").first, 1.5)
    r.sincronizar("Em Fontes")
    t.a.rolar_ate(t.p.locator("#fontes"), "start")
    t.a.apontar(t.p.locator("#fontes blockquote").first, 2.0)
    r.sincronizar("Mais abaixo")
    t.a.rolar_ate(t.p.locator("#decisoes"), "start")
    t.a.apontar(t.p.locator("#decisoes"), 0.9)
    t.a.apontar(t.p.locator("#versoes"), 0.9)


@cena("nao-funcionais")
def _nao_funcionais(t: Tour, r: Ritmo) -> None:
    t.menu("Não funcionais")
    for kpi in t.p.locator(".kpis .kpi").all()[:3]:
        t.a.apontar(kpi, 0.8)
    r.sincronizar("Cada um mostra")
    cartoes = t.p.locator(".cartao-rnf")
    for k in range(min(cartoes.count(), 2)):
        t.a.rolar_ate(cartoes.nth(k), "center")
        t.a.apontar(cartoes.nth(k), 1.5)


@cena("diagramas")
def _diagramas(t: Tour, r: Ritmo) -> None:
    t.menu("Diagramas")
    r.sincronizar("São processos")
    for item in t.p.locator(".resumo-tipos li").all():
        t.a.apontar(item, 0.8)
    abrir_diagrama(t, "PRC-")
    r.sincronizar("O visor")
    for botao in ("mais", "mais", "menos", "ajustar"):
        t.a.clicar(t.p.locator(f"[data-zoom={botao}]"), 0.5)
    r.sincronizar("Abaixo, uma explicação")
    t.a.rolar_ate(t.p.locator("#explicacao"), "start")
    t.a.apontar(t.p.locator("#explicacao"), 1.5)
    r.sincronizar("E o arquivo sai")
    t.a.topo()
    t.baixar(t.p.locator(".barra-baixar a[download]").first)
    for prefixo in ("SEQ-", "WFL-", "JOR-"):
        t.menu("Diagramas")
        if abrir_diagrama(t, prefixo):
            t.a.apontar(t.p.locator("#visor"), 1.5)


def escolher_requisito(t: Tour) -> str:
    """Um requisito funcional com fonte e critério; de preferência com conflito apontado, para mostrar os dois."""
    reqs = [
        q
        for q in t.ws().listar_requisitos()
        if q.tipo.value == "funcional" and q.fontes and q.criterios_aceite
    ]
    reqs.sort(key=lambda q: (not q.conflitos, len(q.criterios_aceite) < 2, q.id))
    return reqs[0].id


def abrir_diagrama(t: Tour, prefixo: str) -> bool:
    link = t.p.locator(f".cartoes-diagrama a[href*='/diagramas/{prefixo}']").first
    if not link.count():
        return False
    t.a.rolar_ate(link, "center")
    t.clicar_e_navegar(link)
    t.p.wait_for_selector("#visor svg", timeout=60_000)
    t.a.esperar(0.8)
    return True


@cena("questionamento")
def _questionamento(t: Tour, r: Ritmo) -> None:
    t.esperar_tarefa_fora(t.tarefa_questionamento)
    t.ir(f"{t.ent}/questionamento")
    perguntas = t.p.locator("form[data-rascunhos] li.pergunta-cartao")
    if not perguntas.count():
        raise RuntimeError("a análise não abriu nenhuma pergunta: não há questionamento para mostrar")
    primeira = perguntas.first
    t.a.rolar_ate(primeira, "start")
    r.sincronizar("Cada pergunta explica")
    t.a.apontar(primeira.locator(".pergunta-titulo"), 1.2)
    t.a.apontar(primeira.locator(".recomendacao"), 1.5)
    t.marcar_cartao(primeira, "sim")
    r.sincronizar("No TUI, a tecla F8")
    t.tecla("F8")
    t.tecla("F8")
    fieldsets = t.p.locator("form[data-rascunhos] fieldset[data-rascunho]")
    for k in range(fieldsets.count()):
        if not fieldsets.nth(k).locator("input[type=radio]:checked").count():
            if k < 3:
                t.marcar_cartao(fieldsets.nth(k), "sim")
            else:
                fieldsets.nth(k).locator("input[value=sim]").check(force=True)
    r.sincronizar("A tecla F2")
    t.tecla("F2")
    estado = t.p.locator("[data-rascunho-estado]").filter(has_text=re.compile("salvo", re.IGNORECASE))
    estado.first.wait_for(timeout=20_000)
    t.a.apontar(estado.first, 1.0)
    r.sincronizar("A tecla F9")
    t.a.focar(t.p.locator("[data-teclas] [data-tecla=F9]"))
    t.a.esperar(0.9)
    t.p.keyboard.press("F9")
    with suppress(Esgotado):
        t.confirmar_dialogo(1500)
    t.esperar_tarefa(tempo_real=3.0)


@cena("rodadas")
def _rodadas(t: Tour, r: Ritmo) -> None:
    t.ver_resultado()
    t.ate_fronteira_vazia()
    r.sincronizar("O que uma fonte")
    t.ir(f"{t.ent}/questionamento")
    fatos = t.p.locator("section:has(#t-fatos)")
    t.a.rolar_ate(fatos, "start")
    t.a.apontar(fatos, 2.0)
    r.sincronizar("As rodadas terminam")
    t.a.topo()
    t.a.apontar(t.p.locator("section:has(#t-progresso)"), 1.5)


@cena("arvore")
def _arvore(t: Tour, r: Ritmo) -> None:
    t.exibir("cabine", "escuro")
    alvo, _ = t.alvo_da_alteracao()
    t.alterada = alvo.id
    t.aba("Árvore de decisão")
    for no in t.p.locator("li.no .no-cartao").all()[:3]:
        t.a.apontar(no, 0.8)
    r.sincronizar("Ao selecionar")
    t.clicar_e_navegar(t.p.locator(f"#no-{alvo.id} > .no-cartao a").first)
    t.a.rolar_ate(t.p.locator("#painel"), "start")
    for titulo in ("Resposta vigente", "Histórico de respostas", "Itens afetados"):
        h = t.p.locator("#painel h3", has_text=titulo)
        if h.count():
            t.a.visivel(h)
            t.a.focar(h, h.locator("xpath=following-sibling::*[1]"))
            t.a.esperar(1.2)


@cena("alterar")
def _alterar(t: Tour, r: Ritmo) -> None:
    alvo = next(p for p in t.perguntas() if p.id == t.alterada)
    t.clicar_e_navegar(t.p.locator("#painel a", has_text="Alterar esta resposta"))
    r.sincronizar("Ana troca")
    form = t.p.locator("form.form-alterar")
    opcoes = [k for k, o in enumerate(alvo.opcoes, start=1) if o.strip() != (alvo.resposta or "").strip()]
    if opcoes:
        t.marcar_cartao(form, str(opcoes[-1]))
    else:
        t.marcar_cartao(form, "outra")
        t.a.digitar(form.locator("textarea[name^=texto]"), "A área decidiu pelo critério mais conservador.")
    t.a.digitar(form.locator("#motivo"), MOTIVO, intervalo_ms=26)
    r.sincronizar("Antes de gravar")
    t.clicar_e_navegar(form.locator("button[type=submit]"))
    t.esperar_tarefa(tempo_real=5.0)
    t.ver_resultado()
    previa = t.p.locator("section.impacto")
    t.a.rolar_ate(previa, "start")
    r.sincronizar("A prévia mostra")
    for kpi in previa.locator(".kpi").all():
        t.a.apontar(kpi, 0.8)
    r.sincronizar("Só depois")
    t.a.clicar(previa.locator("form[action$='/alterar/confirmar'] button"), 0.4)
    t.confirmar_dialogo()
    t.esperar_tarefa(tempo_real=4.0)
    t.ver_resultado()
    t.ate_fronteira_vazia()
    t.resolver_bloqueios(t.principal)


@cena("concluir")
def _concluir(t: Tour, r: Ritmo) -> None:
    t.ir(f"{t.ent}/questionamento")
    portao = t.p.locator("section.portao")
    t.a.rolar_ate(portao, "center")
    t.a.apontar(portao, 1.5)
    t.clicar_e_navegar(portao.locator(f"a[href='{t.ent}/aceitar']"))
    r.sincronizar("Ela lê o desfecho")
    t.a.apontar(t.p.locator("section.desfecho h2"), 1.0)
    t.a.rolar(620)
    t.a.esperar(0.8)
    t.a.rolar(620)
    r.sincronizar("Concluir é concordar")
    concluir = t.p.locator("section[aria-labelledby=t-concluir]")
    t.a.rolar_ate(concluir, "center")
    t.a.apontar(concluir, 2.5)
    r.sincronizar("O aplicativo aprova")
    t.concluir(t.principal)
    t.ver_resultado()
    r.sincronizar("A entrega fica")
    if not t.p.url.split("#")[0].endswith(f"{t.ent}/aceitar"):
        t.ir(f"{t.ent}/aceitar")
    t.a.apontar(t.p.locator("section[aria-labelledby=t-pronto]"), 2.0)


@cena("publicar")
def _publicar(t: Tour, r: Ritmo) -> None:
    t.aba("Publicação")
    t.a.apontar(t.p.locator(".destinos"), 1.2)
    r.sincronizar("Nesta gravação")
    t.a.digitar(t.p.locator("#chave_rastreador"), "CGPJ", intervalo_ms=120, limpar=True)
    t.a.clicar(t.p.locator(f"form[action='{t.ent}/publicar'] button[type=submit]"), 0.4)
    t.confirmar_dialogo()
    t.esperar_tarefa(tempo_real=6.0)
    t.ver_resultado()
    r.sincronizar("Cada requisito guarda")
    if not t.p.url.split("#")[0].endswith(f"{t.ent}/publicar"):
        t.ir(f"{t.ent}/publicar")
    t.a.rolar_ate(t.p.locator("#t-publicados"), "start")
    t.a.apontar(t.p.locator("td.link-externo").first, 1.5)


@cena("transcricao")
def _transcricao(t: Tour, r: Ritmo) -> None:
    t.exibir("cabine", "claro")
    t.menu("Visão geral")
    t.a.clicar(t.p.locator(".cabecalho-acoes a[href='#nova-entrevista']"), 0.4)
    t.abrir(t.p.locator("details#nova-entrevista"))
    form = t.p.locator(f"form[action='{t.raiz}/entrevistas']")
    t.a.digitar(form.locator("[name=titulo]"), "Reunião sobre a análise de crédito", intervalo_ms=24)
    t.a.digitar(form.locator("[name=area]"), "Crédito PJ", intervalo_ms=24)
    t.a.digitar(form.locator("[name=produto]"), "capital de giro", intervalo_ms=24)
    form.locator("[name=data]").fill(time.strftime("%Y-%m-%d"))
    pessoas = (("Marcelo Tavares", "Gerente PJ"), ("Patrícia Lemos", "Analista de crédito"))
    for n, (nome, cargo) in enumerate(pessoas, start=1):
        t.a.digitar(form.locator(f"[name='entrevistados-{n}-nome']"), nome, intervalo_ms=24)
        t.a.digitar(form.locator(f"[name='entrevistados-{n}-cargo']"), cargo, intervalo_ms=24)
    t.clicar_e_navegar(form.locator("button[type=submit]"))
    soltar_arquivos(t)
    r.sincronizar("O Estúdio aceita")
    t.a.apontar(t.p.locator("#arquivos-ajuda"), 1.5)
    r.sincronizar("Os dados pessoais")
    t.clicar_e_navegar(t.p.locator("button[data-upload-enviar]"))
    t.a.apontar(t.p.locator(".kpis-entrevista .kpi").nth(1), 1.2)
    r.sincronizar("Veja o documento")
    marca = re.compile(r"\[(CPF|CNPJ)\]")
    trn = t.p.locator("details.transcricao").filter(has=t.p.locator("li", has_text=marca)).first
    t.a.clicar(trn.locator("> summary"), 0.5)
    pii = trn.locator("ol.segmentos li", has_text=marca).first
    t.a.rolar_ate(pii, "center")
    t.a.apontar(pii, 2.0)
    r.sincronizar("Daqui em diante")
    t.a.topo()
    t.a.apontar(t.p.locator(".passo-principal"), 1.5)


def soltar_arquivos(t: Tour) -> None:
    """Arrasta a transcrição até a área de soltar, com o evento que o navegador dispararia."""
    zona = t.p.locator("[data-soltar]")
    t.a.rolar_ate(zona, "center")
    conteudos = [{"nome": p.name, "texto": p.read_text(encoding="utf-8")} for p in t.partes]
    t.a.mover_para(LARGURA - 30, ALTURA * 0.55, 0.6)
    t.p.evaluate("(r) => window.__demo.arrastando(r)", f"{len(conteudos)} arquivos de transcrição")
    disparar = """([tipo, arquivos]) => {
      const zona = document.querySelector('[data-soltar]');
      const dt = new DataTransfer();
      if (tipo === 'drop') for (const a of arquivos) dt.items.add(new File([a.texto], a.nome, {type: 'text/plain'}));
      zona.dispatchEvent(new DragEvent(tipo, {bubbles: true, cancelable: true, dataTransfer: dt}));
    }"""
    t.a.focar(zona)
    t.p.evaluate(disparar, ["dragenter", []])
    t.a.mover_para(*t.a.centro(zona), 0.9)
    t.p.evaluate(disparar, ["dragover", []])
    t.a.esperar(0.6)
    t.p.evaluate(disparar, ["drop", conteudos])
    t.p.evaluate("() => window.__demo.arrastando(null)")
    t.a.apontar(t.p.locator("[data-arquivos-lista]"), 0.9)


@cena("ciclo")
def _ciclo(t: Tour, r: Ritmo) -> None:
    t.ir(t.ent)
    t.exibir("tui")
    r.sincronizar("Ana conta")
    ciclo = t.p.locator("details#novo-ciclo")
    t.abrir(ciclo)
    t.a.digitar(ciclo.locator("#ciclo-intencao"), INTENCAO_CICLO, intervalo_ms=20)
    t.clicar_e_navegar(ciclo.locator("button[type=submit]"))
    achado = re.search(r"/entrevistas/(ENT-\d{4})/conversa", t.p.url)
    if achado is None:
        raise RuntimeError(f"o novo ciclo não abriu a conversa: {t.p.url}")
    t.ciclo = achado.group(1)
    conversa = f"{t.url_entrevista(t.ciclo)}/conversa"
    t.esperar_entrevistador(conversa)
    t.confirmar_enquadramento()
    r.sincronizar("O entrevistador já recebe")
    t.a.apontar(t.p.locator("#pergunta-aberta"), 2.0)
    r.sincronizar("No TUI, a tecla F2")
    t.falar(conversa, NO_CICLO, tui=True)
    t.ate_propor_encerrar(conversa, NO_CICLO, livres=4)
    t.encerrar_conversa()
    t.esperar_tarefa(tempo_real=3.0)
    r.sincronizar("O resultado parte")
    t.ver_resultado()
    t.a.rolar_ate(t.p.locator("#relatorio"), "start")
    t.a.apontar(t.p.locator(".kpis-analise"), 2.0)


@cena("auditoria")
def _auditoria(t: Tour, r: Ritmo) -> None:
    t.exibir("cabine", "claro")
    t.menu("Auditoria")
    r.sincronizar("A auditoria mostra")
    t.a.apontar(t.p.locator("section:has(#t-integridade)").last, 1.5)
    t.a.rolar_ate(t.p.locator("#t-linha"), "start")
    t.a.esperar(1.0)
    r.sincronizar("A tela de custo")
    t.menu("Custo")
    for kpi in t.p.locator(".kpis .kpi").all()[:3]:
        t.a.apontar(kpi, 0.9)
    r.sincronizar("E o histórico")
    t.menu("Histórico")
    commit = t.p.locator(".linha-commits a", has_text=re.compile("alterar|responder|aceitar")).first
    if not commit.count():
        commit = t.p.locator(".linha-commits a").first
    t.clicar_e_navegar(commit)
    diff = t.p.locator(".links-arquivo a", has_text="Diferença").first
    if diff.count():
        t.clicar_e_navegar(diff)


@cena("agentes")
def _agentes(t: Tour, r: Ritmo) -> None:
    t.ir(f"{t.raiz}/arquivo?caminho=AGENTS.md")
    r.sincronizar("O arquivo AGENTS.md")
    t.a.apontar(t.p.locator("main h1"), 1.0)
    r.sincronizar("Ele mostra")
    arquivo = t.p.locator("pre.arquivo")
    t.a.focar(arquivo)
    for _ in range(3):
        arquivo.evaluate("e => e.scrollBy({top: e.clientHeight * 0.8, behavior: 'smooth'})")
        t.a.esperar(2.0)
    r.sincronizar("Basta abrir")
    t.g.nota(f"No terminal: cd data/workspaces/{t.projeto} && claude", 7.0)


@cena("celular")
def _celular(t: Tour, r: Ritmo) -> None:
    cel = t.cel
    assert cel is not None
    a = Ator(cel)
    cel.goto(f"{t.base}/projetos")
    cel.wait_for_load_state("networkidle")
    t.g.ligar(cel, "celular")
    a.esperar(1.2)
    with cel.expect_navigation():
        a.tocar(cel.locator(".cartao-projeto h3 a", has_text=PROJETO), 0.2)
    cel.wait_for_load_state("networkidle")
    r.sincronizar("O menu lateral")
    a.tocar(cel.locator("[data-gaveta]"), 1.2)
    with cel.expect_navigation():
        a.tocar(cel.locator("nav.trilho li a").filter(has_text=exato("Requisitos")), 0.2)
    cel.wait_for_load_state("networkidle")
    for _ in range(2):
        cel.evaluate("() => window.scrollBy({top: 600, behavior: 'smooth'})")
        a.esperar(1.2)
    t.g.ligar(t.p, "tela")


@cena("encerramento")
def _encerramento(t: Tour, r: Ritmo) -> None:
    t.ir("/projetos")
    r.sincronizar("O painel")
    t.a.apontar(t.p.locator(".kpis"), 1.5)
    t.a.apontar(t.p.locator("section:has(> .cartao-cabeca #t-etapas)"), 1.2)
    t.a.apontar(t.p.locator("section:has(> .cartao-cabeca #t-situacao)"), 1.2)
    t.a.apontar(t.p.locator("#custo-mes"), 1.2)
    r.sincronizar("Uma ideia vaga")
    t.a.topo()


# ---------------------------------------------------------------------------------------------------------------


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # o progresso aparece no log enquanto grava
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--dados", type=Path, default=RAIZ / "data" / "demo-video")
    args.add_argument("--saida", type=Path, default=RAIZ / "data" / "video" / "gravacao")
    args.add_argument("--narracao", type=Path, help="narracao.json (padrão: o da voz do roteiro)")
    args.add_argument("--porta", type=int, default=8010)
    args.add_argument("--fake", action="store_true", help="LLM de demonstração, sem custo, para ensaiar")
    args.add_argument(
        "--limpar", action="store_true", help="apaga a pasta de dados e a saída se já existirem"
    )
    args.add_argument("--cenas", help="só estas cenas, separadas por vírgula (para depurar)")
    args.add_argument("--sem-ritmo", action="store_true", help="não espera a narração (ensaio rápido)")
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
    if erros := ancoras_sem_frase(narracao, ids):
        raise SystemExit("Âncoras r.sincronizar(...) sem frase na narração:\n  " + "\n  ".join(erros))
    for pasta in (o.dados, o.saida):
        if pasta.exists():
            if not o.limpar:
                raise SystemExit(f"{pasta} já existe; use --limpar para recomeçar do zero")
            apagar(pasta)
    o.saida.mkdir(parents=True)
    partes = transcricoes_em_partes(o.saida / "arquivos")

    g = Gravador(o.saida)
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
        try:
            t.rodar(ids)
        except Exception:
            t.p.screenshot(path=str(o.saida / "falha.png"))
            raise
        finally:
            g.salvar()
            custo = custo_llm(o.dados)
            (o.saida / "custo.json").write_text(
                json.dumps({"custo_usd": custo, "custo_ana_usd": round(t.ana.custo_usd, 2)}), encoding="utf-8"
            )
            print(f"Gravação: {(time.time() - inicio) / 60:.1f} min reais, {len(g.linha.quadros)} quadros")
            print(f"Custo do LLM: US$ {custo:.2f}")
            nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
