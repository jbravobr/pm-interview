"""U2: o chat pergunta em rodadas com recomendação (grilling) e a transcrição guarda a que a pessoa respondeu."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import (
    FALANTE_ENTREVISTADOR,
    Fonte,
    ItemRodada,
    Requisito,
    Segmento,
    TurnoFala,
    TurnoPergunta,
)
from estudio.llm.fake import LLMFake
from estudio.pipeline.conversa import Conversa, transcricao_da_conversa
from estudio.pipeline.fontes import verificar_requisitos
from estudio.pipeline.tarefas import SaidaEntrevistar
from estudio.servicos import Estudio

from .conftest import renderizar_falso
from .test_conversa_servicos import _elicitando

T = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
PRAZO = ItemRodada(
    titulo="Qual é o prazo da análise de crédito?",
    corpo="O gerente precisa avisar o cliente.",
    recomendacao="A análise de crédito termina em até 2 dias úteis.",
)
CANAL = ItemRodada(
    titulo="Por onde o cliente recebe o aviso?",
    recomendacao="O cliente recebe o aviso por e-mail.",
)


def test_a_rodada_tem_no_maximo_tres_perguntas():
    with pytest.raises(ValidationError):
        SaidaEntrevistar(pergunta="Três pontos:", rodada=[PRAZO, CANAL, PRAZO, CANAL])


def test_o_turno_mostra_a_rodada_numerada_com_a_recomendacao():
    turno = TurnoPergunta.com_rodada(T, "Dois pontos agora:", [PRAZO, CANAL])
    assert turno.rodada == [PRAZO, CANAL]
    assert turno.texto.startswith("Dois pontos agora:")
    assert "1. Qual é o prazo da análise de crédito?" in turno.texto
    assert "Recomendação: A análise de crédito termina em até 2 dias úteis." in turno.texto
    assert "2. Por onde o cliente recebe o aviso?" in turno.texto


def _conversa(*turnos) -> Conversa:
    return Conversa(turnos=tuple(turnos))


def test_a_fala_depois_da_rodada_leva_as_recomendacoes_a_que_respondeu():
    c = _conversa(
        TurnoPergunta.com_rodada(T, "Dois pontos agora:", [PRAZO, CANAL]),
        TurnoFala(ts=T, por="ana", nome="Ana", texto="1 sim. 2 não, é pelo aplicativo."),
    )
    trn = transcricao_da_conversa(c, "TRN-0001", "ENT-0001", "ana", T)
    entrevistador, pessoa = trn.segmentos[-2:]
    assert entrevistador.falante == FALANTE_ENTREVISTADOR and entrevistador.contexto
    assert not pessoa.contexto
    assert pessoa.texto.startswith("1 sim. 2 não, é pelo aplicativo.")
    assert (
        '1) Qual é o prazo da análise de crédito? → recomendação: "A análise de crédito termina em até 2 dias úteis."'
        in pessoa.texto
    )


def test_a_fala_depois_de_pergunta_sem_rodada_fica_como_foi_dita():
    c = _conversa(
        TurnoPergunta(ts=T, texto="Como funciona hoje?"),
        TurnoFala(ts=T, por="ana", nome="Ana", texto="O gerente pede a renovação pelo sistema."),
    )
    pessoa = transcricao_da_conversa(c, "TRN-0001", "ENT-0001", "ana", T).segmentos[-1]
    assert pessoa.texto == "O gerente pede a renovação pelo sistema."


def test_a_recomendacao_aceita_pode_ser_fonte_do_requisito():
    c = _conversa(
        TurnoPergunta.com_rodada(T, "Um ponto:", [PRAZO]),
        TurnoFala(ts=T, por="ana", nome="Ana", texto="Sim."),
    )
    trn = transcricao_da_conversa(c, "TRN-0001", "ENT-0001", "ana", T)
    n = trn.segmentos[-1].n
    r = Requisito(
        id="RN-0001",
        tipo="regra_negocio",
        titulo="Análise de crédito em até 2 dias úteis",
        descricao="d",
        segmento="PJ",
        produto="giro",
        ator="Analista",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[
            Fonte(
                transcricao_id="TRN-0001",
                segmento=n,
                trecho="A análise de crédito termina em até 2 dias úteis",
            )
        ],
    )
    assert [a.id for a in verificar_requisitos([r], [trn]).aceitos] == ["RN-0001"]


class LLMComRodada(LLMFake):
    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "entrevistar" and not resposta.dados["basta"]:
            resposta.dados["rodada"] = [
                {
                    "titulo": "Quem aprova a renovação?",
                    "recomendacao": "O comitê de crédito aprova; CPF 836.159.274-19.",
                }
            ]
        return resposta


def test_o_servico_grava_a_rodada_no_turno_sem_dado_pessoal(tmp_path, ana):
    estudio = Estudio(
        tmp_path,
        LLMComRodada(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: T,
    )
    pid = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="d", segmento=Segmento.PJ, produtos=["giro"]
    ).id
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, "O gerente PJ monta a proposta.")
    turno = estudio.responder_conversa(ana, pid, ent)
    (item,) = turno.rodada
    assert item.titulo == "Quem aprova a renovação?"
    assert "836.159.274-19" not in item.recomendacao and "[CPF]" in item.recomendacao
    assert "Recomendação: O comitê de crédito aprova" in turno.texto
    assert estudio.conversa(pid, ent).turnos[-1] == turno
