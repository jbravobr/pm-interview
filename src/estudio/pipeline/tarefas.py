"""Envelope de saída de cada tarefa do LLM. Só compõe tipos do contrato; nenhum formato novo de item."""

from __future__ import annotations

from pydantic import Field

from estudio.domain.models import (
    DiagramaSequencia,
    Jornada,
    Modelo,
    Pergunta,
    ProcessoBPMN,
    Requisito,
    TermoGlossario,
    VeredictoImpacto,
    Workflow,
)


class SaidaRequisitos(Modelo):
    requisitos: list[Requisito]


class SaidaProcessos(Modelo):
    processos: list[ProcessoBPMN]


class SaidaSequencias(Modelo):
    sequencias: list[DiagramaSequencia]


class SaidaWorkflows(Modelo):
    workflows: list[Workflow]


class SaidaJornadas(Modelo):
    jornadas: list[Jornada]


class SaidaPerguntas(Modelo):
    perguntas: list[Pergunta]


class SaidaGlossario(Modelo):
    termos: list[TermoGlossario]


class SaidaIncorporacao(Modelo):
    requisitos: list[Requisito] = Field(default_factory=list)
    processos: list[ProcessoBPMN] = Field(default_factory=list)
    sequencias: list[DiagramaSequencia] = Field(default_factory=list)
    workflows: list[Workflow] = Field(default_factory=list)
    jornadas: list[Jornada] = Field(default_factory=list)
    glossario: list[TermoGlossario] = Field(default_factory=list)


class SaidaAvaliacaoImpacto(Modelo):
    veredictos: list[VeredictoImpacto] = Field(default_factory=list)
    novas_perguntas: list[Pergunta] = Field(default_factory=list)


class SaidaEntrevistar(Modelo):
    pergunta: str = Field(min_length=3, max_length=2000)
    levantado: list[str] = Field(default_factory=list, max_length=60)
    basta: bool = False
    ilustrar: bool = False


class SaidaResolverFato(Modelo):
    resolvida: bool
    resposta: str = ""
    evidencia: str = ""


DIAGRAMAS: dict[str, type[Modelo]] = {
    "processos": SaidaProcessos,
    "sequencias": SaidaSequencias,
    "workflows": SaidaWorkflows,
    "jornadas": SaidaJornadas,
}
