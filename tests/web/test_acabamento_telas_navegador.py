"""Acabamento das telas no Edge: a transcrição sem caixas sobrepostas, a data numa linha só no cartão e o ícone
afastado do texto nos títulos dobráveis, nas duas peles.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest

from .telas import EdgeAusente, edge, entrar, servidor

pytestmark = pytest.mark.visual


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


_TEXTO_DO_TRECHO = """() => {
  const li = document.querySelector('details.transcricao ol.segmentos li');
  const texto = li.querySelector('span:last-child');
  const c = getComputedStyle(texto);
  return {borda: c.borderTopWidth, padding: [c.paddingTop, c.paddingRight, c.paddingBottom, c.paddingLeft]};
}"""

_DATA_DO_CARTAO = """() => {
  const dd = [...document.querySelectorAll('.cartao-entrevista .mini-dados > div')]
    .find((d) => d.querySelector('dt').textContent.trim() === 'Data').querySelector('dd');
  const r = document.createRange();
  r.selectNodeContents(dd);
  const linhas = new Set([...r.getClientRects()].map((q) => Math.round(q.top))).size;
  return {texto: dd.textContent.trim(), linhas};
}"""

# Distância entre a borda direita do ícone e o começo do texto que vem depois dele.
_RESPIRO = """(seletor) => {
  const alvo = document.querySelector(seletor);
  const icone = alvo.querySelector('svg.icone');
  let no = icone.nextSibling;
  while (no && !(no.nodeType === 3 && no.textContent.trim())) no = no.nextSibling;
  const r = document.createRange();
  r.selectNodeContents(no);
  return r.getClientRects()[0].left - icone.getBoundingClientRect().right;
}"""


@pytest.mark.parametrize("layout", ["cabine", "tui"])
def test_texto_do_trecho_da_transcricao_nao_tem_borda_nem_espaco_de_fala(bancada, layout):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=1366, layout=layout)
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}/entrevistas/{s.ids['entrevista2']}")
    pagina.locator("details.transcricao > summary").first.click()
    m = pagina.evaluate(_TEXTO_DO_TRECHO)
    assert m["borda"] == "0px"
    assert m["padding"] == ["0px"] * 4
    pagina.context.close()


@pytest.mark.parametrize("layout", ["cabine", "tui"])
@pytest.mark.parametrize("largura", [1366, 390])
def test_data_do_cartao_da_entrevista_fica_numa_linha(bancada, layout, largura):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=largura, layout=layout)
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}")
    m = pagina.evaluate(_DATA_DO_CARTAO)
    assert m["linhas"] == 1, f"a data {m['texto']!r} partiu em {m['linhas']} linhas"
    pagina.context.close()


@pytest.mark.parametrize("layout", ["cabine", "tui"])
@pytest.mark.parametrize("seletor", ["#nova-skill > summary", "#nova-fundacao > summary"])
def test_icone_dos_titulos_dobraveis_do_projeto_nao_cola_no_texto(bancada, layout, seletor):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=1366, layout=layout)
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}")
    if not pagina.locator(seletor).count():
        pytest.skip(f"{seletor} não aparece neste projeto")
    assert pagina.evaluate(_RESPIRO, seletor) > 0
    pagina.context.close()


@pytest.mark.parametrize("layout", ["cabine", "tui"])
def test_icone_da_nota_de_skills_da_entrevista_nao_cola_no_texto(bancada, layout):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=1366, layout=layout)
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}/entrevistas/{s.ids['entrevista2']}")
    assert pagina.evaluate(_RESPIRO, "p#skills.nota") > 0
    pagina.context.close()


_VAO_DOS_TRACOS = """() => [...document.querySelectorAll('.ciclo-mini-tracos')].map((t) => ({
  tracos: t.children.length,
  vao: t.getBoundingClientRect().right - t.lastElementChild.getBoundingClientRect().right,
}))"""


@pytest.mark.parametrize("layout", ["cabine", "tui"])
def test_tracos_do_cartao_enchem_a_barra_com_quatro_ou_cinco_etapas(bancada, layout):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=1366, layout=layout)
    projeto = f"{s.base}/projetos/{s.ids['projeto']}"
    pagina.goto(projeto)
    pagina.locator("#nova-skill").evaluate("d => { d.open = true; }")
    pagina.fill("#ns-nome", f"Garantias {layout}")
    pagina.locator("#nova-skill button[type=submit]").click()
    pagina.wait_for_url("**/entrevistas/ENT-*")
    pagina.goto(projeto)
    barras = pagina.evaluate(_VAO_DOS_TRACOS)
    assert {b["tracos"] for b in barras} == {4, 5}
    assert all(abs(b["vao"]) < 1 for b in barras), barras
    pagina.context.close()
