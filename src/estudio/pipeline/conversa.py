"""Entrevista por chat: o redutor que dobra os turnos da conversa no estado dela.

`aplicar` é a única forma de acrescentar um turno. Os turnos da pessoa passam pela máquina `CONVERSA` com os papéis
de quem fala. Os do entrevistador só valem na vez dele: a pessoa falou e espera a resposta.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from estudio.domain.models import (
    Enquadramento,
    Papel,
    StatusConversa,
    Turno,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
)
from estudio.domain.states import CONVERSA, TransicaoInvalida

C = StatusConversa
# O turno lido do arquivo já passou pela máquina com os papéis de quem o enviou.
GRAVADO = frozenset(Papel)
_DA_PESSOA = (TurnoAbertura, TurnoEnquadramento, TurnoFala)


class TurnoForaDeOrdem(TransicaoInvalida):
    pass


@dataclass(frozen=True)
class Conversa:
    turnos: tuple[Turno, ...] = ()
    status: StatusConversa = C.ENQUADRANDO

    def _ultimo(self, tipo: type) -> Turno | None:
        return next((t for t in reversed(self.turnos) if isinstance(t, tipo)), None)

    @property
    def aguardando(self) -> bool:
        """A última fala da pessoa ainda espera a resposta do entrevistador."""
        ultimo = next((t for t in reversed(self.turnos) if not isinstance(t, TurnoIlustracao)), None)
        return isinstance(ultimo, _DA_PESSOA)

    @property
    def intencao(self) -> str:
        return self.turnos[0].texto if self.turnos and isinstance(self.turnos[0], TurnoAbertura) else ""

    @property
    def proposta(self) -> Enquadramento | None:
        t = self._ultimo(TurnoProposta)
        return t.enquadramento if isinstance(t, TurnoProposta) else None

    @property
    def enquadramento(self) -> Enquadramento | None:
        t = self._ultimo(TurnoEnquadramento)
        return t.enquadramento if isinstance(t, TurnoEnquadramento) else None

    @property
    def ultima_pergunta(self) -> TurnoPergunta | None:
        t = self._ultimo(TurnoPergunta)
        return t if isinstance(t, TurnoPergunta) else None

    @property
    def levantado(self) -> list[str]:
        return self.ultima_pergunta.levantado if self.ultima_pergunta else []

    @property
    def propoe_encerrar(self) -> bool:
        """O entrevistador propôs encerrar e a pessoa ainda não respondeu."""
        return (
            self.status is C.ELICITANDO
            and not self.aguardando
            and self.ultima_pergunta is not None
            and self.ultima_pergunta.basta
        )

    @property
    def ilustracoes(self) -> list[TurnoIlustracao]:
        return [t for t in self.turnos if isinstance(t, TurnoIlustracao)]

    @property
    def ultima_atividade(self) -> datetime | None:
        return self.turnos[-1].ts if self.turnos else None


def _exigir(condicao: bool, motivo: str) -> None:
    if not condicao:
        raise TurnoForaDeOrdem(motivo)


def aplicar(c: Conversa, turno: Turno, papeis: frozenset[Papel]) -> Conversa:
    """A conversa com o turno acrescentado. Turno fora da vez ou de quem não pode levanta `TransicaoInvalida`."""
    status = c.status
    match turno:
        case TurnoAbertura():
            _exigir(not c.turnos, "a conversa já foi aberta")
        case TurnoProposta():
            _exigir(
                c.status is C.ENQUADRANDO and c.aguardando, "o enquadramento só é proposto depois da intenção"
            )
        case TurnoPergunta():
            _exigir(
                c.status is C.ELICITANDO and c.aguardando,
                "o entrevistador só pergunta depois da fala da pessoa",
            )
        case TurnoIlustracao():
            _exigir(c.status is C.ELICITANDO, "a ilustração só entra durante a entrevista")
        case TurnoEnquadramento():
            _exigir(
                c.proposta is not None and not c.aguardando, "confirme o enquadramento depois da proposta"
            )
            status = CONVERSA.disparar(c.status, "confirmar_enquadramento", papeis)
        case TurnoFala():
            status = CONVERSA.disparar(c.status, "falar", papeis)
            _exigir(not c.aguardando, "aguarde a resposta do entrevistador antes de falar de novo")
        case TurnoEncerramento():
            status = CONVERSA.disparar(c.status, "encerrar", papeis)
            _exigir(c.propoe_encerrar, "a conversa só encerra quando o entrevistador propõe e você concorda")
    return Conversa((*c.turnos, turno), status)


def conversa_de(turnos: Iterable[Turno]) -> Conversa:
    c = Conversa()
    for t in turnos:
        c = aplicar(c, t, GRAVADO)
    return c
