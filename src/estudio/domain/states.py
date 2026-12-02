"""Máquinas de estado: única fonte de verdade de transições e de quem pode dispará-las."""

from __future__ import annotations

from enum import StrEnum
from typing import Generic, TypeVar

from estudio.domain.models import Papel, StatusConversa, StatusEntrevista, StatusRequisito

S = TypeVar("S", bound=StrEnum)


class TransicaoInvalida(Exception):
    pass


class Maquina(Generic[S]):
    def __init__(self, tabela: dict[tuple[S, str], tuple[S, frozenset[Papel]]]):
        self._tabela = tabela

    def disparar(self, atual: S, evento: str, papeis: frozenset[Papel]) -> S:
        regra = self._tabela.get((atual, evento))
        if regra is None:
            raise TransicaoInvalida(f"evento '{evento}' inválido no estado '{atual}'")
        destino, permitidos = regra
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
E = StatusEntrevista
R = StatusRequisito
C = StatusConversa

ENTREVISTA = Maquina[StatusEntrevista](
    {
        (E.CRIADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        # a outra porta: a área conversa com o entrevistador até concordar que basta, e a conversa vira transcrição
        (E.CRIADA, "conversar"): (E.EM_ENTREVISTA, frozenset({A})),
        (E.EM_ENTREVISTA, "analisar_conversa"): (E.ANALISADA, frozenset({A})),
        # só o sistema, pelo prazo: a conversa parada some, e a entrevista volta a ter as duas portas
        (E.EM_ENTREVISTA, "expirar_conversa"): (E.CRIADA, frozenset()),
        (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.TRANSCRICOES_CARREGADAS, "analisar"): (E.ANALISADA, frozenset({A})),
        (E.ANALISADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.ANALISADA, "iniciar_questionamento"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.EM_QUESTIONAMENTO, "confirmar_entendimento"): (E.ENTENDIMENTO_CONFIRMADO, frozenset({A})),
        (E.ENTENDIMENTO_CONFIRMADO, "reabrir"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        # o aceite também exige que o login não tenha participado da entrevista (`servicos.participantes`)
        (E.ENTENDIMENTO_CONFIRMADO, "aceitar"): (E.ACEITA, frozenset({P})),
        (E.ENTENDIMENTO_CONFIRMADO, "devolver"): (E.EM_QUESTIONAMENTO, frozenset({P})),
        # publicar é opcional e repetível: não muda o estado
        (E.ACEITA, "publicar"): (E.ACEITA, frozenset({P})),
        (E.ACEITA, "enviar"): (E.ACEITA, frozenset({P})),
        # outra entrevista levou um requisito desta de volta a rascunho: a aceita espera um novo aceite
        (E.ACEITA, "requisito_revisado"): (E.ENTENDIMENTO_CONFIRMADO, frozenset({A})),
        # alterar uma resposta já dada reabre o questionamento a partir do galho alterado
        (E.EM_QUESTIONAMENTO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.ENTENDIMENTO_CONFIRMADO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.ACEITA, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A})),
    }
)

# Com o desfecho confirmado à espera do aceite, os requisitos da entrevista não mudam de situação.
ESPERA_O_ACEITE = frozenset({E.ENTENDIMENTO_CONFIRMADO})

REQUISITO = Maquina[StatusRequisito](
    {
        (R.RASCUNHO, "rejeitar"): (R.REJEITADO, frozenset({A})),
        (R.RASCUNHO, "aprovar"): (R.APROVADO, frozenset({P})),
        # decisão alterada que muda o requisito o devolve a rascunho
        (R.APROVADO, "revisar"): (R.RASCUNHO, frozenset({A})),
    }
)

# Só os turnos da pessoa disparam eventos. Os do entrevistador não mudam o estado: `pipeline.conversa.aplicar`
# confere só a vez de cada um.
CONVERSA = Maquina[StatusConversa](
    {
        (C.ENQUADRANDO, "confirmar_enquadramento"): (C.ELICITANDO, frozenset({A})),
        (C.ELICITANDO, "falar"): (C.ELICITANDO, frozenset({A})),
        (C.ELICITANDO, "ilustrar"): (C.ELICITANDO, frozenset({A})),
        # o entrevistador propõe encerrar; só a concordância da pessoa leva a conversa à análise
        (C.ELICITANDO, "encerrar"): (C.SUFICIENTE, frozenset({A})),
    }
)
