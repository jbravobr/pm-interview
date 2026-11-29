"""Motor de diagramas: modelo tipado entra, notação e explicação numerada saem. Funções puras, sem I/O."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from estudio.diagrams import bpmn, mermaid
from estudio.domain.models import DiagramaSequencia, Jornada, ProcessoBPMN, Workflow

__all__ = ["Artefatos", "Diagrama", "renderizar"]

Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada


@dataclass(frozen=True)
class Artefatos:
    """`erros` com `fonte` vazia: modelo inválido. `erros` com `fonte` preenchida: avisos do verificador."""

    fonte: str
    extensao: str
    explicacao_md: str
    erros: tuple[str, ...] = ()


def _sem_avisos(_: Any) -> list[str]:
    return []


@dataclass(frozen=True)
class _Renderizador:
    extensao: str
    validar: Callable[[Any], list[str]]
    fonte: Callable[[Any], str]
    explicar: Callable[[Any], str]
    avisos: Callable[[Any], list[str]] = _sem_avisos


_REGISTRO: dict[type, _Renderizador] = {
    ProcessoBPMN: _Renderizador(
        ".bpmn", bpmn.validar, bpmn.para_xml, bpmn.explicar, lambda p: bpmn.verificar_layout(bpmn.layout(p))
    ),
    DiagramaSequencia: _Renderizador(
        ".mmd", mermaid.validar_sequencia, mermaid.sequencia, mermaid.explicar_sequencia
    ),
    Workflow: _Renderizador(".mmd", mermaid.validar_workflow, mermaid.workflow, mermaid.explicar_workflow),
    Jornada: _Renderizador(".mmd", mermaid.validar_jornada, mermaid.jornada, mermaid.explicar_jornada),
}


def renderizar(modelo: Diagrama) -> Artefatos:
    r = _REGISTRO.get(type(modelo))
    if r is None:
        raise TypeError(f"sem renderizador para {type(modelo).__name__}")
    erros = r.validar(modelo)
    if erros:
        return Artefatos("", r.extensao, "", tuple(erros))
    return Artefatos(r.fonte(modelo), r.extensao, r.explicar(modelo), tuple(r.avisos(modelo)))
