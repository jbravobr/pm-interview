from __future__ import annotations

import pytest

from estudio.diagrams import Artefatos, renderizar
from estudio.diagrams.exemplos import TODOS
from estudio.domain.models import (
    Estado,
    Lane,
    NoBPMN,
    ProcessoBPMN,
    Segmento,
    TipoNoBPMN,
    Transicao,
    Workflow,
)


@pytest.mark.parametrize("fabrica", TODOS, ids=lambda f: f.__name__)
def test_renderiza_cada_tipo_pelo_registro(fabrica):
    modelo = fabrica()
    artefatos = renderizar(modelo)
    assert isinstance(artefatos, Artefatos)
    assert artefatos.erros == ()
    assert artefatos.explicacao_md.startswith(("**Objetivo:**", "**Entidade:**", "**Persona:**"))
    if isinstance(modelo, ProcessoBPMN):
        assert artefatos.extensao == ".bpmn" and artefatos.fonte.startswith("<?xml")
    else:
        assert artefatos.extensao == ".mmd"
        assert artefatos.fonte.splitlines()[0] == "stateDiagram-v2" or (
            artefatos.fonte.splitlines()[1] in ("sequenceDiagram", "journey")
        )


def test_modelo_invalido_volta_erros_sem_fonte():
    p = ProcessoBPMN(
        id="PRC-0200",
        titulo="x",
        objetivo="x",
        segmento=Segmento.PF,
        produto="x",
        lanes=[Lane(id="a", nome="A")],
        nos=[
            NoBPMN(id="t", tipo=TipoNoBPMN.TAREFA_USUARIO, nome="t", lane="a"),
            NoBPMN(id="e", tipo=TipoNoBPMN.FIM, nome="e", lane="a"),
        ],
        fluxos=[{"id": "f", "origem": "t", "destino": "e"}],
    )
    artefatos = renderizar(p)
    assert artefatos.fonte == "" and artefatos.extensao == ".bpmn"
    assert "processo sem evento de início" in artefatos.erros

    w = Workflow(
        id="WFL-0200",
        titulo="x",
        entidade="x",
        objetivo="x",
        estados=[Estado(id="a", nome="A"), Estado(id="b", nome="B")],
        transicoes=[Transicao(origem="a", destino="b", evento="e")],
    )
    assert renderizar(w).erros == ("workflow sem estado inicial",)


def test_tipo_sem_renderizador():
    with pytest.raises(TypeError, match="sem renderizador para Lane"):
        renderizar(Lane(id="a", nome="A"))  # type: ignore[arg-type]
