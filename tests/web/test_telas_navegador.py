"""Telas principais no Edge: sem violação grave ou crítica do axe, sem rolagem horizontal e sem erro de console.

Marcado como `visual` (precisa do Edge). O fluxo completo pela interface, com screenshots em quatro larguras,
fica em `scripts/verificar_telas.py`.
"""

from __future__ import annotations

import pytest

from .telas import EdgeAusente, axe, edge, entrar, graves, rolagem_horizontal, servidor

pytestmark = pytest.mark.visual

TELAS = [
    ("painel", "bruno", "/projetos"),
    ("projeto", "ana", "/projetos/{projeto}"),
    ("entrevista", "ana", "/projetos/{projeto}/entrevistas/{entrevista}"),
    ("questionamento", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/questionamento"),
    ("conversa", "ana", "/projetos/{projeto}/entrevistas/{conversa}/conversa"),
    ("conclusao-travada", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/aceitar"),
    (
        "rodadas-anteriores",
        "bruno",
        "/projetos/{projeto}/entrevistas/{entrevista}/questionamento?aba=anteriores",
    ),
    ("arvore", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/arvore?no={rascunho}"),
    ("respostas", "ana", "/projetos/{projeto}/entrevistas/{entrevista}/respostas"),
    ("custo-entrevista", "ana", "/projetos/{projeto}/entrevistas/{entrevista}/custo"),
    ("requisitos", "bruno", "/projetos/{projeto}/requisitos"),
    ("nao-funcionais", "bruno", "/projetos/{projeto}/requisitos/nao-funcionais"),
    ("requisito", "ana", "/projetos/{projeto}/requisitos/{requisito}"),
    ("diagramas", "ana", "/projetos/{projeto}/diagramas"),
    ("diagrama", "ana", "/projetos/{projeto}/diagramas/{diagrama}"),
    ("rede", "ana", "/projetos/{projeto}/rede"),
    ("entrevista-aceita", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}"),
    ("conclusao", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_c}/aceitar"),
    ("conclusao-feita", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}/aceitar"),
    ("conclusao-com-mudancas", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_d}/aceitar"),
    ("requisito-em-rascunho", "bruno", "/projetos/{projeto_b}/requisitos/{requisito_c}"),
    ("publicacao", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}/publicar"),
    ("auditoria", "ana", "/projetos/{projeto}/auditoria"),
    ("custo-projeto", "ana", "/projetos/{projeto}/custo"),
    ("historico", "ana", "/projetos/{projeto}/historico"),
    ("config-llm", "admin", "/configuracoes/llm"),
    ("config-conexoes", "admin", "/configuracoes/conexoes"),
    ("config-repositorio", "admin", "/configuracoes/repositorio"),
    ("config-precos", "admin", "/configuracoes/custos"),
    ("auditoria-global", "admin", "/configuracoes/auditoria"),
]


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


@pytest.mark.parametrize("layout", ["cabine", "tui"])
@pytest.mark.parametrize("largura", [1440, 390])
def test_telas_principais_acessiveis_e_sem_rolagem(bancada, largura, layout):
    s, navegador = bancada
    problemas = []
    paginas = {}
    for nome, login, url in TELAS:
        if login not in paginas:
            paginas[login] = entrar(navegador, s.base, login, largura=largura, layout=layout)
        pagina = paginas[login]
        pagina.erros.clear()
        pagina.goto(s.base + url.format(**s.ids))
        pagina.wait_for_load_state("networkidle")
        if "/diagramas/" in url:
            pagina.wait_for_selector("#visor svg", timeout=30_000)
        if (rolagem := rolagem_horizontal(pagina)) > 0:
            problemas.append(f"{nome}: rolagem horizontal de {rolagem} px")
        problemas += [f"{nome}: {erro}" for erro in pagina.erros]
        problemas += [f"{nome}: axe {v['impacto']} {v['id']} em {v['alvos']}" for v in graves(axe(pagina))]
    assert not problemas, "\n".join(problemas)


def test_login_acessivel(bancada):
    s, navegador = bancada
    pagina = navegador.new_page(viewport={"width": 390, "height": 900}, locale="pt-BR")
    pagina.goto(f"{s.base}/entrar")
    assert rolagem_horizontal(pagina) == 0
    assert not graves(axe(pagina))


_MEDIDAS_DA_CONVERSA = """() => {
  const ret = el => { const r = el.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; };
  const rolagem = document.querySelector('[data-rolagem]');
  const aberta = document.getElementById('pergunta-aberta');
  const r = aberta.getBoundingClientRect();
  const pontos = [[r.left + 4, r.top + 4], [(r.left + r.right) / 2, (r.top + r.bottom) / 2], [r.right - 4, r.bottom - 4]];
  return {
    aberta: ret(aberta), rolagem: ret(rolagem), rodape: ret(document.querySelector('.conversa-rodape')),
    status: ret(document.querySelector('[data-teclas]')), statusVisivel: document.querySelector('[data-teclas]').checkVisibility(),
    topo: ret(document.querySelector('.topo')), janela: innerHeight, paginaRolada: scrollY,
    rolaPorDentro: rolagem.scrollHeight > rolagem.clientHeight,
    ultimaFala: [...document.querySelectorAll('.fala')].at(-1) === aberta,
    porCima: pontos.map(([x, y]) => document.elementFromPoint(x, y)).filter(e => !e || !aberta.contains(e)).map(e => e ? e.outerHTML.slice(0, 80) : 'fora da janela'),
  };
}"""


# A TUI tem um tema só (prototipos/layout/tui.css): o do sistema não muda nada nela.
@pytest.mark.parametrize(("layout", "tema"), [("cabine", "light"), ("cabine", "dark"), ("tui", "light")])
def test_conversa_em_1366x768_mostra_a_pergunta_em_aberto_inteira_e_o_campo_nao_a_cobre(
    bancada, layout, tema
):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", tema=tema, largura=1366, layout=layout)
    pagina.set_viewport_size({"width": 1366, "height": 768})
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}/entrevistas/{s.ids['conversa']}/conversa")
    pagina.wait_for_load_state("networkidle")
    m = pagina.evaluate(_MEDIDAS_DA_CONVERSA)
    a, r, pe = m["aberta"], m["rolagem"], m["rodape"]
    assert m["rolaPorDentro"], "a conversa do cenário passa da altura da área das falas"
    assert m["ultimaFala"], "a pergunta em aberto é a última fala"
    assert m["paginaRolada"] == 0
    assert r["top"] - 0.5 <= a["top"] and a["bottom"] <= r["bottom"] + 0.5, f"inteira na área das falas: {m}"
    assert m["topo"]["bottom"] <= a["top"] and a["bottom"] <= m["janela"], f"inteira na janela: {m}"
    assert a["bottom"] <= pe["top"], f"o rodapé com o campo de resposta não a cobre: {m}"
    assert m["statusVisivel"] == (layout == "tui"), "a barra de status das teclas F só existe na TUI"
    if m["statusVisivel"]:
        assert pe["bottom"] <= m["status"]["top"], f"a barra de status não cobre o campo de resposta: {m}"
    assert m["porCima"] == [], f"nada por cima da pergunta: {m['porCima']}"
    pagina.context.close()
