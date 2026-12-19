"""Máquinas de estado: única fonte de verdade de transições e de quem pode dispará-las."""

from __future__ import annotations

from enum import StrEnum
from typing import Generic, TypeVar

from estudio.domain.models import (
    Entrevista,
    Papel,
    StatusConversa,
    StatusEntrevista,
    StatusRequisito,
    TipoEntrevista,
)

S = TypeVar("S", bound=StrEnum)


class TransicaoInvalida(Exception):
    pass


class Maquina(Generic[S]):
    def __init__(self, tabela: dict[tuple[S, str], tuple[S, frozenset[Papel]]]):
        self._tabela = tabela

    @property
    def estados(self) -> frozenset[S]:
        return frozenset(st for st, _ in self._tabela) | frozenset(st for st, _ in self._tabela.values())

    def tem_evento(self, evento: str) -> bool:
        return any(ev == evento for _, ev in self._tabela)

    def _regra(self, atual: S, evento: str) -> tuple[S, frozenset[Papel]]:
        regra = self._tabela.get((atual, evento))
        if regra is None:
            raise TransicaoInvalida(f"evento '{evento}' inválido no estado '{atual}'")
        return regra

    def destino(self, atual: S, evento: str) -> S:
        return self._regra(atual, evento)[0]

    def disparar(self, atual: S, evento: str, papeis: frozenset[Papel]) -> S:
        destino, permitidos = self._regra(atual, evento)
        if not (papeis & (permitidos | {Papel.ADMIN})):
            raise TransicaoInvalida(f"papéis {sorted(papeis)} não podem disparar '{evento}'")
        return destino

    def eventos(self, atual: S, papeis: frozenset[Papel]) -> list[str]:
        return [
            ev
            for (st, ev), (_, perm) in self._tabela.items()
            if st == atual and papeis & (perm | {Papel.ADMIN})
        ]


A, P = Papel.AREA, Papel.APROVADOR
SO_ADMIN: frozenset[Papel] = frozenset()
E = StatusEntrevista
R = StatusRequisito
C = StatusConversa

ENTREVISTA = Maquina[StatusEntrevista](
    {
        (E.CRIADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.CRIADA, "conversar"): (E.EM_ENTREVISTA, frozenset({A})),
        (E.EM_ENTREVISTA, "analisar_conversa"): (E.ANALISADA, frozenset({A})),
        (E.EM_ENTREVISTA, "expirar_conversa"): (E.CRIADA, SO_ADMIN),
        (E.EM_ENTREVISTA, "descartar_conversa"): (E.CRIADA, SO_ADMIN),
        (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.TRANSCRICOES_CARREGADAS, "analisar"): (E.ANALISADA, frozenset({A})),
        (E.ANALISADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.ANALISADA, "iniciar_questionamento"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.EM_QUESTIONAMENTO, "confirmar_entendimento"): (E.ENTENDIMENTO_CONFIRMADO, frozenset({A})),
        (E.ENTENDIMENTO_CONFIRMADO, "reabrir"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        # o aceite também exige que o login não tenha participado da entrevista (`servicos.onde_participou`)
        (E.ENTENDIMENTO_CONFIRMADO, "aceitar"): (E.ACEITA, frozenset({P})),
        (E.ENTENDIMENTO_CONFIRMADO, "devolver"): (E.EM_QUESTIONAMENTO, frozenset({P})),
        # publicar é opcional e repetível: não muda o estado
        (E.ACEITA, "publicar"): (E.ACEITA, frozenset({P})),
        (E.ACEITA, "enviar"): (E.ACEITA, frozenset({P})),
        (E.ACEITA, "novo_ciclo"): (E.ACEITA, frozenset({A})),
        # outra entrevista levou um requisito desta de volta a rascunho: a aceita espera um novo aceite
        (E.ACEITA, "requisito_revisado"): (E.ENTENDIMENTO_CONFIRMADO, frozenset({A})),
        # alterar uma resposta já dada reabre o questionamento a partir do galho alterado
        (E.EM_QUESTIONAMENTO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.ENTENDIMENTO_CONFIRMADO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.ACEITA, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
    }
)


def _de_proposta(o_que: str) -> Maquina[StatusEntrevista]:
    """A entrevista que não tem questionamento: a análise dela é uma proposta, que o aprovador aceita."""
    return Maquina[StatusEntrevista](
        {
            (E.CRIADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
            (E.CRIADA, "conversar"): (E.EM_ENTREVISTA, frozenset({A})),
            (E.EM_ENTREVISTA, f"propor_{o_que}_da_conversa"): (E.ANALISADA, frozenset({A})),
            (E.EM_ENTREVISTA, "expirar_conversa"): (E.CRIADA, SO_ADMIN),
            (E.EM_ENTREVISTA, "descartar_conversa"): (E.CRIADA, SO_ADMIN),
            (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
            (E.TRANSCRICOES_CARREGADAS, f"propor_{o_que}"): (E.ANALISADA, frozenset({A})),
            (E.ANALISADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
            (E.ANALISADA, f"propor_{o_que}"): (E.ANALISADA, frozenset({A})),
            # o aceite também exige que o login não tenha participado da entrevista (`servicos.onde_participou`)
            (E.ANALISADA, f"aceitar_{o_que}"): (E.ACEITA, frozenset({P})),
            (E.ACEITA, "enviar"): (E.ACEITA, frozenset({P})),
            (E.ACEITA, "novo_ciclo"): (E.ACEITA, frozenset({A})),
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


# Com o desfecho confirmado à espera do aceite, os requisitos da entrevista não mudam de situação.
ESPERA_O_ACEITE = frozenset({E.ENTENDIMENTO_CONFIRMADO})

REQUISITO = Maquina[StatusRequisito](
    {
        (R.RASCUNHO, "rejeitar"): (R.REJEITADO, frozenset({A})),
        (R.RASCUNHO, "aprovar"): (R.APROVADO, frozenset({P})),
        # decisão alterada que muda o requisito o devolve a rascunho
        (R.APROVADO, "revisar"): (R.RASCUNHO, frozenset({A})),
        # a decisão que revogou o requisito foi substituída por outra que não o revoga
        (R.REJEITADO, "restaurar"): (R.RASCUNHO, frozenset({A})),
    }
)

CONVERSA = Maquina[StatusConversa](
    {
        (C.ENQUADRANDO, "confirmar_enquadramento"): (C.ELICITANDO, frozenset({A})),
        (C.ELICITANDO, "falar"): (C.ELICITANDO, frozenset({A})),
        (C.ELICITANDO, "encerrar"): (C.SUFICIENTE, frozenset({A})),
    }
)
