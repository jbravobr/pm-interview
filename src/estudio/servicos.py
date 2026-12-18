"""Casos de uso do Estúdio de Requisitos, chamados pela camada web.

Cada caso de uso aplica `estudio.domain.states` com os papéis do usuário e grava no workspace em um
único commit. As dependências externas (LLM, renderização de diagramas, fontes de conhecimento,
rastreador e wiki) chegam por injeção.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple, Protocol

from estudio.config import ConfiguracaoStore
from estudio.config.repositorio import Repositorio
from estudio.connectors import (
    Conectores,
    ConfiguracaoConectores,
    FonteConhecimento,
    ResultadoBusca,
    montar_conectores,
)
from estudio.domain.models import (
    Aceite,
    Decisao,
    Enquadramento,
    Entrevista,
    Entrevistado,
    EventoAuditoria,
    IdentidadeSkill,
    Papel,
    Pergunta,
    Projeto,
    PropostaSkill,
    PropostaVerdades,
    Requisito,
    RNFSugerido,
    Segmento,
    SkillProjeto,
    SkillsEntrevista,
    StatusConversa,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    TipoEntrevista,
    TipoRequisito,
    Transcricao,
    Turno,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
    UsoLLM,
    Usuario,
)
from estudio.domain.states import ESPERA_O_ACEITE, REQUISITO, TransicaoInvalida, maquina
from estudio.llm import LLM, ConfiguracaoLLM, ErroLLM, ErroProvedor, RespostaLLM, SaidaInvalida, criar_llm
from estudio.pipeline import definitivos, fundacao, skill_projeto
from estudio.pipeline.analisar import Analise, Diagrama, Numerador, Renderizador, consolidar, executar_tarefas
from estudio.pipeline.conversa import (
    Conversa,
    TurnoForaDeOrdem,
    aplicar,
    cobertura_somada,
    conversa_de,
    enquadrar,
    entrevistar,
    entrevistar_fundacao,
    entrevistar_skill,
    exigir_ilustravel,
    exigir_versao,
    ilustrar,
    situacao_dos_temas,
    transcricao_da_conversa,
)
from estudio.pipeline.desfecho import (
    Desfecho,
    Impressao,
    Mudanca,
    diferencas,
    escrever,
    impressao,
    mudancas,
    selecionar,
    sha256,
)
from estudio.pipeline.impacto import (
    Alteracao,
    Cascata,
    Impacto,
    aplicar_impacto,
    assinatura,
    avaliar_impacto,
    descendentes,
)
from estudio.pipeline.ingest import LIMITE_BYTES, ler
from estudio.pipeline.questionamento import (
    ADOTAR,
    COM_RESPOSTA,
    NAO_ADOTAR,
    Bloqueio,
    PerguntaFechada,
    Progresso,
    Rodada,
    Transicao,
    alterar,
    base_da_adocao,
    bloqueios,
    da_area,
    eventos_da_decisao,
    fronteira,
    incorporar,
    materializar_rnf,
    nova_rodada,
    pergunta_de_devolucao,
    progresso,
    questionario_md,
    resolver_fatos,
    responder,
    rnf_adotado,
    trava,
    validar_alteracao,
)
from estudio.pipeline.redact import Redacao, Redator, RedatorRegexBR, redigir_segmentos
from estudio.progresso import notificar
from estudio.prompts import (
    ACEITE,
    ROTEIROS,
    TAREFAS,
    DominioInvalido,
    ItemChecklist,
    SelecaoSkills,
    Skill,
    carregar,
    checklist,
    checklist_do_roteiro,
    ler_skills_do_projeto,
    skills_disponiveis,
)
from estudio.store.auditoria import (
    ACAO_ALTERAR,
    ACAO_IMPACTO,
    ACAO_LLM,
    ACAO_RASCUNHO,
    ACAO_RASCUNHO_GRAVADO,
    ACAO_REABERTA,
    ACAO_RESOLVER_FONTE,
    ACAO_RESPONDER,
    CadeiaQuebrada,
    LogAuditoria,
    RespostaAuditada,
    log_do_projeto,
    log_global,
    perguntas_e_respostas,
)
from estudio.store.conversas import ConversaIlegivel, Conversas
from estudio.store.custos import Custos, MediaAnalise, ResumoCusto, media_por_analise
from estudio.store.rascunhos import Pendentes, RascunhoPendente
from estudio.store.workspace import SLUG, ErroWorkspace, NaoEncontrado, Origin, Workspace, sem_credencial

log = logging.getLogger(__name__)
A = Papel.AREA
# Eventos do requisito que só rodam dentro de outro caso de uso, nunca por `transicionar_requisito`.
SO_NO_CASO_DE_USO = {
    "aprovar": "um requisito só é aprovado pelo aceite da entrevista",
    "revisar": "um requisito aprovado só volta a rascunho quando uma resposta o muda ou revoga a decisão que o sustenta",
    "restaurar": "um requisito rejeitado só volta quando a decisão que o revogou é substituída por outra que não o revoga",
}
EVENTO_ALTERAR = "alterar_resposta"  # na entrevista: quem pode alterar, e de qual estado
VALIDADE_AVALIACAO = timedelta(minutes=30)
INTERVALO_RASCUNHO = timedelta(seconds=30)  # no máximo um commit de rascunho por pergunta nesse intervalo
INTERVALO_FORCADO = timedelta(seconds=5)  # no máximo um commit forçado por usuário e pergunta nesse intervalo
PRAZO_CONVERSA = timedelta(days=7)
SISTEMA = Usuario(login="sistema", nome="Estúdio", papeis=frozenset({Papel.ADMIN}))
# A cascata de um aceite de verdades revisa requisitos e devolve entrevistas que a área conduz: quem a autoriza é o
# aceite, já conferido; as transições da cascata não pedem de novo o papel da área.
CASCATA_DO_ACEITE = frozenset({Papel.ADMIN})
# Requisito que uma resposta muda, ou cuja decisão ela revoga, perde a aprovação e volta a rascunho pelo `revisar`.
REVISAR_NA_ALTERACAO = frozenset({StatusRequisito.APROVADO})
APROVADOS = frozenset({StatusRequisito.APROVADO})
NAO_REJEITADOS = frozenset({StatusRequisito.RASCUNHO, StatusRequisito.APROVADO})
ACAO_DA_TRANSICAO = {
    "revisar": "requisito.revisado",
    "rejeitar": "requisito.transicionar",
    "restaurar": "requisito.restaurado",
}


class AcessoNegado(PermissionError):
    pass


# As skills travam na análise: os artefatos que saem dela dependem do conhecimento com que a entrevista foi lida.
ANTES_DA_ANALISE = frozenset(
    {StatusEntrevista.CRIADA, StatusEntrevista.EM_ENTREVISTA, StatusEntrevista.TRANSCRICOES_CARREGADAS}
)


def _rotulo_skills(s: SkillsEntrevista) -> str:
    return "+".join([s.perfil, *s.conhecimento])


@dataclass(frozen=True)
class SkillDoProjeto:
    """Uma skill aceita do projeto, para a tela dele (F7)."""

    skill: Skill
    entrevista_id: str  # a que escreveu a versão vigente, de onde sai o próximo ciclo
    mudanca_id: str | None  # o ciclo em andamento, que ainda não foi aceito


class LLMNaoEscolhido(RuntimeError):
    """A jornada começa pela conexão com o modelo de linguagem: sem provedor escolhido, nada de projeto."""


class ParticipouDaEntrevista(AcessoNegado):
    """Separação de funções: quem participou da entrevista não dá o aceite dela, nem com o papel admin."""


class ConfirmacaoBloqueada(Exception):
    def __init__(self, entrevista_id: str, bloqueios: Sequence[Bloqueio]):
        self.bloqueios = list(bloqueios)
        super().__init__(f"{entrevista_id}: {'; '.join(map(str, self.bloqueios))}")


class DesfechoDivergente(Exception):
    def __init__(self, entrevista_id: str, mudancas: Sequence[str]):
        self.mudancas = list(mudancas)
        resumo = "; ".join(self.mudancas[:5]) + (
            f"; e mais {len(self.mudancas) - 5}" if len(self.mudancas) > 5 else ""
        )
        super().__init__(
            f"{entrevista_id}: o desfecho mudou depois que a área o confirmou ({resumo}). O aceite fica bloqueado: "
            "devolva à área para ela revisar e confirmar de novo."
        )


class DesfechoDesatualizado(Exception):
    def __init__(self, entrevista_id: str):
        super().__init__(
            f"{entrevista_id}: o desfecho mudou desde que a tela foi aberta; nada foi gravado. Recarregue a tela e "
            "leia o desfecho de novo."
        )


class ProjetoMudou(ErroWorkspace):
    """Outra operação gravou no projeto durante a fase longa (LLM, rastreador): nada desta foi gravado."""


class AvaliacaoInvalida(Exception):
    """Token de avaliação desconhecido, vencido, de outro projeto, ou de perguntas que já mudaram."""


@dataclass(frozen=True)
class Arquivo:
    nome: str
    conteudo: bytes


@dataclass(frozen=True)
class Publicacao:
    requisitos: list[str]
    itens: list[str]
    paginas: list[str]
    envio: Envio


@dataclass(frozen=True)
class DesfechoConfirmado:
    texto: str
    mudancas: list[Mudanca]

    @property
    def divergencias(self) -> list[str]:
        return [str(m) for m in self.mudancas]


@dataclass(frozen=True)
class DesfechoSemImpressao:
    """Legado: confirmada antes da impressão. Compara o texto do desfecho.md, glossário incluído."""

    texto: str
    diff: list[str]

    @property
    def divergencias(self) -> list[str]:
        return self.diff


@dataclass(frozen=True)
class DesfechoMontado:
    """Legado: confirmada antes de o Estúdio gravar o desfecho. O aceite grava este, montado agora."""

    texto: str

    @property
    def divergencias(self) -> list[str]:
        return []


DesfechoDoAceite = DesfechoConfirmado | DesfechoSemImpressao | DesfechoMontado


class EstadoEnvio(StrEnum):
    ENVIADO = "enviado"
    FALHOU = "falhou"
    SEM_REMOTE = "sem_remote"
    PENDENTE = "pendente"


@dataclass(frozen=True)
class Envio:
    estado: EstadoEnvio
    erro: str = ""
    em: datetime | None = None


@dataclass(frozen=True)
class Alinhamento:
    """Projetos cujo origin já segue a configuração, e os que falharam, com o motivo."""

    alinhados: list[str]
    falhas: dict[str, str]


@dataclass(frozen=True)
class ResultadoAceite:
    aceite: Aceite
    aprovados: list[str]
    envio: Envio


@dataclass(frozen=True)
class AvaliacaoAlteracao:
    """O que a confirmação aplica, exatamente como foi pré-visualizado, sem chamar o LLM de novo."""

    token: str
    projeto_id: str
    entrevista_id: str
    pergunta: Pergunta  # como estava na avaliação
    usuario: str
    resposta_digitada: str  # já redigida
    resposta_nova: str  # depois de interpretar "sim" e o número da opção
    motivo: str  # já redigido
    impacto: Impacto
    previsao: Cascata
    revisar_na_confirmacao: list[str]
    revisar_na_confirmacao_se_mudar: list[str]
    revisar_quando_reaberta_respondida: list[str]
    rejeitar_na_confirmacao: list[str]
    revisar_ou_rejeitar_na_confirmacao: list[str]
    rejeitar_na_confirmacao_se_recusa: list[str]
    perdem_a_aprovacao: list[str]
    assinatura: str
    criada_em: datetime

    @property
    def ref(self) -> str:
        """Id curto da avaliação no log: liga avaliação e alteração sem gravar o token."""
        return hashlib.sha256(self.token.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class ResultadoAlteracao:
    pergunta: Pergunta
    decisao: Decisao
    cascata: Cascata
    novas: list[Pergunta]
    revisados: list[str]
    rejeitados: list[str]
    rodada: Rodada | None


@dataclass(frozen=True)
class Rascunho:
    gravado: bool
    espera_s: int = 0  # quando não gravou: segundos até o próximo commit possível desta pergunta


@dataclass(frozen=True)
class Retomada:
    projeto: Projeto
    entrevista: Entrevista
    progresso: Progresso
    rascunho: Pergunta | None  # último rascunho do usuário nesta entrevista


@dataclass(frozen=True)
class ConversaEmAndamento:
    entrevista: Entrevista
    status: StatusConversa
    turnos: int
    ultima_atividade: datetime | None
    expira_em: datetime | None


@dataclass(frozen=True)
class ConversaSemLeitura:
    entrevista: Entrevista
    motivo: str


class Expirada(NamedTuple):
    projeto_id: str
    entrevista_id: str


class Ocupado(Protocol):
    def __call__(self, projeto_id: str, entrevista_id: str) -> bool: ...


def _livre(projeto_id: str, entrevista_id: str) -> bool:
    return False


def expira_em(c: Conversa, entrevista: Entrevista, prazo: timedelta) -> datetime | None:
    if c.status is StatusConversa.SUFICIENTE:
        return None
    return (c.ultima_atividade or entrevista.criada_em) + prazo


CRIAR = frozenset({A})  # projeto e entrevista
RESPONDER = frozenset({A})  # perguntas da rodada


def permitido(usuario: Usuario, permitidos: frozenset[Papel]) -> bool:
    return bool(usuario.papeis & (permitidos | {Papel.ADMIN}))


def _exigir(usuario: Usuario, permitidos: frozenset[Papel]) -> None:
    if not permitido(usuario, permitidos):
        raise AcessoNegado(f"{usuario.login} não tem nenhum dos papéis {sorted(permitidos)}")


def slug(nome: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:63].rstrip("-")


def _agora() -> datetime:
    return datetime.now(UTC)


@contextmanager
def _fase_longa(ws: Workspace) -> Iterator[Callable[[], None]]:
    trava = ws.exclusivo()
    with trava:
        inicio = ws.head()
    travada = False

    def travar_se_inalterado() -> None:
        nonlocal travada
        trava.acquire()
        travada = True
        if ws.head() != inicio:
            raise ProjetoMudou("o projeto mudou durante a operação; nada foi gravado. Rode de novo")

    try:
        yield travar_se_inalterado
    finally:
        if travada:
            trava.release()


def substituidos_na_reanalise(
    entrevista: Entrevista, requisitos: Sequence[Requisito], diagramas: Sequence[Diagrama]
) -> tuple[set[str], set[str]]:
    """O que a nova análise da entrevista substitui, em vez de duplicar.

    Requisitos em rascunho cujas fontes são todas transcrições desta entrevista e diagramas cujos
    requisitos vinculados estão todos entre eles. Os demais estados ficam intactos.
    """
    transcricoes = set(entrevista.transcricoes)
    req = {
        r.id
        for r in requisitos
        if r.status is StatusRequisito.RASCUNHO
        and r.fontes
        and all(f.transcricao_id in transcricoes for f in r.fontes)
    }
    diag = {d.id for d in diagramas if d.requisitos and set(d.requisitos) <= req}
    return req, diag


ACAO_ENVIAR = "entrevista.enviar"
ACAO_TROCAR_ORIGIN = "projeto.trocar_origin"
ACOES_DO_APROVADOR = frozenset(
    {"entrevista.aceitar", "entrevista.publicar", "entrevista.devolver", ACAO_ENVIAR}
)


def _do_aprovador(e: EventoAuditoria) -> bool:
    return e.acao in ACOES_DO_APROVADOR or (e.acao == ACAO_LLM and e.alvo in ACEITE)


def participantes(eventos: Iterable[EventoAuditoria], entrevista_id: str) -> frozenset[str]:
    return frozenset(
        e.usuario
        for e in eventos
        if e.entrevista_id == entrevista_id and e.usuario != "sistema" and not _do_aprovador(e)
    )


class Ligacoes(NamedTuple):
    entrevistas: frozenset[str]
    orfas: frozenset[str]


def entrevistas_ligadas(
    requisito: Requisito,
    por_transcricao: Mapping[str, str],
    por_decisao: Mapping[str, str],
    por_sugestao: Mapping[str, str],
) -> Ligacoes:
    if requisito.fontes:
        refs, origem = [f.transcricao_id for f in requisito.fontes], por_transcricao
    elif sugeridas := [d for d in requisito.decisoes if d in por_sugestao]:
        refs, origem = sugeridas, por_sugestao
    else:
        refs, origem = requisito.decisoes, por_decisao
    return Ligacoes(
        frozenset(origem[r] for r in refs if r in origem), frozenset(r for r in refs if r not in origem)
    )


def entrevista_dona(
    requisito: Requisito,
    por_transcricao: Mapping[str, str],
    por_decisao: Mapping[str, str],
    por_sugestao: Mapping[str, str],
) -> str | None:
    """A única entrevista de onde o requisito vem, ou `None` quando ele vem de mais de uma, ou de nenhuma. O aceite e
    a publicação de uma entrevista valem só para os requisitos de que ela é dona: um requisito sem dona nenhum aceite
    aprova."""
    ligadas, orfas = entrevistas_ligadas(requisito, por_transcricao, por_decisao, por_sugestao)
    return next(iter(ligadas)) if len(ligadas) == 1 and not orfas else None


def cadeia(entrevista: Entrevista, entrevistas: Iterable[Entrevista]) -> list[str]:
    anterior = {e.id: e.ciclo_de for e in entrevistas}
    ids, atual = [], entrevista.ciclo_de
    while atual is not None:
        ids.append(atual)
        atual = anterior.get(atual)
    return ids


def ciclo_seguinte(entrevista_id: str, entrevistas: Iterable[Entrevista]) -> str | None:
    return next((e.id for e in entrevistas if e.ciclo_de == entrevista_id), None)


def vigentes_da_cadeia(
    entrevista: Entrevista,
    entrevistas: Iterable[Entrevista],
    requisitos: Iterable[Requisito],
    origens: tuple[Mapping[str, str], Mapping[str, str], Mapping[str, str]],
    situacoes: frozenset[StatusRequisito] = APROVADOS,
) -> list[Requisito]:
    anteriores = set(cadeia(entrevista, entrevistas))
    return [r for r in requisitos if r.status in situacoes and entrevista_dona(r, *origens) in anteriores]


def recusadas_da_cadeia(
    entrevista: Entrevista,
    entrevistas: Iterable[Entrevista],
    perguntas: Iterable[Pergunta],
    requisitos: Iterable[Requisito],
) -> list[RNFSugerido]:
    anteriores = set(cadeia(entrevista, entrevistas))
    adotadas = {d for r in requisitos if r.status is not StatusRequisito.REJEITADO for d in r.decisoes}
    return [
        p.rnf_sugerido
        for p in perguntas
        if p.rnf_sugerido is not None
        and p.entrevista_id in anteriores
        and p.status is StatusPergunta.RESPONDIDA
        and p.decisao_id not in adotadas
    ]


def voltaram_a_rascunho(transicoes: Iterable[Transicao]) -> list[str]:
    return [t.requisito for t in transicoes if t.evento in ("revisar", "restaurar")]


@dataclass(frozen=True)
class FonteRedigida:
    """O que vem dos conectores passa pelo redator antes de chegar ao prompt, ao workspace e ao log."""

    fonte: FonteConhecimento
    redator: Redator

    @property
    def nome(self) -> str:
        return self.fonte.nome

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        def redigir(texto: str) -> str:
            return self.redator.redigir(texto).texto if texto else texto

        return [
            ResultadoBusca(r.fonte, redigir(r.titulo), redigir(r.trecho), redigir(r.url), redigir(r.ref))
            for r in self.fonte.buscar(consulta, limite)
        ]


class LLMAuditado:
    """Repassa ao LLM e entrega o uso de cada chamada, com sucesso ou falha, a quem registra."""

    def __init__(self, llm: LLM, registrar: Callable[[UsoLLM, dict[str, object]], None]):
        self.info = llm.info
        self._llm = llm
        self._registrar = registrar

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        notificar(tarefa)
        inicio = time.monotonic()
        try:
            resposta = self._llm.gerar_json(tarefa, sistema, usuario, schema)
        except ErroLLM as e:
            uso = e.uso or UsoLLM(
                provedor=self.info.provedor,
                modelo=self.info.modelo,
                tarefa=tarefa,
                prompt_versao="",
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )
            detalhes: dict[str, object] = {"tarefa": tarefa, "sucesso": False, "erro": type(e).__name__}
            if isinstance(e, ErroProvedor) and e.status is not None:
                detalhes["status"] = e.status
            self._registrar(uso.model_copy(update={"sucesso": False}), detalhes)
            raise
        self._registrar(resposta.uso, {"tarefa": tarefa, "sucesso": True})
        return resposta


def _dados_pergunta(p: Pergunta) -> dict[str, object]:
    respondida_em = p.respondida_em.isoformat() if p.respondida_em else None
    return {
        "rodada": p.rodada,
        "titulo": p.titulo,
        "corpo": p.corpo,
        "natureza": p.natureza.value,
        "respondida_em": respondida_em,
    }


def por_chat(transcricoes: Iterable[Transcricao]) -> bool:
    return any(t.formato == "chat" for t in transcricoes)


def _ciclo(entrevista: Entrevista) -> dict[str, object]:
    return {"ciclo_de": entrevista.ciclo_de} if entrevista.ciclo_de else {}


def _alvo(entrevista: Entrevista) -> dict[str, object]:
    return {"skill": entrevista.skill_alvo.model_dump()} if entrevista.skill_alvo else {}


def _por_fonte(antes: Sequence[Pergunta], depois: Sequence[Pergunta]) -> list[Pergunta]:
    """Perguntas que a busca nas fontes acabou de resolver."""
    resolvidas = {p.id for p in antes if p.status is StatusPergunta.RESOLVIDA_POR_FONTE}
    return [p for p in depois if p.status is StatusPergunta.RESOLVIDA_POR_FONTE and p.id not in resolvidas]


@dataclass
class Estudio:
    raiz: Path
    llm: LLM
    renderizar: Renderizador
    conectores: Conectores
    dominio: str
    redator: Redator = field(default_factory=RedatorRegexBR)
    relogio: Callable[[], datetime] = field(default_factory=lambda: _agora)
    limite_upload: int = LIMITE_BYTES
    configuracao: ConfiguracaoStore | None = None
    llm_fixo: bool = False  # o LLM veio de quem montou o Estúdio, não da tela nem do ambiente
    prazo_conversa: timedelta = PRAZO_CONVERSA
    # Estado de processo, como a trava do workspace: some ao reiniciar, e a avaliação é refeita.
    _avaliacoes: dict[str, AvaliacaoAlteracao] = field(default_factory=dict, init=False, repr=False)
    _rascunhos: dict[tuple[str, str], datetime] = field(default_factory=dict, init=False, repr=False)
    _forcados: dict[tuple[str, str, str], datetime] = field(default_factory=dict, init=False, repr=False)
    _memoria: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @property
    def llm_escolhido(self) -> bool:
        """Quem montou o Estúdio com um LLM, ou sem `ConfiguracaoStore`, já o escolheu."""
        return self.llm_fixo or self.configuracao is None or self.configuracao.llm_escolhido()

    def __post_init__(self) -> None:
        """Domínio sem perfil, ou com perfil inválido, falha aqui, e não na primeira chamada ao LLM."""
        for tarefa in TAREFAS:
            carregar(tarefa, self.dominio)

    @classmethod
    def configurado(
        cls,
        raiz: Path,
        renderizar: Renderizador,
        *,
        dominio: str,
        llm: ConfiguracaoLLM | None = None,
        conectores: ConfiguracaoConectores | None = None,
        prazo_conversa: timedelta = PRAZO_CONVERSA,
    ) -> Estudio:
        """Monta LLM, fontes, rastreador e wiki pela configuração em `<raiz>/config/conexoes.json`, com os
        prompts do `dominio`.

        As variáveis `ESTUDIO_*` vencem o arquivo. Uma configuração passada aqui vence as duas.
        """
        store = ConfiguracaoStore(raiz)
        return cls(
            raiz,
            criar_llm(llm, store.tabela_precos()) if llm else store.montar_llm(),
            renderizar,
            montar_conectores(conectores) if conectores else store.montar_conectores(),
            dominio,
            configuracao=store,
            llm_fixo=llm is not None,
            prazo_conversa=prazo_conversa,
        )

    def recarregar_configuracao(self) -> None:
        """Remonta LLM e conectores depois de uma mudança na configuração. Chamadas em curso seguem com os antigos."""
        if self.configuracao is not None:
            # Monta os dois antes de trocar: se um falhar, nada muda e o Estúdio segue com a configuração anterior.
            llm, conectores = self.configuracao.montar_llm(), self.configuracao.montar_conectores()
            self.llm, self.conectores = llm, conectores

    # ---------- auditoria e custo ----------

    def auditoria(self, projeto_id: str) -> LogAuditoria:
        return log_do_projeto(self.workspace(projeto_id), self.relogio)

    def auditoria_global(self) -> LogAuditoria:
        """Login, logout, mudança de configuração e teste de conexão."""
        return log_global(self.raiz, self.relogio)

    def _custos(self, projeto_id: str) -> Custos:
        taxa = self.configuracao.taxa_usd_brl() if self.configuracao is not None else None
        return Custos(self.auditoria(projeto_id), taxa)

    def media_por_analise(self) -> MediaAnalise | None:
        """Custo médio de uma análise com o provedor em execução, somado da auditoria de todos os projetos."""
        eventos = (e for p in self.listar_projetos() for e in self.auditoria(p.id).eventos())
        return media_por_analise(eventos, self.llm.info.provedor)

    def custo_entrevista(self, projeto_id: str, entrevista_id: str) -> ResumoCusto:
        self.workspace(projeto_id).ler_entrevista(entrevista_id)
        return self._custos(projeto_id).resumo_entrevista(entrevista_id)

    def custo_projeto(self, projeto_id: str) -> ResumoCusto:
        return self._custos(projeto_id).resumo_projeto()

    def perguntas_e_respostas(self, projeto_id: str, entrevista_id: str) -> list[RespostaAuditada]:
        """Perguntas e respostas da entrevista reconstruídas só pelo log de auditoria."""
        eventos = self.auditoria(projeto_id).consultar(entrevista_id=entrevista_id)
        return perguntas_e_respostas(eventos, entrevista_id)

    def _registrar(
        self,
        ws: Workspace,
        usuario: Usuario,
        acao: str,
        *,
        entrevista_id: str | None = None,
        alvo: str | None = None,
        detalhes: dict[str, object] | None = None,
    ) -> EventoAuditoria:
        return log_do_projeto(ws, self.relogio).registrar(
            usuario.login, acao, projeto=ws.slug, entrevista_id=entrevista_id, alvo=alvo, detalhes=detalhes
        )

    def skills_da_entrevista(self, entrevista: Entrevista | None) -> SkillsEntrevista:
        """As skills com que a entrevista é conduzida. Sem entrevista, ou de antes da F3, vale o perfil da
        instalação."""
        if entrevista is None or entrevista.skills is None:
            return SkillsEntrevista(perfil=self.dominio)
        return entrevista.skills

    def temas_da_conversa(self, projeto_id: str, entrevista_id: str, c: Conversa) -> list[tuple[ItemChecklist, str]]:
        """F4: cada tema do checklist das skills da entrevista, com a situação dele na conversa."""
        ws = self.workspace(projeto_id)
        return situacao_dos_temas(c, self._temas(ws, ws.ler_entrevista(entrevista_id)))

    def _temas(self, ws: Workspace, entrevista: Entrevista) -> tuple[ItemChecklist, ...]:
        if roteiro := ROTEIROS.get(entrevista.tipo):
            return checklist_do_roteiro(roteiro)
        return checklist(self._dominio(ws, entrevista.id))

    def _dominio(self, ws: Workspace, entrevista_id: str) -> SelecaoSkills:
        try:
            entrevista = ws.ler_entrevista(entrevista_id)
        except NaoEncontrado:
            entrevista = None
        skills = self.skills_da_entrevista(entrevista)
        do_projeto = {s.id: s for s in self._skills_aceitas(ws)} if skills.conhecimento else {}
        return SelecaoSkills(skills.perfil, tuple(do_projeto.get(i, i) for i in skills.conhecimento))

    @staticmethod
    def _skills_aceitas(ws: Workspace) -> list[Skill]:
        with ws.exclusivo():  # o aceite pode estar gravando a versão nova
            return ler_skills_do_projeto(ws.dir_skills)

    def skills_para_escolher(self, projeto_id: str) -> list[Skill]:
        """As skills que uma entrevista do projeto pode escolher: as do app e as dele. No mesmo id vale a do projeto:
        o Estúdio pode ganhar depois uma skill com o nome que o projeto já usava."""
        do_app = {s.id: s for s in skills_disponiveis()}
        do_projeto = {s.id: s for s in self._skills_aceitas(self.workspace(projeto_id))}
        return list({**do_app, **do_projeto}.values())

    def _escolher_skills(self, projeto_id: str, ids: Sequence[str]) -> SkillsEntrevista:
        """Valida a escolha: skills que existem, sem repetição, no máximo um perfil (o padrão é o da instalação)."""
        if len(set(ids)) < len(ids):
            raise DominioInvalido(f"skill repetida na escolha: {list(ids)}")
        tipos = {s.id: s.tipo for s in self.skills_para_escolher(projeto_id)}
        if faltam := [i for i in ids if i not in tipos]:
            raise DominioInvalido(f"sem skill {faltam[0]!r}; skills: {', '.join(sorted(tipos))}")
        do_app = {"metodo": "método de condução", "roteiro": "roteiro de um tipo de entrevista"}
        if fixas := [i for i in ids if tipos[i] in do_app]:
            raise DominioInvalido(f"{fixas[0]} é {do_app[tipos[fixas[0]]]}: entra sozinho, sem escolha")
        perfis = [i for i in ids if tipos[i] == "perfil"]
        if len(perfis) > 1:
            raise DominioInvalido(f"escolha só um perfil por entrevista: {perfis}")
        return SkillsEntrevista(
            perfil=perfis[0] if perfis else self.dominio,
            conhecimento=[i for i in ids if tipos[i] == "conhecimento"],
        )

    def definir_skills(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, skills: Sequence[str]
    ) -> Entrevista:
        """Troca as skills da entrevista. Depois da análise a escolha trava: os artefatos já saíram dela."""
        _exigir(usuario, CRIAR)
        escolha = self._escolher_skills(projeto_id, skills)
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            if entrevista.status not in ANTES_DA_ANALISE:
                raise TransicaoInvalida(
                    f"{entrevista_id}: as skills travam depois da análise ({entrevista.status.value})"
                )
            antes = self.skills_da_entrevista(entrevista)
            nova = entrevista.model_copy(update={"skills": escolha})
            with ws.transacao(usuario, f"entrevista({entrevista_id}): skills {_rotulo_skills(escolha)}") as w:
                w.salvar_entrevista(nova)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.skills",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={"antes": antes.model_dump(), "depois": escolha.model_dump()},
                )
        return nova

    def _fontes(self) -> list[FonteConhecimento]:
        return [FonteRedigida(f, self.redator) for f in self.conectores.fontes]

    def _llm_auditado(self, usuario: Usuario, ws: Workspace, entrevista_id: str) -> LLM:
        log = log_do_projeto(ws, self.relogio)
        # Lido aqui, e não depois da resposta: o aceite de uma skill no meio da chamada trocaria a versão registrada.
        dominio = self._dominio(ws, entrevista_id)

        def registrar(uso: UsoLLM, detalhes: dict[str, object]) -> None:
            versao = carregar(uso.tarefa, dominio).versao if uso.tarefa in TAREFAS else ""
            log.registrar(
                usuario.login,
                ACAO_LLM,
                projeto=ws.slug,
                entrevista_id=entrevista_id,
                alvo=uso.tarefa,
                detalhes=detalhes,
                uso_llm=uso.model_copy(update={"prompt_versao": versao}),
            )

        return LLMAuditado(self.llm, registrar)

    def _registrar_resolvidas(
        self,
        w: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        antes: Sequence[Pergunta],
        depois: Sequence[Pergunta],
    ) -> None:
        for p in _por_fonte(antes, depois):
            self._registrar(
                w,
                usuario,
                ACAO_RESOLVER_FONTE,
                entrevista_id=entrevista_id,
                alvo=p.id,
                detalhes={
                    **_dados_pergunta(p),
                    "resposta": p.resposta,
                    "evidencia": p.evidencia,
                    "respondida_por": p.respondida_por,
                },
            )

    def _registrar_rodada(self, w: Workspace, usuario: Usuario, entrevista_id: str, rodada: Rodada) -> None:
        if rodada.perguntas:
            self._registrar(
                w,
                usuario,
                "questionamento.rodada",
                entrevista_id=entrevista_id,
                detalhes={"numero": rodada.numero, "perguntas": [p.id for p in rodada.perguntas]},
            )

    def _registrar_rascunho(
        self, w: Workspace, usuario: Usuario, p: Pergunta, fase: str, caracteres: int
    ) -> None:
        """Quando o rascunho ganha autor e no envio: o log não guarda cada versão digitada."""
        self._registrar(
            w,
            usuario,
            ACAO_RASCUNHO,
            entrevista_id=p.entrevista_id,
            alvo=p.id,
            detalhes={"fase": fase, "caracteres": caracteres},
        )

    def _registrar_substituida(
        self, w: Workspace, usuario: Usuario, entrevista_id: str, nova: Decisao
    ) -> None:
        self._registrar(
            w,
            usuario,
            "decisao.substituida",
            entrevista_id=entrevista_id,
            alvo=nova.substitui,
            detalhes={"nova": nova.id, "pergunta_id": nova.pergunta_id},
        )

    def _registrar_ignorados(
        self, w: Workspace, usuario: Usuario, entrevista_id: str, decisao: Decisao, requisitos: Sequence[str]
    ) -> None:
        for rid in requisitos:
            self._registrar(
                w,
                usuario,
                "requisito.rejeitado_ignorado",
                entrevista_id=entrevista_id,
                alvo=rid,
                detalhes={"pergunta_id": decisao.pergunta_id, "decisao_id": decisao.id},
            )

    def _registrar_transicoes(
        self,
        w: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        transicoes: Sequence[Transicao],
    ) -> None:
        for t in transicoes:
            self._registrar(
                w,
                usuario,
                ACAO_DA_TRANSICAO[t.evento],
                entrevista_id=entrevista_id,
                alvo=t.requisito,
                detalhes={
                    "evento": t.evento,
                    "de": t.de.value,
                    "para": t.para.value,
                    "decisao_id": t.decisao,
                },
            )

    def _devolver_donas_aceitas(
        self,
        w: Workspace,
        usuario: Usuario,
        origem: str,
        mudaram: Sequence[str],
        papeis: frozenset[Papel] | None = None,
    ) -> None:
        """O aceite vale para a situação de cada requisito: a dona aceita de um requisito que uma decisão revisou,
        revogou ou restaurou volta a `entendimento_confirmado`, para um novo aceite. A própria `origem` segue o evento
        `alterar_resposta`."""
        if not mudaram:
            return
        origens = self._origens(w)
        por_dona: dict[str, list[str]] = {}
        for rid in mudaram:
            dona = entrevista_dona(w.ler_requisito(rid), *origens)
            if dona is not None and dona != origem:
                por_dona.setdefault(dona, []).append(rid)
        for dona, ids in por_dona.items():
            entrevista = w.ler_entrevista(dona)
            if entrevista.status is not StatusEntrevista.ACEITA:
                continue
            novo = maquina(entrevista).disparar(entrevista.status, "requisito_revisado", papeis or usuario.papeis)
            w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
            self._registrar(
                w,
                usuario,
                "entrevista.requisito_revisado",
                entrevista_id=dona,
                alvo=dona,
                detalhes={
                    "de": entrevista.status.value,
                    "para": novo.value,
                    "requisitos": ids,
                    "origem": origem,
                },
            )

    def _registrar_impacto(
        self,
        ws: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        origem: str,
        impacto: Impacto,
        contexto: str,
        *,
        avaliacao: str | None = None,
        previsao: Cascata | None = None,
    ) -> None:
        detalhes: dict[str, object] = {
            "contexto": contexto,
            "veredictos": [v.model_dump(mode="json") for v in impacto.veredictos],
            "sem_veredicto": impacto.sem_veredicto,
            "ignorados": impacto.ignorados,
            "novas": [n.titulo for n in impacto.novas],
        }
        if avaliacao:
            detalhes["avaliacao"] = avaliacao
        if previsao:
            detalhes["previsao"] = {
                "reabrir": sorted(previsao.reabertas),
                "suspender": previsao.suspensas,
                "manter": previsao.mantidas,
                "retomar": previsao.retomadas,
            }
        self._registrar(
            ws, usuario, ACAO_IMPACTO, entrevista_id=entrevista_id, alvo=origem, detalhes=detalhes
        )

    def _registrar_cascata(
        self, w: Workspace, usuario: Usuario, entrevista_id: str, cascata: Cascata, novas: Sequence[Pergunta]
    ) -> None:
        por_id = {p.id: p for p in cascata.perguntas}
        for pid, justificativa in cascata.reabertas.items():
            p = por_id[pid]
            self._registrar(
                w,
                usuario,
                ACAO_REABERTA,
                entrevista_id=entrevista_id,
                alvo=pid,
                detalhes={
                    **_dados_pergunta(p),
                    "origem": p.reaberta_por,
                    "justificativa": justificativa,
                    "resposta_anterior": p.historico[-1].resposta,
                    "decisao_revogada": p.historico[-1].decisao_id,
                    "motivo": p.historico[-1].motivo,
                },
            )
        for pid in cascata.suspensas:
            p = por_id[pid]
            aguarda = [d for d in p.depende_de if d in por_id and trava(por_id[d])]
            self._registrar(
                w,
                usuario,
                "pergunta.suspensa",
                entrevista_id=entrevista_id,
                alvo=pid,
                detalhes={"origem": p.reaberta_por, "aguarda": aguarda, "resposta": p.resposta},
            )
        for pid in cascata.retomadas:
            self._registrar(
                w,
                usuario,
                "pergunta.retomada",
                entrevista_id=entrevista_id,
                alvo=pid,
                detalhes={"status": por_id[pid].status.value, "resposta": por_id[pid].resposta},
            )
        for n in novas:
            self._registrar(
                w,
                usuario,
                "pergunta.nova",
                entrevista_id=entrevista_id,
                alvo=n.id,
                detalhes={**_dados_pergunta(n), "depende_de": n.depende_de, "afeta": n.afeta},
            )

    def _projetos(self) -> list[str]:
        raiz = self.raiz / "workspaces"
        nomes = sorted(p.name for p in raiz.iterdir() if (p / ".git").is_dir()) if raiz.is_dir() else []
        return [n for n in nomes if SLUG.match(n)]

    def listar_projetos(self) -> list[Projeto]:
        return [self.workspace(n).ler_projeto() for n in self._projetos()]

    @property
    def pendentes(self) -> Pendentes:
        return Pendentes(self.raiz / "rascunhos")

    def workspace(self, projeto_id: str) -> Workspace:
        ws = Workspace(self.raiz / "workspaces", projeto_id)
        if not ws.existe():
            raise NaoEncontrado(f"projeto inexistente: {projeto_id}")
        return ws

    # ---------- projeto e entrevista ----------

    def criar_projeto(
        self, usuario: Usuario, *, nome: str, descricao: str, segmento: Segmento, produtos: list[str]
    ) -> Projeto:
        _exigir(usuario, CRIAR)
        if not self.llm_escolhido:
            raise LLMNaoEscolhido("conecte o modelo de linguagem em Configurações antes de criar o projeto")
        projeto = Projeto(
            id=slug(nome),
            nome=nome,
            descricao=descricao,
            segmento=segmento,
            produtos=produtos,
            criado_por=usuario.login,
            criado_em=self.relogio(),
        )
        ws = Workspace(self.raiz / "workspaces", projeto.id)
        ws.criar(
            projeto,
            usuario,
            lambda w: self._registrar(
                w,
                usuario,
                "projeto.criar",
                alvo=projeto.id,
                detalhes={"nome": nome, "segmento": projeto.segmento.value, "produtos": produtos},
            ),
        )
        self._alinhar(ws, self.repositorio(), usuario)
        return projeto

    def criar_entrevista(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        titulo: str,
        area: str,
        entrevistados: Sequence[str | Entrevistado],
        produto: str,
        segmento: Segmento,
        data: str,
        ciclo_de: str | None = None,
        skills: Sequence[str] = (),
        tipo: TipoEntrevista = TipoEntrevista.NEGOCIO,
        skill_alvo: IdentidadeSkill | None = None,
    ) -> Entrevista:
        _exigir(usuario, CRIAR)
        escolha = self._escolher_skills(projeto_id, skills)
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            if ciclo_de is not None:
                self._anterior_do_ciclo(ws, usuario, ciclo_de)
            entrevista = Entrevista(
                id=ws.proximo_id("ENT"),
                titulo=titulo,
                area=area,
                entrevistados=list(entrevistados),
                criada_por=usuario.login,
                criada_em=self.relogio(),
                produto=produto,
                segmento=segmento,
                data=data,
                status=StatusEntrevista.CRIADA,
                transcricoes=[],
                ciclo_de=ciclo_de,
                skills=escolha,
                tipo=tipo,
                skill_alvo=skill_alvo,
            )
            with ws.transacao(usuario, f"entrevista({entrevista.id}): cria '{titulo}' com {area}") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.criar",
                    entrevista_id=entrevista.id,
                    alvo=entrevista.id,
                    detalhes={
                        "titulo": titulo,
                        "area": area,
                        "produto": produto,
                        "segmento": entrevista.segmento.value,
                        "data": data,
                        "entrevistados": len(entrevista.entrevistados),
                        "skills": escolha.model_dump(),
                        "tipo": tipo.value,
                        **_alvo(entrevista),
                        **_ciclo(entrevista),
                    },
                )
        return entrevista

    @staticmethod
    def _anterior_do_ciclo(ws: Workspace, usuario: Usuario, entrevista_id: str) -> Entrevista:
        anterior = ws.ler_entrevista(entrevista_id)
        maquina(anterior).disparar(anterior.status, "novo_ciclo", usuario.papeis)
        if seguinte := ciclo_seguinte(anterior.id, ws.listar_entrevistas()):
            raise TransicaoInvalida(
                f"{anterior.id} já tem o ciclo {seguinte}: cada entrevista tem um ciclo seguinte só"
            )
        return anterior

    # ---------- transcrições ----------

    def carregar_transcricoes(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, arquivos: Sequence[Arquivo]
    ) -> list[Transcricao]:
        """Valida, normaliza e redige PII antes de gravar. O original fica em `raw/`, fora do Git."""
        if not arquivos:
            raise ValueError("nenhum arquivo enviado")
        ws = self.workspace(projeto_id)
        maquina(ws.ler_entrevista(entrevista_id)).disparar(ws.ler_entrevista(entrevista_id).status, "carregar_transcricao", usuario.papeis)
        if por_chat(ws.listar_transcricoes(entrevista_id)):
            raise TransicaoInvalida(
                f"{entrevista_id} é uma entrevista por chat: a conversa é a transcrição dela, e ela não recebe "
                "transcrição carregada"
            )
        lidos = [(a, ler(a.nome, a.conteudo, self.limite_upload)) for a in arquivos]
        with ws.exclusivo():
            numerar = Numerador(ws.proximo_id)
            transcricoes = []
            for arquivo, lido in lidos:
                segmentos, remocoes = redigir_segmentos(lido.segmentos, self.redator)
                nome = self.redator.redigir(re.split(r"[\\/]", arquivo.nome)[-1])
                transcricoes.append(
                    Transcricao(
                        id=numerar("TRN"),
                        entrevista_id=entrevista_id,
                        nome_arquivo=nome.texto,
                        formato=lido.formato,
                        segmentos=segmentos,
                        pii_removidas=sum((remocoes + nome.remocoes).values()),
                        carregada_por=usuario.login,
                        carregada_em=self.relogio(),
                    )
                )
            total = sum(t.pii_removidas for t in transcricoes)
            mensagem = f"transcricoes({entrevista_id}): carrega {', '.join(t.id for t in transcricoes)} ({total} PII removidas)"
            with ws.transacao(usuario, mensagem) as w:
                entrevista = w.ler_entrevista(entrevista_id)
                novo = maquina(entrevista).disparar(entrevista.status, "carregar_transcricao", usuario.papeis)
                for t, (arquivo, _) in zip(transcricoes, lidos, strict=True):
                    w.salvar_transcricao(t)
                    self._registrar(
                        w,
                        usuario,
                        "transcricao.carregar",
                        entrevista_id=entrevista_id,
                        alvo=t.id,
                        detalhes={
                            "arquivo": t.nome_arquivo,
                            "formato": t.formato,
                            "bytes": len(arquivo.conteudo),
                            "segmentos": len(t.segmentos),
                            "pii_removidas": t.pii_removidas,
                        },
                    )
                ids = [*entrevista.transcricoes, *(t.id for t in transcricoes)]
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo, "transcricoes": ids}))
        for t, (arquivo, _) in zip(transcricoes, lidos, strict=True):
            destino = self.raiz / "raw" / projeto_id / entrevista_id / f"{t.id}.{t.formato}"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(arquivo.conteudo)
        return transcricoes

    @property
    def conversas(self) -> Conversas:
        return Conversas(self.raiz / "conversas", self.relogio)

    def _conversa(self, ws: Workspace, entrevista_id: str) -> Conversa:
        turnos = self.conversas.ler(ws, entrevista_id)
        try:
            return conversa_de(turnos)
        except TurnoForaDeOrdem as e:
            raise ConversaIlegivel(f"a conversa de {entrevista_id} tem turno fora de ordem: {e}") from e

    def conversa(self, projeto_id: str, entrevista_id: str) -> Conversa:
        return self._conversa(self.workspace(projeto_id), entrevista_id)

    def versao_registrada(self, projeto_id: str, entrevista_id: str) -> str:
        return self.conversas.versao(self.workspace(projeto_id), entrevista_id)

    def _turno(
        self,
        ws: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        turno: Turno,
        base: Conversa | None = None,
        versao: str | None = None,
    ) -> Conversa:
        with ws.exclusivo():
            atual = self._conversa(ws, entrevista_id)
            if base is not None and atual.turnos != base.turnos:
                raise TurnoForaDeOrdem(
                    f"a conversa de {entrevista_id} mudou enquanto o entrevistador respondia: a resposta foi "
                    "descartada"
                )
            exigir_versao(atual, versao)
            c = aplicar(atual, turno, usuario.papeis)
            self.conversas.acrescentar(ws, usuario.login, entrevista_id, turno)
        return c

    def _redigir(self, texto: str) -> Redacao:
        redacao = self.redator.redigir(texto.strip())
        if not redacao.texto:
            raise ValueError("escreva a mensagem antes de enviar")
        return redacao

    def iniciar_conversa(
        self,
        usuario: Usuario,
        projeto_id: str,
        intencao: str,
        *,
        ciclo_de: str | None = None,
        skills: Sequence[str] = (),
    ) -> Entrevista:
        _exigir(usuario, CRIAR)
        escolha = self._escolher_skills(projeto_id, skills)
        abertura = self._abertura(usuario, intencao)
        ws = self.workspace(projeto_id)
        projeto = ws.ler_projeto()
        with ws.exclusivo():
            semente = (
                self._anterior_do_ciclo(ws, usuario, ciclo_de).model_dump(
                    include={"titulo", "area", "produto", "segmento"}
                )
                if ciclo_de is not None
                else {
                    "titulo": "Entrevista por chat",
                    "area": projeto.nome,
                    "produto": projeto.produtos[0] if projeto.produtos else "não informado",
                    "segmento": projeto.segmento,
                }
            )
            entrevista = Entrevista(
                id=ws.proximo_id("ENT"),
                **semente,
                entrevistados=[Entrevistado(nome=usuario.nome)],
                criada_por=usuario.login,
                criada_em=self.relogio(),
                data=self.relogio().date().isoformat(),
                status=StatusEntrevista.CRIADA,
                transcricoes=[],
                ciclo_de=ciclo_de,
                skills=escolha,
            )
            return self._abrir(ws, usuario, entrevista, abertura, nova=True)

    def abrir_conversa(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, intencao: str
    ) -> Entrevista:
        _exigir(usuario, CRIAR)
        abertura = self._abertura(usuario, intencao)
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            return self._abrir(ws, usuario, ws.ler_entrevista(entrevista_id), abertura, nova=False)

    def _abertura(self, usuario: Usuario, intencao: str) -> TurnoAbertura:
        redacao = self._redigir(intencao)
        return TurnoAbertura(
            ts=self.relogio(),
            por=usuario.login,
            nome=usuario.nome,
            texto=redacao.texto,
            pii_removidas=redacao.total,
        )

    def _abrir(
        self, ws: Workspace, usuario: Usuario, entrevista: Entrevista, abertura: TurnoAbertura, *, nova: bool
    ) -> Entrevista:
        novo = maquina(entrevista).disparar(entrevista.status, "conversar", usuario.papeis)
        if self.conversas.existe(ws, entrevista.id):
            log.warning("conversa órfã de %s/%s apagada antes de abrir outra", ws.slug, entrevista.id)
            self.conversas.apagar(ws, SISTEMA.login, entrevista.id, motivo="órfã: a entrevista estava criada")
        aplicar(self._conversa(ws, entrevista.id), abertura, usuario.papeis)
        entrevista = entrevista.model_copy(update={"status": novo})
        with ws.transacao(usuario, f"entrevista({entrevista.id}): abre a conversa com o entrevistador") as w:
            w.salvar_entrevista(entrevista)
            self._registrar(
                w,
                usuario,
                "entrevista.conversar",
                entrevista_id=entrevista.id,
                alvo=entrevista.id,
                detalhes={
                    "nova": nova,
                    **({"skills": entrevista.skills.model_dump()} if nova and entrevista.skills else {}),
                    **_ciclo(entrevista),
                },
            )
        self._turno(ws, usuario, entrevista.id, abertura)
        if entrevista.tipo is not TipoEntrevista.NEGOCIO:
            # Título, área e produto já vêm da criação: o enquadramento é o da entrevista, sem pedir ao modelo.
            enquadramento = Enquadramento.model_validate(
                entrevista.model_dump(include={"titulo", "area", "produto", "segmento"})
            )
            self._turno(ws, usuario, entrevista.id, TurnoProposta(ts=self.relogio(), enquadramento=enquadramento))
            self._turno(
                ws,
                usuario,
                entrevista.id,
                TurnoEnquadramento(ts=self.relogio(), por=usuario.login, enquadramento=enquadramento),
            )
        return entrevista

    def confirmar_enquadramento(
        self,
        usuario: Usuario,
        projeto_id: str,
        entrevista_id: str,
        enquadramento: Enquadramento,
        versao: str | None = None,
    ) -> Entrevista:
        enquadramento = Enquadramento.model_validate(
            {
                **enquadramento.model_dump(),
                **{c: self._redigir(getattr(enquadramento, c)).texto for c in ("titulo", "area", "produto")},
            }
        )
        ws = self.workspace(projeto_id)
        turno = TurnoEnquadramento(ts=self.relogio(), por=usuario.login, enquadramento=enquadramento)
        with ws.exclusivo():
            atual = self._conversa(ws, entrevista_id)
            exigir_versao(atual, versao)
            aplicar(atual, turno, usuario.papeis)
            entrevista = ws.ler_entrevista(entrevista_id).model_copy(
                update=enquadramento.model_dump(include={"titulo", "area", "produto", "segmento"})
            )
            with ws.transacao(usuario, f"entrevista({entrevista_id}): enquadra '{entrevista.titulo}'") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.enquadrar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes=enquadramento.model_dump(mode="json"),
                )
            self._turno(ws, usuario, entrevista_id, turno)
        return entrevista

    def falar(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, texto: str, versao: str | None = None
    ) -> Conversa:
        redacao = self._redigir(texto)
        turno = TurnoFala(
            ts=self.relogio(),
            por=usuario.login,
            nome=usuario.nome,
            texto=redacao.texto,
            pii_removidas=redacao.total,
        )
        return self._turno(self.workspace(projeto_id), usuario, entrevista_id, turno, versao=versao)

    def responder_conversa(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, versao: str | None = None
    ) -> Turno | None:
        ws = self.workspace(projeto_id)
        c = self.conversa(projeto_id, entrevista_id)
        exigir_versao(c, versao)
        if not c.aguardando:
            return None
        llm = self._llm_auditado(usuario, ws, entrevista_id)
        entrevista = ws.ler_entrevista(entrevista_id)
        vigentes = self._vigentes(ws, entrevista)
        turno: Turno
        if c.status is StatusConversa.ENQUADRANDO:
            proposta = enquadrar(
                llm,
                c,
                ws.ler_projeto(),
                entrevista,
                dominio=self._dominio(ws, entrevista_id),
                vigentes=vigentes,
            )
            turno = TurnoProposta(ts=self.relogio(), enquadramento=proposta)
        else:
            dominio = self._dominio(ws, entrevista_id)
            projeto = ws.ler_projeto()
            match entrevista:
                case Entrevista(tipo=TipoEntrevista.FUNDACAO):
                    s = entrevistar_fundacao(llm, c, projeto, dominio=dominio, verdades=ws.verdades_vigentes())
                case Entrevista(skill_alvo=IdentidadeSkill() as alvo):
                    vigente = self._skill_vigente(ws, entrevista)
                    s = entrevistar_skill(llm, c, projeto, dominio=dominio, alvo=alvo, vigente=vigente)
                case _:
                    s = entrevistar(llm, c, projeto, dominio=dominio, vigentes=vigentes)

            def redigir(texto: str) -> str:  # vai à transcrição: o LLM pode ecoar PII
                return self.redator.redigir(texto).texto

            turno = TurnoPergunta.com_rodada(
                self.relogio(),
                redigir(s.pergunta),
                [
                    i.model_copy(
                        update={"titulo": redigir(i.titulo), "corpo": redigir(i.corpo), "recomendacao": redigir(i.recomendacao)}
                    )
                    for i in s.rodada
                ],
                levantado=s.levantado,
                cobertura=cobertura_somada(c, s),
                propoe_encerrar=s.basta,
                ilustrar=s.ilustrar,
            )
        self._turno(ws, usuario, entrevista_id, turno, base=c)
        return turno

    def ilustrar_conversa(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, versao: str | None = None
    ) -> TurnoIlustracao:
        _exigir(usuario, CRIAR)
        ws = self.workspace(projeto_id)
        c = self.conversa(projeto_id, entrevista_id)
        exigir_versao(c, versao)
        exigir_ilustravel(c)
        s = ilustrar(
            self._llm_auditado(usuario, ws, entrevista_id),
            c,
            ws.ler_projeto(),
            self.renderizar,
            dominio=self._dominio(ws, entrevista_id),
        )
        turno = TurnoIlustracao(ts=self.relogio(), legenda=s.legenda, diagrama=s.diagrama)
        self._turno(ws, usuario, entrevista_id, turno, base=c)
        return turno

    def conversas_em_andamento(self, projeto_id: str) -> list[ConversaEmAndamento | ConversaSemLeitura]:
        ws = self.workspace(projeto_id)
        andamento: list[ConversaEmAndamento | ConversaSemLeitura] = []
        for e in ws.listar_entrevistas():
            if e.status is not StatusEntrevista.EM_ENTREVISTA:
                continue
            try:
                c = self._conversa(ws, e.id)
            except ConversaIlegivel as erro:
                log.warning("conversa de %s/%s ilegível: %s", projeto_id, e.id, erro)
                andamento.append(ConversaSemLeitura(e, str(erro)))
                continue
            fim = expira_em(c, e, self.prazo_conversa)
            andamento.append(ConversaEmAndamento(e, c.status, len(c.turnos), c.ultima_atividade, fim))
        return andamento

    def expirar_conversas(self, ocupado: Ocupado = _livre) -> list[Expirada]:
        agora = self.relogio()
        expiradas = []
        for projeto_id in self._projetos():
            try:
                andamento = self.conversas_em_andamento(projeto_id)
            except Exception:
                log.exception("a expiração pulou o projeto %s, que não pôde ser lido", projeto_id)
                continue
            for a in andamento:
                if not isinstance(a, ConversaEmAndamento) or a.expira_em is None or a.expira_em > agora:
                    continue
                try:
                    if self._expirar(projeto_id, a.entrevista.id, agora, ocupado):
                        expiradas.append(Expirada(projeto_id, a.entrevista.id))
                except Exception:
                    log.exception("a conversa de %s/%s não expirou", projeto_id, a.entrevista.id)
        return expiradas

    def _expirar(self, projeto_id: str, entrevista_id: str, agora: datetime, ocupado: Ocupado) -> bool:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            if ocupado(projeto_id, entrevista_id):
                return False
            c = self._conversa(ws, entrevista_id)
            entrevista = ws.ler_entrevista(entrevista_id)
            fim = expira_em(c, entrevista, self.prazo_conversa)
            if fim is None or fim > agora or entrevista.status is not StatusEntrevista.EM_ENTREVISTA:
                return False
            novo = maquina(entrevista).disparar(entrevista.status, "expirar_conversa", SISTEMA.papeis)
            self.conversas.apagar(ws, SISTEMA.login, entrevista_id, motivo="expirou")
            with ws.transacao(
                SISTEMA, f"entrevista({entrevista_id}): a conversa expirou sem chegar ao fim"
            ) as w:
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                self._registrar(
                    w,
                    SISTEMA,
                    "entrevista.conversa_expirada",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "turnos": len(c.turnos),
                        "ultima_atividade": c.ultima_atividade,
                        "prazo_dias": self.prazo_conversa.days,
                    },
                )
        return True

    def descartar_conversa(
        self,
        usuario: Usuario,
        projeto_id: str,
        entrevista_id: str,
        motivo: str,
        ocupado: Ocupado = _livre,
        versao: str | None = None,
    ) -> Entrevista:
        motivo = self._redigir(motivo).texto
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, "descartar_conversa", usuario.papeis)
            if ocupado(projeto_id, entrevista_id):
                raise TransicaoInvalida(
                    "Há uma tarefa do projeto ou uma resposta do entrevistador em andamento nesta conversa. "
                    "Descarte quando terminar."
                )
            if versao is not None and versao != self.conversas.versao(ws, entrevista_id):
                raise TurnoForaDeOrdem(
                    "a conversa mudou desde que a página foi aberta: nada foi apagado. Recarregue a página "
                    "para ver a conversa atual"
                )
            self.conversas.apagar(ws, usuario.login, entrevista_id, motivo=motivo)
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"entrevista({entrevista_id}): descarta a conversa") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.conversa_descartada",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={"motivo": motivo},
                )
        return entrevista

    # ---------- análise ----------

    def analisar_entrevista(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Analise:
        return self._analisar(usuario, self.workspace(projeto_id), entrevista_id, "analisar")

    def encerrar_conversa(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, versao: str | None = None
    ) -> Conversa:
        turno = TurnoEncerramento(ts=self.relogio(), por=usuario.login)
        return self._turno(self.workspace(projeto_id), usuario, entrevista_id, turno, versao=versao)

    def analisar_conversa(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Analise:
        ws = self.workspace(projeto_id)
        entrevista = ws.ler_entrevista(entrevista_id)
        maquina(entrevista).disparar(entrevista.status, "analisar_conversa", usuario.papeis)
        trn = self._transcricao_da_conversa_encerrada(ws, usuario, entrevista_id)
        return self._analisar(usuario, ws, entrevista_id, "analisar_conversa", trn)

    def _transcricao_da_conversa_encerrada(self, ws: Workspace, usuario: Usuario, entrevista_id: str) -> Transcricao:
        with ws.exclusivo():
            integridade = self.auditoria(ws.slug).verificar_integridade()
            if not integridade.ok:
                raise CadeiaQuebrada(
                    f"a auditoria do projeto tem a cadeia quebrada na linha {integridade.primeira_quebrada} "
                    f"({integridade.motivo}): a conversa de {entrevista_id} não é analisada"
                )
            c = self._conversa(ws, entrevista_id)
            if c.status is not StatusConversa.SUFICIENTE:
                raise TransicaoInvalida(
                    "a conversa ainda não terminou: a análise começa quando você concorda em encerrar"
                )
            return transcricao_da_conversa(c, ws.proximo_id("TRN"), entrevista_id, usuario.login, self.relogio())

    def _com_transcricoes(
        self, w: Workspace, usuario: Usuario, entrevista: Entrevista, novas: Sequence[Transcricao]
    ) -> Entrevista:
        nomes = {e.nome for e in entrevista.entrevistados}
        falantes = [
            f
            for f in dict.fromkeys(s.falante for t in novas for s in t.segmentos if not s.contexto)
            if f and f not in nomes
        ]  # o entrevistador do chat não é entrevistado
        for t in novas:
            if w.proximo_id("TRN") != t.id:
                raise ProjetoMudou(f"{t.id} foi usado por outra operação durante a análise; nada foi gravado")
            w.salvar_transcricao(t)
            self._registrar(
                w,
                usuario,
                "transcricao.carregar",
                entrevista_id=entrevista.id,
                alvo=t.id,
                detalhes={
                    "formato": t.formato,
                    "segmentos": len(t.segmentos),
                    "pii_removidas": t.pii_removidas,
                },
            )
        return entrevista.model_copy(
            update={
                "transcricoes": [*entrevista.transcricoes, *(t.id for t in novas)],
                "entrevistados": [*entrevista.entrevistados, *(Entrevistado(nome=f) for f in falantes)],
            }
        )

    def _analisar(
        self,
        usuario: Usuario,
        ws: Workspace,
        entrevista_id: str,
        evento: str,
        da_conversa: Transcricao | None = None,
    ) -> Analise:
        entrevista = ws.ler_entrevista(entrevista_id)
        maquina(entrevista).disparar(entrevista.status, evento, usuario.papeis)
        novas = [da_conversa] if da_conversa else []
        # Só decisão de pergunta desta entrevista sustenta requisito sem fonte: todo requisito novo é dela.
        perguntas = {p.id for p in ws.listar_perguntas(entrevista_id)}
        vigentes = self._vigentes(ws, entrevista)
        bruto = executar_tarefas(
            entrevista,
            [*ws.listar_transcricoes(entrevista_id), *novas],
            self._llm_auditado(usuario, ws, entrevista_id),
            dominio=self._dominio(ws, entrevista_id),
            decisoes_validas=frozenset(d.id for d in ws.listar_decisoes() if d.pergunta_id in perguntas),
            requisitos_vigentes=vigentes,
            verdades=ws.verdades_vigentes(),
            rnf_vigentes=[
                r
                for r in self._vigentes(ws, entrevista, NAO_REJEITADOS)
                if r.tipo is TipoRequisito.NAO_FUNCIONAL
            ],
            recusadas=recusadas_da_cadeia(
                entrevista, ws.listar_entrevistas(), ws.listar_perguntas(), ws.listar_requisitos()
            ),
        )
        notificar("gravar")
        with ws.exclusivo():
            existentes = ws.listar_requisitos()
            velhos_req, velhos_diag = substituidos_na_reanalise(entrevista, existentes, ws.listar_diagramas())
            analise = consolidar(
                bruto,
                proximo_id=ws.proximo_id,
                renderizar=self.renderizar,
                existentes=[q for q in existentes if q.id not in velhos_req],
            )
            r = analise.resultado
            diagramas: list[Diagrama] = [*r.processos, *r.sequencias, *r.workflows, *r.jornadas]
            mensagem = (
                f"analisar({entrevista_id}): {len(r.requisitos)} requisitos, {len(diagramas)} diagramas, "
                f"{len(r.perguntas)} perguntas, {len(bruto.descartes)} descartes ({self.llm.info.provedor}/"
                f"{self.llm.info.modelo})"
            )
            if velhos_req or velhos_diag:
                mensagem += f"; substitui {', '.join(sorted(velhos_req | velhos_diag))}"
            if da_conversa:
                mensagem += f"; a conversa vira {da_conversa.id}"
            with ws.transacao(usuario, mensagem) as w:
                entrevista = w.ler_entrevista(entrevista_id)
                novo = maquina(entrevista).disparar(entrevista.status, evento, usuario.papeis)
                entrevista = self._com_transcricoes(w, usuario, entrevista, novas)
                for velho in velhos_req:
                    w.remover_requisito(velho)
                for velho in velhos_diag:
                    w.remover_diagrama(velho)
                for anterior in w.listar_perguntas(entrevista_id):
                    if (
                        anterior.status is StatusPergunta.ABERTA
                    ):  # reanálise: a nova árvore substitui a antiga
                        w.salvar_pergunta(anterior.model_copy(update={"status": StatusPergunta.DESCARTADA}))
                for requisito in r.requisitos:
                    w.salvar_requisito(requisito)
                for d in diagramas:
                    w.salvar_diagrama(d, analise.artefatos[d.id])
                for p in r.perguntas:
                    w.salvar_pergunta(p)
                w.atualizar_glossario(r.glossario)
                w.salvar_analise(entrevista_id, analise.relatorio_md)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                self._registrar(
                    w,
                    usuario,
                    "entrevista.analisar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "provedor": self.llm.info.provedor,
                        "modelo": self.llm.info.modelo,
                        "requisitos": dict(Counter(q.id.split("-")[0] for q in r.requisitos)),
                        "rnf_por_categoria": dict(
                            Counter(
                                q.categoria_rnf.value for q in r.requisitos if q.categoria_rnf is not None
                            )
                        ),
                        "diagramas": {
                            "processos": len(r.processos),
                            "sequencias": len(r.sequencias),
                            "workflows": len(r.workflows),
                            "jornadas": len(r.jornadas),
                        },
                        "perguntas": len(da_area(r.perguntas)),
                        "lacunas_tecnicas": len(r.perguntas) - len(da_area(r.perguntas)),
                        "glossario": len(r.glossario),
                        "descartes": len(bruto.descartes),
                        "correcoes_de_fonte": len(bruto.correcoes),
                        "falhas_de_tarefa": [f.tarefa for f in bruto.falhas],
                        "substituidos": sorted(velhos_req | velhos_diag),
                    },
                )
        return analise

    # ---------- questionamento ----------

    def _salvar_rodada(self, w: Workspace, entrevista: Entrevista, rodada: Rodada, usuario: Usuario) -> None:
        if rodada.perguntas:
            md = questionario_md(rodada, entrevista, de=usuario.nome, para=entrevista.area)
            w.salvar_questionario(entrevista.id, rodada.numero, md)

    def iniciar_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Rodada:
        ws = self.workspace(projeto_id)
        maquina(ws.ler_entrevista(entrevista_id)).disparar(ws.ler_entrevista(entrevista_id).status, "iniciar_questionamento", usuario.papeis)
        antes = ws.listar_perguntas(entrevista_id)
        perguntas = resolver_fatos(
            antes,
            self._fontes(),
            self._llm_auditado(usuario, ws, entrevista_id),
            dominio=self._dominio(ws, entrevista_id),
            agora=self.relogio(),
        )
        rodada, perguntas = nova_rodada(perguntas)
        por_fonte = sum(p.status is StatusPergunta.RESOLVIDA_POR_FONTE for p in perguntas)
        mensagem = (
            f"questionar({entrevista_id}): rodada {rodada.numero} com {len(rodada.perguntas)} perguntas, "
            f"{por_fonte} fatos resolvidos por fonte"
        )
        notificar("gravar")
        with ws.transacao(usuario, mensagem) as w:
            entrevista = w.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, "iniciar_questionamento", usuario.papeis)
            entrevista = entrevista.model_copy(update={"status": novo})
            for p in perguntas:
                w.salvar_pergunta(p)
            self._salvar_rodada(w, entrevista, rodada, usuario)
            w.salvar_entrevista(entrevista)
            self._registrar(
                w,
                usuario,
                "questionamento.iniciar",
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={
                    "rodada": rodada.numero,
                    "perguntas": len(rodada.perguntas),
                    "fatos_resolvidos": por_fonte,
                },
            )
            self._registrar_resolvidas(w, usuario, entrevista_id, antes, perguntas)
            self._registrar_rodada(w, usuario, entrevista_id, rodada)
        return rodada

    def responder_perguntas(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, respostas: Mapping[str, str]
    ) -> Rodada | None:
        """Responde perguntas da fronteira. Fechada a rodada atual, abre a próxima (ou None, se não houver)."""
        _exigir(usuario, RESPONDER)
        if not respostas:
            raise ValueError("nenhuma resposta enviada")
        # Texto livre do usuário: redigido uma vez, aqui, antes de virar pergunta, decisão, evento ou prompt.
        respostas = {pid: self.redator.redigir(texto).texto for pid, texto in respostas.items()}
        ws = self.workspace(projeto_id)
        with _fase_longa(ws) as travar_se_inalterado:
            entrevista = ws.ler_entrevista(entrevista_id)
            if entrevista.status is not StatusEntrevista.EM_QUESTIONAMENTO:
                raise TransicaoInvalida(
                    f"{entrevista_id} não está em questionamento ({entrevista.status.value})"
                )
            perguntas = {p.id: p for p in ws.listar_perguntas(entrevista_id)}
            llm = self._llm_auditado(usuario, ws, entrevista_id)
            fora = sorted(set(respostas) - {p.id for p in fronteira(list(perguntas.values()))})
            if fora:
                raise ValueError(f"perguntas fora da fronteira ou inexistentes: {fora}")

            numerar = Numerador(ws.proximo_id)
            decisoes = []
            itens: dict[str, Requisito | Diagrama] = {}
            termos: list[TermoGlossario] = []
            transicoes: list[Transicao] = []
            ignorados: dict[str, list[str]] = {}
            vistas = {pid: self.pendentes.aplicar(projeto_id, perguntas[pid]) for pid in respostas}
            com_rascunho = {pid: p.rascunho for pid, p in vistas.items() if p.rascunho}
            reabertas_antes = [pid for pid in respostas if perguntas[pid].historico]
            for pid, texto in respostas.items():
                pergunta, decisao = responder(
                    perguntas[pid], texto, usuario, decisao_id=numerar("DEC"), agora=self.relogio()
                )
                perguntas[pid] = pergunta
                substituida = ws.ler_decisao(decisao.substitui) if decisao.substitui else None
                decisao, t, r, ignorados[decisao.id] = self._incorporar(
                    ws, usuario, llm, pergunta, decisao, substituida, itens, numerar, decisoes
                )
                decisoes.append(decisao)
                termos += t
                transicoes += r

            antes = list(perguntas.values())
            cascata, novas, impactos = self._reavaliar(
                ws, usuario, llm, antes, [perguntas[pid] for pid in reabertas_antes], numerar
            )
            lista = [*cascata.perguntas, *novas]
            rodada_atual = max((p.rodada or 0) for p in lista)
            nova: Rodada | None = None
            if not any(p.status is StatusPergunta.ABERTA and p.rodada == rodada_atual for p in lista):
                lista = resolver_fatos(
                    lista, self._fontes(), llm, dominio=self._dominio(ws, entrevista_id), agora=self.relogio()
                )
                proxima, lista = nova_rodada(lista)
                nova = proxima if proxima.perguntas else None

            mensagem = (
                f"responder({entrevista_id}): {', '.join(respostas)} -> {', '.join(d.id for d in decisoes)}"
                + (f"; reabre {', '.join(cascata.reabertas)}" if cascata.reabertas else "")
                + (f"; abre rodada {nova.numero}" if nova else "")
            )
            notificar("gravar")
            travar_se_inalterado()
            with ws.transacao(usuario, mensagem) as w:
                for d in decisoes:
                    w.salvar_decisao(d)
                for d in self._revogadas(w, cascata):
                    w.salvar_decisao(d)
                for p in lista:
                    w.salvar_pergunta(p)
                self._salvar_itens(w, itens)
                w.atualizar_glossario(termos)
                if nova:
                    self._salvar_rodada(w, entrevista, nova, usuario)
                for d in decisoes:
                    p = perguntas[d.pergunta_id]
                    if p.id in com_rascunho:
                        self._registrar_rascunho(w, usuario, p, "enviado", len(com_rascunho[p.id] or ""))
                    self._registrar(
                        w,
                        usuario,
                        ACAO_RESPONDER,
                        entrevista_id=entrevista_id,
                        alvo=p.id,
                        detalhes={
                            **_dados_pergunta(p),
                            "opcoes": p.opcoes,
                            "recomendacao": p.recomendacao,
                            "resposta_digitada": respostas[p.id],
                            "resposta": p.resposta,
                            "respondida_por": usuario.login,
                            "decisao_id": d.id,
                            "decisao_substituida": d.substitui,
                            "itens_alterados": sorted(
                                i
                                for i, item in itens.items()
                                if i in p.afeta or (isinstance(item, Requisito) and d.id in item.decisoes)
                            ),
                        },
                    )
                    if d.substitui:
                        self._registrar_substituida(w, usuario, entrevista_id, d)
                    self._registrar_ignorados(w, usuario, entrevista_id, d, ignorados[d.id])
                self._registrar_transicoes(w, usuario, entrevista_id, transicoes)
                self._devolver_donas_aceitas(w, usuario, entrevista_id, [t.requisito for t in transicoes])
                for origem, impacto in impactos:
                    self._registrar_impacto(w, usuario, entrevista_id, origem, impacto, "resposta")
                self._registrar_cascata(w, usuario, entrevista_id, cascata, novas)
                self._registrar_resolvidas(w, usuario, entrevista_id, antes, lista)
                if nova:
                    self._registrar_rodada(w, usuario, entrevista_id, nova)
            for pid in respostas:
                self.pendentes.apagar(projeto_id, pid)
        return nova

    # ---------- alteração de resposta e cascata ----------

    def _incorporar(
        self,
        ws: Workspace,
        usuario: Usuario,
        llm: LLM,
        pergunta: Pergunta,
        decisao: Decisao,
        substituida: Decisao | None,
        itens: dict[str, Requisito | Diagrama],
        numerar: Numerador,
        anteriores: Sequence[Decisao] = (),
    ) -> tuple[Decisao, list[TermoGlossario], list[Transicao], list[str]]:
        """Aplica a decisão aos itens que ela afeta. Devolve a decisão com os requisitos que revogou em `revoga`.

        `anteriores`: as decisões do mesmo envio, ainda sem commit."""
        if (sugestao := pergunta.rnf_sugerido) is not None:
            entrevista = ws.ler_entrevista(pergunta.entrevista_id)
            transicoes = self._materializar(
                ws, usuario, llm, sugestao, entrevista, decisao, substituida, itens, numerar
            )
            return decisao, [], transicoes, []
        ids = list(decisao.afeta)
        if substituida is not None:
            ids += [r.id for r in ws.listar_requisitos() if substituida.id in r.decisoes and r.id not in ids]
            # A co-revogação não grava a decisão no requisito: ele só aparece no `revoga` dela.
            ids += [i for i in substituida.revoga if i not in ids]
        afetados = {a.id: a for a in (itens.get(i) or self.ler_item(ws, i) for i in ids) if a is not None}
        origens = self._origens(ws)
        # O que outra decisão vigente revoga: não volta quando esta muda, e esta também o registra se o revogar.
        outras = {
            r
            for d in [*ws.listar_decisoes(), *anteriores]
            if d.vigente and (substituida is None or d.id != substituida.id)
            for r in d.revoga
        }
        devolver = frozenset(substituida.revoga if substituida else ()) - outras
        ignorados = [
            a.id
            for a in afetados.values()
            if isinstance(a, Requisito)
            and a.status is StatusRequisito.REJEITADO
            and a.id not in devolver
            and a.id not in outras
            and entrevista_dona(a, *origens) != pergunta.entrevista_id
        ]
        for rid in ignorados:
            del afetados[rid]
        if not afetados and pergunta.resposta in (pergunta.recomendacao, *pergunta.opcoes):
            return decisao, [], [], ignorados
        inc = incorporar(
            decisao,
            list(afetados.values()),
            llm,
            dominio=self._dominio(ws, pergunta.entrevista_id),
            substituida=substituida,
        )
        # Rejeitado que outra decisão revoga só vai à incorporação para esta dizer se também o revoga: nada o reescreve.
        so_registra = {
            i
            for i, a in afetados.items()
            if i in outras and i not in devolver and a.status is StatusRequisito.REJEITADO
        }
        itens.update({i.id: i for i in [*inc.requisitos, *inc.diagramas] if i.id not in so_registra})
        novos = {r.id: r for r in inc.requisitos if r.id not in so_registra}
        revogados = frozenset(inc.revogados)
        revoga: list[str] = []  # o que esta decisão de fato tira do escopo, ou herda e continua tirando
        transicoes = []
        for a in afetados.values():
            if not isinstance(a, Requisito):
                continue
            if a.id in so_registra:
                if a.id in revogados:
                    revoga.append(a.id)
                continue
            r = novos.get(a.id, a)
            sustentado = substituida is not None and substituida.id in a.decisoes
            eventos = eventos_da_decisao(
                r.status, revoga=a.id in revogados, devolve=a.id in devolver, muda=a.id in novos or sustentado
            )
            if not eventos and a.id not in revogados:
                continue
            status = r.status
            for evento in eventos:
                status = REQUISITO.disparar(status, evento, usuario.papeis)
            if a.id in revogados and ("rejeitar" in eventos or a.id in devolver):
                revoga.append(a.id)
            if a.id in revoga or "restaurar" in eventos:
                r = r.model_copy(update={"decisoes": list(dict.fromkeys([*r.decisoes, decisao.id]))})
            itens[r.id] = r.model_copy(update={"status": status})
            if eventos:
                transicoes.append(Transicao(r.id, eventos[-1], r.status, status, decisao.id))
        return decisao.model_copy(update={"revoga": revoga}), inc.glossario, transicoes, ignorados

    def _materializar(
        self,
        ws: Workspace,
        usuario: Usuario,
        llm: LLM,
        sugestao: RNFSugerido,
        entrevista: Entrevista,
        decisao: Decisao,
        substituida: Decisao | None,
        itens: dict[str, Requisito | Diagrama],
        numerar: Numerador,
    ) -> list[Transicao]:
        vivo = next(
            (
                r
                for r in (itens.get(q.id, q) for q in ws.listar_requisitos())
                if substituida is not None
                and substituida.id in r.decisoes
                and r.status is not StatusRequisito.REJEITADO
            ),
            None,
        )
        da_pergunta = frozenset(d.id for d in ws.listar_decisoes() if d.pergunta_id == decisao.pergunta_id)
        rnf, transicao = materializar_rnf(
            rnf_adotado(
                base_da_adocao(sugestao, vivo, da_pergunta),
                decisao,
                llm,
                dominio=self._dominio(ws, entrevista.id),
            ),
            decisao,
            vivo,
            entrevista=entrevista,
            novo_id=lambda: numerar("RNF"),
            papeis=usuario.papeis,
        )
        if rnf is None:
            return []
        itens[rnf.id] = rnf
        return [] if transicao is None else [transicao]

    def _salvar_itens(self, w: Workspace, itens: Mapping[str, Requisito | Diagrama]) -> None:
        for item in itens.values():
            if isinstance(item, Requisito):
                w.salvar_requisito(item)
            else:
                w.salvar_diagrama(item, self.renderizar(item))

    @staticmethod
    def _revogadas(ws: Workspace, cascata: Cascata) -> list[Decisao]:
        """A decisão de cada pergunta reaberta deixa de valer. O arquivo fica, com `vigente` falso."""
        por_id = {p.id: p for p in cascata.perguntas}
        ids = [por_id[pid].historico[-1].decisao_id for pid in cascata.reabertas]
        return [ws.ler_decisao(d).model_copy(update={"vigente": False}) for d in ids if d]

    @staticmethod
    def _requisitos_de(ws: Workspace, perguntas: Sequence[Pergunta]) -> list[Requisito]:
        ids = dict.fromkeys(i for p in perguntas for i in p.afeta if i.split("-")[0] in ("RF", "RNF", "RN"))
        requisitos = []
        for i in ids:
            try:
                requisitos.append(ws.ler_requisito(i))
            except NaoEncontrado:
                continue
        return requisitos

    def _reavaliar(
        self,
        ws: Workspace,
        usuario: Usuario,
        llm: LLM,
        perguntas: list[Pergunta],
        respondidas_de_novo: Sequence[Pergunta],
        numerar: Numerador,
    ) -> tuple[Cascata, list[Pergunta], list[tuple[str, Impacto]]]:
        """A pergunta reaberta respondeu de novo: as suspensas abaixo dela passam pela mesma avaliação."""
        suspensas = {p.id for p in perguntas if p.status is StatusPergunta.SUSPENSA}
        veredictos, novas, impactos = [], [], []
        for c in respondidas_de_novo:
            abaixo = descendentes(perguntas, c.id)
            alvo = [d for d in abaixo if d.id in suspensas]
            if not alvo:
                continue
            ultima = c.historico[-1]
            impacto = avaliar_impacto(
                Alteracao(c, ultima.resposta, c.resposta or "", ultima.motivo),
                alvo,
                [d for d in abaixo if d.status is StatusPergunta.ABERTA],
                self._requisitos_de(ws, [c, *abaixo]),
                llm,
                dominio=self._dominio(ws, c.entrevista_id),
            )
            veredictos += [(c.id, v) for v in impacto.veredictos]
            novas += [n.model_copy(update={"id": numerar("PRG")}) for n in impacto.novas]
            impactos.append((c.id, impacto))
        cascata = aplicar_impacto(perguntas, veredictos, por=usuario.login, agora=self.relogio())
        return cascata, novas, impactos

    def avaliar_alteracao(
        self, usuario: Usuario, projeto_id: str, pergunta_id: str, nova_resposta: str, motivo: str
    ) -> AvaliacaoAlteracao:
        """Pré-visualização: o LLM avalia os descendentes, e a cascata é simulada sem gravar nada."""
        # Texto livre do usuário: redigido aqui, antes de virar prompt, evento, histórico ou decisão.
        nova = self.redator.redigir(nova_resposta).texto.strip()
        motivo = self.redator.redigir(motivo).texto.strip()
        if not motivo:
            raise ValueError(f"{pergunta_id}: informe o motivo da alteração")
        ws = self.workspace(projeto_id)
        p = ws.ler_pergunta(pergunta_id)
        entrevista = ws.ler_entrevista(p.entrevista_id)
        maquina(entrevista).disparar(entrevista.status, EVENTO_ALTERAR, usuario.papeis)
        decidido = validar_alteracao(p, nova)
        perguntas = ws.listar_perguntas(p.entrevista_id)
        abaixo = descendentes(perguntas, p.id)
        impacto = avaliar_impacto(
            Alteracao(p, p.resposta or "", decidido, motivo),
            [d for d in abaixo if d.status in COM_RESPOSTA],
            [d for d in abaixo if d.status is StatusPergunta.ABERTA],
            self._requisitos_de(ws, [p, *abaixo]),
            self._llm_auditado(usuario, ws, p.entrevista_id),
            dominio=self._dominio(ws, p.entrevista_id),
        )
        agora = self.relogio()
        previsao = aplicar_impacto(
            perguntas, [(p.id, v) for v in impacto.veredictos], por=usuario.login, agora=agora
        )
        requisitos = ws.listar_requisitos()
        aprovados = [r for r in requisitos if r.status in REVISAR_NA_ALTERACAO]
        perdem_a_aprovacao = certos = [r.id for r in aprovados if p.decisao_id in r.decisoes]
        possiveis = [r.id for r in aprovados if r.id in p.afeta and r.id not in certos]
        revogadas = {q.decisao_id for q in perguntas if q.id in previsao.reabertas}
        reabertas = [r.id for r in aprovados if revogadas & set(r.decisoes) and r.id not in certos]
        rejeitar: list[str] = []
        revisar_ou_rejeitar: list[str] = []
        rejeitar_se_recusa: list[str] = []
        if p.rnf_sugerido is not None:
            vivos = [
                r.id
                for r in requisitos
                if p.decisao_id in r.decisoes and r.status is not StatusRequisito.REJEITADO
            ]
            rejeitar = vivos if decidido == NAO_ADOTAR else []
            livre = decidido not in (ADOTAR, NAO_ADOTAR)
            revisar_ou_rejeitar = certos if livre else []
            rejeitar_se_recusa = [r for r in vivos if r not in certos] if livre else []
            certos = certos if decidido == ADOTAR else []
            possiveis = []
        avaliacao = AvaliacaoAlteracao(
            token=secrets.token_urlsafe(24),
            projeto_id=projeto_id,
            entrevista_id=p.entrevista_id,
            pergunta=p,
            usuario=usuario.login,
            resposta_digitada=nova,
            resposta_nova=decidido,
            motivo=motivo,
            impacto=impacto,
            previsao=previsao,
            revisar_na_confirmacao=certos,
            revisar_na_confirmacao_se_mudar=possiveis,
            revisar_quando_reaberta_respondida=reabertas,
            rejeitar_na_confirmacao=rejeitar,
            revisar_ou_rejeitar_na_confirmacao=revisar_ou_rejeitar,
            rejeitar_na_confirmacao_se_recusa=rejeitar_se_recusa,
            perdem_a_aprovacao=perdem_a_aprovacao,
            assinatura=assinatura(perguntas, requisitos, entrevista.status),
            criada_em=agora,
        )
        self._registrar_impacto(
            ws,
            usuario,
            p.entrevista_id,
            p.id,
            impacto,
            "alteracao",
            avaliacao=avaliacao.ref,
            previsao=previsao,
        )
        with self._memoria:
            vivas = {t: a for t, a in self._avaliacoes.items() if agora - a.criada_em <= VALIDADE_AVALIACAO}
            self._avaliacoes = {**vivas, avaliacao.token: avaliacao}
        return avaliacao

    def avaliacao(self, usuario: Usuario, projeto_id: str, token: str) -> AvaliacaoAlteracao:
        with self._memoria:
            av = self._avaliacoes.get(token)
        if av is None or av.projeto_id != projeto_id or self.relogio() - av.criada_em > VALIDADE_AVALIACAO:
            raise AvaliacaoInvalida("avaliação inexistente ou vencida: avalie a alteração de novo")
        if av.usuario != usuario.login:
            raise AcessoNegado(f"a avaliação é de outro usuário, não de {usuario.login}")
        return av

    def confirmar_alteracao(self, usuario: Usuario, projeto_id: str, token: str) -> ResultadoAlteracao:
        """Aplica exatamente a avaliação pré-visualizada. Só chama o LLM para incorporar a decisão nova."""
        av = self.avaliacao(usuario, projeto_id, token)
        ws = self.workspace(projeto_id)
        with _fase_longa(ws) as travar_se_inalterado:
            entrevista = ws.ler_entrevista(av.entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, EVENTO_ALTERAR, usuario.papeis)
            perguntas = ws.listar_perguntas(av.entrevista_id)
            if assinatura(perguntas, ws.listar_requisitos(), entrevista.status) != av.assinatura:
                raise AvaliacaoInvalida(
                    "as perguntas, os requisitos ou a entrevista mudaram depois da avaliação:"
                    " avalie a alteração de novo"
                )
            agora = self.relogio()
            numerar = Numerador(ws.proximo_id)
            p = next(q for q in perguntas if q.id == av.pergunta.id)
            alterada, decisao = alterar(
                p, av.resposta_digitada, usuario, av.motivo, decisao_id=numerar("DEC"), agora=agora
            )
            cascata = aplicar_impacto(
                [alterada if q.id == p.id else q for q in perguntas],
                [(p.id, v) for v in av.impacto.veredictos],
                por=usuario.login,
                agora=agora,
            )
            novas = [n.model_copy(update={"id": numerar("PRG")}) for n in av.impacto.novas]
            lista = [*cascata.perguntas, *novas]
            llm = self._llm_auditado(usuario, ws, av.entrevista_id)
            anterior = ws.ler_decisao(p.decisao_id) if p.decisao_id else None
            itens: dict[str, Requisito | Diagrama] = {}
            decisao, termos, transicoes, ignorados = self._incorporar(
                ws, usuario, llm, alterada, decisao, anterior, itens, numerar
            )
            rodada: Rodada | None = None
            if cascata.reabertas or novas:
                lista = resolver_fatos(
                    lista, self._fontes(), llm, dominio=self._dominio(ws, av.entrevista_id), agora=agora
                )
                proxima, lista = nova_rodada(lista)
                rodada = proxima if proxima.perguntas else None
            alterada = next(q for q in lista if q.id == p.id)
            mensagem = (
                f"alterar({p.id}): {decisao.id}"
                + (f" substitui {anterior.id}" if anterior else " substitui a resposta da fonte")
                + f"; reabre {len(cascata.reabertas)}, suspende {len(cascata.suspensas)}, {len(novas)} nova(s)"
                + (f"; abre rodada {rodada.numero}" if rodada else "")
            )
            notificar("gravar")
            travar_se_inalterado()
            with ws.transacao(usuario, mensagem) as w:
                w.salvar_decisao(decisao)
                for d in [anterior.model_copy(update={"vigente": False})] if anterior else []:
                    w.salvar_decisao(d)
                for d in self._revogadas(w, cascata):
                    w.salvar_decisao(d)
                for q in lista:
                    w.salvar_pergunta(q)
                self._salvar_itens(w, itens)
                w.atualizar_glossario(termos)
                if rodada:
                    self._salvar_rodada(w, entrevista, rodada, usuario)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                self._registrar(
                    w,
                    usuario,
                    ACAO_ALTERAR,
                    entrevista_id=av.entrevista_id,
                    alvo=p.id,
                    detalhes={
                        **_dados_pergunta(alterada),
                        "antes": p.resposta,
                        "depois": alterada.resposta,
                        "resposta": alterada.resposta,
                        "resposta_digitada": av.resposta_digitada,
                        "motivo": av.motivo,
                        "respondida_por": usuario.login,
                        "natureza_anterior": p.natureza.value,
                        "decisao_id": decisao.id,
                        "decisao_anterior": anterior.id if anterior else None,
                        "avaliacao": av.ref,
                        "entrevista": {"de": entrevista.status.value, "para": novo.value},
                        "itens_alterados": sorted(itens),
                    },
                )
                if anterior:
                    self._registrar_substituida(w, usuario, av.entrevista_id, decisao)
                self._registrar_ignorados(w, usuario, av.entrevista_id, decisao, ignorados)
                self._registrar_transicoes(w, usuario, av.entrevista_id, transicoes)
                self._devolver_donas_aceitas(w, usuario, av.entrevista_id, [t.requisito for t in transicoes])
                self._registrar_cascata(w, usuario, av.entrevista_id, cascata, novas)
                self._registrar_resolvidas(w, usuario, av.entrevista_id, cascata.perguntas, lista)
                if rodada:
                    self._registrar_rodada(w, usuario, av.entrevista_id, rodada)
        with self._memoria:
            self._avaliacoes.pop(token, None)
        rejeitados = [t.requisito for t in transicoes if t.evento == "rejeitar"]
        return ResultadoAlteracao(
            alterada, decisao, cascata, novas, voltaram_a_rascunho(transicoes), rejeitados, rodada
        )

    def alterar_resposta(
        self, usuario: Usuario, projeto_id: str, pergunta_id: str, nova_resposta: str, motivo: str
    ) -> ResultadoAlteracao:
        """Avalia e aplica numa chamada. A tela usa os dois passos, com a pré-visualização no meio."""
        avaliacao = self.avaliar_alteracao(usuario, projeto_id, pergunta_id, nova_resposta, motivo)
        return self.confirmar_alteracao(usuario, projeto_id, avaliacao.token)

    # ---------- rascunho e retomada ----------

    def salvar_rascunho(
        self, usuario: Usuario, projeto_id: str, pergunta_id: str, texto: str, *, forcar: bool = False
    ) -> Rascunho:
        """Grava a resposta em edição sem responder. No máximo um commit por pergunta a cada 30 s;
        `forcar` (saída da página) grava já, com no máximo um commit por usuário e pergunta a cada 5 s.
        O excesso de `forcar` fica pendente fora do Git, até o próximo commit de rascunho ou o envio da
        resposta. Texto vazio apaga o rascunho."""
        _exigir(usuario, RESPONDER)
        texto = self.redator.redigir(texto).texto.strip()[:2000]
        ws = self.workspace(projeto_id)
        chave = (projeto_id, pergunta_id)
        chave_forcada = (usuario.login, projeto_id, pergunta_id)
        with ws.exclusivo():
            p = ws.ler_pergunta(pergunta_id)
            if p.status is not StatusPergunta.ABERTA:
                raise PerguntaFechada(f"{p.id} não está aberta ({p.status.value})")
            if (self.pendentes.aplicar(projeto_id, p).rascunho or "") == texto:
                return Rascunho(True)
            agora = self.relogio()
            ultimo = self._rascunhos.get(chave)
            if not forcar and ultimo is not None and agora - ultimo < INTERVALO_RASCUNHO:
                return Rascunho(False, int((INTERVALO_RASCUNHO - (agora - ultimo)).total_seconds()) + 1)
            forcado = self._forcados.get(chave_forcada)
            if forcar and forcado is not None and agora - forcado < INTERVALO_FORCADO:
                self.pendentes.gravar(
                    projeto_id, p.id, RascunhoPendente(texto=texto, autor=usuario.login, ts=agora)
                )
                return Rascunho(True)
            novo = p.model_copy(
                update={
                    "rascunho": texto or None,
                    "rascunho_por": usuario.login if texto else None,
                    "rascunho_em": agora if texto else None,
                }
            )
            acao = "salvo" if texto else "apagado"
            with ws.transacao(
                usuario, f"rascunho({p.entrevista_id}/{p.id}): {acao} por {usuario.login}"
            ) as w:
                w.salvar_pergunta(novo)
                if texto and p.rascunho_por != usuario.login:
                    fase = "primeiro" if p.rascunho is None else "editado"
                    self._registrar_rascunho(w, usuario, novo, fase, len(texto))
                else:  # R0: todo commit tem evento; o texto digitado não vai ao log
                    self._registrar(
                        w,
                        usuario,
                        ACAO_RASCUNHO_GRAVADO,
                        entrevista_id=p.entrevista_id,
                        alvo=p.id,
                        detalhes={"acao": acao, "caracteres": len(texto)},
                    )
            self.pendentes.apagar(projeto_id, p.id)
            self._rascunhos[chave] = agora
            if forcar:
                self._forcados[chave_forcada] = agora
        return Rascunho(True)

    def com_rascunhos(self, projeto_id: str, perguntas: Iterable[Pergunta]) -> list[Pergunta]:
        """As perguntas com o rascunho pendente por cima do gravado, como a tela e a retomada mostram."""
        return [self.pendentes.aplicar(projeto_id, p) for p in perguntas]

    def retomadas(self, usuario: Usuario, projeto_id: str | None = None) -> list[Retomada]:
        """Entrevistas em questionamento, com o progresso. As com rascunho do usuário vêm antes, do mais recente."""
        projetos = [self.workspace(projeto_id).ler_projeto()] if projeto_id else self.listar_projetos()
        nunca = datetime.min.replace(tzinfo=UTC)
        saida = []
        for projeto in projetos:
            ws = self.workspace(projeto.id)
            for e in ws.listar_entrevistas():
                if e.status is not StatusEntrevista.EM_QUESTIONAMENTO:
                    continue
                perguntas = self.com_rascunhos(projeto.id, ws.listar_perguntas(e.id))
                meus = [
                    p
                    for p in perguntas
                    if p.rascunho and p.rascunho_por == usuario.login and p.status is StatusPergunta.ABERTA
                ]
                ultimo = max(meus, key=lambda p: p.rascunho_em or nunca, default=None)
                saida.append(Retomada(projeto, e, progresso(perguntas), ultimo))
        com = sorted(
            (r for r in saida if r.rascunho), key=lambda r: r.rascunho.rascunho_em or nunca, reverse=True
        )
        return [*com, *(r for r in saida if not r.rascunho)]

    @staticmethod
    def ler_item(ws: Workspace, item_id: str) -> Requisito | Diagrama | None:
        try:
            return (
                ws.ler_diagrama(item_id)
                if item_id[:3] in ("PRC", "SEQ", "WFL", "JOR")
                else ws.ler_requisito(item_id)
            )
        except NaoEncontrado:
            return None

    def confirmar_entendimento(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, desfecho_sha256: str | None = None
    ) -> Entrevista:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, "confirmar_entendimento", usuario.papeis)
            perguntas = ws.listar_perguntas(entrevista_id)
            if pendentes := self.bloqueios(ws, entrevista):
                raise ConfirmacaoBloqueada(entrevista_id, pendentes)
            d = self._desfecho(ws, entrevista)
            desfecho = escrever(d)
            if desfecho_sha256 is not None and desfecho_sha256 != sha256(desfecho):
                raise DesfechoDesatualizado(entrevista_id)
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"confirmar({entrevista_id}): entendimento confirmado") as w:
                w.salvar_entrevista(entrevista)
                w.salvar_desfecho(entrevista_id, desfecho)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.confirmar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "perguntas": len(perguntas),
                        "desfecho_sha256": sha256(desfecho),
                        "impressao": impressao(d),
                    },
                )
        return entrevista

    def reabrir_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Entrevista:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, "reabrir", usuario.papeis)
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"reabrir({entrevista_id}): volta ao questionamento") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w, usuario, "entrevista.reabrir", entrevista_id=entrevista_id, alvo=entrevista_id
                )
        return entrevista

    def devolver(
        self,
        usuario: Usuario,
        projeto_id: str,
        entrevista_id: str,
        motivo: str,
        afeta: Sequence[str] = (),
    ) -> Pergunta:
        motivo = self.redator.redigir(motivo).texto.strip()
        if not motivo:
            raise ValueError(f"{entrevista_id}: informe o motivo da devolução")
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, "devolver", usuario.papeis)
            fora = sorted(set(afeta) - {r.id for r in self.requisitos_da_entrevista(ws, entrevista)})
            if fora:
                raise ValueError(f"requisitos fora da entrevista {entrevista_id}: {', '.join(fora)}")
            pergunta = pergunta_de_devolucao(
                Numerador(ws.proximo_id)("PRG"), entrevista_id, motivo, usuario, afeta
            )
            rodada, _ = nova_rodada([*ws.listar_perguntas(entrevista_id), pergunta])
            pergunta = next(p for p in rodada.perguntas if p.id == pergunta.id)
            entrevista = entrevista.model_copy(update={"status": novo})
            mensagem = f"devolver({entrevista_id}): {pergunta.id} para a área na rodada {rodada.numero}"
            with ws.transacao(usuario, mensagem) as w:
                for p in rodada.perguntas:
                    w.salvar_pergunta(p)
                self._salvar_rodada(w, entrevista, rodada, usuario)
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.devolver",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "de": StatusEntrevista.ENTENDIMENTO_CONFIRMADO.value,
                        "para": novo.value,
                        "motivo": motivo,
                        "pergunta": pergunta.id,
                        "afeta": pergunta.afeta,
                        "rodada": rodada.numero,
                    },
                )
        return pergunta

    # ---------- aceite e publicação ----------

    def transicionar_requisito(
        self, usuario: Usuario, projeto_id: str, requisito_id: str, evento: str
    ) -> Requisito:
        if evento in SO_NO_CASO_DE_USO:
            raise TransicaoInvalida(SO_NO_CASO_DE_USO[evento])
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            r = ws.ler_requisito(requisito_id)
            anterior = r.status
            novo = REQUISITO.disparar(r.status, evento, usuario.papeis)
            if evento == "rejeitar" and (travada := self.rejeicao_travada(ws, r)):
                raise TransicaoInvalida(travada)
            r = r.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"requisito({requisito_id}): {evento} -> {novo.value}") as w:
                w.salvar_requisito(r)
                # na entrevista dona, rejeitar conta como participação: quem rejeitou não dá o aceite
                self._registrar(
                    w,
                    usuario,
                    "requisito.transicionar",
                    entrevista_id=entrevista_dona(r, *self._origens(ws)),
                    alvo=requisito_id,
                    detalhes={"evento": evento, "de": anterior.value, "para": novo.value},
                )
        return r

    def rejeicao_travada(self, ws: Workspace, requisito: Requisito) -> str | None:
        dona = entrevista_dona(requisito, *self._origens(ws))
        if dona is None or ws.ler_entrevista(dona).status not in ESPERA_O_ACEITE:
            return None
        return (
            f"{requisito.id} não pode ser rejeitado com a entrevista dona {dona} no entendimento confirmado: o "
            "desfecho confirmado não muda até o aceite. Para rejeitar, a área reabre o questionamento ou o aprovador "
            "devolve a entrevista."
        )

    @staticmethod
    def _origens(ws: Workspace) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
        perguntas = ws.listar_perguntas()
        da_pergunta = {p.id: p.entrevista_id for p in perguntas}
        sugeriu = {p.id for p in perguntas if p.rnf_sugerido}
        decisoes = [d for d in ws.listar_decisoes() if d.pergunta_id in da_pergunta]
        por_transcricao = {t: e.id for e in ws.listar_entrevistas() for t in e.transcricoes}
        por_decisao = {d.id: da_pergunta[d.pergunta_id] for d in decisoes}
        por_sugestao = {d.id: da_pergunta[d.pergunta_id] for d in decisoes if d.pergunta_id in sugeriu}
        return por_transcricao, por_decisao, por_sugestao

    def _vigentes(
        self,
        ws: Workspace,
        entrevista: Entrevista,
        situacoes: frozenset[StatusRequisito] = APROVADOS,
    ) -> list[Requisito]:
        return vigentes_da_cadeia(
            entrevista, ws.listar_entrevistas(), ws.listar_requisitos(), self._origens(ws), situacoes
        )

    def onde_participou(self, ws: Workspace, entrevista: Entrevista, login: str) -> list[str]:
        if entrevista.tipo is not TipoEntrevista.NEGOCIO:
            # A fundação e a de skill não têm desfecho de requisitos nem decisões: participar é ter agido nela.
            eventos = log_do_projeto(ws).consultar(usuario=login)
            return [entrevista.id] if login in participantes(eventos, entrevista.id) else []
        por_decisao = self._origens(ws)[1]
        desfecho = self._desfecho(ws, entrevista)
        das_decisoes = {
            por_decisao[d]
            for r in (*desfecho.requisitos, *desfecho.rejeitados)  # revogar por decisão também é participar
            for d in r.decisoes
            if d in por_decisao
        }
        eventos = log_do_projeto(ws).consultar(usuario=login)
        return [
            e
            for e in (entrevista.id, *sorted(das_decisoes - {entrevista.id}))
            if login in participantes(eventos, e)
        ]

    def _verificar_aceite(
        self, ws: Workspace, usuario: Usuario, entrevista: Entrevista, desfecho_sha256: str | None
    ) -> tuple[StatusEntrevista, DesfechoDoAceite]:
        novo = maquina(entrevista).disparar(entrevista.status, "aceitar", usuario.papeis)
        if onde := self.onde_participou(ws, entrevista, usuario.login):
            raise ParticipouDaEntrevista(
                f"{usuario.login} participou de {', '.join(onde)}: quem participou da entrevista não pode aceitá-la, "
                "nem quem participou de outra de onde vem decisão do desfecho dela"
            )
        desfecho = self.desfecho_do_aceite(ws, entrevista)
        if desfecho.divergencias:
            raise DesfechoDivergente(entrevista.id, desfecho.divergencias)
        if desfecho_sha256 is not None and desfecho_sha256 != sha256(desfecho.texto):
            raise DesfechoDesatualizado(entrevista.id)
        return novo, desfecho

    def verificar_aceite(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, desfecho_sha256: str | None = None
    ) -> None:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            self._verificar_aceite(ws, usuario, ws.ler_entrevista(entrevista_id), desfecho_sha256)

    def desfecho_do_aceite(self, ws: Workspace, entrevista: Entrevista) -> DesfechoDoAceite:
        atual = self._desfecho(ws, entrevista)
        try:
            gravado = ws.ler_desfecho(entrevista.id)
        except NaoEncontrado:
            return DesfechoMontado(escrever(atual))
        confirmada = self._impressao_confirmada(ws, entrevista)
        if confirmada is None:
            return DesfechoSemImpressao(gravado, diferencas(gravado, escrever(atual)))
        return DesfechoConfirmado(gravado, mudancas(confirmada, impressao(atual)))

    @staticmethod
    def _impressao_confirmada(ws: Workspace, entrevista: Entrevista) -> Impressao | None:
        confirmacoes = log_do_projeto(ws).consultar(acao="entrevista.confirmar", entrevista_id=entrevista.id)
        gravada = confirmacoes[-1].detalhes.get("impressao") if confirmacoes else None
        return {str(k): str(v) for k, v in gravada.items()} if isinstance(gravada, dict) else None

    def _base_do_aceite(self, ws: Workspace, entrevista: Entrevista) -> tuple[Desfecho, list[Diagrama]]:
        d = self._desfecho(ws, entrevista)
        ids = {r.id for r in d.requisitos}
        return d, [x for x in ws.listar_diagramas() if set(x.requisitos) & ids]

    def aceitar(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, desfecho_sha256: str | None = None
    ) -> ResultadoAceite:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            self._verificar_aceite(ws, usuario, entrevista, desfecho_sha256)
            base = self._base_do_aceite(ws, entrevista)
        desfecho, ilustracoes = base
        llm = self._llm_auditado(usuario, ws, entrevista_id)
        gerados = definitivos.gerar(
            desfecho, ilustracoes, llm, dominio=self._dominio(ws, entrevista_id), renderizar=self.renderizar
        )
        notificar("gravar")
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo, desfecho_aceito = self._verificar_aceite(ws, usuario, entrevista, desfecho_sha256)
            if self._base_do_aceite(ws, entrevista) != base:
                raise ProjetoMudou(
                    f"{entrevista_id}: os requisitos, as decisões ou os diagramas da entrevista mudaram enquanto o "
                    "modelo gerava os diagramas definitivos; nada foi aceito. Aceite de novo"
                )
            diagramas = definitivos.numerar(
                gerados, (r.id for r in desfecho.requisitos), Numerador(ws.proximo_id)
            )
            artefatos = {d.id: self.renderizar(d) for d in diagramas}
            if erros := definitivos.falhas(artefatos.items()):
                raise SaidaInvalida("aceite", erros)
            aprovados = [
                r.model_copy(update={"status": REQUISITO.disparar(r.status, "aprovar", usuario.papeis)})
                for r in desfecho.requisitos
                if r.status is StatusRequisito.RASCUNHO
            ]
            try:
                anteriores = ws.ler_aceite(entrevista_id).diagramas
            except NaoEncontrado:
                anteriores = []
            aceite = Aceite(
                entrevista_id=entrevista_id,
                tag=ws.proxima_tag_aceite(entrevista_id),
                aceito_por=usuario.login,
                aceito_em=self.relogio(),
                desfecho_sha256=sha256(desfecho_aceito.texto),
                requisitos=[r.id for r in desfecho.requisitos],
                diagramas=[d.id for d in diagramas],
            )
            ids = [r.id for r in aprovados]
            sem_dona = [r.id for r in self.requisitos_sem_dona(ws, entrevista)]
            mensagem = (
                f"aceitar({entrevista_id}): {len(ids)} requisitos aprovados ({', '.join(ids)}); "
                f"{len(diagramas)} diagramas definitivos ({', '.join(aceite.diagramas)}); tag {aceite.tag}"
            )
            with ws.transacao(usuario, mensagem, tag=aceite.tag) as w:
                for r in aprovados:
                    w.salvar_requisito(r)
                for velho in anteriores:
                    w.remover_diagrama(velho)
                for d in diagramas:
                    w.salvar_diagrama(d, artefatos[d.id])
                if isinstance(desfecho_aceito, DesfechoMontado):
                    w.salvar_desfecho(entrevista_id, desfecho_aceito.texto)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                evento = self._registrar(
                    w,
                    usuario,
                    "entrevista.aceitar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "aprovados": ids,
                        "sem_dona": sem_dona,
                        "diagramas": aceite.diagramas,
                        "desfecho_sha256": aceite.desfecho_sha256,
                        "tag": aceite.tag,
                    },
                )
                aceite = aceite.model_copy(update={"auditoria_hash": evento.hash})
                w.salvar_aceite(aceite)
        return ResultadoAceite(
            aceite, ids, self._enviar(ws, usuario, entrevista_id, aceite.tag, automatico=True)
        )

    # ---------- as entrevistas do projeto inteiro: a fundação (F5) e as skills (F7) ----------

    def _criar_do_projeto(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        titulo: str,
        entrevistados: Sequence[str | Entrevistado],
        data: str,
        ciclo_de: str | None,
        tipo: TipoEntrevista,
        skill_alvo: IdentidadeSkill | None = None,
    ) -> Entrevista:
        projeto = self.workspace(projeto_id).ler_projeto()
        produto = ", ".join(projeto.produtos) or projeto.nome
        return self.criar_entrevista(
            usuario,
            projeto_id,
            titulo=titulo,
            area="Projeto",
            entrevistados=entrevistados,
            produto=produto[:140],  # o limite do enquadramento, que a conversa grava sem pedir ao modelo
            segmento=projeto.segmento,
            data=data,
            ciclo_de=ciclo_de,
            tipo=tipo,
            skill_alvo=skill_alvo,
        )

    def _para_propor(
        self, ws: Workspace, usuario: Usuario, entrevista_id: str, o_que: str
    ) -> tuple[Entrevista, str, list[Transcricao]]:
        """A entrevista, o evento da máquina e a transcrição da conversa encerrada, que a proposta grava."""
        entrevista = ws.ler_entrevista(entrevista_id)
        da_conversa = entrevista.status is StatusEntrevista.EM_ENTREVISTA
        evento = f"propor_{o_que}_da_conversa" if da_conversa else f"propor_{o_que}"
        maquina(entrevista).disparar(entrevista.status, evento, usuario.papeis)
        novas = [self._transcricao_da_conversa_encerrada(ws, usuario, entrevista_id)] if da_conversa else []
        return entrevista, evento, novas

    @contextmanager
    def _gravar_proposta(
        self,
        ws: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        evento: str,
        novas: Sequence[Transcricao],
        mensagem: str,
    ) -> Iterator[Workspace]:
        notificar("gravar")
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = maquina(entrevista).disparar(entrevista.status, evento, usuario.papeis)
            mensagem += "".join(f"; a conversa vira {t.id}" for t in novas)
            with ws.transacao(usuario, mensagem) as w:
                entrevista = self._com_transcricoes(w, usuario, entrevista, novas)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                yield w

    def _para_aceitar(self, ws: Workspace, usuario: Usuario, entrevista_id: str, evento: str) -> Entrevista:
        """A entrevista já com o status de aceita. Quem participou dela não passa."""
        entrevista = ws.ler_entrevista(entrevista_id)
        novo = maquina(entrevista).disparar(entrevista.status, evento, usuario.papeis)
        if self.onde_participou(ws, entrevista, usuario.login):
            raise ParticipouDaEntrevista(
                f"{usuario.login} participou de {entrevista_id}: quem participou da entrevista não pode aceitá-la"
            )
        return entrevista.model_copy(update={"status": novo})

    def _selar_aceite(
        self,
        w: Workspace,
        usuario: Usuario,
        aceita: Entrevista,
        tag: str,
        arquivo: str,
        detalhes: dict[str, object],
    ) -> Aceite:
        """Grava a entrevista aceita, o evento com o hash da proposta em `arquivo` e o aceite que aponta para ele."""
        w.salvar_entrevista(aceita)
        aceite = Aceite(
            entrevista_id=aceita.id,
            tag=tag,
            aceito_por=usuario.login,
            aceito_em=self.relogio(),
            desfecho_sha256=sha256(w.ler_texto(f"entrevistas/{aceita.id}/{arquivo}")),
            requisitos=[],
            diagramas=[],
        )
        evento = self._registrar(
            w,
            usuario,
            "entrevista.aceitar",
            entrevista_id=aceita.id,
            alvo=aceita.id,
            detalhes={**detalhes, "desfecho_sha256": aceite.desfecho_sha256, "tag": tag},
        )
        aceite = aceite.model_copy(update={"auditoria_hash": evento.hash})
        w.salvar_aceite(aceite)
        return aceite

    # ---------- fundação: as verdades do projeto (F5) ----------

    def criar_fundacao(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        entrevistados: Sequence[str | Entrevistado],
        data: str,
        ciclo_de: str | None = None,
    ) -> Entrevista:
        """O projeto tem uma entrevista de fundação só; mudar as verdades é abrir um ciclo novo dela."""
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            fundacoes = [e.id for e in ws.listar_entrevistas() if e.tipo is TipoEntrevista.FUNDACAO]
            if ciclo_de is None and fundacoes:
                raise TransicaoInvalida(
                    f"o projeto já tem a entrevista de fundação {fundacoes[0]}: mude as verdades num ciclo novo dela"
                )
            if ciclo_de is not None and ciclo_de not in fundacoes:
                raise TransicaoInvalida(f"{ciclo_de} não é uma entrevista de fundação do projeto")
            return self._criar_do_projeto(
                usuario,
                projeto_id,
                titulo="Verdades do projeto",
                entrevistados=entrevistados,
                data=data,
                ciclo_de=ciclo_de,
                tipo=TipoEntrevista.FUNDACAO,
            )

    def propor_verdades(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> PropostaVerdades:
        ws = self.workspace(projeto_id)
        entrevista, evento, novas = self._para_propor(ws, usuario, entrevista_id, "verdades")
        r = fundacao.propor(
            entrevista,
            [*ws.listar_transcricoes(entrevista_id), *novas],
            self._llm_auditado(usuario, ws, entrevista_id),
            dominio=self._dominio(ws, entrevista_id),
            vigentes=ws.verdades_vigentes(),
        )
        p = r.proposta
        mensagem = (
            f"propor_verdades({entrevista_id}): {len(p.verdades)} verdades, {len(p.revogadas)} revogadas, "
            f"{len(p.descartes)} descartadas"
        )
        with self._gravar_proposta(ws, usuario, entrevista_id, evento, novas, mensagem) as w:
            w.salvar_proposta_verdades(p)
            self._registrar(
                w,
                usuario,
                "entrevista.propor_verdades",
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={
                    "verdades": len(p.verdades),
                    "substitui": [v.substitui for v in p.verdades if v.substitui],
                    "revogadas": p.revogadas,
                    "descartes": len(p.descartes),
                    "versao_prompt": r.versao_prompt,
                },
            )
        return p

    def aceitar_verdades(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> ResultadoAceite:
        """As propostas viram verdades vigentes; a trocada deixa de valer, o requisito aprovado que se apoiava nela
        volta a rascunho e a entrevista aceita dona dele espera um novo aceite. O aceite vai ao remoto como o da
        entrevista de negócio."""
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            aceita = self._para_aceitar(ws, usuario, entrevista_id, "aceitar_verdades")
            proposta = ws.ler_proposta_verdades(entrevista_id)
            troca = fundacao.aplicar(
                proposta, ws.verdades_vigentes(), ws.listar_requisitos(), Numerador(ws.proximo_id)
            )
            tag = ws.proxima_tag_aceite(entrevista_id)
            novas = [v.id for v in troca.novas]
            encerradas = [v.id for v in troca.encerradas]
            mensagem = (
                f"aceitar_verdades({entrevista_id}): vigentes {', '.join(novas) or 'nenhuma'}; "
                f"encerradas {', '.join(encerradas) or 'nenhuma'}; tag {tag}"
            )
            with ws.transacao(usuario, mensagem, tag=tag) as w:
                for v in troca.encerradas:
                    w.salvar_verdade(v)
                    self._registrar(
                        w,
                        usuario,
                        "verdade.encerrada",
                        entrevista_id=entrevista_id,
                        alvo=v.id,
                        detalhes={"substituida_por": [n.id for n in troca.novas if n.substitui == v.id]},
                    )
                for v in troca.novas:
                    w.salvar_verdade(v)
                    self._registrar(
                        w,
                        usuario,
                        "verdade.vigente",
                        entrevista_id=entrevista_id,
                        alvo=v.id,
                        detalhes={"texto": v.texto, "substitui": v.substitui},
                    )
                for rid, vid in troca.revisar.items():
                    r = w.ler_requisito(rid)
                    para = REQUISITO.disparar(r.status, "revisar", CASCATA_DO_ACEITE)
                    w.salvar_requisito(r.model_copy(update={"status": para}))
                    self._registrar(
                        w,
                        usuario,
                        ACAO_DA_TRANSICAO["revisar"],
                        entrevista_id=entrevista_id,
                        alvo=rid,
                        detalhes={"evento": "revisar", "de": r.status.value, "para": para.value, "verdade_id": vid},
                    )
                self._devolver_donas_aceitas(w, usuario, entrevista_id, list(troca.revisar), CASCATA_DO_ACEITE)
                aceite = self._selar_aceite(
                    w,
                    usuario,
                    aceita,
                    tag,
                    "verdades.yaml",
                    {"verdades": novas, "encerradas": encerradas, "revisados": list(troca.revisar)},
                )
        return ResultadoAceite(
            aceite, novas, self._enviar(ws, usuario, entrevista_id, aceite.tag, automatico=True)
        )

    # ---------- skills do projeto (F7) ----------

    def skills_do_projeto(self, projeto_id: str) -> list[SkillDoProjeto]:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            skills, entrevistas = self._skills_aceitas(ws), ws.listar_entrevistas()
        ultima_aceita = {
            e.skill_alvo.id: e.id for e in entrevistas if e.skill_alvo and e.status is StatusEntrevista.ACEITA
        }
        return [
            SkillDoProjeto(s, ultima_aceita[s.id], ciclo_seguinte(ultima_aceita[s.id], entrevistas)) for s in skills
        ]

    def criar_skill(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        nome: str,
        entrevistados: Sequence[str | Entrevistado],
        data: str,
    ) -> Entrevista:
        """Abre a entrevista que escreve uma skill nova do projeto. O id sai do nome, e nenhum dos dois muda depois."""
        _exigir(usuario, CRIAR)
        nome = " ".join(self.redator.redigir(nome).texto.split())
        if len(slug(nome)) < 3 or len(nome) > 80:
            raise ValueError("o nome da skill precisa ter de 3 a 80 caracteres, com letras ou números")
        alvo = IdentidadeSkill(id=slug(nome), nome=nome)
        if alvo.id in {s.id for s in skills_disponiveis()}:
            raise ValueError(f"a skill {alvo.id!r} já existe no Estúdio: escolha outro nome")
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            if donas := [e for e in ws.listar_entrevistas() if e.skill_alvo and e.skill_alvo.id == alvo.id]:
                dona = donas[-1]
                caminho = (
                    "mude a skill num ciclo novo dela"
                    if dona.status is StatusEntrevista.ACEITA
                    else "continue a entrevista dela"
                )
                raise TransicaoInvalida(
                    f"o projeto já tem a skill {alvo.id!r}, da entrevista {dona.id}: {caminho} ou escolha outro nome"
                )
            return self._criar_de_skill(usuario, projeto_id, alvo, entrevistados, data, None)

    def mudar_skill(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        entrevistados: Sequence[str | Entrevistado],
        data: str,
        ciclo_de: str,
    ) -> Entrevista:
        """Mudar uma skill é um ciclo novo da entrevista dela: o id fica e o aceite sobe a versão."""
        alvo = self.workspace(projeto_id).ler_entrevista(ciclo_de).skill_alvo
        if alvo is None:
            raise TransicaoInvalida(f"{ciclo_de} não é uma entrevista de skill do projeto")
        return self._criar_de_skill(usuario, projeto_id, alvo, entrevistados, data, ciclo_de)

    def _criar_de_skill(
        self,
        usuario: Usuario,
        projeto_id: str,
        alvo: IdentidadeSkill,
        entrevistados: Sequence[str | Entrevistado],
        data: str,
        ciclo_de: str | None,
    ) -> Entrevista:
        return self._criar_do_projeto(
            usuario,
            projeto_id,
            titulo=f"Skill do projeto: {alvo.nome}",
            entrevistados=entrevistados,
            data=data,
            ciclo_de=ciclo_de,
            tipo=TipoEntrevista.SKILL,
            skill_alvo=alvo,
        )

    @staticmethod
    def _skill_vigente(ws: Workspace, entrevista: Entrevista) -> SkillProjeto | None:
        """O ciclo só abre de uma entrevista aceita: a proposta da anterior é a versão vigente da skill."""
        return ws.ler_proposta_skill(entrevista.ciclo_de).skill if entrevista.ciclo_de else None

    def propor_skill(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> PropostaSkill:
        ws = self.workspace(projeto_id)
        entrevista, evento, novas = self._para_propor(ws, usuario, entrevista_id, "skill")
        r = skill_projeto.propor(
            entrevista,
            [*ws.listar_transcricoes(entrevista_id), *novas],
            self._llm_auditado(usuario, ws, entrevista_id),
            dominio=self._dominio(ws, entrevista_id),
            vigente=self._skill_vigente(ws, entrevista),
        )
        p = r.proposta
        mensagem = (
            f"propor_skill({entrevista_id}): {p.skill.id}@{p.skill.versao} com {len(p.skill.itens)} itens, "
            f"{len(p.retirados)} retirados, {len(p.descartes)} descartados"
        )
        with self._gravar_proposta(ws, usuario, entrevista_id, evento, novas, mensagem) as w:
            w.salvar_proposta_skill(p)
            self._registrar(
                w,
                usuario,
                "entrevista.propor_skill",
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={
                    "skill": p.skill.id,
                    "versao": p.skill.versao,
                    "itens": len(p.skill.itens),
                    "retirados": len(p.retirados),
                    "descartes": len(p.descartes),
                    "versao_prompt": r.versao_prompt,
                },
            )
        return p

    def aceitar_skill(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> ResultadoAceite:
        """A proposta vira a versão vigente da skill, em `skills/<id>/SKILL.md`, e as entrevistas do projeto passam a
        poder escolhê-la. O aceite vai ao remoto como o da entrevista de negócio."""
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            aceita = self._para_aceitar(ws, usuario, entrevista_id, "aceitar_skill")
            skill = ws.ler_proposta_skill(entrevista_id).skill
            if not skill.itens:
                raise TransicaoInvalida(
                    f"{entrevista_id}: a proposta não tem nenhum item com trecho conferido; proponha a skill de novo"
                )
            tag = ws.proxima_tag_aceite(entrevista_id)
            mensagem = f"aceitar_skill({entrevista_id}): vigente {skill.id}@{skill.versao}; tag {tag}"
            with ws.transacao(usuario, mensagem, tag=tag) as w:
                arquivo = w.salvar_skill(skill)
                self._registrar(
                    w,
                    usuario,
                    "skill.vigente",
                    entrevista_id=entrevista_id,
                    alvo=skill.id,
                    detalhes={
                        "nome": skill.nome,
                        "versao": skill.versao,
                        "itens": len(skill.itens),
                        "sha256": sha256(w.ler_texto(arquivo)),
                    },
                )
                aceite = self._selar_aceite(
                    w, usuario, aceita, tag, "skill.yaml", {"skill": skill.id, "versao": skill.versao}
                )
        return ResultadoAceite(
            aceite, [skill.id], self._enviar(ws, usuario, entrevista_id, aceite.tag, automatico=True)
        )

    def repositorio(self, *, com_credencial: bool = False) -> Repositorio:
        if self.configuracao is None:
            return Repositorio()
        return self.configuracao.repositorio(com_credencial=com_credencial)

    def _alinhar(self, ws: Workspace, repositorio: Repositorio, usuario: Usuario) -> None:
        """Um origin posto à mão que dá lugar ao do modelo fica na auditoria do projeto, sem credencial."""
        url = repositorio.url(ws.slug)
        if url is None:
            ws.tirar_origin_gerenciado()
        elif (anterior := ws.alinhar_origin(url)) is not None:
            self._registrar(
                ws,
                usuario,
                ACAO_TROCAR_ORIGIN,
                alvo=ws.slug,
                detalhes={
                    "anterior": [sem_credencial(u) for u in (anterior.url, *anterior.outras_urls) if u],
                    "pushurls_anteriores": [sem_credencial(u) for u in anterior.pushurls],
                    "novo": url,
                },
            )

    def alinhar_remotos(self, usuario: Usuario) -> Alinhamento:
        """Um projeto que falha não para os outros: o motivo vai para o log e para `falhas`."""
        repositorio = self.repositorio()
        alinhados: list[str] = []
        falhas: dict[str, str] = {}
        for p in self.listar_projetos():
            try:
                self._alinhar(self.workspace(p.id), repositorio, usuario)
            except ErroWorkspace as e:
                log.warning("o origin de %s não seguiu a configuração: %s", p.id, e)
                falhas[p.id] = str(e)
            else:
                alinhados.append(p.id)
        return Alinhamento(alinhados, falhas)

    def origens_manuais(self) -> dict[str, Origin]:
        """O origin de cada projeto que o tem posto à mão, fora do Estúdio."""
        origens = {p.id: self.workspace(p.id).origin() for p in self.listar_projetos()}
        return {p: o for p, o in origens.items() if o is not None and not o.gerenciado}

    def origens_com_senha(self) -> list[str]:
        return [p for p, origin in self.origens_manuais().items() if origin.com_credencial]

    def _enviar(
        self, ws: Workspace, usuario: Usuario, entrevista_id: str, tag: str, *, automatico: bool = False
    ) -> Envio:
        segredos: set[str] = set()
        destino: str | None = None
        try:
            repositorio = self.repositorio(com_credencial=True)
            credencial = repositorio.credencial
            segredos = credencial.segredos() if credencial is not None else set()
            url = repositorio.url(ws.slug)
            self._alinhar(ws, repositorio, usuario)
            destino = self._destino(ws, repositorio)
            if automatico and not repositorio.push_no_aceite:
                return Envio(EstadoEnvio.PENDENTE if url or ws.tem_remote() else EstadoEnvio.SEM_REMOTE)
            # A URL e a credencial vêm da mesma leitura da configuração: o push não relê o `.git/config`, que
            # outro admin pode ter apontado para outro servidor nesse meio-tempo.
            if not ws.push(url, credencial):
                return Envio(EstadoEnvio.SEM_REMOTE)
            envio = Envio(EstadoEnvio.ENVIADO, em=self.relogio())
        except ErroWorkspace as e:
            envio = Envio(EstadoEnvio.FALHOU, str(e), self.relogio())
        except Exception as e:
            log.exception("envio de %s ao remoto falhou", entrevista_id)
            envio = Envio(
                EstadoEnvio.FALHOU, sem_credencial(f"{type(e).__name__}: {e}", segredos)[:300], self.relogio()
            )
        detalhes: dict[str, object] = {"ok": envio.estado is EstadoEnvio.ENVIADO, "tag": tag}
        if destino is not None:
            detalhes["destino"] = sem_credencial(destino)
        if envio.erro:
            detalhes["erro"] = envio.erro
        self._registrar(
            ws, usuario, ACAO_ENVIAR, entrevista_id=entrevista_id, alvo=entrevista_id, detalhes=detalhes
        )
        return envio

    def enviar(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Envio:
        ws = self.workspace(projeto_id)
        maquina(ws.ler_entrevista(entrevista_id)).disparar(ws.ler_entrevista(entrevista_id).status, "enviar", usuario.papeis)
        notificar("enviar")
        return self._enviar(ws, usuario, entrevista_id, ws.ler_aceite(entrevista_id).tag)

    @staticmethod
    def _destino(ws: Workspace, repositorio: Repositorio) -> str | None:
        """Para onde o próximo envio vai, só lendo: o modelo configurado ou, sem provedor, o origin posto à mão."""
        if (url := repositorio.url(ws.slug)) is not None:
            return url
        origin = ws.origin()
        return origin.url if origin is not None and not origin.gerenciado else None

    def situacao_envio(self, projeto_id: str, entrevista_id: str) -> Envio:
        """Só lê: o origin segue a configuração ao salvá-la, ao criar o projeto e antes de cada envio. Conta só o
        envio feito ao destino de agora: trocar o endereço faz a tag voltar a pendente."""
        ws = self.workspace(projeto_id)
        destino = self._destino(ws, self.repositorio())
        if destino is None:
            return Envio(EstadoEnvio.SEM_REMOTE)
        tag = ws.ler_aceite(entrevista_id).tag
        envios = [
            e
            for e in self.auditoria(projeto_id).consultar(acao=ACAO_ENVIAR, entrevista_id=entrevista_id)
            if e.detalhes.get("tag") == tag and e.detalhes.get("destino") == sem_credencial(destino)
        ]
        if not envios:
            return Envio(EstadoEnvio.PENDENTE)
        ultimo = envios[-1]
        estado = EstadoEnvio.ENVIADO if ultimo.detalhes.get("ok") else EstadoEnvio.FALHOU
        return Envio(estado, str(ultimo.detalhes.get("erro", "")), ultimo.ts)

    def _desfecho(self, ws: Workspace, entrevista: Entrevista) -> Desfecho:
        return selecionar(
            entrevista,
            self.requisitos_da_entrevista(ws, entrevista),
            ws.listar_perguntas(entrevista.id),
            ws.listar_decisoes(),
            ws.ler_glossario(),
        )

    def desfecho(self, ws: Workspace, entrevista: Entrevista) -> str:
        return escrever(self._desfecho(ws, entrevista))

    def bloqueios(self, ws: Workspace, entrevista: Entrevista) -> list[Bloqueio]:
        return bloqueios(
            ws.listar_perguntas(entrevista.id),
            self.requisitos_da_entrevista(ws, entrevista),
            ws.listar_requisitos(),
        )

    def requisitos_da_entrevista(self, ws: Workspace, entrevista: Entrevista) -> list[Requisito]:
        """Requisitos de que a entrevista é dona (`entrevista_dona`): os que o aceite e a publicação dela alcançam."""
        origens = self._origens(ws)
        return [r for r in ws.listar_requisitos() if entrevista_dona(r, *origens) == entrevista.id]

    def requisitos_sem_dona(self, ws: Workspace, entrevista: Entrevista) -> list[Requisito]:
        """Rascunhos que vêm desta e de outra entrevista, ou de alguma que não existe: nenhum aceite os aprova."""
        origens = self._origens(ws)
        return [
            r
            for r in ws.listar_requisitos()
            if r.status is StatusRequisito.RASCUNHO
            and entrevista_dona(r, *origens) is None
            and entrevista.id in entrevistas_ligadas(r, *origens).entrevistas
        ]

    def publicar(
        self,
        usuario: Usuario,
        projeto_id: str,
        entrevista_id: str,
        *,
        chave_rastreador: str,
    ) -> Publicacao:
        ws = self.workspace(projeto_id)
        with _fase_longa(ws) as travar_se_inalterado:
            entrevista = ws.ler_entrevista(entrevista_id)
            maquina(entrevista).disparar(entrevista.status, "publicar", usuario.papeis)
            aprovados = [
                r
                for r in self.requisitos_da_entrevista(ws, entrevista)
                if r.status is StatusRequisito.APROVADO
            ]
            publicados: list[Requisito] = []
            notificar("publicar")
            for r in aprovados:
                item = self.conectores.rastreador.publicar_requisito(r, chave_rastreador)
                markdown = ws.corpo_requisito(r)
                pagina = self.conectores.wiki.publicar_pagina(
                    f"{projeto_id}/requisitos/{r.id}", f"{r.id} — {r.titulo}", markdown
                )
                publicacoes = {**r.publicacoes, "rastreador": item.url, "wiki": pagina.url}
                publicados.append(r.model_copy(update={"publicacoes": publicacoes}))
            mensagem = f"publicar({entrevista_id}): {len(publicados)} requisitos ({', '.join(r.id for r in publicados)})"
            notificar("gravar")
            travar_se_inalterado()
            with ws.transacao(usuario, mensagem) as w:
                for r in publicados:
                    w.salvar_requisito(r)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.publicar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "chave_rastreador": chave_rastreador,
                        "requisitos": [r.id for r in publicados],
                        "publicacoes": {r.id: dict(r.publicacoes) for r in publicados},
                    },
                )
        return Publicacao(
            [r.id for r in publicados],
            [r.publicacoes["rastreador"] for r in publicados],
            [r.publicacoes["wiki"] for r in publicados],
            self._enviar(ws, usuario, entrevista_id, ws.ler_aceite(entrevista_id).tag, automatico=True),
        )
