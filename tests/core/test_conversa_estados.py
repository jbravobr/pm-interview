"""Máquinas da entrevista por chat e o redutor que dobra os turnos da conversa."""

import pytest

from estudio.diagrams.exemplos import workflow_proposta_credito
from estudio.domain.models import (
    Enquadramento,
    Papel,
    StatusConversa,
    StatusEntrevista,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
)
from estudio.domain.states import CONVERSA, ENTREVISTA, TransicaoInvalida
from estudio.pipeline.conversa import Conversa, aplicar, conversa_de

from .conftest import AGORA, fala

AREA, APROVADOR = frozenset({Papel.AREA}), frozenset({Papel.APROVADOR})
C = StatusConversa
E = StatusEntrevista


def test_entrevista_tem_a_porta_do_chat_ao_lado_da_do_upload():
    assert ENTREVISTA.disparar(E.CRIADA, "conversar", AREA) is E.EM_ENTREVISTA
    assert ENTREVISTA.disparar(E.EM_ENTREVISTA, "analisar_conversa", AREA) is E.ANALISADA
    assert ENTREVISTA.disparar(E.CRIADA, "carregar_transcricao", AREA) is E.TRANSCRICOES_CARREGADAS
    for evento in ("carregar_transcricao", "analisar", "iniciar_questionamento"):
        with pytest.raises(TransicaoInvalida, match="inválido no estado"):
            ENTREVISTA.disparar(E.EM_ENTREVISTA, evento, AREA)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        ENTREVISTA.disparar(E.CRIADA, "conversar", APROVADOR)


def test_tabela_da_conversa():
    assert {s: sorted(CONVERSA.eventos(s, AREA)) for s in C} == {
        C.ENQUADRANDO: ["confirmar_enquadramento"],
        C.ELICITANDO: ["encerrar", "falar", "ilustrar"],
        C.SUFICIENTE: [],
    }
    assert all(not CONVERSA.eventos(s, APROVADOR) for s in C)


ENQ = Enquadramento(
    titulo="Renovação de capital de giro", area="Crédito PJ", produto="capital de giro", segmento="PJ"
)


def _turnos(*turnos):
    c = Conversa()
    for t in turnos:
        c = aplicar(c, t, AREA)
    return c


ABERTURA = TurnoAbertura(ts=AGORA, por="ana", nome="Ana Souza", texto="Quero renovar capital de giro no app.")
PROPOSTA = TurnoProposta(ts=AGORA, enquadramento=ENQ)
CONFIRMA = TurnoEnquadramento(ts=AGORA, por="ana", enquadramento=ENQ)


def _pergunta(basta=False) -> TurnoPergunta:
    return TurnoPergunta(
        ts=AGORA, texto="Quem aprova a renovação?", levantado=["renovação pelo app"], basta=basta
    )


def test_conversa_segue_enquadrando_elicitando_suficiente():
    c = _turnos(ABERTURA)
    assert (c.status, c.aguardando, c.proposta) == (C.ENQUADRANDO, True, None)
    c = aplicar(c, PROPOSTA, AREA)
    assert (c.aguardando, c.proposta) == (False, ENQ)
    c = aplicar(c, CONFIRMA, AREA)
    assert (c.status, c.aguardando, c.enquadramento) == (C.ELICITANDO, True, ENQ)
    c = aplicar(c, _pergunta(), AREA)
    assert (c.aguardando, c.levantado, c.propoe_encerrar) == (False, ["renovação pelo app"], False)
    c = aplicar(c, fala("O gerente aprova até a alçada."), AREA)
    c = aplicar(c, _pergunta(basta=True), AREA)
    assert c.propoe_encerrar
    c = aplicar(c, TurnoEncerramento(ts=AGORA, por="ana"), AREA)
    assert c.status is C.SUFICIENTE and len(c.turnos) == 7


@pytest.mark.parametrize(
    ("antes", "turno"),
    [
        ((), PROPOSTA),
        ((ABERTURA,), CONFIRMA),
        ((ABERTURA,), fala("Fala antes da proposta.")),
        ((ABERTURA, PROPOSTA), _pergunta()),
        ((ABERTURA, PROPOSTA), ABERTURA),
        ((ABERTURA, PROPOSTA, CONFIRMA), fala("Fala sem esperar a pergunta.")),
        ((ABERTURA, PROPOSTA, CONFIRMA, _pergunta()), _pergunta()),
        ((ABERTURA, PROPOSTA, CONFIRMA, _pergunta()), TurnoEncerramento(ts=AGORA, por="ana")),
    ],
    ids=[
        "proposta-sem-abertura",
        "confirmar-sem-proposta",
        "falar-enquadrando",
        "pergunta-enquadrando",
        "segunda-abertura",
        "falar-esperando-resposta",
        "pergunta-sem-fala",
        "encerrar-sem-proposta-de-encerrar",
    ],
)
def test_turno_fora_de_ordem_e_recusado(antes, turno):
    c = _turnos(*antes)
    with pytest.raises(TransicaoInvalida):
        aplicar(c, turno, AREA)


def test_so_a_area_fala_confirma_e_encerra():
    c = _turnos(ABERTURA, PROPOSTA)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        aplicar(c, CONFIRMA, APROVADOR)
    c = _turnos(ABERTURA, PROPOSTA, CONFIRMA, _pergunta())
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        aplicar(c, fala("Fala do aprovador."), APROVADOR)


def test_ilustracao_nao_muda_quem_fala_agora():
    diagrama = workflow_proposta_credito()
    c = _turnos(ABERTURA, PROPOSTA, CONFIRMA, _pergunta())
    c = aplicar(c, TurnoIlustracao(ts=AGORA, legenda="Como o fluxo está hoje", diagrama=diagrama), AREA)
    assert not c.aguardando and len(c.ilustracoes) == 1
    with pytest.raises(TransicaoInvalida):
        aplicar(_turnos(ABERTURA), TurnoIlustracao(ts=AGORA, legenda="x", diagrama=diagrama), AREA)


def test_conversa_gravada_e_lida_de_volta_pelo_mesmo_redutor(ws, conversas):
    for t in (ABERTURA, PROPOSTA, CONFIRMA, _pergunta()):
        conversas.acrescentar(ws, "ana", "ENT-0001", t)
    c = conversa_de(conversas.ler(ws.slug, "ENT-0001"))
    assert (c.status, c.aguardando, c.enquadramento) == (C.ELICITANDO, False, ENQ)
