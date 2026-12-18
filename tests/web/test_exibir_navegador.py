"""Menu Exibir no Edge: layout e tema chegam ao <html> antes da pintura e a troca vale na hora, sem navegar.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest

from .telas import EdgeAusente, edge, entrar, servidor

pytestmark = pytest.mark.visual

# Guarda o layout e o tema do <html> no instante em que o <body> nasce: antes disso não há o que pintar.
_AO_NASCER_O_BODY = """
window.__aoNascerBody = null;
new MutationObserver((_, vigia) => {
  if (!document.body) return;
  const d = document.documentElement.dataset;
  window.__aoNascerBody = {layout: d.layout || null, tema: d.tema || null};
  vigia.disconnect();
}).observe(document, {childList: true, subtree: true});
"""


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor(cenario=False) as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


def _pagina(bancada, tema_do_sistema: str):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", tema=tema_do_sistema, largura=1366)
    pagina.context.add_init_script(_AO_NASCER_O_BODY)
    pagina.goto(f"{s.base}/projetos")
    return pagina


def _ao_nascer(pagina) -> dict:
    return pagina.evaluate("window.__aoNascerBody")


@pytest.mark.parametrize(("sistema", "tema"), [("light", "claro"), ("dark", "escuro")])
def test_sem_escolha_o_layout_e_cabine_e_o_tema_segue_o_sistema(bancada, sistema, tema):
    pagina = _pagina(bancada, sistema)
    assert _ao_nascer(pagina) == {"layout": "cabine", "tema": tema}
    pagina.context.close()


def test_escolha_guardada_no_navegador_vale_antes_da_pintura(bancada):
    pagina = _pagina(bancada, "light")
    pagina.evaluate(
        "localStorage.setItem('estudio.layout', 'tui'); localStorage.setItem('estudio.tema', 'escuro')"
    )
    pagina.reload()
    assert _ao_nascer(pagina) == {"layout": "tui", "tema": "escuro"}
    pagina.evaluate(
        "localStorage.setItem('estudio.layout', 'outro'); localStorage.setItem('estudio.tema', 'roxo')"
    )
    pagina.reload()
    assert _ao_nascer(pagina) == {"layout": "cabine", "tema": "claro"}, "valor desconhecido cai no padrão"
    assert pagina.erros == []
    pagina.context.close()


def test_menu_exibir_troca_layout_e_tema_sem_navegar_e_a_escolha_fica_depois_de_recarregar(bancada):
    pagina = _pagina(bancada, "light")
    raiz = "document.documentElement.dataset"
    botao = pagina.locator("[data-exibir]")
    painel = pagina.locator("#exibir-painel")
    assert painel.is_hidden()

    botao.focus()
    pagina.keyboard.press("Enter")
    assert painel.is_visible() and botao.get_attribute("aria-expanded") == "true"
    pagina.evaluate("window.__mesmaPagina = true")

    pagina.get_by_role("radio", name="TUI").check()
    assert pagina.evaluate(f"{raiz}.layout") == "tui"
    pagina.get_by_role("radio", name="Escuro").focus()
    pagina.get_by_role("radio", name="Escuro").check()
    assert pagina.evaluate(f"{raiz}.tema") == "escuro"
    pagina.keyboard.press("ArrowDown")
    assert pagina.evaluate(f"{raiz}.tema") == "claro", "a seta troca o tema pelo teclado"
    pagina.keyboard.press("ArrowUp")
    assert pagina.evaluate(f"{raiz}.tema") == "escuro"
    assert pagina.evaluate("window.__mesmaPagina") is True, "a troca não navega"

    pagina.keyboard.press("Escape")
    assert painel.is_hidden() and botao.get_attribute("aria-expanded") == "false"
    assert pagina.evaluate("document.activeElement.hasAttribute('data-exibir')"), "o foco volta ao botão"

    pagina.reload()
    assert _ao_nascer(pagina) == {"layout": "tui", "tema": "escuro"}
    botao.click()
    assert pagina.get_by_role("radio", name="TUI").is_checked()
    assert pagina.get_by_role("radio", name="Escuro").is_checked()
    pagina.mouse.click(5, 700)
    assert painel.is_hidden(), "clique fora fecha o menu"
    assert pagina.erros == []
    pagina.context.close()
