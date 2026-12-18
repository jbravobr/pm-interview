from __future__ import annotations

from datetime import UTC, datetime, timedelta

from estudio.diagrams.exemplos import workflow_proposta_credito
from estudio.domain.models import (
    Enquadramento,
    Segmento,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
)
from estudio.pipeline.conversa import Conversa, conversa_de
from estudio.web.conversa_visao import em_rodadas

INICIO = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
ENQ = Enquadramento(
    titulo="Renovação de capital de giro", area="Crédito PJ", produto="capital de giro", segmento=Segmento.PJ
)
ABERTURA = TurnoAbertura(
    ts=INICIO, por="ana", nome="Ana Souza", texto="Quero renovar capital de giro no app."
)
PROPOSTA = TurnoProposta(ts=INICIO, enquadramento=ENQ)
CONFIRMA = TurnoEnquadramento(ts=INICIO, por="ana", enquadramento=ENQ)


def _pergunta(texto: str, **kw) -> TurnoPergunta:
    return TurnoPergunta(ts=INICIO + timedelta(minutes=1), texto=texto, **kw)


def _fala(texto: str) -> TurnoFala:
    return TurnoFala(ts=INICIO + timedelta(minutes=2), por="ana", nome="Ana Souza", texto=texto)


def _ilustracao(legenda: str) -> TurnoIlustracao:
    return TurnoIlustracao(
        ts=INICIO + timedelta(minutes=3), legenda=legenda, diagrama=workflow_proposta_credito()
    )


P1, P2, P3 = (
    _pergunta("Quem participa?"),
    _pergunta("Que prazos valem?"),
    _pergunta("Posso encerrar?", propoe_encerrar=True),
)
F1, F2 = _fala("O gerente e o Crédito."), _fala("Dois dias úteis.")


def _forma(c: Conversa) -> tuple[list, list]:
    """A estrutura vista pela tela: os turnos da abertura e, por rodada, o número e cada fala com o diagrama e a
    marca de em aberto."""
    r = em_rodadas(c)
    abertura = [f.turno for f in r.abertura]
    rodadas = [(d.numero, [(f.turno, f.diagrama, f.em_aberto) for f in d.falas]) for d in r.rodadas]
    return abertura, rodadas


def test_conversa_vazia_nao_tem_abertura_nem_rodada():
    assert _forma(Conversa()) == ([], [])


def test_antes_da_primeira_pergunta_tudo_e_abertura():
    assert _forma(conversa_de([ABERTURA, PROPOSTA])) == ([ABERTURA, PROPOSTA], [])


def test_cada_pergunta_abre_uma_rodada_e_a_ultima_fica_em_aberto():
    abertura, rodadas = _forma(conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1, P2]))
    assert abertura == [ABERTURA, PROPOSTA, CONFIRMA]
    assert rodadas == [(1, [(P1, 0, False), (F1, 0, False)]), (2, [(P2, 0, True)])]
    assert em_rodadas(conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1, P2])).rodadas[-1].em_aberto


def test_resposta_enviada_tira_a_rodada_de_em_aberto():
    _, rodadas = _forma(conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1]))
    assert rodadas == [(1, [(P1, 0, False), (F1, 0, False)])]
    assert not em_rodadas(conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1])).rodadas[-1].em_aberto


def test_ilustracao_fica_na_rodada_em_que_foi_pedida_e_numera_os_diagramas_da_conversa():
    i1, i2 = _ilustracao("Fluxo como entendi"), _ilustracao("Fluxo corrigido")
    _, rodadas = _forma(conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1, i1, P2, i2]))
    assert rodadas == [
        (1, [(P1, 0, False), (F1, 0, False), (i1, 1, False)]),
        (2, [(P2, 0, True), (i2, 2, False)]),
    ]


def test_conversa_encerrada_nao_tem_rodada_em_aberto():
    fim = TurnoEncerramento(ts=INICIO + timedelta(minutes=9), por="ana")
    c = conversa_de([ABERTURA, PROPOSTA, CONFIRMA, P1, F1, P2, F2, P3, fim])
    _, rodadas = _forma(c)
    assert [n for n, _ in rodadas] == [1, 2, 3]
    assert rodadas[-1] == (3, [(P3, 0, False), (fim, 0, False)])
    assert not any(r.em_aberto for r in em_rodadas(c).rodadas)
