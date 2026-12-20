"""Contrato de dados do Estúdio de Requisitos.

Todo artefato persistido, gerado por LLM ou exportado para agentes usa estes tipos.
A saída do LLM é validada contra eles na fronteira; dentro do sistema, confie nos tipos.
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

Id = Annotated[str, Field(pattern=r"^[A-Z]{2,5}-\d{4}$")]
TAG_ACEITE = r"^aceite/(ENT-\d{4})(?:-([2-9]|[1-9]\d{1,3}))?$"
_TAG_ACEITE = re.compile(TAG_ACEITE)


def tag_aceite(entrevista_id: str, numero: int) -> str:
    return f"aceite/{entrevista_id}" if numero == 1 else f"aceite/{entrevista_id}-{numero}"


def numero_da_tag_aceite(tag: str, entrevista_id: str) -> int | None:
    m = _TAG_ACEITE.match(tag)
    return int(m[2] or 1) if m and m[1] == entrevista_id else None


Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
Timestamp = Annotated[str, Field(pattern=r"^\d{2}:\d{2}:\d{2}$")]


def _numa_linha(v: object) -> object:
    return " ".join(v.split()) if isinstance(v, str) else v


# O texto que vira item de lista ou cabeçalho de um arquivo gerado: uma quebra de linha nele abriria outra seção.
UmaLinha = Annotated[str, BeforeValidator(_numa_linha)]


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


class Segmento(StrEnum):
    PF = "PF"
    PJ = "PJ"
    AMBOS = "AMBOS"


class Usuario(Modelo):
    login: Slug
    nome: str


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
    EM_ENTREVISTA = "em_entrevista"
    TRANSCRICOES_CARREGADAS = "transcricoes_carregadas"
    ANALISADA = "analisada"
    EM_QUESTIONAMENTO = "em_questionamento"
    ACEITA = "aceita"


_STATUS_ENTREVISTA_ANTIGO = {"publicada": "aceita", "entendimento_confirmado": "em_questionamento"}


class TipoEntrevista(StrEnum):
    """`negocio` levanta requisitos; `fundacao` levanta as verdades do projeto (F5); `skill` escreve uma skill do
    projeto (F7)."""

    NEGOCIO = "negocio"
    FUNDACAO = "fundacao"
    SKILL = "skill"


class Entrevistado(Modelo):
    """Quem foi ouvido. `nome` casa com o `falante` dos segmentos da transcrição."""

    nome: str = Field(min_length=1)
    cargo: str = ""
    area: str = ""
    contato: str = ""  # e-mail ou login corporativo, opcional


class SkillsEntrevista(Modelo):
    """As skills com que a entrevista é conduzida: um perfil e as de conhecimento, na ordem escolhida (F3)."""

    perfil: str = Field(min_length=1)
    conhecimento: list[str] = []

    @property
    def ids(self) -> list[str]:
        return [self.perfil, *self.conhecimento]


class IdentidadeSkill(Modelo):
    """O id e o nome de uma skill do projeto. O id sai do nome e os dois valem para todas as versões dela (F7)."""

    id: Slug
    nome: UmaLinha = Field(min_length=3, max_length=80)


class Confronto(Modelo):
    passadas: int = Field(ge=1)
    impressao: dict[str, str] = {}


class Entrevista(Modelo):
    id: Id  # ENT-0001
    titulo: str
    area: str
    entrevistados: list[Entrevistado]
    conduzida_por: str = ""  # login de quem conduziu
    criada_por: str = ""
    criada_em: datetime | None = None
    produto: str
    segmento: Segmento
    data: str  # AAAA-MM-DD da entrevista real
    status: StatusEntrevista
    transcricoes: list[Id]  # TRN-0001
    ciclo_de: Id | None = None
    skills: SkillsEntrevista | None = None  # None: entrevista de antes da F3, usa o perfil da instalação
    tipo: TipoEntrevista = TipoEntrevista.NEGOCIO
    skill_alvo: IdentidadeSkill | None = (
        None  # F7: a skill do projeto que a entrevista de tipo `skill` escreve
    )
    confronto: Confronto | None = None

    @field_validator("entrevistados", mode="before")
    @classmethod
    def _aceita_nomes_legados(cls, v: object) -> object:
        if isinstance(v, list):
            return [{"nome": x} if isinstance(x, str) else x for x in v]
        return v

    @field_validator("status", mode="before")
    @classmethod
    def _aceita_status_legado(cls, v: object) -> object:
        """A publicada antes do aceite por entrevista vale como aceita. A que esperava o aceite de outra pessoa volta ao
        questionamento, de onde quem a conduziu conclui."""
        return _STATUS_ENTREVISTA_ANTIGO.get(v, v) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _ciclo_de_anterior(self) -> Entrevista:
        if self.ciclo_de is not None and self.ciclo_de >= self.id:
            raise ValueError(f"ciclo_de {self.ciclo_de} não é anterior a {self.id}")
        return self

    @model_validator(mode="after")
    def _skill_alvo_so_na_de_skill(self) -> Entrevista:
        if (self.tipo is TipoEntrevista.SKILL) != (self.skill_alvo is not None):
            raise ValueError("skill_alvo é obrigatória na entrevista de skill e proibida nas demais")
        return self


class Aceite(Modelo):
    """O aceite de uma entrevista, em `entrevistas/<ENT>/aceite.yaml`, no commit que a tag marca. O próximo aceite
    da mesma entrevista grava outro, com outra tag."""

    entrevista_id: Id
    tag: str = Field(pattern=TAG_ACEITE)
    aceito_por: str
    aceito_em: datetime
    desfecho_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    requisitos: list[Id]  # os aprovados da entrevista: o insumo de desenvolvimento
    diagramas: list[Id]  # os definitivos, gerados do desfecho no aceite
    # O hash do evento `entrevista.aceitar` na trilha de auditoria do projeto: ancora o aceite na cadeia de hash.
    # Ausente nos aceites gravados antes da R0.
    auditoria_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


FALANTE_ENTREVISTADOR = "Entrevistador"
MARCA_CONTEXTO = " · contexto"


class SegmentoTranscricao(Modelo):
    n: int = Field(ge=1)
    falante: str | None
    inicio: Timestamp | None
    texto: str
    contexto: bool = (
        False  # pergunta do entrevistador: explica a resposta seguinte, nunca é fonte de requisito
    )

    @property
    def rotulo(self) -> str | None:
        """O falante como o LLM e o repositório o leem: a marca separa contexto de fonte."""
        return f"{self.falante}{MARCA_CONTEXTO}" if self.contexto else self.falante

    @staticmethod
    def do_rotulo(rotulo: str | None) -> tuple[str | None, bool]:
        if rotulo is not None and rotulo.endswith(MARCA_CONTEXTO):
            return rotulo.removesuffix(MARCA_CONTEXTO), True
        return rotulo, False


class Transcricao(Modelo):
    id: Id  # TRN-0001
    entrevista_id: Id
    nome_arquivo: str
    formato: Literal["txt", "md", "vtt", "docx", "chat"]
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

    @property
    def nome(self) -> str:
        return "segurança" if self is CategoriaRNF.SEGURANCA else self.value


class Prioridade(StrEnum):
    MUST = "must"
    SHOULD = "should"
    COULD = "could"
    WONT = "wont"


class StatusRequisito(StrEnum):
    RASCUNHO = "rascunho"
    APROVADO = "aprovado"
    REJEITADO = "rejeitado"


# Status gravados antes do aceite por entrevista. O link de um requisito publicado continua em `publicacoes`.
_STATUS_REQUISITO_ANTIGO = {"em_revisao": "rascunho", "validado": "rascunho", "publicado": "aprovado"}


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
    verdades: list[Id] = []  # F5: VRD-0001, as verdades do projeto em que o requisito se apoia
    conflitos: list[Id] = []
    publicacoes: dict[str, str] = {}  # destino (rastreador, wiki) -> URL externa

    @field_validator("status", mode="before")
    @classmethod
    def _aceita_status_legado(cls, v: object) -> object:
        return _STATUS_REQUISITO_ANTIGO.get(v, v) if isinstance(v, str) else v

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


Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada


class StatusConversa(StrEnum):
    ENQUADRANDO = "enquadrando"
    ELICITANDO = "elicitando"
    SUFICIENTE = "suficiente"


class Enquadramento(Modelo):
    titulo: str = Field(min_length=5, max_length=140)
    area: str = Field(min_length=2, max_length=140)
    produto: str = Field(min_length=2, max_length=140)
    segmento: Segmento
    # Os temas próprios desta necessidade, que a conversa cobre além do checklist das skills.
    temas: list[Annotated[str, Field(min_length=5, max_length=300)]] = Field(default=[], max_length=12)


class TurnoAbertura(Modelo):
    tipo: Literal["abertura"] = "abertura"
    ts: datetime
    por: str
    nome: str
    texto: str = Field(min_length=1)
    pii_removidas: int = Field(default=0, ge=0)


class TurnoProposta(Modelo):
    tipo: Literal["proposta"] = "proposta"
    ts: datetime
    enquadramento: Enquadramento


class TurnoEnquadramento(Modelo):
    tipo: Literal["enquadramento"] = "enquadramento"
    ts: datetime
    por: str
    enquadramento: Enquadramento


SituacaoTema = Literal["coberto", "nao_sabe", "nao_se_aplica"]


class FatoConsultado(Modelo):
    """O que uma fonte conectada respondeu durante a conversa, já sem dado pessoal."""

    fonte: str
    titulo: str
    trecho: str
    evidencia: str  # a url do resultado ou, sem ela, a referência na fonte


class ItemRodada(Modelo):
    """Uma pergunta da rodada do chat (grilling): "sim" aceita a recomendação, "não" a recusa."""

    titulo: str = Field(min_length=3, max_length=300)
    corpo: str = Field(default="", max_length=1500)
    recomendacao: str = Field(min_length=3, max_length=600)
    evidencias: list[str] = []  # o que sustenta a recomendação: fato consultado, verdade ou requisito vigente


def texto_da_rodada(abertura: str, rodada: list[ItemRodada]) -> str:
    """O que a pessoa lê: a abertura e cada pergunta numerada com a recomendação."""
    itens = [
        f"{n}. {i.titulo}" + (f"\n{i.corpo}" if i.corpo else "") + f"\nRecomendação: {i.recomendacao}"
        for n, i in enumerate(rodada, start=1)
    ]
    return "\n\n".join([abertura, *itens])


def anotacao_da_rodada(rodada: list[ItemRodada]) -> str:
    """Vai no fim da fala da pessoa na transcrição: as perguntas e as recomendações a que ela respondeu."""
    itens = "; ".join(
        f'{n}) {i.titulo} → recomendação: "{i.recomendacao}"'
        + (f" (base: {', '.join(i.evidencias)})" if i.evidencias else "")
        for n, i in enumerate(rodada, start=1)
    )
    return f"[em resposta a: {itens}]"


class TurnoPergunta(Modelo):
    tipo: Literal["pergunta"] = "pergunta"
    ts: datetime
    texto: str = Field(min_length=1)
    levantado: list[str] = []
    cobertura: dict[str, SituacaoTema] = {}  # F4: id do tema do checklist -> situação; ausente é pendente
    propoe_encerrar: bool = False
    ilustrar: bool = False
    rodada: list[ItemRodada] = []  # a rodada da grilling; vazia na pergunta aberta
    fatos: list[FatoConsultado] = []  # o que as fontes responderam neste turno
    fontes_sem_resposta: list[str] = []

    @classmethod
    def com_rodada(cls, ts: datetime, abertura: str, rodada: list[ItemRodada], **kw: object) -> TurnoPergunta:
        return cls(ts=ts, texto=texto_da_rodada(abertura, rodada), rodada=list(rodada), **kw)


class TurnoFala(Modelo):
    tipo: Literal["fala"] = "fala"
    ts: datetime
    por: str
    nome: str
    texto: str = Field(min_length=1)
    pii_removidas: int = Field(default=0, ge=0)


class TurnoIlustracao(Modelo):
    tipo: Literal["ilustracao"] = "ilustracao"
    ts: datetime
    legenda: str
    diagrama: Diagrama


class TurnoEncerramento(Modelo):
    tipo: Literal["encerramento"] = "encerramento"
    ts: datetime
    por: str


Turno = Annotated[
    TurnoAbertura
    | TurnoProposta
    | TurnoEnquadramento
    | TurnoPergunta
    | TurnoFala
    | TurnoIlustracao
    | TurnoEncerramento,
    Field(discriminator="tipo"),
]


# ---------- Questionamento (adaptado de mattpocock/skills: grilling + to-questionnaire + domain-modeling) ----------


class NaturezaPergunta(StrEnum):
    FATO = "fato"  # resolvido pelo sistema consultando fontes (Confluence, Wiki, Jira, Databricks)
    DECISAO = "decisao"  # só um humano da área decide
    TECNICA = "tecnica"  # F6: só o time técnico responde; vira lacuna técnica, nunca vai à área de negócio


class StatusPergunta(StrEnum):
    ABERTA = "aberta"
    RESPONDIDA = "respondida"
    RESOLVIDA_POR_FONTE = "resolvida_por_fonte"
    DESCARTADA = "descartada"
    SUSPENSA = (
        "suspensa"  # tem resposta, mas um pré-requisito foi reaberto: reavaliar quando ele for respondido
    )


class RespostaRegistrada(Modelo):
    """Uma resposta já dada. O histórico só cresce; a resposta vigente fica nos campos da Pergunta."""

    resposta: str
    respondida_por: str
    respondida_em: datetime
    decisao_id: Id | None = None
    substituida_em: datetime
    substituida_por: str
    motivo: str  # "alterada pelo usuário" | "reaberta por PRG-0003: <justificativa do LLM>"


class RNFSugerido(Modelo):
    titulo: str = Field(min_length=5, max_length=140)
    descricao: str
    categoria_rnf: CategoriaRNF
    criterios_aceite: list[Annotated[str, Field(pattern=r"\S")]] = Field(min_length=1)
    prioridade: Prioridade
    ator: str = Field(pattern=r"\S")
    motivo: str
    motivado_por: list[Id] = []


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
    tema: str | None = None  # F4: id do tema do checklist que motivou a pergunta
    verdade: Id | None = None  # F5: a verdade do projeto que a fala contradiz
    status: StatusPergunta = StatusPergunta.ABERTA
    rodada: int | None = None
    resposta: str | None = None
    respondida_por: str | None = None
    respondida_em: datetime | None = None
    evidencia: str | None = None  # URL/ref da fonte quando resolvida por fonte
    decisao_id: Id | None = None  # DEC vigente gerada pela resposta atual
    historico: list[RespostaRegistrada] = []
    reaberta_por: Id | None = None  # pergunta cuja alteração reabriu ou suspendeu esta
    rascunho: str | None = None  # resposta em edição, salva sem enviar (pausa e retomada)
    rascunho_por: str | None = None
    rascunho_em: datetime | None = None
    rnf_sugerido: SkipJsonSchema[RNFSugerido | None] = None

    @model_validator(mode="after")
    def _sugestao_e_decisao(self) -> Pergunta:
        if self.rnf_sugerido is not None and self.natureza is not NaturezaPergunta.DECISAO:
            raise ValueError("pergunta de RNF sugerido é sempre de decisão: só a área adota")
        return self


class Decisao(Modelo):
    """Toda resposta de decisão vira registro rastreável (corrige a perda de decisões apontada no grill-with-docs)."""

    id: Id  # DEC-0001
    titulo: str
    contexto: str
    decisao: str
    recomendacao: str | None = None  # a da pergunta: "confirmo a recomendação" só vale junto do texto
    alternativas: list[str] = []
    consequencias: str = ""
    pergunta_id: Id
    decidido_por: str
    decidido_em: datetime
    afeta: list[Id] = []
    substitui: Id | None = None  # DEC anterior da mesma pergunta
    revoga: list[Id] = []  # requisitos que a decisão tirou do escopo (levou a rejeitado)
    vigente: bool = True  # False quando outra DEC a substituiu (o arquivo nunca é apagado)


class Verdade(Modelo):
    """Uma verdade ou um mandato do projeto (F5): o que toda entrevista do projeto respeita. A pessoa a cadastra no
    projeto ou a adota da entrevista de fundação; trocada, ganha outro id e a anterior deixa de valer (o arquivo
    nunca é apagado)."""

    id: Id  # VRD-0001
    texto: str = Field(min_length=5)
    fontes: list[Fonte] = []
    entrevista_id: Id | None = None  # a entrevista de fundação que a propôs; None na cadastrada à mão
    substitui: Id | None = None
    vigente: bool = True


class VerdadeProposta(Modelo):
    """Uma verdade que a entrevista de fundação propõe. Ganha id só no aceite."""

    texto: str = Field(min_length=5)
    fontes: list[Fonte] = []
    substitui: Id | None = None


class PropostaVerdades(Modelo):
    """A proposta da entrevista de fundação, em `entrevistas/<ENT>/verdades.yaml`, que o aceite aplica."""

    entrevista_id: Id
    verdades: list[VerdadeProposta] = []
    revogadas: list[Id] = []
    descartes: list[str] = []


class SecaoSkill(StrEnum):
    """O que um item da skill do projeto traz. `pergunta` é um tema do checklist; as outras são conhecimento."""

    USO = "uso"
    TERMO = "termo"
    REGRA = "regra"
    EXCECAO = "excecao"
    PAPEL = "papel"
    ERRO_COMUM = "erro_comum"
    PERGUNTA = "pergunta"


class ItemSkill(Modelo):
    """Um item da skill do projeto (F7), com os trechos da transcrição que o sustentam. Sem trecho, não existe."""

    secao: SecaoSkill
    texto: UmaLinha = Field(min_length=3, max_length=600)
    fontes: list[Fonte] = Field(min_length=1)


DESCRICAO_MAX = 1024  # o limite de `description` no formato de Agent Skills


class SkillProjeto(IdentidadeSkill):
    """Uma versão da skill do projeto: de conhecimento, escolhível só nas entrevistas dele. `skills/<id>/SKILL.md` é
    gerado dela no aceite da entrevista que a escreveu."""

    versao: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    entrevista_id: Id
    itens: list[ItemSkill]

    @property
    def descricao(self) -> str:
        uso = " ".join(i.texto for i in self.itens if i.secao is SecaoSkill.USO)
        texto = uso or f"Conhecimento do projeto sobre {self.nome}."
        return texto if len(texto) <= DESCRICAO_MAX else texto[: DESCRICAO_MAX - 1].rstrip() + "…"


class PropostaSkill(Modelo):
    """A proposta da entrevista de skill, em `entrevistas/<ENT>/skill.yaml`: a skill como fica depois do aceite."""

    skill: SkillProjeto
    retirados: list[str] = []  # o texto dos itens da versão vigente que saem ou dão lugar a outro
    descartes: list[str] = []


class TermoGlossario(Modelo):
    termo: str
    definicao: str
    evitar: list[str] = []  # sinônimos ambíguos a não usar
    fonte: Id | None = None  # entrevista ou decisão de origem
    cadastrado: bool = False  # escrito pela pessoa: a análise não o sobrescreve


class VeredictoImpacto(Modelo):
    """Saída do LLM ao avaliar uma resposta alterada contra as perguntas que dependem dela."""

    pergunta_id: Id
    acao: Literal["manter", "reabrir"]
    justificativa: str


# ---------- Auditoria e custo ----------


class UsoLLM(Modelo):
    provedor: str
    modelo: str
    tarefa: str
    prompt_versao: str
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_cache_leitura: int = 0
    tokens_cache_escrita: int = 0
    custo_usd: float = 0.0
    custo_origem: Literal["provedor", "tabela", "desconhecido"] = "desconhecido"
    duracao_ms: int = 0
    sucesso: bool = True


class EventoAuditoria(Modelo):
    """Linha do log de auditoria (JSONL só de acréscimo, encadeado por hash)."""

    ts: datetime
    usuario: str  # login, ou "sistema"
    acao: (
        str  # ex.: entrevista.criar, transcricao.carregar, pergunta.responder, pergunta.alterar, llm.chamada
    )
    projeto: str | None = None
    entrevista_id: Id | None = None
    alvo: str | None = None  # id do artefato afetado
    detalhes: dict[str, object] = {}
    uso_llm: UsoLLM | None = None
    hash_anterior: str
    hash: str


class ResultadoAnalise(Modelo):
    """Saída agregada da etapa de análise de uma entrevista, antes da verificação de fontes."""

    requisitos: list[Requisito]
    processos: list[ProcessoBPMN]
    sequencias: list[DiagramaSequencia]
    workflows: list[Workflow]
    jornadas: list[Jornada]
    perguntas: list[Pergunta]
    glossario: list[TermoGlossario]
