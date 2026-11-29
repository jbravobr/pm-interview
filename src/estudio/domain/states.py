"""Máquinas de estado: única fonte de verdade de transições e de quem pode dispará-las."""

from __future__ import annotations

from enum import StrEnum
from typing import Generic, TypeVar

from estudio.domain.models import Papel, StatusEntrevista, StatusRequisito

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


A, N, P = Papel.ANALISTA, Papel.AREA_NEGOCIO, Papel.APROVADOR
E = StatusEntrevista
R = StatusRequisito

ENTREVISTA = Maquina[StatusEntrevista](
    {
        (E.CRIADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.TRANSCRICOES_CARREGADAS, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.TRANSCRICOES_CARREGADAS, "analisar"): (E.ANALISADA, frozenset({A})),
        (E.ANALISADA, "carregar_transcricao"): (E.TRANSCRICOES_CARREGADAS, frozenset({A})),
        (E.ANALISADA, "iniciar_questionamento"): (E.EM_QUESTIONAMENTO, frozenset({A})),
        (E.EM_QUESTIONAMENTO, "confirmar_entendimento"): (E.ENTENDIMENTO_CONFIRMADO, frozenset({A, N})),
        (E.ENTENDIMENTO_CONFIRMADO, "reabrir"): (E.EM_QUESTIONAMENTO, frozenset({A, N})),
        (E.ENTENDIMENTO_CONFIRMADO, "publicar"): (E.PUBLICADA, frozenset({P})),
        # alterar uma resposta já dada reabre o questionamento a partir do galho alterado
        (E.ENTENDIMENTO_CONFIRMADO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A, N})),
        (E.PUBLICADA, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A, N})),
        (E.EM_QUESTIONAMENTO, "alterar_resposta"): (E.EM_QUESTIONAMENTO, frozenset({A, N})),
    }
)

REQUISITO = Maquina[StatusRequisito](
    {
        (R.RASCUNHO, "enviar_revisao"): (R.EM_REVISAO, frozenset({A})),
        (R.EM_REVISAO, "validar"): (R.VALIDADO, frozenset({N})),
        (R.EM_REVISAO, "devolver"): (R.RASCUNHO, frozenset({N, A})),
        (R.VALIDADO, "aprovar"): (R.APROVADO, frozenset({P})),
        (R.VALIDADO, "devolver"): (R.RASCUNHO, frozenset({P})),
        (R.APROVADO, "publicar"): (R.PUBLICADO, frozenset({P})),
        (R.RASCUNHO, "rejeitar"): (R.REJEITADO, frozenset({A, N, P})),
        (R.EM_REVISAO, "rejeitar"): (R.REJEITADO, frozenset({N, P})),
        # decisão alterada que muda o requisito o devolve a rascunho; a área também altera resposta
        (R.PUBLICADO, "revisar"): (R.RASCUNHO, frozenset({A, N})),
        (R.EM_REVISAO, "revisar"): (R.RASCUNHO, frozenset({A, N})),
        (R.VALIDADO, "revisar"): (R.RASCUNHO, frozenset({A, N})),
        (R.APROVADO, "revisar"): (R.RASCUNHO, frozenset({A, N})),
    }
)
