"""Formatação para as telas: rótulos, Markdown seguro, métrica de RNF e linhas de diff. Funções puras."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict
from markupsafe import Markup

from estudio.config import TAREFAS_LLM
from estudio.domain.models import (
    CategoriaRNF,
    Entrevista,
    NaturezaPergunta,
    Papel,
    Pergunta,
    Requisito,
    SecaoSkill,
    Segmento,
    StatusConversa,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoEntrevista,
    TipoRequisito,
)
from estudio.domain.states import maquina
from estudio.llm import TAREFA_TESTE
from estudio.llm.porta import LLMInfo
from estudio.pipeline.questionamento import (
    Bloqueio,
    ConflitoAberto,
    PerguntaPendente,
    SemCriterio,
    aceita_recomendacao,
    trava,
)
from estudio.servicos import Envio, EstadoEnvio
from estudio.store.workspace import SECOES_SKILL
from estudio.tarefas import EstadoEtapa, EstadoTarefa

# html=False: tag HTML vinda do LLM ou da transcrição sai como texto. O validador de links do markdown-it
# já recusa javascript:, vbscript:, file: e data: fora de imagem.
_MD = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable(
    ["table", "strikethrough"]
)


def _tabela_rolavel(
    self: RendererHTML, tokens: Sequence[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Cada tabela fica num contêiner próprio que rola na horizontal em vez de cortar a última coluna."""
    html = self.renderToken(tokens, idx, options, env)
    abre = tokens[idx].type == "table_open"
    return f'<div class="tabela-rolavel" tabindex="0">{html}' if abre else f"{html}</div>"


_MD.add_render_rule("table_open", _tabela_rolavel)
_MD.add_render_rule("table_close", _tabela_rolavel)


def markdown(texto: str) -> Markup:
    return Markup(_MD.render(texto))


ROTULOS: dict[object, str] = {
    Papel.AREA: "Área de negócio",
    Papel.APROVADOR: "Aprovador",
    Papel.ADMIN: "Admin",
    TipoRequisito.FUNCIONAL: "Funcional",
    TipoRequisito.NAO_FUNCIONAL: "Não funcional",
    TipoRequisito.REGRA_NEGOCIO: "Regra de negócio",
    StatusRequisito.RASCUNHO: "Rascunho",
    StatusRequisito.APROVADO: "Aprovado",
    StatusRequisito.REJEITADO: "Rejeitado",
    StatusEntrevista.CRIADA: "Criada",
    StatusEntrevista.EM_ENTREVISTA: "Em conversa",
    StatusEntrevista.TRANSCRICOES_CARREGADAS: "Transcrições carregadas",
    StatusEntrevista.ANALISADA: "Analisada",
    StatusEntrevista.EM_QUESTIONAMENTO: "Em questionamento",
    StatusEntrevista.ENTENDIMENTO_CONFIRMADO: "Entendimento confirmado",
    StatusEntrevista.ACEITA: "Aceita",
    StatusConversa.ENQUADRANDO: "Enquadrando",
    StatusConversa.ELICITANDO: "Em entrevista",
    StatusConversa.SUFICIENTE: "Encerrada",
    StatusPergunta.ABERTA: "Aberta",
    StatusPergunta.RESPONDIDA: "Respondida",
    StatusPergunta.RESOLVIDA_POR_FONTE: "Resolvida por fonte",
    StatusPergunta.DESCARTADA: "Descartada",
    StatusPergunta.SUSPENSA: "Suspensa",
    NaturezaPergunta.FATO: "Fato",
    NaturezaPergunta.DECISAO: "Decisão",
    NaturezaPergunta.TECNICA: "Técnica",
    EstadoTarefa.NA_FILA: "Na fila",
    EstadoTarefa.RODANDO: "Em andamento",
    EstadoTarefa.CONCLUIDA: "Concluída",
    EstadoTarefa.FALHOU: "Falhou",
    EstadoTarefa.CANCELADA: "Cancelada",
    EstadoEtapa.PENDENTE: "A fazer",
    EstadoEtapa.RODANDO: "Em andamento",
    EstadoEtapa.FEITA: "Feita",
    EstadoEtapa.FALHOU: "Falhou",
    EstadoEtapa.PULADA: "Não foi preciso",
    Segmento.PF: "Pessoa física",
    Segmento.PJ: "Pessoa jurídica",
    Segmento.AMBOS: "PF e PJ",
    **{c: c.nome.capitalize() for c in CategoriaRNF},
}


def rotulo(valor: object) -> str:
    return ROTULOS.get(valor, str(getattr(valor, "value", valor)))


# O status nunca depende só da cor: cada selo leva um ícone do sprite (lucide) e o texto.
ICONES: dict[object, str] = {
    StatusEntrevista.CRIADA: "circle-dashed",
    StatusEntrevista.EM_ENTREVISTA: "messages-square",
    StatusEntrevista.TRANSCRICOES_CARREGADAS: "file-up",
    StatusEntrevista.ANALISADA: "sparkles",
    StatusEntrevista.EM_QUESTIONAMENTO: "message-circle-question",
    StatusEntrevista.ENTENDIMENTO_CONFIRMADO: "badge-check",
    StatusEntrevista.ACEITA: "file-check",
    StatusConversa.ENQUADRANDO: "route",
    StatusConversa.ELICITANDO: "messages-square",
    StatusConversa.SUFICIENTE: "circle-check",
    StatusRequisito.RASCUNHO: "pencil",
    StatusRequisito.APROVADO: "badge-check",
    StatusRequisito.REJEITADO: "ban",
    StatusPergunta.ABERTA: "circle-dashed",
    StatusPergunta.RESPONDIDA: "circle-check",
    StatusPergunta.RESOLVIDA_POR_FONTE: "database",
    StatusPergunta.SUSPENSA: "circle-pause",
    StatusPergunta.DESCARTADA: "circle-x",
    TipoRequisito.FUNCIONAL: "list-checks",
    TipoRequisito.NAO_FUNCIONAL: "gauge",
    TipoRequisito.REGRA_NEGOCIO: "scale",
    NaturezaPergunta.FATO: "database",
    NaturezaPergunta.DECISAO: "scale",
    NaturezaPergunta.TECNICA: "plug",
    EstadoTarefa.NA_FILA: "hourglass",
    EstadoTarefa.RODANDO: "loader-circle",
    EstadoTarefa.CONCLUIDA: "circle-check",
    EstadoTarefa.FALHOU: "circle-x",
    EstadoTarefa.CANCELADA: "circle-stop",
    EstadoEtapa.PENDENTE: "circle-dashed",
    EstadoEtapa.RODANDO: "loader-circle",
    EstadoEtapa.FEITA: "circle-check",
    EstadoEtapa.FALHOU: "circle-x",
    EstadoEtapa.PULADA: "circle-dot",
}

# Etapa de uma tarefa em segundo plano: as tarefas do LLM mais os passos que gravam.
ROTULOS_ETAPAS: dict[str, str] = {
    **TAREFAS_LLM,
    "gravar": "Gravar no repositório do projeto",
    "publicar": "Enviar ao rastreador e à wiki",
    "enviar": "Enviar ao repositório remoto",
    TAREFA_TESTE: "Chamada de teste ao modelo",
}


def texto_envio(envio: Envio, automatico: bool = True) -> str:
    if envio.estado is EstadoEnvio.PENDENTE and not automatico:
        return (
            "O envio automático está desligado nas Configurações: o aceite ficou só neste servidor até alguém da "
            "aprovação clicar em Enviar ao repositório remoto."
        )
    match envio.estado:
        case EstadoEnvio.ENVIADO:
            return "Repositório e tag enviados ao repositório remoto."
        case EstadoEnvio.FALHOU:
            return f"Aceite gravado; envio ao repositório remoto falhou: {envio.erro}. Tente de novo."
        case EstadoEnvio.SEM_REMOTE:
            return "O aceite ficou só no repositório local: o projeto não tem repositório remoto configurado."
        case EstadoEnvio.PENDENTE:
            return "O aceite ainda não foi enviado ao repositório remoto."


def icone_de(valor: object) -> str:
    return ICONES.get(valor, "circle-dot")


MESMA_ETAPA = {StatusEntrevista.EM_ENTREVISTA: StatusEntrevista.TRANSCRICOES_CARREGADAS}
# Ciclo de vida da entrevista, na ordem do stepper.
CICLO_ENTREVISTA = [s for s in StatusEntrevista if s not in MESMA_ETAPA]


def ciclo_entrevista(e: Entrevista) -> list[StatusEntrevista]:
    usados = maquina(e).estados
    porta = MESMA_ETAPA.get(e.status)
    return [e.status if s is porta else s for s in CICLO_ENTREVISTA if s in usados]


ABAS_ENTREVISTA = (
    ("visao", "", "Visão geral"),
    ("conversa", "/conversa", "Conversa"),
    ("questionamento", "/questionamento", "Questionamento"),
    ("arvore", "/arvore", "Árvore de decisão"),
    ("respostas", "/respostas", "Perguntas e respostas"),
    ("custo", "/custo", "Custo"),
    ("publicar", "/publicar", "Publicação"),
)
# O evento da máquina de estados sem o qual a aba nunca tem o que mostrar.
EVENTO_DA_ABA = {
    "questionamento": "iniciar_questionamento",
    "arvore": "iniciar_questionamento",
    "respostas": "iniciar_questionamento",
    "publicar": "publicar",
}


def abas_entrevista(e: Entrevista) -> list[tuple[str, str, str]]:
    m = maquina(e)
    return [a for a in ABAS_ENTREVISTA if a[0] not in EVENTO_DA_ABA or m.tem_evento(EVENTO_DA_ABA[a[0]])]


def etapa(status: StatusEntrevista) -> int:
    return CICLO_ENTREVISTA.index(MESMA_ETAPA.get(status, status)) + 1


ICONES_PERGUNTA = {
    StatusPergunta.ABERTA: "○",
    StatusPergunta.RESPONDIDA: "✓",
    StatusPergunta.RESOLVIDA_POR_FONTE: "◆",
    StatusPergunta.SUSPENSA: "⏸",
    StatusPergunta.DESCARTADA: "✕",
}


@dataclass(frozen=True)
class NoArvore:
    pergunta: Pergunta
    filhos: list[NoArvore]
    outros_pais: list[str]  # dependências além do pai visual, que é a primeira
    aguarda: list[str]  # dependências ainda pendentes


@dataclass(frozen=True)
class GrupoRodada:
    rodada: int | None
    nos: list[NoArvore]


def arvore(perguntas: Sequence[Pergunta]) -> list[GrupoRodada]:
    """Perguntas por rodada da raiz e por dependência. Num DAG, o pai visual é a primeira dependência viva."""
    vivas = {p.id: p for p in perguntas if p.status is not StatusPergunta.DESCARTADA}
    pai = {pid: next((d for d in p.depende_de if d in vivas), None) for pid, p in vivas.items()}
    filhos: dict[str | None, list[Pergunta]] = {}
    for p in vivas.values():
        filhos.setdefault(pai[p.id], []).append(p)
    for lista in filhos.values():
        lista.sort(key=lambda p: (p.rodada or 10**6, p.id))

    def no(p: Pergunta, caminho: frozenset[str]) -> NoArvore:
        deps = [d for d in p.depende_de if d in vivas]
        return NoArvore(
            p,
            [no(f, caminho | {p.id}) for f in filhos.get(p.id, []) if f.id not in caminho],
            [d for d in deps if d != pai[p.id]],
            [d for d in deps if trava(vivas[d])],
        )

    grupos: dict[int | None, list[NoArvore]] = {}
    for raiz in filhos.get(None, []):
        grupos.setdefault(raiz.rodada, []).append(no(raiz, frozenset()))
    return [GrupoRodada(r, nos) for r, nos in sorted(grupos.items(), key=lambda g: g[0] or 0)]


def escolha_do_rascunho(p: Pergunta) -> tuple[str, str]:
    """Como o rascunho volta ao formulário: ("sim" | número da opção | "outra" | "", texto livre)."""
    texto = (p.rascunho or "").strip()
    if not texto:
        return "", ""
    if aceita_recomendacao(texto):
        return "sim", ""
    if texto.isdigit() and 1 <= int(texto) <= len(p.opcoes):
        return texto, ""
    return "outra", texto


# Botões das máquinas de estado: o evento é o que `states` oferece; aqui só o texto e a confirmação.
EVENTOS_REQUISITO = {"rejeitar": "Rejeitar"}
EVENTOS_ENTREVISTA = {
    "analisar": ("Analisar transcrições", "analisar"),
    "iniciar_questionamento": ("Iniciar questionamento", "questionamento/iniciar"),
    "confirmar_entendimento": ("Confirmar entendimento compartilhado", "confirmar"),
    "reabrir": ("Reabrir questionamento", "reabrir"),
}

# Número com unidade de medida: o que torna um RNF verificável. Sem ele, a tela marca o RNF como sem métrica.
_METRICA = re.compile(
    r"\b(?:até |no máximo |mínimo de |pelo menos |acima de |abaixo de )?\d+(?:[.,]\d+)?\s*"
    r"(?:%|ms\b|milissegundos?|segundos?|s\b|minutos?|min\b|horas?|h\b|dias(?: úteis)?|dia\b|meses|mês|anos?|"
    r"requisições|transações|usuários|acessos|tps\b|rps\b|mb\b|gb\b|vezes)",
    re.IGNORECASE,
)


def metrica(r: Requisito) -> str | None:
    for texto in (r.descricao, *r.criterios_aceite, r.titulo):
        m = _METRICA.search(texto)
        if m:
            return m.group(0).strip()
    return None


@dataclass(frozen=True)
class LinhaDiff:
    texto: str
    classe: str


def linhas_diff(diff: str) -> list[LinhaDiff]:
    def classe(linha: str) -> str:
        if linha.startswith(("+++", "---", "diff ", "index ")):
            return "meta"
        if linha.startswith("@@"):
            return "trecho"
        return {"+": "add", "-": "del"}.get(linha[:1], "ctx")

    return [LinhaDiff(linha, classe(linha)) for linha in diff.splitlines()]


def evidencia_href(evidencia: str | None, rota_memoria: str) -> str | None:
    """Link clicável da evidência: http(s) direto; `memoria://` (conectores fake) abre a página da semente."""
    if not evidencia:
        return None
    if evidencia.startswith(("https://", "http://")):
        return evidencia
    if evidencia.startswith("memoria://"):
        return rota_memoria
    return None


def externo(url: str) -> bool:
    return url.startswith(("https://", "http://"))


# ---------- números e dinheiro em pt-BR ----------


def milhar(n: float) -> str:
    """12345 -> 12.345."""
    return f"{n:,.0f}".replace(",", ".")


def _decimal(v: float, casas: int) -> str:
    return f"{v:,.{casas}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def usd(v: float) -> str:
    """US$ 1,42; valores abaixo de 1 centavo ganham 4 casas, para o custo de uma chamada não sumir."""
    return f"US$ {_decimal(v, 4 if 0 < abs(v) < 0.01 else 2)}"


def brl(v: float | None) -> str:
    return "—" if v is None else f"R$ {_decimal(v, 4 if 0 < abs(v) < 0.01 else 2)}"


def duracao_ms(ms: int) -> str:
    """Duração legível: 850 ms, 12 s, 4 min 05 s, 1 h 02 min."""
    if ms < 1000:
        return f"{ms} ms"
    s = ms // 1000
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


# Origem do custo de LLM: só "provedor" é valor cobrado; as outras são estimativas e a tela diz isso.
ORIGEM_CUSTO: dict[str, tuple[str, str, str]] = {
    "provedor": ("Informado pelo provedor", "sucesso", "badge-check"),
    "tabela": ("Estimativa pela tabela de preços", "estimativa", "receipt"),
    "desconhecido": ("Estimativa parcial: há chamadas sem preço", "erro", "circle-help"),
}


@dataclass(frozen=True)
class SeloLLM:
    rotulo: str
    modelo: str
    pago: bool


# Provedor em execução -> (rótulo, gera custo real). O compatível com OpenAI pode ser um Ollama local e
# gratuito, mas a tela não sabe: avisa como pago. Provedor fora do mapa também conta como pago.
PROVEDORES_LLM: dict[str, tuple[str, bool]] = {
    "claude_code": ("Claude Code", True),
    "anthropic": ("Claude API", True),
    "openai_compat": ("API compatível com OpenAI", True),
    "fake": ("Demonstração offline", False),
}


def selo_llm(info: LLMInfo) -> SeloLLM:
    rotulo, pago = PROVEDORES_LLM.get(info.provedor, (info.provedor, True))
    return SeloLLM(rotulo, info.modelo, pago)


# ---------- frente projeto: passos do critério de aceite ----------

_PASSO_GHERKIN = re.compile(r"(?:^|\s+)(Dado|Dada|Dados|Dadas|Quando|Então|Mas|E)\s+")


def passos_gherkin(texto: str) -> list[tuple[str, str]]:
    """ "Dado x Quando y Então z" em [("Dado", "x"), ("Quando", "y"), ("Então", "z")], um passo por linha na tela.
    Texto que não começa por palavra-chave do Gherkin fica num passo só, sem palavra-chave."""
    partes = _PASSO_GHERKIN.split(texto.strip())
    if len(partes) < 3 or partes[0]:
        return [("", texto.strip())]
    return [(partes[k], partes[k + 1].strip()) for k in range(1, len(partes) - 1, 2)]


# ---------- frente entrevista: próximos passos ----------


@dataclass(frozen=True)
class Passo:
    rotulo: str
    descricao: str
    tempo: str
    icone: str
    destino: str
    post: bool
    motivo: str = ""

    @property
    def habilitado(self) -> bool:
        return not self.motivo


_PASSOS_POR_PRIORIDADE: dict[str, Passo] = {
    "propor_verdades": Passo(
        "Propor as verdades",
        "O modelo lê as transcrições e propõe as verdades e os mandatos do projeto, cada um com o trecho que o "
        "sustenta. Nada vale antes do aceite.",
        "Cerca de 1 minuto com o modelo real. Roda em segundo plano e avisa quando terminar.",
        "sparkles",
        "/verdades/propor",
        post=True,
    ),
    "aceitar_verdades": Passo(
        "Aceitar as verdades",
        "As verdades propostas passam a valer para o projeto inteiro. Requisito aprovado que se apoiava numa "
        "verdade trocada volta a rascunho, e a entrevista dele espera novo aceite.",
        "Na hora.",
        "badge-check",
        "/verdades/aceitar",
        post=True,
    ),
    "propor_verdades_da_conversa": Passo(
        "Continuar a conversa",
        "Responda ao entrevistador. Quando vocês concordarem que basta, as verdades são propostas a partir das "
        "suas falas.",
        "Cada resposta do entrevistador leva alguns segundos.",
        "messages-square",
        "/conversa",
        post=False,
    ),
    "propor_skill": Passo(
        "Propor a skill",
        "O modelo lê as transcrições e propõe os itens da skill: quando usar, termos, regras, exceções, papéis, erros "
        "comuns e o que sempre perguntar. Cada um traz o trecho que o sustenta. Nada vale antes do aceite.",
        "Cerca de 1 minuto com o modelo real. Roda em segundo plano e avisa quando terminar.",
        "sparkles",
        "/skill/propor",
        post=True,
    ),
    "aceitar_skill": Passo(
        "Aceitar a skill",
        "As entrevistas deste projeto passam a poder escolher a skill. A versão nova vale na próxima resposta do "
        "entrevistador, também nas entrevistas em andamento que já a escolheram.",
        "Na hora.",
        "badge-check",
        "/skill/aceitar",
        post=True,
    ),
    "propor_skill_da_conversa": Passo(
        "Continuar a conversa",
        "Responda ao entrevistador. Quando vocês concordarem que basta, a skill é proposta a partir das suas falas.",
        "Cada resposta do entrevistador leva alguns segundos.",
        "messages-square",
        "/conversa",
        post=False,
    ),
    "analisar": Passo(
        "Analisar transcrições",
        "O modelo lê as transcrições e gera requisitos, diagramas, perguntas para a área e glossário.",
        "Cerca de 5 minutos com o modelo real. Roda em segundo plano e avisa quando terminar.",
        "sparkles",
        "/analisar",
        post=True,
    ),
    "iniciar_questionamento": Passo(
        "Iniciar questionamento",
        "Busca nas fontes de conhecimento os fatos que já têm resposta e abre a rodada 1 para a área.",
        "Até alguns minutos, conforme os fatos a buscar. Roda em segundo plano.",
        "message-circle-question",
        "/questionamento/iniciar",
        post=True,
    ),
    "confirmar_entendimento": Passo(
        "Confirmar entendimento compartilhado",
        "Revise o desfecho e confirme: confirmar é concordar com ele. Fecha o questionamento e libera a entrevista "
        "para o aceite de engenharia ou arquitetura.",
        "Na hora.",
        "badge-check",
        "/confirmar",
        post=False,
    ),
    "responder": Passo(
        "Abrir o questionamento",
        "Responda às perguntas da rodada. Cada envio incorpora as respostas aos requisitos e diagramas.",
        "De 1 a 4 minutos por envio, em segundo plano. O rascunho fica salvo enquanto você escreve.",
        "messages-square",
        "/questionamento",
        post=False,
    ),
    "aceitar": Passo(
        "Aceitar entrevista",
        "Aceite formal de engenharia ou arquitetura, sobre o desfecho que a área confirmou. Aprova de uma vez os "
        "requisitos em rascunho desta entrevista, gera os diagramas definitivos e marca a tag do aceite no "
        "repositório; os rejeitados ficam como estão. Ou devolva à área com um motivo.",
        "Cerca de 2 minutos com o modelo real, em segundo plano.",
        "file-check",
        "/aceitar",
        post=False,
    ),
    "publicar": Passo(
        "Publicar",
        "Opcional: o aceite já vale sem publicar. Envia os requisitos aprovados ao rastreador e à wiki e grava os "
        "links em cada requisito.",
        "Em geral menos de 1 minuto, em segundo plano.",
        "rocket",
        "/publicar",
        post=False,
    ),
    "enviar": Passo(
        "Ver o aceite",
        "A tag, os diagramas definitivos e o envio ao repositório remoto. Reenvie, se o envio falhou.",
        "Na hora.",
        "git-branch",
        "/aceitar",
        post=False,
    ),
    "novo_ciclo": Passo(
        "Abrir novo ciclo",
        "Uma entrevista nova por chat, ligada a esta, para o que mudou ou faltou. O entrevistador já conhece os "
        "requisitos aprovados; se um deles mudar, ele volta a rascunho e esta entrevista passa por novo aceite.",
        "Cada resposta do entrevistador leva alguns segundos.",
        "refresh-cw",
        "#novo-ciclo",
        post=False,
    ),
    "reabrir": Passo(
        "Reabrir questionamento",
        "Volta ao questionamento para rever respostas antes do aceite.",
        "Na hora.",
        "rotate-ccw",
        "/reabrir",
        post=True,
    ),
    "alterar_resposta": Passo(
        "Rever uma resposta",
        "Escolha a pergunta na árvore de decisão. O impacto nas perguntas e nos requisitos aparece antes de gravar.",
        "A avaliação do impacto leva até 1 minuto, em segundo plano.",
        "network",
        "/arvore",
        post=False,
    ),
    "carregar_transcricao": Passo(
        "Carregar transcrições",
        "Envie os arquivos da entrevista. CPF, e-mail, telefone e outros dados pessoais saem antes de gravar.",
        "Alguns segundos.",
        "file-up",
        "#carregar",
        post=False,
    ),
    "conversar": Passo(
        "Entrevistar por chat",
        "Em vez de carregar transcrições, conte ao entrevistador o que você quer. Ele pergunta em rodadas curtas, de até três perguntas com recomendação, "
        "até vocês concordarem que basta; então a conversa vira a transcrição desta entrevista.",
        "Cada resposta do entrevistador leva alguns segundos.",
        "messages-square",
        "/conversa",
        post=False,
    ),
    "analisar_conversa": Passo(
        "Continuar a conversa",
        "Responda ao entrevistador. Quando ele propuser encerrar e você concordar, a análise roda sobre as suas "
        "falas.",
        "Cada resposta do entrevistador leva alguns segundos.",
        "messages-square",
        "/conversa",
        post=False,
    ),
}
_SEM_CONFIRMAR = (
    "Libera quando não houver pergunta aberta ou suspensa, conflito em aberto nem requisito funcional sem "
    "critério de aceite."
)
PARTICIPOU = (
    "Você participou desta entrevista, ou de outra de onde vem decisão do desfecho dela, e quem participou não pode "
    "aceitá-la. O aceite fica com outra pessoa de engenharia ou arquitetura."
)

SKILL_VAZIA = (
    "A proposta não trouxe nenhum item com trecho da transcrição, então não há o que aceitar. A área propõe a skill de "
    "novo."
)


def passos_entrevista(eventos: Sequence[str], questionando: bool, pode_confirmar: bool) -> list[Passo]:
    disponiveis = set(eventos) | ({"responder"} if questionando else set())
    bloqueado = {} if pode_confirmar else {"confirmar_entendimento": _SEM_CONFIRMAR}
    return [
        Passo(p.rotulo, p.descricao, p.tempo, p.icone, p.destino, p.post, bloqueado[chave])
        if chave in bloqueado
        else p
        for chave, p in _PASSOS_POR_PRIORIDADE.items()
        if chave in disponiveis
    ]


# ---------- frente entrevista: o que muda com o tipo dela ----------


@dataclass(frozen=True)
class TextosDaConversa:
    """O que a tela da conversa diz em cada tipo de entrevista: como ela começa e o que o fim dela dispara."""

    convite: str
    pergunta: str
    roda: str
    encerrar: str
    depois: str
    disparar: str


_CONVITE = (
    "Conte ao entrevistador o que você quer que mude ou passe a existir. Ele propõe o enquadramento e pergunta até "
    "vocês concordarem que basta."
)
_PERGUNTA = "O que você quer que mude ou passe a existir?"
TEXTOS_DA_CONVERSA = {
    TipoEntrevista.NEGOCIO: TextosDaConversa(
        _CONVITE,
        _PERGUNTA,
        "A análise roda em segundo plano.",
        "Concordo: encerrar e analisar",
        "A análise transforma as falas em requisitos, diagramas e perguntas.",
        "Analisar a conversa",
    ),
    TipoEntrevista.FUNDACAO: TextosDaConversa(
        _CONVITE,
        _PERGUNTA,
        "A proposta das verdades roda em segundo plano.",
        "Concordo: encerrar e propor as verdades",
        "As suas falas viram a proposta das verdades do projeto, que valem depois do aceite.",
        "Propor as verdades",
    ),
    TipoEntrevista.SKILL: TextosDaConversa(
        "Conte ao entrevistador que assunto você quer ensinar. Ele pergunta pelos termos, pelas regras e pelas "
        "exceções até vocês concordarem que basta.",
        "O que você quer ensinar sobre este assunto?",
        "A proposta da skill roda em segundo plano.",
        "Concordo: encerrar e propor a skill",
        "As suas falas viram a proposta da skill do projeto, que as entrevistas podem escolher depois do aceite.",
        "Propor a skill",
    ),
}
# O `SKILL.md` chama de checklist o que a tela mostra como perguntas.
SECOES_DA_SKILL = {**SECOES_SKILL, SecaoSkill.PERGUNTA: "O que sempre perguntar"}


class Link(NamedTuple):
    id: str
    href: str


@dataclass(frozen=True)
class ItemBloqueio:
    icone: str
    ids: list[Link]
    texto: str


def itens_bloqueio(bloqueios: Sequence[Bloqueio], projeto_id: str) -> list[ItemBloqueio]:
    def requisito(i: str) -> Link:
        return Link(i, f"/projetos/{projeto_id}/requisitos/{i}")

    def pergunta(i: str) -> Link:
        return Link(i, f"/projetos/{projeto_id}/perguntas/{i}")

    itens = []
    for b in bloqueios:
        match b:
            case PerguntaPendente(pergunta=p, status=StatusPergunta.SUSPENSA):
                itens.append(
                    ItemBloqueio(
                        "circle-pause",
                        [pergunta(p)],
                        "Pergunta suspensa: espera a nova resposta de um pré-requisito.",
                    )
                )
            case PerguntaPendente(pergunta=p):
                itens.append(
                    ItemBloqueio(
                        "circle-dashed",
                        [pergunta(p)],
                        "Pergunta aberta: falta a resposta.",
                    )
                )
            case ConflitoAberto(requisito=a, com=c):
                itens.append(
                    ItemBloqueio(
                        "arrow-right-left",
                        [requisito(a), requisito(c)],
                        "Requisitos em conflito: rejeite um deles.",
                    )
                )
            case SemCriterio(requisito=r):
                itens.append(
                    ItemBloqueio("list-checks", [requisito(r)], "Requisito funcional sem critério de aceite.")
                )
    return itens
