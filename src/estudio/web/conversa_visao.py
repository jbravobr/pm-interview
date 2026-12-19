"""A conversa como a tela a mostra: a abertura e uma rodada por pergunta do entrevistador. Função pura.

A abertura vai da intenção até a primeira pergunta (proposta e confirmação do enquadramento). Cada pergunta abre
uma rodada, que guarda a resposta da pessoa, as ilustrações pedidas e o encerramento. A pergunta que espera a
resposta da pessoa fica em aberto.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import quote

from estudio.domain.models import (
    FatoConsultado,
    StatusConversa,
    Turno,
    TurnoAbertura,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    Verdade,
)
from estudio.pipeline.conversa import Conversa
from estudio.web.apresentacao import evidencia_href


@dataclass(frozen=True)
class Fala:
    turno: Turno
    diagrama: int = 0  # posição da ilustração entre os diagramas da conversa; 0 nos outros turnos
    em_aberto: bool = False
    autor: str = (
        ""  # o nome de quem falou; só a abertura e a fala gravam o nome, os outros turnos gravam o login
    )


@dataclass(frozen=True)
class Rodada:
    numero: int
    falas: tuple[Fala, ...]

    @property
    def em_aberto(self) -> bool:
        return self.falas[0].em_aberto


@dataclass(frozen=True)
class ConversaEmRodadas:
    abertura: tuple[Fala, ...]
    rodadas: tuple[Rodada, ...]

    @property
    def aberta(self) -> Rodada | None:
        return next((r for r in self.rodadas if r.em_aberto), None)


def em_rodadas(c: Conversa) -> ConversaEmRodadas:
    aberta = c.ultima_pergunta if c.status is StatusConversa.ELICITANDO and not c.aguardando else None
    nomes = {t.por: t.nome for t in c.turnos if isinstance(t, (TurnoAbertura, TurnoFala))}
    blocos: list[list[Fala]] = [[]]
    diagramas = 0
    for t in c.turnos:
        if isinstance(t, TurnoPergunta):
            blocos.append([])
        if isinstance(t, TurnoIlustracao):
            diagramas += 1
        por = getattr(t, "por", "")
        blocos[-1].append(
            Fala(t, diagramas if isinstance(t, TurnoIlustracao) else 0, t is aberta, nomes.get(por, por))
        )
    abertura, *rodadas = blocos
    return ConversaEmRodadas(
        tuple(abertura), tuple(Rodada(n, tuple(falas)) for n, falas in enumerate(rodadas, start=1))
    )


def citaveis(
    projeto_id: str, fatos: Sequence[FatoConsultado], verdades: Sequence[Verdade]
) -> dict[str, tuple[str, str | None]]:
    """O que uma recomendação pode citar: o rótulo e o endereço de cada fato consultado e de cada verdade."""
    raiz = f"/projetos/{projeto_id}"
    return {
        **{v.id: (v.id, f"{raiz}#verdades") for v in verdades},
        **{
            f.evidencia: (
                f.titulo,
                evidencia_href(f.evidencia, f"{raiz}/evidencias?url={quote(f.evidencia, safe='')}"),
            )
            for f in fatos
        },
    }
