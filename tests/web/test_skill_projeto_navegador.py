"""F7 no Edge: a pessoa de negócio cria uma skill do projeto conversando, outra pessoa aceita e a entrevista nova a
escolhe. Depois, as telas da skill nas duas peles e nos dois temas: sem rolagem horizontal, sem erro de console e sem
violação grave do axe.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

from estudio.domain.models import Segmento

from .telas import EdgeAusente, Servidor, U, axe, edge, entrar, graves, rolagem_horizontal, servidor

pytestmark = pytest.mark.visual

PROJETO = "/projetos/cobranca-pj"
SKILL = f"{PROJETO}/entrevistas/ENT-0001"
PERGUNTA = "Pergunte em que dia de atraso a área começa a cobrar."
FALA = (
    "Use este guia quando a conversa tratar de parcela em atraso. PDD quer dizer provisão para devedores duvidosos. "
    "A cobrança sempre começa no quinto dia de atraso. A regra muda, exceto para cliente em recuperação judicial. "
    f"Quem aprova o desconto é a gerência. Um erro comum é cobrar parcela já renegociada. {PERGUNTA} É só isso."
)


def enviar(pagina: Page, seletor: str) -> None:
    with pagina.expect_navigation():
        pagina.click(seletor)


def criar_projeto(s: Servidor) -> None:
    s.estudio.criar_projeto(
        U["ana"],
        nome="Cobrança PJ",
        descricao="Parcela em atraso de empresas.",
        segmento=Segmento.PJ,
        produtos=["capital de giro"],
    )


def conversar_ate_a_proposta(pagina: Page, base: str, assunto: str = "Cobrança de atrasados") -> None:
    """Da tela do projeto à proposta, só pela interface."""
    pagina.goto(f"{base}{PROJETO}")
    pagina.click("#nova-skill > summary")
    pagina.fill("#ns-nome", assunto)
    enviar(pagina, "#nova-skill button[type=submit]")
    enviar(pagina, ".passos a[href$='/conversa']")
    pagina.fill("#intencao", "Quero ensinar como a cobrança de parcela em atraso funciona.")
    enviar(pagina, "form[action$='/conversa/iniciar'] button[type=submit]")
    pagina.wait_for_selector("#texto")
    pagina.fill("#texto", FALA)
    enviar(pagina, "form.compor .compor-acoes button[type=submit]:not([form])")
    pagina.wait_for_selector("form[action$='/encerrar']")
    enviar(pagina, "form[action$='/encerrar'] button[type=submit]")
    pagina.wait_for_selector("a[href$='#skill']")
    enviar(pagina, "a[href$='#skill']")


def aceitar(pagina: Page, base: str) -> None:
    pagina.goto(f"{base}{SKILL}")
    enviar(pagina, "form[action$='/skill/aceitar'] button[type=submit]")


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor(cenario=False) as s, edge() as navegador:
            criar_projeto(s)
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


@pytest.fixture(scope="module")
def com_skill(bancada):
    """O fluxo inteiro, uma vez, pela interface. As telas abaixo olham o que ele deixou."""
    s, navegador = bancada
    ana = entrar(navegador, s.base, "ana")
    conversar_ate_a_proposta(ana, s.base)
    proposta = ana.inner_text("#skill")
    carla = entrar(navegador, s.base, "carla")
    aceitar(carla, s.base)
    erros = [*ana.erros, *carla.erros]
    ana.context.close()
    carla.context.close()
    return s, navegador, proposta, erros


def test_a_proposta_mostra_o_que_a_pessoa_ensinou(com_skill):
    _, _, proposta, erros = com_skill
    for titulo in (
        "Quando usar",
        "Termos e siglas",
        "Regras que sempre valem",
        "Exceções",
        "Papéis e quem decide",
    ):
        assert titulo.lower() in proposta.lower(), titulo
    assert PERGUNTA in proposta and "TRN-0001" in proposta
    assert erros == []


def test_a_entrevista_nova_escolhe_a_skill_e_herda_o_tema_dela(com_skill):
    s, navegador, _, _ = com_skill
    pagina = entrar(navegador, s.base, "ana")
    pagina.goto(f"{s.base}{PROJETO}")
    pagina.click("#nova-conversa > summary")
    pagina.fill("#nc-intencao", "Quero que o cliente renegocie a parcela em atraso pelo app.")
    pagina.check("#nc-skill-cobranca-de-atrasados")
    enviar(pagina, "#nova-conversa button[type=submit]")
    pagina.wait_for_selector("ul.temas")
    assert PERGUNTA in pagina.inner_text("ul.temas")
    assert pagina.erros == []
    pagina.context.close()


TELAS = [("projeto", "ana", PROJETO), ("proposta", "carla", SKILL), ("ciclo", "ana", SKILL)]


@pytest.mark.parametrize(("layout", "tema"), [("cabine", "light"), ("cabine", "dark"), ("tui", "light")])
@pytest.mark.parametrize("largura", [1366, 390])
def test_telas_da_skill_acessiveis_e_sem_rolagem(com_skill, layout, tema, largura):
    s, navegador, _, _ = com_skill
    problemas = []
    for nome, login, url in TELAS:
        pagina = entrar(navegador, s.base, login, tema=tema, largura=largura, layout=layout)
        pagina.goto(s.base + url)
        pagina.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
        pagina.wait_for_load_state("networkidle")
        if (rolagem := rolagem_horizontal(pagina)) > 0:
            problemas.append(f"{nome}: rolagem horizontal de {rolagem} px")
        problemas += [f"{nome}: {erro}" for erro in pagina.erros]
        problemas += [f"{nome}: axe {v['impacto']} {v['id']} em {v['alvos']}" for v in graves(axe(pagina))]
        pagina.context.close()
    assert problemas == []


@pytest.mark.parametrize("layout", ["cabine", "tui"])
@pytest.mark.parametrize("largura", [1366, 390])
def test_o_selo_do_projeto_no_seletor_fica_numa_linha_e_a_descricao_legivel(com_skill, layout, largura):
    s, navegador, _, _ = com_skill
    pagina = entrar(navegador, s.base, "ana", largura=largura, layout=layout)
    pagina.goto(f"{s.base}{PROJETO}")
    pagina.evaluate("document.querySelector('#nova-conversa').open = true")
    opcao = "#nova-conversa label:has(#nc-skill-cobranca-de-atrasados)"
    altura, linha = pagina.eval_on_selector(
        f"{opcao} .selo",
        "s => [s.getBoundingClientRect().height, parseFloat(getComputedStyle(s).lineHeight)]",
    )
    assert altura < 2 * linha, "o selo quebra linha"
    descricao = pagina.eval_on_selector(f"{opcao} .nota", "n => n.getBoundingClientRect().width")
    assert descricao >= 160, f"a descrição fica espremida em {descricao:.0f} px"
    pagina.context.close()
