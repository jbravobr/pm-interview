from __future__ import annotations

import os

import pytest

from estudio.domain.models import Fonte, Prioridade, Requisito, Segmento, TipoRequisito


@pytest.fixture(autouse=True)
def _sem_variaveis_estudio(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in list(os.environ):
        if nome.upper().startswith("ESTUDIO_"):
            monkeypatch.delenv(nome)


@pytest.fixture
def requisito() -> Requisito:
    return Requisito(
        id="RF-0001",
        tipo=TipoRequisito.FUNCIONAL,
        titulo="Exibir limite pré-aprovado PJ",
        descricao="O app mostra ao cliente PJ o limite pré-aprovado de capital de giro.",
        segmento=Segmento.PJ,
        produto="Capital de giro",
        ator="Cliente PJ",
        criterios_aceite=["Dado cliente PJ com limite Quando abre o app Então vê o limite"],
        regulatorio=["Resolução CMN 4.966"],
        prioridade=Prioridade.MUST,
        fontes=[Fonte(transcricao_id="TRN-0001", segmento=3, trecho="o cliente precisa ver o limite no app")],
    )
