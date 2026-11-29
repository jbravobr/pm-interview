from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from estudio.domain.models import Papel, Projeto, Usuario


@dataclass
class ArtefatosFalsos:
    fonte: str
    extensao: str
    explicacao_md: str
    erros: list[str] = field(default_factory=list)


def renderizar_falso(modelo) -> ArtefatosFalsos:
    """Substitui `estudio.diagrams.renderizar` nos testes do núcleo."""
    if modelo.id.startswith("PRC"):
        return ArtefatosFalsos(f"<bpmn id='{modelo.id}'/>", "bpmn", "1. Início\n2. Fim")
    return ArtefatosFalsos(f"flowchart LR\n  a-->b %% {modelo.id}", "mmd", "1. Passo")


@pytest.fixture
def analista() -> Usuario:
    return Usuario(login="ana", nome="Ana Analista", papeis=frozenset({Papel.ANALISTA}))


@pytest.fixture
def area() -> Usuario:
    return Usuario(login="bruno", nome="Bruno Negócio", papeis=frozenset({Papel.AREA_NEGOCIO}))


@pytest.fixture
def aprovador() -> Usuario:
    return Usuario(login="carla", nome="Carla Aprovadora", papeis=frozenset({Papel.APROVADOR}))


@pytest.fixture
def projeto() -> Projeto:
    return Projeto(
        id="credito-pj",
        nome="Crédito PJ",
        descricao="Renovação de capital de giro.",
        segmento="PJ",
        produtos=["capital de giro"],
        criado_por="ana",
        criado_em=datetime(2026, 11, 29, 10, 0, tzinfo=UTC),
    )
