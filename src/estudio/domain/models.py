"""Contrato de dados do Estúdio de Requisitos.

Todo artefato persistido, gerado por LLM ou exportado para agentes usa estes tipos.
A saída do LLM é validada contra eles na fronteira; dentro do sistema, confie nos tipos.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[A-Z]{2,5}-\d{4}$")]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
Timestamp = Annotated[str, Field(pattern=r"^\d{2}:\d{2}:\d{2}$")]


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


class Segmento(StrEnum):
    PF = "PF"
    PJ = "PJ"
    AMBOS = "AMBOS"


class Papel(StrEnum):
    ANALISTA = "analista"
    AREA_NEGOCIO = "area_negocio"
    APROVADOR = "aprovador"
    ADMIN = "admin"


class Usuario(Modelo):
    login: Slug
    nome: str
    papeis: frozenset[Papel]


class Projeto(Modelo):
    id: Slug
    nome: str
    descricao: str
    segmento: Segmento
    produtos: list[str]
    criado_por: str
    criado_em: datetime


class StatusEntrevista(StrEnum):
    CRIADA = "criada"
    TRANSCRICOES_CARREGADAS = "transcricoes_carregadas"
    ANALISADA = "analisada"
    EM_QUESTIONAMENTO = "em_questionamento"
    ENTENDIMENTO_CONFIRMADO = "entendimento_confirmado"
    PUBLICADA = "publicada"


class Entrevista(Modelo):
    id: Id  # ENT-0001
    titulo: str
    area: str
    entrevistados: list[str]
    produto: str
    segmento: Segmento
    data: str  # AAAA-MM-DD da entrevista real
    status: StatusEntrevista
    transcricoes: list[Id]  # TRN-0001


class SegmentoTranscricao(Modelo):
    n: int = Field(ge=1)
    falante: str | None
    inicio: Timestamp | None
    texto: str


class Transcricao(Modelo):
    id: Id  # TRN-0001
    entrevista_id: Id
    nome_arquivo: str
    formato: Literal["txt", "md", "vtt", "docx"]
    segmentos: list[SegmentoTranscricao]
    pii_removidas: int = Field(ge=0)
    carregada_por: str
    carregada_em: datetime


class Fonte(Modelo):
    """Trecho literal (pós-redação de PII) que sustenta um item. Verificado deterministicamente."""

    transcricao_id: Id
    segmento: int = Field(ge=1)
    trecho: str = Field(min_length=8)
    inicio: Timestamp | None = None


class TipoRequisito(StrEnum):
    FUNCIONAL = "funcional"
    NAO_FUNCIONAL = "nao_funcional"
    REGRA_NEGOCIO = "regra_negocio"


class CategoriaRNF(StrEnum):
    DESEMPENHO = "desempenho"
    DISPONIBILIDADE = "disponibilidade"
    SEGURANCA = "seguranca"
    PRIVACIDADE = "privacidade"
    USABILIDADE = "usabilidade"
    ACESSIBILIDADE = "acessibilidade"
    AUDITABILIDADE = "auditabilidade"
    CONFORMIDADE = "conformidade"
    ESCALABILIDADE = "escalabilidade"
    INTEROPERABILIDADE = "interoperabilidade"
    OBSERVABILIDADE = "observabilidade"
    MANUTENIBILIDADE = "manutenibilidade"


class Prioridade(StrEnum):
    MUST = "must"
    SHOULD = "should"
    COULD = "could"
    WONT = "wont"


class StatusRequisito(StrEnum):
    RASCUNHO = "rascunho"
    EM_REVISAO = "em_revisao"
    VALIDADO = "validado"
    APROVADO = "aprovado"
    PUBLICADO = "publicado"
    REJEITADO = "rejeitado"


class Requisito(Modelo):
    id: Id  # RF-0001 | RNF-0001 | RN-0001
    tipo: TipoRequisito
    titulo: str = Field(min_length=5, max_length=140)
    descricao: str
    segmento: Segmento
    produto: str
    jornada: str | None = None
    ator: str
    categoria_rnf: CategoriaRNF | None = None
    criterios_aceite: list[str]  # Gherkin: "Dado ... Quando ... Então ..."
    dados: list[str] = []
    regulatorio: list[str] = []
    prioridade: Prioridade
    status: StatusRequisito = StatusRequisito.RASCUNHO
    fontes: list[Fonte] = []
    decisoes: list[Id] = []  # DEC-0001
    conflitos: list[Id] = []
    publicacoes: dict[str, str] = {}  # destino (rastreador, wiki) -> URL externa

    @model_validator(mode="after")
    def _coerente(self) -> Requisito:
        if not self.fontes and not self.decisoes:
            raise ValueError("requisito sem fonte nem decisão: não rastreável")
        if (self.tipo is TipoRequisito.NAO_FUNCIONAL) != (self.categoria_rnf is not None):
            raise ValueError("categoria_rnf é obrigatória para RNF e proibida nos demais")
        return self


# ---------- Diagramas: o LLM produz o MODELO; código determinístico produz layout e notação ----------


class Lane(Modelo):
    id: str
    nome: str


class TipoNoBPMN(StrEnum):
    INICIO = "inicio"
    FIM = "fim"
    TAREFA_USUARIO = "tarefa_usuario"
    TAREFA_SERVICO = "tarefa_servico"
    TAREFA_MANUAL = "tarefa_manual"
    GATEWAY_EXCLUSIVO = "gateway_exclusivo"
    GATEWAY_PARALELO = "gateway_paralelo"
    EVENTO_TEMPO = "evento_tempo"
    EVENTO_MENSAGEM = "evento_mensagem"


class NoBPMN(Modelo):
    id: str
    tipo: TipoNoBPMN
    nome: str
    lane: str
    descricao: str = ""


class FluxoBPMN(Modelo):
    id: str
    origem: str
    destino: str
    condicao: str | None = None


class ProcessoBPMN(Modelo):
    id: Id  # PRC-0001
    titulo: str
    objetivo: str
    segmento: Segmento
    produto: str
    lanes: list[Lane] = Field(min_length=1)
    nos: list[NoBPMN] = Field(min_length=2)
    fluxos: list[FluxoBPMN] = Field(min_length=1)
    requisitos: list[Id] = []


class Participante(Modelo):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,30}$")
    nome: str
    tipo: Literal["ator", "sistema", "externo", "banco_dados"]


class Mensagem(Modelo):
    kind: Literal["mensagem"] = "mensagem"
    de: str
    para: str
    texto: str
    tipo: Literal["sincrona", "assincrona", "retorno"]
    descricao: str = ""


class Bloco(Modelo):
    kind: Literal["bloco"] = "bloco"
    tipo: Literal["alt", "opt", "loop", "par"]
    condicao: str
    passos: list[Passo]
    senao: list[Passo] | None = None  # só para alt
    condicao_senao: str | None = None


Passo = Annotated[Mensagem | Bloco, Field(discriminator="kind")]
Bloco.model_rebuild()


class DiagramaSequencia(Modelo):
    id: Id  # SEQ-0001
    titulo: str
    objetivo: str
    participantes: list[Participante] = Field(min_length=2)
    passos: list[Passo] = Field(min_length=1)
    requisitos: list[Id] = []


class Estado(Modelo):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,40}$")
    nome: str
    descricao: str = ""
    inicial: bool = False
    final: bool = False


class Transicao(Modelo):
    origem: str
    destino: str
    evento: str
    guarda: str | None = None
    ator: str | None = None


class Workflow(Modelo):
    """Ciclo de vida de uma entidade de negócio (ex.: proposta de crédito) como máquina de estados."""

    id: Id  # WFL-0001
    titulo: str
    entidade: str
    objetivo: str
    estados: list[Estado] = Field(min_length=2)
    transicoes: list[Transicao] = Field(min_length=1)
    requisitos: list[Id] = []


class PassoJornada(Modelo):
    acao: str
    ator: str
    canal: str  # app, agência, internet banking, gerente, central...
    satisfacao: int = Field(ge=1, le=5)
    dor: str | None = None
    oportunidade: str | None = None


class EtapaJornada(Modelo):
    nome: str
    passos: list[PassoJornada] = Field(min_length=1)


class Jornada(Modelo):
    id: Id  # JOR-0001
    titulo: str
    persona: str
    segmento: Segmento
    objetivo: str
    etapas: list[EtapaJornada] = Field(min_length=1)
    requisitos: list[Id] = []


# ---------- Questionamento (adaptado de mattpocock/skills: grilling + to-questionnaire + domain-modeling) ----------


class NaturezaPergunta(StrEnum):
    FATO = "fato"  # resolvido pelo sistema consultando fontes (Confluence, Wiki, Jira, Databricks)
    DECISAO = "decisao"  # só um humano da área decide


class StatusPergunta(StrEnum):
    ABERTA = "aberta"
    RESPONDIDA = "respondida"
    RESOLVIDA_POR_FONTE = "resolvida_por_fonte"
    DESCARTADA = "descartada"


class Pergunta(Modelo):
    id: Id  # PRG-0001
    entrevista_id: Id
    titulo: str
    corpo: str
    opcoes: list[str] = []
    recomendacao: str  # redigida para que "sim" aceite a recomendação
    natureza: NaturezaPergunta
    depende_de: list[Id] = []
    afeta: list[Id] = []  # requisitos/diagramas impactados
    status: StatusPergunta = StatusPergunta.ABERTA
    rodada: int | None = None
    resposta: str | None = None
    respondida_por: str | None = None
    respondida_em: datetime | None = None
    evidencia: str | None = None  # URL/ref da fonte quando resolvida por fonte


class Decisao(Modelo):
    """Toda resposta de decisão vira registro rastreável (corrige a perda de decisões apontada no grill-with-docs)."""

    id: Id  # DEC-0001
    titulo: str
    contexto: str
    decisao: str
    alternativas: list[str] = []
    consequencias: str = ""
    pergunta_id: Id
    decidido_por: str
    decidido_em: datetime
    afeta: list[Id] = []


class TermoGlossario(Modelo):
    termo: str
    definicao: str
    evitar: list[str] = []  # sinônimos ambíguos a não usar
    fonte: Id | None = None  # entrevista ou decisão de origem


class ResultadoAnalise(Modelo):
    """Saída agregada da etapa de análise de uma entrevista, antes da verificação de fontes."""

    requisitos: list[Requisito]
    processos: list[ProcessoBPMN]
    sequencias: list[DiagramaSequencia]
    workflows: list[Workflow]
    jornadas: list[Jornada]
    perguntas: list[Pergunta]
    glossario: list[TermoGlossario]
