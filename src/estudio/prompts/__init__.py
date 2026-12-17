"""Prompts versionados por tarefa, perfis de domínio e formato único da mensagem do usuário.

Cada `<tarefa>.md` começa com um cabeçalho YAML que traz `versao:`. O texto de sistema enviado ao LLM é
`_comum.md` + `<tarefa>.md`, com cada marcador `{{chave}}` trocado pelo trecho do perfil de domínio. A versão
composta vai para o relatório da análise (auditoria).

Um perfil de domínio é uma skill no formato padrão de skills de agentes: `src/estudio/skills/<id>/SKILL.md`, com
`name`, `description` e `metadata` (`versao`, `nome`) no cabeçalho YAML, depois uma seção `## <chave>` por
marcador. Um domínio novo é uma pasta nova.

A mensagem do usuário tem duas seções: o contexto em JSON e a transcrição, uma linha por segmento:
`[TRN-0001 #12 00:01:02 | Nome (Papel)] texto`. O LLM fake lê o mesmo formato com `ler_usuario`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import MappingProxyType

import yaml

from estudio.domain.models import SegmentoTranscricao, Transcricao

ACEITE = {f"aceite_{t}": t for t in ("processos", "sequencias", "workflows", "jornadas")}
_COM_ARQUIVO = (
    "requisitos",
    "processos",
    "sequencias",
    "workflows",
    "jornadas",
    "perguntas",
    "sugerir_rnf",
    "materializar_rnf",
    "glossario",
    "incorporar_resposta",
    "resolver_fato",
    "avaliar_impacto",
    "enquadrar",
    "entrevistar",
    "ilustrar",
)
TAREFAS = (*_COM_ARQUIVO, *ACEITE)

_DIR = Path(__file__).parent
_SKILLS = _DIR.parent / "skills"
_CABECALHO = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_MARCADOR = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
_SECAO = re.compile(r"^## (.*)$", re.MULTILINE)
_LINHA = re.compile(
    r"^\[(?P<trn>[A-Z]{2,5}-\d{4}) #(?P<n>\d+)(?: (?P<inicio>\d{2}:\d{2}:\d{2}))?(?: \| (?P<falante>[^\]]+))?\] "
    r"(?P<texto>.*)$"
)
_CONTEXTO = re.compile(r"^# Contexto\n```json\n(?P<json>.*?)\n```$", re.DOTALL | re.MULTILINE)


class DominioInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    tarefa: str
    versao: str
    texto: str


@dataclass(frozen=True)
class PerfilDominio:
    id: str
    nome: str
    versao: str
    trechos: Mapping[str, str]


def dominios(diretorio: Path = _SKILLS) -> list[str]:
    """Os perfis instalados: uma skill por pasta `<id>/SKILL.md`."""
    return sorted(p.parent.name for p in diretorio.glob("*/SKILL.md"))


@cache
def ler_perfil(dominio: str, diretorio: Path = _SKILLS) -> PerfilDominio:
    if dominio not in dominios(diretorio):
        raise DominioInvalido(f"domínio sem perfil: {dominio!r}; perfis: {', '.join(dominios(diretorio))}")
    cabecalho, corpo = _ler(diretorio / dominio / "SKILL.md")
    if cabecalho.get("name") != dominio or not cabecalho.get("description"):
        raise DominioInvalido(f"skill {dominio}: o cabeçalho precisa de name igual à pasta e de description")
    meta = cabecalho.get("metadata") or {}
    antes, *secoes = _SECAO.split(corpo)
    chaves = secoes[::2]
    if antes.strip() or len(set(chaves)) < len(chaves):
        raise DominioInvalido(f"perfil {dominio}: texto antes da primeira seção ou seção repetida")
    trechos = {chave: trecho.strip("\n") for chave, trecho in zip(chaves, secoes[1::2], strict=True)}
    return PerfilDominio(dominio, str(meta["nome"]), str(meta["versao"]), MappingProxyType(trechos))


def compor(tarefa: str, perfil: PerfilDominio) -> Prompt:
    """`_comum` + tarefa com os marcadores trocados pelos trechos do perfil.

    O perfil precisa ter exatamente as chaves que os prompts usam: chave faltando, chave sobrando ou `{{`
    restante depois da troca levantam `DominioInvalido`.
    """
    if tarefa not in TAREFAS:
        raise KeyError(f"tarefa sem prompt: {tarefa}")
    faltam = sorted(_marcadores() - set(perfil.trechos))
    sobram = sorted(set(perfil.trechos) - _marcadores())
    if faltam or sobram:
        raise DominioInvalido(
            f"perfil {perfil.id}: marcadores sem trecho {faltam}; trechos que nenhum prompt usa {sobram}"
        )
    versao_comum, comum = _prompt("_comum")
    if tarefa in ACEITE:
        (versao_base, base), (versao, variante) = _prompt(ACEITE[tarefa]), _prompt("aceite")
        texto, versao = f"{base}\n\n{variante}", f"{versao}+{ACEITE[tarefa]}@{versao_base}"
    else:
        versao, texto = _prompt(tarefa)
    composto = _MARCADOR.sub(lambda m: perfil.trechos[m[1]], f"{comum}\n\n{texto}")
    if "{{" in composto:
        raise DominioInvalido(
            f"perfil {perfil.id}: o prompt de {tarefa} ainda tem '{{{{' depois da composição"
        )
    return Prompt(
        tarefa, f"{tarefa}@{versao}+comum@{versao_comum}+dominio:{perfil.id}@{perfil.versao}", composto
    )


@cache
def carregar(tarefa: str, dominio: str) -> Prompt:
    return compor(tarefa, ler_perfil(dominio))


@cache
def _marcadores() -> frozenset[str]:
    return frozenset(
        c for nome in ("_comum", "aceite", *_COM_ARQUIVO) for c in _MARCADOR.findall(_prompt(nome)[1])
    )


@cache
def _prompt(nome: str) -> tuple[str, str]:
    cabecalho, corpo = _ler(_DIR / f"{nome}.md")
    return str(cabecalho["versao"]), corpo.strip()


def _ler(arquivo: Path) -> tuple[dict, str]:
    bruto = arquivo.read_text(encoding="utf-8")
    m = _CABECALHO.match(bruto)
    if m is None:
        raise ValueError(f"{arquivo.name} sem cabeçalho YAML")
    return yaml.safe_load(m.group(1)), bruto[m.end() :]


@dataclass(frozen=True)
class Linha:
    transcricao_id: str
    segmento: SegmentoTranscricao


def montar_usuario(contexto: dict, transcricoes: Iterable[Transcricao] = ()) -> str:
    partes = ["# Contexto", "```json", json.dumps(contexto, ensure_ascii=False, indent=2), "```"]
    linhas = [_formatar(t.id, s) for t in transcricoes for s in t.segmentos]
    if linhas:
        partes += ["", "# Transcrição", *linhas]
    return "\n".join(partes)


def _formatar(trn: str, s: SegmentoTranscricao) -> str:
    inicio = f" {s.inicio}" if s.inicio else ""
    falante = f" | {s.rotulo}" if s.rotulo else ""
    return f"[{trn} #{s.n}{inicio}{falante}] {s.texto}"


def ler_usuario(texto: str) -> tuple[dict, list[Linha]]:
    m = _CONTEXTO.search(texto)
    contexto = json.loads(m.group("json")) if m else {}
    linhas = []
    for bruta in texto.splitlines():
        lm = _LINHA.match(bruta)
        if lm:
            falante, so_contexto = SegmentoTranscricao.do_rotulo(lm["falante"])
            seg = SegmentoTranscricao(
                n=int(lm["n"]), falante=falante, inicio=lm["inicio"], texto=lm["texto"], contexto=so_contexto
            )
            linhas.append(Linha(lm["trn"], seg))
    return contexto, linhas
