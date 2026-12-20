from __future__ import annotations

import pytest

from .telas import EdgeAusente, edge, entrar, servidor

pytestmark = pytest.mark.visual

_CY = "document.getElementById('rede-grafo')._cyreg.cy"


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


@pytest.fixture
def pagina(bancada):
    s, navegador = bancada
    p = entrar(navegador, s.base, "ana")
    p.goto(f"{s.base}/projetos/{s.ids['projeto_b']}/rede")
    p.wait_for_load_state("networkidle")
    yield p
    assert p.erros == []
    p.context.close()


def _visiveis(pagina) -> set[str]:
    return set(pagina.evaluate(f"{_CY}.nodes(':visible').map(n => n.id())"))


def _itens(pagina) -> set[str]:
    return set(pagina.eval_on_selector_all("[data-item]", "ls => ls.map(l => l.dataset.item)"))


def _mostrar_soltos(pagina) -> None:
    pagina.check("[data-filtro=solto]")


def test_abre_so_com_o_que_tem_ligacao_e_o_filtro_traz_o_resto(pagina):
    soltos = set(pagina.evaluate(f"{_CY}.nodes().filter(n => n.degree() === 0).map(n => n.id())"))
    assert soltos, "o cenário tem requisito sem decisão nem verdade"
    assert _visiveis(pagina) == _itens(pagina) - soltos
    _mostrar_soltos(pagina)
    assert _visiveis(pagina) == _itens(pagina)


def test_o_item_sob_o_mouse_mostra_id_e_titulo_em_tamanho_legivel(pagina):
    x, y = pagina.evaluate(
        f"""() => {{
          const p = {_CY}.getElementById('DEC-0001').renderedPosition();
          const r = document.getElementById('rede-grafo').getBoundingClientRect();
          return [r.x + p.x, r.y + p.y];
        }}"""
    )
    texto = f"""() => {{
      const no = {_CY}.getElementById('DEC-0001');
      return [no.style('label'), {_CY}.zoom() * parseFloat(no.style('font-size'))];
    }}"""
    assert pagina.evaluate(texto)[0] == "DEC-0001"
    pagina.mouse.move(x, y)
    pagina.wait_for_timeout(200)
    rotulo, tamanho = pagina.evaluate(texto)
    assert rotulo.startswith("DEC-0001\n") and tamanho >= 12
    pagina.mouse.move(0, 0)
    pagina.wait_for_timeout(200)
    assert pagina.evaluate(texto)[0] == "DEC-0001"


def test_sem_escolha_nao_ha_o_que_limpar(pagina):
    assert pagina.locator("[data-limpar]").is_hidden()


@pytest.mark.parametrize("soltos", [False, True])
def test_os_itens_nao_se_empilham(pagina, soltos):
    if soltos:
        _mostrar_soltos(pagina)
    sobrepostos = pagina.evaluate(
        f"""() => {{
          const caixas = {_CY}.nodes(':visible').map(n => [n.id(), n.boundingBox({{includeLabels: false}})]);
          return caixas.flatMap(([a, p], i) => caixas.slice(i + 1)
            .filter(([, q]) => p.x1 < q.x2 && q.x1 < p.x2 && p.y1 < q.y2 && q.y1 < p.y2).map(([b]) => a + ' ' + b));
        }}"""
    )
    assert sobrepostos == []


def test_a_mesma_rede_sai_no_mesmo_desenho(pagina):
    posicoes = f"JSON.stringify({_CY}.nodes().map(n => [n.id(), Math.round(n.position('x')), Math.round(n.position('y'))]))"
    antes = pagina.evaluate(posicoes)
    pagina.reload()
    pagina.wait_for_load_state("networkidle")
    assert pagina.evaluate(posicoes) == antes


def test_clique_no_item_mostra_o_detalhe_e_apaga_o_resto(pagina):
    x, y, id_, vizinhos = pagina.evaluate(
        f"""() => {{
          const no = {_CY}.nodes('[tipo = "decisao"]').max(n => n.degree()).ele;
          const p = no.renderedPosition(), r = document.getElementById('rede-grafo').getBoundingClientRect();
          return [r.x + p.x, r.y + p.y, no.id(), no.closedNeighborhood().nodes().map(n => n.id())];
        }}"""
    )
    pagina.mouse.click(x, y)
    detalhe = pagina.locator("[data-detalhe]")
    assert id_ in detalhe.inner_text()
    assert all(v in detalhe.inner_text() for v in vizinhos)
    rotulo = pagina.evaluate(f"{_CY}.getElementById('{id_}').style('label')")
    assert rotulo.startswith(f"{id_}\n"), "o item escolhido mostra o título; na visão geral, só o id"
    acesos = pagina.evaluate(f"{_CY}.nodes().not('.apagado').map(n => n.id())")
    assert set(acesos) == set(vizinhos)
    pagina.click("[data-limpar]")
    assert detalhe.is_hidden()
    assert pagina.evaluate(f"{_CY}.elements('.apagado').length") == 0


def test_a_escolha_fica_na_url_e_o_link_abre_nela(pagina):
    pagina.click("[data-ver='DEC-0001']")
    assert pagina.url.endswith("/rede?no=DEC-0001")
    pagina.reload()
    pagina.wait_for_load_state("networkidle")
    assert "DEC-0001" in pagina.locator("[data-detalhe]").inner_text()
    pagina.click("[data-limpar]")
    assert pagina.url.endswith("/rede")


def test_os_filtros_ficam_na_url_e_o_link_abre_com_eles(pagina):
    pagina.uncheck("[data-filtro=decisao]")
    _mostrar_soltos(pagina)
    antes = _visiveis(pagina)
    pagina.reload()
    pagina.wait_for_load_state("networkidle")
    assert not pagina.is_checked("[data-filtro=decisao]") and pagina.is_checked("[data-filtro=solto]")
    assert _visiveis(pagina) == antes


def test_link_para_item_que_nao_existe_abre_a_rede_inteira(pagina):
    pagina.goto(pagina.url + "?no=DEC-9999")
    pagina.wait_for_load_state("networkidle")
    assert pagina.locator("[data-detalhe]").is_hidden()
    assert _visiveis(pagina)


def test_os_textos_nao_se_cobrem(pagina):
    cobertos = f"""seletor => {{
      const caixas = {_CY}.nodes(':visible').filter(seletor).map(n => [n.id(), n.boundingBox({{includeNodes: false, includeEdges: false, includeOverlays: false}})]);
      return caixas.flatMap(([a, p], i) => caixas.slice(i + 1)
        .filter(([, q]) => p.x1 + 4 < q.x2 && q.x1 + 4 < p.x2 && p.y1 + 4 < q.y2 && q.y1 + 4 < p.y2).map(([b]) => a + ' ' + b));
    }}"""
    assert pagina.evaluate(cobertos, "node") == []
    pagina.click("[data-ver='DEC-0001']")
    assert pagina.evaluate(cobertos, ".vizinha") == []


def test_ver_na_rede_mostra_o_item_solto(pagina):
    solto = pagina.evaluate(f"{_CY}.nodes().filter(n => n.degree() === 0)[0].id()")
    pagina.click(f"[data-ver='{solto}']")
    assert solto in _visiveis(pagina)
    assert "Nenhuma" in pagina.locator("[data-detalhe]").inner_text()


def test_filtro_esconde_o_tipo_e_ver_na_rede_traz_de_volta(pagina):
    _mostrar_soltos(pagina)
    pagina.uncheck("[data-filtro=decisao]")
    assert not any(i.startswith("DEC-") for i in _visiveis(pagina))
    pagina.click("[data-ver='DEC-0001']")
    assert _visiveis(pagina) == _itens(pagina)
    assert "DEC-0001" in pagina.locator("[data-detalhe]").inner_text()


def test_filtro_de_fora_de_vigor_esconde_so_o_que_nao_vale(pagina):
    _mostrar_soltos(pagina)
    fora = set(pagina.evaluate(f"{_CY}.nodes('[!em_vigor]').map(n => n.id())"))
    assert fora, "o cenário tem requisito rejeitado e decisão substituída"
    pagina.uncheck("[data-filtro=fora]")
    assert _visiveis(pagina) == _itens(pagina) - fora


def test_trocar_o_tema_troca_as_cores_sem_recarregar(pagina):
    cor = f"{_CY}.nodes()[0].style('color')"
    claro = pagina.evaluate(cor)
    pagina.evaluate("document.documentElement.setAttribute('data-tema', 'escuro')")
    assert pagina.evaluate(cor) != claro
