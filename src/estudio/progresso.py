"""Progresso da execução corrente, sem dependência de web.

Os casos de uso avisam a etapa em que entram com `notificar`. Quem roda um caso de uso em segundo plano
instala um ouvinte com `ouvindo`. O ouvinte pode levantar `Cancelada` para parar na próxima etapa: como as
etapas avisam antes de chamar o LLM e antes de gravar, o cancelamento nunca interrompe uma gravação.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_ouvinte: ContextVar[Callable[[str], None] | None] = ContextVar("estudio_progresso", default=None)


class Cancelada(Exception):
    """O cancelamento da tarefa foi pedido. O ouvinte levanta na notificação seguinte ao pedido."""


def notificar(etapa: str) -> None:
    """Avisa o ouvinte da execução corrente. Sem ouvinte, não faz nada."""
    ouvinte = _ouvinte.get()
    if ouvinte is not None:
        ouvinte(etapa)


@contextmanager
def ouvindo(fn: Callable[[str], None]) -> Iterator[None]:
    """Instala `fn` como ouvinte do bloco, na thread e no contexto correntes."""
    token = _ouvinte.set(fn)
    try:
        yield
    finally:
        _ouvinte.reset(token)
