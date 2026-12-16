from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from estudio.domain.models import Papel, Projeto, TurnoFala, Usuario
from estudio.pipeline.questionamento import ConflitoAberto
from estudio.store.conversas import Conversas
from estudio.store.workspace import Workspace

from .apoio_auditoria import criar_auditado

AGORA = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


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


def rejeitar_conflitos(estudio, usuario: Usuario, projeto_id: str, entrevista_id: str) -> list[str]:
    """Como a área faria antes de confirmar: em cada conflito em aberto, rejeita o lado desta entrevista de id
    maior. Devolve os rejeitados."""
    ws = estudio.workspace(projeto_id)
    entrevista = ws.ler_entrevista(entrevista_id)
    minhas = {r.id for r in estudio.requisitos_da_entrevista(ws, entrevista)}
    rejeitados = []
    for b in estudio.bloqueios(ws, entrevista):
        if isinstance(b, ConflitoAberto):
            rid = b.com if b.com in minhas else b.requisito
            estudio.transicionar_requisito(usuario, projeto_id, rid, "rejeitar")
            rejeitados.append(rid)
    return rejeitados


@pytest.fixture
def ana() -> Usuario:
    return Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))


@pytest.fixture
def area() -> Usuario:
    return Usuario(login="bruno", nome="Bruno Lima", papeis=frozenset({Papel.AREA}))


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


@pytest.fixture
def ws(tmp_path, projeto, ana) -> Workspace:
    w = Workspace(tmp_path / "workspaces", projeto.id)
    criar_auditado(w, projeto, ana)
    return w


@pytest.fixture
def conversas(tmp_path) -> Conversas:
    return Conversas(tmp_path / "conversas", relogio=lambda: AGORA)


def fala(texto: str) -> TurnoFala:
    return TurnoFala(ts=AGORA, por="ana", nome="Ana Souza", texto=texto)
