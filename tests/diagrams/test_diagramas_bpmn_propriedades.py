"""Propriedade: todo processo válido gerado ao acaso tem layout sem sobreposição e XML completo."""

from __future__ import annotations

import pytest

from estudio.diagrams import bpmn
from estudio.diagrams.bpmn import AFASTAMENTO_ROTULO

from .conferencia import NS, conferir_xml
from .gerador import gerar_processo

SEMENTES = range(250)


@pytest.mark.parametrize("semente", SEMENTES)
def test_processo_aleatorio_sem_sobreposicao(semente):
    p = gerar_processo(semente)
    assert bpmn.validar(p) == []
    lay = bpmn.layout(p)
    assert bpmn.verificar_layout(lay) == []

    caixas = {n.id: n.caixa for n in lay.nos}
    fundo = max(c.y2 for c in caixas.values())
    for a in lay.arestas:
        (x0, y0), (x1, y1) = a.pontos[:2]
        origem = caixas[a.origem]
        if a.retorno:
            assert x0 == x1 and y1 > y0 >= origem.cy  # sai por baixo
            assert any(y > fundo for _, y in a.pontos)  # volta pelo corredor do fundo
        else:
            assert y0 == y1 and x1 > x0 >= origem.cx  # sai pela direita
            assert caixas[a.destino].x > origem.x  # colunas crescem no sentido do fluxo
            if a.rotulo is not None:
                r = a.rotulo
                encostado = AFASTAMENTO_ROTULO in (y0 - r.y2, r.y - y0)
                assert encostado and x0 < r.x and r.x2 < x1, f"rótulo de {a.id} longe do 1º segmento"

    xml = bpmn.para_xml(p)
    raiz = conferir_xml(p, xml)
    pontos = [len(e.findall("di:waypoint", NS)) for e in raiz.iter(f"{{{NS['bpmndi']}}}BPMNEdge")]
    assert pontos == [len(a.pontos) for a in lay.arestas]


def test_gerador_exercita_os_casos_dificeis():
    """Sem isto, a propriedade acima poderia passar por só ver grafos fáceis."""
    layouts = [bpmn.layout(gerar_processo(s)) for s in SEMENTES]
    assert len(SEMENTES) >= 200
    assert sum(any(a.retorno for a in lay.arestas) for lay in layouts) >= 60
    assert sum(any(a.retorno and a.rotulo for a in lay.arestas) for lay in layouts) >= 30
    assert sum(any(a.origem == a.destino for a in lay.arestas) for lay in layouts) >= 10
    assert sum(len(lay.lanes) == 5 for lay in layouts) >= 30
    assert sum(len(lay.nos) >= 20 for lay in layouts) >= 40
    assert max(len(lay.nos) for lay in layouts) == 25
    assert min(len(lay.lanes) for lay in layouts) == 1
    sublinhas = sum(len({(n.lane, n.caixa.x) for n in lay.nos}) < len(lay.nos) for lay in layouts)
    assert sublinhas >= 100  # nós na mesma lane e coluna
