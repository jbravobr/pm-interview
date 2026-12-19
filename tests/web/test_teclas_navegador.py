"""Teclas F da pele TUI no Edge: cada tecla da barra de status faz a ação real da tela, a tecla sem alvo na tela não
aparece, F1 abre a ajuda e Esc a fecha. Na cabine, nem barra nem tecla.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .telas import EdgeAusente, edge, entrar, servidor

pytestmark = pytest.mark.visual

QUESTIONAMENTO = "/projetos/{projeto}/entrevistas/{entrevista}/questionamento"
CONVERSA = "/projetos/{projeto}/entrevistas/{conversa}/conversa"

_NA_BARRA = """() => [...document.querySelectorAll('[data-teclas] [data-tecla]')]
  .filter(b => b.checkVisibility()).map(b => b.dataset.tecla)"""
_NA_AJUDA = """() => [...document.querySelectorAll('#ajuda-teclas tbody th')]
  .filter(th => th.checkVisibility()).map(th => th.textContent.trim())"""


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


def _abrir(bancada, login: str, url: str, *, layout: str = "tui", largura: int = 1366):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, login, largura=largura, layout=layout)
    pagina.set_viewport_size({"width": largura, "height": 768})
    pagina.goto(s.base + url.format(**s.ids))
    pagina.wait_for_load_state("networkidle")
    return pagina


def _foco_em(pagina, seletor: str) -> bool:
    """O foco está no elemento do seletor ou dentro dele."""
    return pagina.evaluate("s => Boolean(document.activeElement.closest(s))", seletor)


def test_no_questionamento_cada_tecla_f_faz_a_acao_real_da_tela(bancada):
    pagina = _abrir(bancada, "bruno", QUESTIONAMENTO)
    lacunas = pagina.locator("#t-lacunas").count() > 0
    assert pagina.evaluate(_NA_BARRA) == ["F1", "F2", *(["F4"] if lacunas else []), "F8", "F9", "F10"]

    pagina.keyboard.press("F8")
    assert _foco_em(pagina, "fieldset[data-rascunho]"), "F8 leva à primeira pergunta aberta"
    primeira = pagina.evaluate("document.activeElement.closest('fieldset').dataset.rascunho")
    pagina.keyboard.press("F8")
    pagina.keyboard.press("Shift+F8")
    assert pagina.evaluate("document.activeElement.closest('fieldset').dataset.rascunho") == primeira, (
        "Shift+F8 volta à pergunta de antes"
    )

    if lacunas:
        pagina.keyboard.press("F4")
        assert _foco_em(pagina, "[aria-labelledby=t-lacunas]"), "F4 leva às lacunas técnicas"

    pagina.route("**/rascunho", lambda rota: rota.fulfill(json={"gravado": True, "espera_s": 0}))
    pagina.locator("fieldset[data-rascunho] textarea").first.fill("Prazo de 4 dias úteis, contados do envio.")
    with pagina.expect_request(
        lambda r: r.url.endswith("/rascunho") and "forcar=1" in (r.post_data or ""), timeout=1000
    ):
        pagina.keyboard.press("F2")
    expect(pagina.locator("[data-rascunho-estado]").first).to_contain_text("Rascunho salvo")

    pagina.keyboard.press("F10")
    assert _foco_em(pagina, "#trilho a[aria-current=page]"), "F10 leva ao menu"

    pagina.route("**/questionamento/responder", lambda rota: rota.abort())
    with pagina.expect_request(lambda r: r.url.endswith("/questionamento/responder") and r.method == "POST"):
        pagina.keyboard.press("F9")
    pagina.context.close()


def test_tecla_sem_alvo_na_tela_nao_aparece_na_barra_nem_na_ajuda(bancada):
    pagina = _abrir(bancada, "ana", f"{QUESTIONAMENTO}?aba=anteriores")
    assert pagina.locator("form[data-rascunhos]").count() == 0, "as rodadas anteriores são só leitura"
    lacunas = ["F4"] if pagina.locator("#t-lacunas").count() else []
    assert pagina.evaluate(_NA_BARRA) == ["F1", *lacunas, "F10"]
    pagina.keyboard.press("F1")
    assert pagina.evaluate(_NA_AJUDA) == ["F1", *lacunas, "F10", "Esc"]
    pagina.keyboard.press("F9")
    assert pagina.url.endswith("?aba=anteriores"), "F9 sem formulário não faz nada"
    assert pagina.erros == []
    pagina.context.close()


def test_na_conversa_cada_tecla_f_faz_a_acao_real_da_tela(bancada):
    pagina = _abrir(bancada, "ana", CONVERSA)
    assert pagina.evaluate(_NA_BARRA) == ["F1", "F2", "F4", "F8", "F9", "F10"]

    pagina.keyboard.press("F2")
    assert _foco_em(pagina, "#texto"), "F2 leva ao campo da resposta"

    pagina.keyboard.press("F4")
    assert _foco_em(pagina, "[aria-labelledby=t-temas]"), "F4 leva aos temas do negócio"

    pagina.evaluate("document.querySelector('[data-rolagem]').scrollTop = 0")
    pagina.keyboard.press("F8")
    assert _foco_em(pagina, "#pergunta-aberta"), "F8 leva à pergunta em aberto"
    assert pagina.evaluate("""() => {
      const a = document.getElementById('pergunta-aberta').getBoundingClientRect();
      const r = document.querySelector('[data-rolagem]').getBoundingClientRect();
      return a.top >= r.top - 1 && a.top < r.bottom;
    }"""), "e a pergunta volta à vista"

    pagina.keyboard.press("F10")
    assert _foco_em(pagina, "#trilho a[aria-current=page]")

    pagina.fill("#texto", "O prazo conta do envio com todos os documentos.")
    pagina.route("**/falas", lambda rota: rota.abort())
    with pagina.expect_request(lambda r: r.url.endswith("/falas") and r.method == "POST"):
        pagina.keyboard.press("F9")
    pagina.context.close()


def test_f1_abre_a_ajuda_e_esc_fecha_com_o_foco_de_volta(bancada):
    pagina = _abrir(bancada, "ana", CONVERSA)
    pagina.focus("#texto")
    pagina.keyboard.press("F1")
    ajuda = pagina.locator("#ajuda-teclas")
    assert ajuda.is_visible() and pagina.evaluate("document.getElementById('ajuda-teclas').open")
    assert _foco_em(pagina, "#ajuda-teclas"), "o foco entra na ajuda"
    assert pagina.evaluate(_NA_AJUDA) == ["F1", "F2", "F4", "F8", "F9", "F10", "Esc"]
    pagina.keyboard.press("F2")
    assert _foco_em(pagina, "#ajuda-teclas"), "com a ajuda aberta, as outras teclas esperam"
    pagina.keyboard.press("Escape")
    assert ajuda.is_hidden()
    assert _foco_em(pagina, "#texto"), "o foco volta para onde estava"

    pagina.locator("[data-teclas] [data-tecla=F1]").click()
    assert ajuda.is_visible()
    ajuda.get_by_role("button", name="OK").click()
    assert ajuda.is_hidden() and _foco_em(pagina, "[data-tecla=F1]")
    assert pagina.erros == []
    pagina.context.close()


def test_na_cabine_nao_ha_barra_nem_tecla_f_e_escolher_tui_liga_as_duas_sem_recarregar(bancada):
    pagina = _abrir(bancada, "ana", CONVERSA, layout="cabine")
    barra = pagina.locator("[data-teclas]")
    assert barra.is_hidden()
    pagina.focus("#texto")
    for tecla in ("F4", "F8", "F10", "F1"):
        pagina.keyboard.press(tecla)
        assert _foco_em(pagina, "#texto"), f"{tecla} não faz nada na cabine"
    assert pagina.locator("#ajuda-teclas").is_hidden()

    pagina.evaluate("window.__mesmaPagina = true")
    pagina.locator("[data-exibir]").click()
    pagina.get_by_role("radio", name="TUI").check()
    pagina.keyboard.press("Escape")
    assert barra.is_visible()
    pagina.keyboard.press("F2")
    assert _foco_em(pagina, "#texto")
    pagina.keyboard.press("F10")
    assert _foco_em(pagina, "#trilho a[aria-current=page]")
    assert pagina.evaluate("window.__mesmaPagina") is True
    pagina.context.close()


def test_em_tela_estreita_f10_abre_a_gaveta_do_menu(bancada):
    pagina = _abrir(bancada, "ana", CONVERSA, largura=390)
    assert pagina.locator("#trilho").is_hidden()
    pagina.locator("[data-teclas] [data-tecla=F10]").click()
    assert pagina.locator("#trilho").is_visible()
    assert _foco_em(pagina, "#trilho a[aria-current=page]")
    pagina.context.close()
