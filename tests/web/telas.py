"""Bancada de telas no Edge headless: servidor real, cenário de demonstração e medições por tela.

Usada por `tests/web/test_telas_navegador.py` (marcador `visual`) e por `scripts/verificar_telas.py`. Mede, em
cada tela e largura: rolagem horizontal da página, erros de console (inclusive violação de CSP, que o Chromium
registra como erro de console), `pageerror` e as violações do axe-core 4.14.0 (vendorizado em
`tests/web/vendor/axe-core`, injetado por `page.evaluate`, que a CSP não bloqueia; a aplicação nunca o serve).

O cenário usa o LLM fake. `LLMDemo` pode atrasar cada chamada (para ver o progresso das tarefas) e precificar os
tokens do fake pela tabela do claude-opus-5-5: o custo das telas é uma **estimativa** de demonstração.
"""

from __future__ import annotations

import dataclasses
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import uvicorn
from core.apoio_auditoria import ajuste
from core.conftest import rejeitar_conflitos
from fastapi import FastAPI
from playwright.sync_api import Browser, Error, Page, sync_playwright
from pydantic import SecretStr

from estudio.config.permissoes import Concessao
from estudio.config.repositorio import TrocarCredencial
from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import Entrevistado, Papel, Segmento, StatusPergunta, StatusRequisito
from estudio.llm import PRECOS_PADRAO, ConfiguracaoLLM, precificar
from estudio.pipeline.questionamento import fronteira
from estudio.servicos import Arquivo, Estudio
from estudio.web.app import criar_app
from estudio.web.config import USUARIOS_DEV_PADRAO, ConfiguracaoWeb, usuarios_dev

RAIZ = Path(__file__).resolve().parents[2]
SAMPLES = RAIZ / "samples" / "transcricoes"
AXE = Path(__file__).with_name("vendor") / "axe-core" / "axe.min.js"
U = usuarios_dev(USUARIOS_DEV_PADRAO)
GRAVES = ("serious", "critical")
# Repositório configurado com o envio automático desligado: nenhuma tela nem fluxo fala com a rede.
MODELO_REPOSITORIO = "https://dev.azure.com/banco-demo/requisitos/_git/{projeto}"


class LLMDemo:
    """Repassa ao LLM fake, com atraso opcional por chamada e custo estimado pela tabela de preços."""

    def __init__(self, llm, atraso_s: float = 0.0, modelo: str = "claude-opus-5-5"):
        self._llm = llm
        self.info = llm.info
        self.atraso_s = atraso_s
        self._modelo = modelo

    def gerar_json(self, tarefa, sistema, usuario, schema):
        if self.atraso_s:
            time.sleep(self.atraso_s)
        r = self._llm.gerar_json(tarefa, sistema, usuario, schema)
        uso = r.uso.model_copy(
            update={
                "modelo": self._modelo,
                "custo_origem": "desconhecido",
                "tokens_entrada": r.uso.tokens_entrada * 6,
                "tokens_saida": r.uso.tokens_saida * 3,
            }
        )
        return dataclasses.replace(r, uso=precificar(uso, PRECOS_PADRAO))


def _arquivos(*nomes: str) -> list[Arquivo]:
    return [Arquivo(n, (SAMPLES / n).read_bytes()) for n in nomes]


def _abertas(est: Estudio, projeto: str, ent: str):
    return [
        p
        for p in fronteira(est.workspace(projeto).listar_perguntas(ent))
        if p.status is StatusPergunta.ABERTA
    ]


def _responder_tudo(est: Estudio, usuario, projeto: str, ent: str) -> None:
    for _ in range(12):
        if not (abertas := _abertas(est, projeto, ent)):
            return
        est.responder_perguntas(usuario, projeto, ent, {p.id: "sim" for p in abertas})


INTENCAO_CHAT = (
    "Quero renovar o limite de capital de giro PJ sem copiar dados entre telas. Hoje o gerente monta a proposta "
    "à mão e o cliente espera dias pela resposta do Crédito."
)
FALAS_CHAT = (
    (
        "O gerente da conta monta a proposta, o analista de crédito confere os documentos e roda o rating, e a "
        "alçada aprova: gerente geral, regional ou comitê acima de 500 mil reais."
    ),
    (
        "O aviso de vencimento sai 60 dias antes. O parecer do Crédito deve sair em 5 dias úteis, contados do envio "
        "com todos os documentos anexados."
    ),
    (
        "Quando o rating cai abaixo de B, a garantia mínima sobe para 120% do limite e só o comitê pode abrir exceção, "
        "registrando o motivo na proposta."
    ),
)


def _conversar(est: Estudio, usuario, projeto: str) -> str:
    """Entrevista por chat com três rodadas respondidas, um diagrama pedido na segunda e a quarta pergunta (a
    proposta de encerrar) em aberto."""
    e = est.iniciar_conversa(usuario, projeto, INTENCAO_CHAT)
    est.responder_conversa(usuario, projeto, e.id)
    est.confirmar_enquadramento(usuario, projeto, e.id, est.conversa(projeto, e.id).proposta)
    est.responder_conversa(usuario, projeto, e.id)
    for n, fala in enumerate(FALAS_CHAT):
        est.falar(usuario, projeto, e.id, fala)
        est.responder_conversa(usuario, projeto, e.id)
        if n == 0:
            est.ilustrar_conversa(usuario, projeto, e.id)
    return e.id


def _configurar_instalacao(est: Estudio) -> None:
    """Repositório Git do Azure Repos sem envio automático e duas permissões salvas na tela, além das de
    `ESTUDIO_USUARIOS_DEV`."""
    if est.configuracao is None:
        return
    admin = U["admin"]
    est.configuracao.salvar_repositorio(
        admin,
        provedor="azure_repos",
        modelo_url=MODELO_REPOSITORIO,
        credencial=TrocarCredencial(SecretStr("pat-de-demonstracao")),
        push_no_aceite=False,
    )
    base = [Concessao(tipo="login", valor=u.login, papeis=u.papeis) for u in U.values()]
    est.configuracao.salvar_permissoes(
        admin,
        [
            Concessao(tipo="login", valor="diego", papeis=frozenset({Papel.AREA, Papel.APROVADOR})),
            Concessao(tipo="login", valor="erica", papeis=frozenset({Papel.ADMIN})),
        ],
        modo="dev",
        base=base,
    )


def montar_cenario(est: Estudio) -> dict[str, str]:
    """Crédito PJ com ENT-0001 em questionamento (rascunho pendente), ENT-0002 analisada e ENT-0003 em entrevista por
    chat, com a quarta rodada em aberto (`_conversar`); Cartões PF com ENT-0001
    devolvida uma vez, aceita e publicada, com o envio ao remoto pendente; ENT-0002 confirmada à espera do aceite;
    e ENT-0003 confirmada, com um requisito que mudou depois da confirmação: o desfecho diverge. No fim, o
    repositório Git e as permissões das Configurações (`_configurar_instalacao`)."""
    ana, bruno, carla = U["ana"], U["bruno"], U["carla"]
    a = est.criar_projeto(
        ana,
        nome="Crédito PJ",
        descricao="Renovação de capital de giro e conta garantida para empresas, com alçadas e garantias.",
        segmento=Segmento.PJ,
        produtos=["capital de giro", "conta garantida"],
    )
    e1 = est.criar_entrevista(
        ana,
        a.id,
        titulo="Renovação de capital de giro",
        area="Crédito PJ",
        entrevistados=[
            Entrevistado(
                nome="Fábio Moura", cargo="Gerente de carteira PJ", area="Crédito PJ", contato="fmoura"
            ),
            Entrevistado(nome="Camila Reis", cargo="Coordenadora de risco", area="Risco de crédito"),
        ],
        produto="capital de giro",
        segmento=Segmento.PJ,
        data="2026-11-20",
    )
    est.carregar_transcricoes(
        ana,
        a.id,
        e1.id,
        _arquivos("a-capital-giro-pj.txt", "b-contestacao-cartao-pf.vtt", "c-suitability-crm-pf.txt"),
    )
    est.analisar_entrevista(ana, a.id, e1.id)
    est.iniciar_questionamento(ana, a.id, e1.id)
    abertas = _abertas(est, a.id, e1.id)
    if len(abertas) > 1:
        est.responder_perguntas(bruno, a.id, e1.id, {p.id: "sim" for p in abertas[:-1]})
    restantes = _abertas(est, a.id, e1.id)
    rascunho = restantes[0].id if restantes else ""
    if rascunho:
        est.salvar_rascunho(
            bruno, a.id, rascunho, "Prazo de 3 dias úteis, com exceção pelo comitê.", forcar=True
        )

    e2 = est.criar_entrevista(
        ana,
        a.id,
        titulo="Conta garantida: limites e alçadas",
        area="Crédito PJ",
        entrevistados=[Entrevistado(nome="Renata Lopes", cargo="Superintendente PJ", area="Comercial PJ")],
        produto="conta garantida",
        segmento=Segmento.PJ,
        data="2026-11-24",
    )
    est.carregar_transcricoes(ana, a.id, e2.id, _arquivos("a-capital-giro-pj.txt"))
    est.analisar_entrevista(ana, a.id, e2.id)

    b = est.criar_projeto(
        ana,
        nome="Cartões PF",
        descricao="Contestação de compras no cartão de crédito pessoa física.",
        segmento=Segmento.PF,
        produtos=["cartão de crédito"],
    )
    eb = est.criar_entrevista(
        ana,
        b.id,
        titulo="Contestação de compra",
        area="Cartões PF",
        entrevistados=[Entrevistado(nome="Paulo Teixeira", cargo="Especialista de disputas", area="Cartões")],
        produto="cartão de crédito",
        segmento=Segmento.PF,
        data="2026-11-18",
    )
    est.carregar_transcricoes(ana, b.id, eb.id, _arquivos("b-contestacao-cartao-pf.vtt"))
    est.analisar_entrevista(ana, b.id, eb.id)
    est.iniciar_questionamento(ana, b.id, eb.id)
    _responder_tudo(est, bruno, b.id, eb.id)
    wb = est.workspace(b.id)
    primeiro = est.requisitos_da_entrevista(wb, wb.ler_entrevista(eb.id))[0]
    est.transicionar_requisito(bruno, b.id, primeiro.id, "rejeitar")
    rejeitar_conflitos(est, bruno, b.id, eb.id)
    est.confirmar_entendimento(bruno, b.id, eb.id)
    est.devolver(
        carla, b.id, eb.id, "Detalhar o prazo da contestação.\nSem ele não há como testar o estorno."
    )
    _responder_tudo(est, bruno, b.id, eb.id)
    est.confirmar_entendimento(bruno, b.id, eb.id)
    est.aceitar(carla, b.id, eb.id)
    est.publicar(carla, b.id, eb.id, chave_rastreador="CART")

    ec = est.criar_entrevista(
        ana,
        b.id,
        titulo="Estorno provisório",
        area="Cartões PF",
        entrevistados=[Entrevistado(nome="Lúcia Prado", cargo="Analista de disputas", area="Cartões")],
        produto="cartão de crédito",
        segmento=Segmento.PF,
        data="2026-11-25",
    )
    est.carregar_transcricoes(ana, b.id, ec.id, _arquivos("c-suitability-crm-pf.txt"))
    est.analisar_entrevista(ana, b.id, ec.id)
    est.iniciar_questionamento(ana, b.id, ec.id)
    _responder_tudo(est, bruno, b.id, ec.id)
    rejeitar_conflitos(est, bruno, b.id, ec.id)
    est.confirmar_entendimento(bruno, b.id, ec.id)
    requisito_c = next(
        r.id
        for r in est.requisitos_da_entrevista(wb, wb.ler_entrevista(ec.id))
        if r.status is StatusRequisito.RASCUNHO
    )

    ed = est.criar_entrevista(
        ana,
        b.id,
        titulo="Limite emergencial",
        area="Cartões PF",
        entrevistados=[Entrevistado(nome="Sérgio Melo", cargo="Gerente de produto", area="Cartões")],
        produto="cartão de crédito",
        segmento=Segmento.PF,
        data="2026-11-26",
    )
    est.carregar_transcricoes(ana, b.id, ed.id, _arquivos("a-capital-giro-pj.txt"))
    est.analisar_entrevista(ana, b.id, ed.id)
    est.iniciar_questionamento(ana, b.id, ed.id)
    _responder_tudo(est, bruno, b.id, ed.id)
    rejeitar_conflitos(est, bruno, b.id, ed.id)
    est.confirmar_entendimento(bruno, b.id, ed.id)
    mudou = next(
        r
        for r in est.requisitos_da_entrevista(wb, wb.ler_entrevista(ed.id))
        if r.status is StatusRequisito.RASCUNHO
    )
    with ajuste(wb, ana, f"cenário: decisão de outra entrevista muda o título de {mudou.id}") as w:
        w.salvar_requisito(
            mudou.model_copy(update={"titulo": "Limite emergencial só com rating B ou melhor"})
        )

    conversa = _conversar(est, ana, a.id)
    _configurar_instalacao(est)
    requisito = est.workspace(a.id).listar_requisitos()[0].id
    diagrama = est.workspace(a.id).listar_diagramas()[0].id
    return {
        "projeto": a.id,
        "entrevista": e1.id,
        "entrevista2": e2.id,
        "rascunho": rascunho,
        "requisito": requisito,
        "diagrama": diagrama,
        "projeto_b": b.id,
        "entrevista_b": eb.id,
        "entrevista_c": ec.id,
        "requisito_c": requisito_c,
        "entrevista_d": ed.id,
        "conversa": conversa,
    }


@dataclass
class Servidor:
    app: FastAPI
    base: str
    dados: Path
    ids: dict[str, str] = field(default_factory=dict)

    @property
    def estudio(self) -> Estudio:
        return self.app.state.estudio


@contextmanager
def servidor(
    porta: int = 0, *, atraso_s: float = 0.0, cenario: bool = True, taxa: float | None = 5.4
) -> Iterator[Servidor]:
    with tempfile.TemporaryDirectory(prefix="estudio-telas-") as pasta:
        dados = Path(pasta)
        app = criar_app(
            ConfiguracaoWeb(_env_file=None, dados=dados, modo_dev=True),
            llm=ConfiguracaoLLM(provedor="fake"),
            conectores=ConfiguracaoConectores(
                _env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"
            ),
        )
        est: Estudio = app.state.estudio
        demo = LLMDemo(est.llm)
        est.llm = demo
        if taxa and est.configuracao is not None:
            est.configuracao.definir_taxa_usd_brl(U["admin"], taxa)
        ids = montar_cenario(est) if cenario else {}
        demo.atraso_s = atraso_s
        config = uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning")
        srv = uvicorn.Server(config)
        fio = threading.Thread(target=srv.run, daemon=True)
        fio.start()
        while not srv.started:
            time.sleep(0.05)
        porta_real = srv.servers[0].sockets[0].getsockname()[1]
        try:
            yield Servidor(app, f"http://127.0.0.1:{porta_real}", dados, ids)
        finally:
            srv.should_exit = True
            fio.join(5)
            app.state.tarefas.encerrar(1)


class EdgeAusente(RuntimeError):
    pass


@contextmanager
def edge(*, args: Sequence[str] = ()) -> Iterator[Browser]:
    with sync_playwright() as pw:
        try:
            navegador = pw.chromium.launch(channel="msedge", headless=True, args=args)
        except Error as e:
            raise EdgeAusente(f"Microsoft Edge não encontrado para o Playwright (channel=msedge): {e}") from e
        try:
            yield navegador
        finally:
            navegador.close()


def entrar(
    navegador: Browser,
    base: str,
    login: str,
    *,
    tema: str = "light",
    largura: int = 1440,
    layout: str | None = None,
) -> Page:
    """Contexto novo com sessão do usuário. Guarda erros de console e de página em `pagina.erros`. Com `layout`,
    cada página do contexto já abre nele, como se a pessoa o tivesse escolhido no menu Exibir."""
    ctx = navegador.new_context(viewport={"width": largura, "height": 900}, locale="pt-BR", color_scheme=tema)
    if layout:
        ctx.add_init_script(f"localStorage.setItem('estudio.layout', '{layout}')")
    pagina = ctx.new_page()
    erros: list[str] = []
    pagina.on("console", lambda m: m.type == "error" and erros.append(f"console: {m.text}"))
    pagina.on("pageerror", lambda e: erros.append(f"pageerror: {e}"))
    pagina.erros = erros  # type: ignore[attr-defined]
    pagina.goto(f"{base}/entrar")
    pagina.check(f"#login-{login}", force=True)
    pagina.click("form[action='/entrar'] button[type=submit]")
    pagina.wait_for_load_state()
    return pagina


def rolagem_horizontal(pagina: Page) -> int:
    return pagina.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def axe(pagina: Page) -> list[dict]:
    """Violações do axe (WCAG 2.x A e AA) com impacto, regra, ajuda e os seletores atingidos."""
    if not pagina.evaluate("typeof window.axe !== 'undefined'"):
        pagina.evaluate(AXE.read_text(encoding="utf-8"))
    resultado = pagina.evaluate(
        """async () => {
          const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']},
                                             resultTypes: ['violations']});
          return r.violations.map(v => ({id: v.id, impacto: v.impact, ajuda: v.help,
                                         alvos: v.nodes.slice(0, 5).map(n => n.target.join(' '))}));
        }"""
    )
    return resultado


def graves(violacoes: list[dict]) -> list[dict]:
    return [v for v in violacoes if v["impacto"] in GRAVES]
