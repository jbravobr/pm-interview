"""Envelope de saída de cada tarefa do LLM. Só compõe tipos do contrato; nenhum formato novo de item."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from estudio.domain.models import (
    DiagramaSequencia,
    Fonte,
    Id,
    ItemRodada,
    Jornada,
    Modelo,
    Pergunta,
    Prioridade,
    ProcessoBPMN,
    Requisito,
    RNFSugerido,
    SecaoSkill,
    SituacaoTema,
    TermoGlossario,
    UmaLinha,
    VerdadeProposta,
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


def _sem_rnf_sugerido(perguntas: object) -> object:
    if not isinstance(perguntas, list):
        return perguntas
    return [
        {k: v for k, v in p.items() if k != "rnf_sugerido"} if isinstance(p, dict) else p for p in perguntas
    ]


class Ligacao(Modelo):
    pergunta: Id
    vigentes: list[Id] = Field(min_length=1)


class SaidaVerdades(Modelo):
    verdades: list[VerdadeProposta] = Field(default_factory=list)
    revogadas: list[Id] = Field(default_factory=list)


class ItemSkillExtraido(Modelo):
    secao: SecaoSkill
    texto: UmaLinha = Field(min_length=3, max_length=600)
    fontes: list[Fonte] = Field(default_factory=list)
    substitui: str | None = None  # o id de um item vigente, como foi no contexto


class SaidaSkill(Modelo):
    itens: list[ItemSkillExtraido] = Field(default_factory=list)
    retirados: list[str] = Field(default_factory=list)


class SaidaPerguntas(Modelo):
    perguntas: list[Pergunta]
    ligacoes: list[Ligacao] = Field(default_factory=list)

    _tira_rnf_sugerido = field_validator("perguntas", mode="before")(_sem_rnf_sugerido)


PRIORIDADES_SUGERIDAS = frozenset({Prioridade.SHOULD, Prioridade.COULD})


class SaidaSugerirRNF(Modelo):
    sugestoes: list[RNFSugerido] = Field(default_factory=list)

    @model_validator(mode="after")
    def _a_area_decide_o_obrigatorio(self) -> SaidaSugerirRNF:
        for i, s in enumerate(self.sugestoes):
            if s.prioridade not in PRIORIDADES_SUGERIDAS:
                raise ValueError(
                    f"sugestoes.{i}.prioridade: só should ou could, a área decide o que é obrigatório"
                )
        return self


class SaidaMaterializarRNF(Modelo):
    adotar: bool
    rnf: RNFSugerido | None = None

    @model_validator(mode="after")
    def _rnf_quando_adota(self) -> SaidaMaterializarRNF:
        if self.adotar and self.rnf is None:
            raise ValueError("rnf é obrigatório quando adotar é true")
        return self


class SaidaGlossario(Modelo):
    termos: list[TermoGlossario]


class SaidaIncorporacao(Modelo):
    requisitos: list[Requisito] = Field(default_factory=list)
    processos: list[ProcessoBPMN] = Field(default_factory=list)
    sequencias: list[DiagramaSequencia] = Field(default_factory=list)
    workflows: list[Workflow] = Field(default_factory=list)
    jornadas: list[Jornada] = Field(default_factory=list)
    glossario: list[TermoGlossario] = Field(default_factory=list)
    revogados: list[Id] = Field(default_factory=list)


class SaidaAvaliacaoImpacto(Modelo):
    veredictos: list[VeredictoImpacto] = Field(default_factory=list)
    novas_perguntas: list[Pergunta] = Field(default_factory=list)

    _tira_rnf_sugerido = field_validator("novas_perguntas", mode="before")(_sem_rnf_sugerido)


class TemaCoberto(Modelo):
    item: str = Field(min_length=1, max_length=120)
    situacao: SituacaoTema


class SaidaEntrevistar(Modelo):
    pergunta: str = Field(min_length=3, max_length=2000)
    levantado: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=60
    )
    basta: bool = False
    ilustrar: bool = False
    cobertura: list[TemaCoberto] = Field(default_factory=list, max_length=200)
    rodada: list[ItemRodada] = Field(default_factory=list, max_length=3)
    consultas: list[Annotated[str, Field(min_length=2, max_length=200)]] = Field(
        default_factory=list, max_length=3
    )


class SaidaIlustrar(Modelo):
    legenda: str = Field(min_length=3, max_length=300)
    processo: ProcessoBPMN | None = None
    sequencia: DiagramaSequencia | None = None
    workflow: Workflow | None = None
    jornada: Jornada | None = None

    @model_validator(mode="after")
    def _um_so(self) -> SaidaIlustrar:
        if sum(d is not None for d in (self.processo, self.sequencia, self.workflow, self.jornada)) != 1:
            raise ValueError("preencha exatamente um entre processo, sequencia, workflow e jornada")
        return self

    @property
    def diagrama(self) -> ProcessoBPMN | DiagramaSequencia | Workflow | Jornada:
        return next(d for d in (self.processo, self.sequencia, self.workflow, self.jornada) if d is not None)


class Contradicao(Modelo):
    requisito: Id
    trecho_requisito: str
    trecho_fonte: str
    caso: str = Field(min_length=10)


class SaidaResolverFato(Modelo):
    resolvida: bool
    resposta: str = ""
    evidencia: str = ""
    contradicoes: list[Contradicao] = Field(default_factory=list)


class TipoAchado(StrEnum):
    CONTRADICAO = "contradicao"
    LACUNA = "lacuna"


class Citacao(Modelo):
    item: Id
    trecho: str


class Achado(Modelo):
    tipo: TipoAchado
    titulo: str = Field(min_length=5, max_length=300)
    caso: str = Field(min_length=10)
    citacoes: list[Citacao] = Field(min_length=1)
    opcoes: list[Annotated[str, Field(min_length=3)]] = Field(min_length=2, max_length=4)
    recomendacao: str = Field(min_length=3)

    @model_validator(mode="after")
    def _contradicao_tem_dois_lados(self) -> Achado:
        if self.tipo is TipoAchado.CONTRADICAO and len({(c.item, c.trecho) for c in self.citacoes}) < 2:
            raise ValueError("contradicao cita os dois lados")
        return self


class CenarioRespondido(Modelo):
    requisito: Id
    criterio: str
    citacoes: list[Citacao] = Field(min_length=1)


class SaidaConfrontar(Modelo):
    achados: list[Achado] = Field(default_factory=list, max_length=6)
    cenarios: list[CenarioRespondido] = Field(default_factory=list, max_length=20)


DIAGRAMAS: dict[str, type[Modelo]] = {
    "processos": SaidaProcessos,
    "sequencias": SaidaSequencias,
    "workflows": SaidaWorkflows,
    "jornadas": SaidaJornadas,
}
