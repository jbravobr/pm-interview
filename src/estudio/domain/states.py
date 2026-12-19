"""Máquinas de estado: única fonte de verdade das transições."""

from __future__ import annotations

from enum import StrEnum
from typing import Generic, TypeVar

from estudio.domain.models import (
    Entrevista,
    StatusConversa,
    StatusEntrevista,
    StatusRequisito,
    TipoEntrevista,
)

S = TypeVar("S", bound=StrEnum)


class TransicaoInvalida(Exception):
    pass


class Maquina(Generic[S]):
    def __init__(self, tabela: dict[tuple[S, str], S]):
        self._tabela = tabela

    @property
    def estados(self) -> frozenset[S]:
        return frozenset(st for st, _ in self._tabela) | frozenset(self._tabela.values())

    def tem_evento(self, evento: str) -> bool:
        return any(ev == evento for _, ev in self._tabela)

    def destino(self, atual: S, evento: str) -> S:
        destino = self._tabela.get((atual, evento))
        if destino is None:
            raise TransicaoInvalida(f"evento '{evento}' inválido no estado '{atual}'")
        return destino

    def eventos(self, atual: S) -> list[str]:
        return [ev for st, ev in self._tabela if st == atual]


E = StatusEntrevista
R = StatusRequisito
C = StatusConversa

ENTREVISTA = Maquina[StatusEntrevista](
    {
        (E.CRIADA, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
        (E.CRIADA, "conversar"): E.EM_ENTREVISTA,
        (E.EM_ENTREVISTA, "analisar_conversa"): E.ANALISADA,
        (E.EM_ENTREVISTA, "expirar_conversa"): E.CRIADA,
        (E.EM_ENTREVISTA, "descartar_conversa"): E.CRIADA,
        (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
        (E.TRANSCRICOES_CARREGADAS, "analisar"): E.ANALISADA,
        (E.ANALISADA, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
        (E.ANALISADA, "iniciar_questionamento"): E.EM_QUESTIONAMENTO,
        # concluir exige o portão aberto (`servicos.bloqueios`): nenhuma pergunta nem conflito pendente
        (E.EM_QUESTIONAMENTO, "aceitar"): E.ACEITA,
        # publicar é opcional e repetível: não muda o estado
        (E.ACEITA, "publicar"): E.ACEITA,
        (E.ACEITA, "enviar"): E.ACEITA,
        (E.ACEITA, "novo_ciclo"): E.ACEITA,
        # outra entrevista levou um requisito desta de volta a rascunho: ela precisa ser concluída de novo
        (E.ACEITA, "requisito_revisado"): E.EM_QUESTIONAMENTO,
        # alterar uma resposta já dada reabre o questionamento a partir do galho alterado
        (E.EM_QUESTIONAMENTO, "alterar_resposta"): E.EM_QUESTIONAMENTO,
        (E.ACEITA, "alterar_resposta"): E.EM_QUESTIONAMENTO,
    }
)


def _de_proposta(o_que: str) -> Maquina[StatusEntrevista]:
    """A entrevista que não tem questionamento: a análise dela é uma proposta, que a pessoa aceita."""
    return Maquina[StatusEntrevista](
        {
            (E.CRIADA, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
            (E.CRIADA, "conversar"): E.EM_ENTREVISTA,
            (E.EM_ENTREVISTA, f"propor_{o_que}_da_conversa"): E.ANALISADA,
            (E.EM_ENTREVISTA, "expirar_conversa"): E.CRIADA,
            (E.EM_ENTREVISTA, "descartar_conversa"): E.CRIADA,
            (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
            (E.TRANSCRICOES_CARREGADAS, f"propor_{o_que}"): E.ANALISADA,
            (E.ANALISADA, "carregar_transcricao"): E.TRANSCRICOES_CARREGADAS,
            (E.ANALISADA, f"propor_{o_que}"): E.ANALISADA,
            (E.ANALISADA, f"aceitar_{o_que}"): E.ACEITA,
            (E.ACEITA, "enviar"): E.ACEITA,
            (E.ACEITA, "novo_ciclo"): E.ACEITA,
        }
    )


FUNDACAO = _de_proposta("verdades")  # F5
SKILL = _de_proposta("skill")  # F7

MAQUINAS = {
    TipoEntrevista.NEGOCIO: ENTREVISTA,
    TipoEntrevista.FUNDACAO: FUNDACAO,
    TipoEntrevista.SKILL: SKILL,
}


def maquina(entrevista: Entrevista) -> Maquina[StatusEntrevista]:
    return MAQUINAS[entrevista.tipo]


REQUISITO = Maquina[StatusRequisito](
    {
        (R.RASCUNHO, "rejeitar"): R.REJEITADO,
        (R.RASCUNHO, "aprovar"): R.APROVADO,
        # decisão alterada que muda o requisito o devolve a rascunho
        (R.APROVADO, "revisar"): R.RASCUNHO,
        # a decisão que revogou o requisito foi substituída por outra que não o revoga
        (R.REJEITADO, "restaurar"): R.RASCUNHO,
    }
)

CONVERSA = Maquina[StatusConversa](
    {
        (C.ENQUADRANDO, "confirmar_enquadramento"): C.ELICITANDO,
        (C.ELICITANDO, "falar"): C.ELICITANDO,
        (C.ELICITANDO, "encerrar"): C.SUFICIENTE,
    }
)
