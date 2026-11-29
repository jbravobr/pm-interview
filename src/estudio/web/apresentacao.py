"""Formatação para as telas: rótulos, Markdown seguro, métrica de RNF e linhas de diff. Funções puras."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict
from markupsafe import Markup

from estudio.domain.models import (
    CategoriaRNF,
    Papel,
    Requisito,
    Segmento,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
)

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
    Papel.ANALISTA: "Analista",
    Papel.AREA_NEGOCIO: "Área de negócio",
    Papel.APROVADOR: "Aprovador",
    Papel.ADMIN: "Admin",
    TipoRequisito.FUNCIONAL: "Funcional",
    TipoRequisito.NAO_FUNCIONAL: "Não funcional",
    TipoRequisito.REGRA_NEGOCIO: "Regra de negócio",
    StatusRequisito.RASCUNHO: "Rascunho",
    StatusRequisito.EM_REVISAO: "Em revisão",
    StatusRequisito.VALIDADO: "Validado",
    StatusRequisito.APROVADO: "Aprovado",
    StatusRequisito.PUBLICADO: "Publicado",
    StatusRequisito.REJEITADO: "Rejeitado",
    StatusEntrevista.CRIADA: "Criada",
    StatusEntrevista.TRANSCRICOES_CARREGADAS: "Transcrições carregadas",
    StatusEntrevista.ANALISADA: "Analisada",
    StatusEntrevista.EM_QUESTIONAMENTO: "Em questionamento",
    StatusEntrevista.ENTENDIMENTO_CONFIRMADO: "Entendimento confirmado",
    StatusEntrevista.PUBLICADA: "Publicada",
    StatusPergunta.ABERTA: "Aberta",
    StatusPergunta.RESPONDIDA: "Respondida",
    StatusPergunta.RESOLVIDA_POR_FONTE: "Resolvida por fonte",
    StatusPergunta.DESCARTADA: "Descartada",
    Segmento.PF: "Pessoa física",
    Segmento.PJ: "Pessoa jurídica",
    Segmento.AMBOS: "PF e PJ",
    **{c: c.value.capitalize() for c in CategoriaRNF},
    CategoriaRNF.SEGURANCA: "Segurança",
}


def rotulo(valor: object) -> str:
    return ROTULOS.get(valor, str(getattr(valor, "value", valor)))


# Botões das máquinas de estado: o evento é o que `states` oferece; aqui só o texto e a confirmação.
EVENTOS_REQUISITO = {
    "enviar_revisao": "Enviar para revisão",
    "validar": "Validar",
    "aprovar": "Aprovar",
    "devolver": "Devolver para rascunho",
    "rejeitar": "Rejeitar",
    "revisar": "Reabrir para revisão",
}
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
