"""Pele TUI no Edge: o texto que a tela mostra fica inteiro, sem palavra cortada nem faixa por cima.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest

from .telas import EdgeAusente, edge, entrar, rolagem_horizontal, servidor

pytestmark = pytest.mark.visual

JANELAS = [(1366, 768), (390, 844)]


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


def _abrir(bancada, login: str, url: str, largura: int, altura: int):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, login, largura=largura, layout="tui")
    pagina.set_viewport_size({"width": largura, "height": altura})
    pagina.goto(s.base + url.format(**s.ids))
    pagina.wait_for_load_state("networkidle")
    return pagina


_SELOS_DOS_TEMAS = """() => [...document.querySelectorAll('ul.temas .selo')].map(s => ({
  texto: s.textContent.trim(), altura: s.getBoundingClientRect().height, linha: parseFloat(getComputedStyle(s).lineHeight),
}))"""


@pytest.mark.parametrize(("largura", "altura"), JANELAS)
def test_selo_dos_temas_do_negocio_fica_numa_linha_sem_rolagem_horizontal(bancada, largura, altura):
    pagina = _abrir(bancada, "ana", "/projetos/{projeto}/entrevistas/{conversa}/conversa", largura, altura)
    selos = pagina.evaluate(_SELOS_DOS_TEMAS)
    assert selos, "o cenário tem temas do negócio na conversa"
    quebrados = [s for s in selos if s["altura"] > s["linha"] + 0.5]
    assert quebrados == [], f"o selo quebra linha: {quebrados}"
    assert rolagem_horizontal(pagina) == 0
    assert pagina.erros == []
    pagina.context.close()


# Rola até o fim de cada aviso, como a pessoa faz ao ler, e olha o que está por cima da última linha do texto.
_AVISOS = """() => [...document.querySelectorAll('.aviso')].filter(a => a.checkVisibility()).map(a => {
  a.scrollIntoView({block: 'end'});
  const texto = a.querySelector(':scope > p, :scope > div') || a;
  const r = texto.getBoundingClientRect();
  const linha = parseFloat(getComputedStyle(texto).lineHeight);
  const y = r.bottom - linha / 2;
  const pontos = [r.left + 4, (r.left + r.right) / 2, r.right - 4].map(x => document.elementFromPoint(x, y));
  return {
    texto: a.textContent.trim().slice(0, 60), rola: a.scrollHeight - a.clientHeight,
    porCima: pontos.filter(e => !e || !a.contains(e)).map(e => e ? e.outerHTML.slice(0, 80) : 'fora da janela'),
  };
})"""


@pytest.mark.parametrize(("largura", "altura"), JANELAS)
def test_avisos_do_questionamento_aparecem_inteiros(bancada, largura, altura):
    pagina = _abrir(bancada, "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/questionamento", largura, altura)
    avisos = pagina.evaluate(_AVISOS)
    assert any(a["texto"].startswith("O que você marca") for a in avisos), "o aviso de rascunho está na tela"
    cortados = [a for a in avisos if a["rola"] > 0 or a["porCima"]]
    assert cortados == [], f"aviso cortado ou coberto: {cortados}"
    assert pagina.erros == []
    pagina.context.close()
