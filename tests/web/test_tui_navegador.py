"""Pele TUI no Edge: o texto que a tela mostra fica inteiro, sem palavra cortada nem faixa por cima.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest

from estudio.web.apresentacao import rotulo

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


def _abrir(bancada, login: str, url: str, largura: int, altura: int, layout: str = "tui"):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, login, largura=largura, layout=layout)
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
    pagina = _abrir(
        bancada, "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/questionamento", largura, altura
    )
    avisos = pagina.evaluate(_AVISOS)
    assert any(a["texto"].startswith("O que você marca") for a in avisos), "o aviso de rascunho está na tela"
    cortados = [a for a in avisos if a["rola"] > 0 or a["porCima"]]
    assert cortados == [], f"aviso cortado ou coberto: {cortados}"
    assert pagina.erros == []
    pagina.context.close()


# Telas de entrevista: (nome, login, projeto, entrevista, sufixo da URL).
TELAS_DA_ENTREVISTA = [
    ("visao-geral", "ana", "projeto", "entrevista", ""),
    ("conversa", "ana", "projeto", "conversa", "/conversa"),
    ("questionamento", "bruno", "projeto", "entrevista", "/questionamento"),
    ("conclusao-travada", "bruno", "projeto", "entrevista", "/aceitar"),
    ("arvore", "bruno", "projeto", "entrevista", "/arvore?no={rascunho}"),
    ("respostas", "ana", "projeto", "entrevista", "/respostas"),
    ("custo", "ana", "projeto", "entrevista", "/custo"),
    ("visao-geral-aceita", "carla", "projeto_b", "entrevista_b", ""),
    ("aceite", "carla", "projeto_b", "entrevista_c", "/aceitar"),
    ("publicacao", "carla", "projeto_b", "entrevista_b", "/publicar"),
]

# O que está desenhado no meio da borda de cima da janela de conteúdo, e cada régua de etapas visível (a lista com
# a etapa atual em aria-current="step") com a posição dela em relação à janela e às abas da entrevista.
_JANELA = """() => {
  const main = document.querySelector('main'), m = main.getBoundingClientRect();
  const sobre = document.elementFromPoint(m.left + m.width / 2, m.top + 2);
  const abas = document.querySelector('nav[aria-label^="Partes da entrevista"]').getBoundingClientRect();
  return {
    borda: sobre && sobre !== main && main.contains(sobre) ? sobre.textContent.trim() : null,
    reguas: [...document.querySelectorAll('ol')].filter(o => o.querySelector('[aria-current="step"]') && o.checkVisibility())
      .map(o => { const r = o.getBoundingClientRect(); return {
        atual: o.querySelector('[aria-current="step"]').textContent.trim(),
        naJanela: m.top < r.top && r.bottom < m.bottom && m.left < r.left && r.right < m.right,
        acimaDasAbas: r.bottom <= abas.top,
      }; }),
  };
}"""

# A cabine de hoje: régua acima das abas só na visão geral e num cartão da lateral na conversa.
REGUA_NA_CABINE = {"visao-geral": True, "visao-geral-aceita": True, "conversa": False}


@pytest.mark.parametrize("layout", ["tui", "cabine"])
def test_janela_da_entrevista_mostra_o_id_e_o_titulo_na_borda_e_a_regua_com_a_etapa_atual_so_na_tui(
    bancada, layout
):
    s, _ = bancada
    problemas = []
    for nome, login, projeto, chave, sufixo in TELAS_DA_ENTREVISTA:
        e = s.estudio.workspace(s.ids[projeto]).ler_entrevista(s.ids[chave])
        url = f"/projetos/{s.ids[projeto]}/entrevistas/{e.id}{sufixo.format(**s.ids)}"
        pagina = _abrir(bancada, login, url, 1366, 768, layout)
        j = pagina.evaluate(_JANELA)
        reguas = j["reguas"]
        if layout == "tui":
            if j["borda"] != f"{e.id} {e.titulo}":
                problemas.append(f"{nome}: na borda da janela está {j['borda']!r}")
            if len(reguas) != 1:
                problemas.append(f"{nome}: {len(reguas)} réguas de etapas visíveis")
            elif not (
                reguas[0]["naJanela"] and reguas[0]["acimaDasAbas"] and rotulo(e.status) in reguas[0]["atual"]
            ):
                problemas.append(
                    f"{nome}: régua fora do cabeçalho da janela ou sem a etapa {rotulo(e.status)}: {reguas}"
                )
        else:
            if j["borda"] is not None:
                problemas.append(f"{nome}: a cabine ganhou {j['borda']!r} no topo do conteúdo")
            esperada = [REGUA_NA_CABINE[nome]] if nome in REGUA_NA_CABINE else []
            if [r["acimaDasAbas"] for r in reguas] != esperada:
                problemas.append(f"{nome}: a régua da cabine mudou: {reguas}")
        problemas += [f"{nome}: {erro}" for erro in pagina.erros]
        pagina.context.close()
    assert problemas == [], "\n".join(problemas)


# A pergunta em aberto (a última fala) e a régua de etapas, na conversa da TUI. Três pontos da pergunta dizem se algo
# está por cima dela.
_CONVERSA = """() => {
  const ret = el => { const r = el.getBoundingClientRect(); return {top: r.top, bottom: r.bottom}; };
  const aberta = document.getElementById('pergunta-aberta'), r = aberta.getBoundingClientRect();
  const pontos = [[r.left + 4, r.top + 4], [(r.left + r.right) / 2, (r.top + r.bottom) / 2], [r.right - 4, r.bottom - 4]];
  const regua = [...document.querySelectorAll('ol')].find(o => o.querySelector('[aria-current="step"]') && o.checkVisibility());
  return {
    aberta: ret(aberta), rolagem: ret(document.querySelector('[data-rolagem]')), topo: ret(document.querySelector('.topo')),
    status: ret(document.querySelector('[data-teclas]')), regua: regua ? ret(regua) : null, paginaRolada: scrollY,
    ultimaFala: [...document.querySelectorAll('.fala')].at(-1) === aberta,
    porCima: pontos.map(([x, y]) => document.elementFromPoint(x, y)).filter(e => !e || !aberta.contains(e))
      .map(e => e ? e.outerHTML.slice(0, 80) : 'fora da janela'),
  };
}"""


@pytest.mark.parametrize("altura", [768, 650])
def test_conversa_mostra_a_pergunta_em_aberto_inteira_com_a_regua_no_cabecalho_da_janela(bancada, altura):
    pagina = _abrir(bancada, "ana", "/projetos/{projeto}/entrevistas/{conversa}/conversa", 1366, altura)
    m = pagina.evaluate(_CONVERSA)
    a, r = m["aberta"], m["rolagem"]
    assert m["ultimaFala"], "a pergunta em aberto é a última fala"
    assert m["paginaRolada"] == 0
    assert r["top"] - 0.5 <= a["top"] and a["bottom"] <= r["bottom"] + 0.5, f"inteira na área das falas: {m}"
    assert m["topo"]["bottom"] <= a["top"] and a["bottom"] <= m["status"]["top"], (
        f"inteira entre as barras: {m}"
    )
    assert m["porCima"] == [], f"nada por cima da pergunta: {m['porCima']}"
    g = m["regua"]
    assert g and m["topo"]["bottom"] <= g["top"] and g["bottom"] <= r["top"], (
        f"régua visível acima das falas: {m}"
    )
    assert pagina.erros == []
    pagina.context.close()
