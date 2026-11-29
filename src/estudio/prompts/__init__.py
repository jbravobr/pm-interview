"""Prompts versionados por tarefa e formato único da mensagem do usuário.

Cada `<tarefa>.md` começa com um cabeçalho YAML que traz `versao:`. O texto de sistema enviado ao LLM é
`_comum.md` + `<tarefa>.md`; a versão composta vai para o relatório da análise (auditoria).

A mensagem do usuário tem duas seções: o contexto em JSON e a transcrição, uma linha por segmento:
`[TRN-0001 #12 00:01:02 | Nome (Papel)] texto`. O LLM fake lê o mesmo formato com `ler_usuario`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from estudio.domain.models import SegmentoTranscricao, Transcricao

TAREFAS = (
    "requisitos",
    "processos",
    "sequencias",
    "workflows",
    "jornadas",
    "perguntas",
    "glossario",
    "incorporar_resposta",
    "resolver_fato",
    "avaliar_impacto",
)

_DIR = Path(__file__).parent
_CABECALHO = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_LINHA = re.compile(
    r"^\[(?P<trn>[A-Z]{2,5}-\d{4}) #(?P<n>\d+)(?: (?P<inicio>\d{2}:\d{2}:\d{2}))?(?: \| (?P<falante>[^\]]+))?\] "
    r"(?P<texto>.*)$"
)
_CONTEXTO = re.compile(r"^# Contexto\n```json\n(?P<json>.*?)\n```$", re.DOTALL | re.MULTILINE)


@dataclass(frozen=True)
class Prompt:
    tarefa: str
    versao: str
    texto: str


@cache
def carregar(tarefa: str) -> Prompt:
    if tarefa not in TAREFAS:
        raise KeyError(f"tarefa sem prompt: {tarefa}")
    versao_comum, comum = _ler("_comum")
    versao, texto = _ler(tarefa)
    return Prompt(tarefa, f"{tarefa}@{versao}+comum@{versao_comum}", f"{comum}\n\n{texto}")


def _ler(nome: str) -> tuple[str, str]:
    bruto = (_DIR / f"{nome}.md").read_text(encoding="utf-8")
    m = _CABECALHO.match(bruto)
    if m is None:
        raise ValueError(f"prompt {nome}.md sem cabeçalho YAML")
    return str(yaml.safe_load(m.group(1))["versao"]), bruto[m.end() :].strip()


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
    falante = f" | {s.falante}" if s.falante else ""
    return f"[{trn} #{s.n}{inicio}{falante}] {s.texto}"


def ler_usuario(texto: str) -> tuple[dict, list[Linha]]:
    m = _CONTEXTO.search(texto)
    contexto = json.loads(m.group("json")) if m else {}
    linhas = []
    for bruta in texto.splitlines():
        lm = _LINHA.match(bruta)
        if lm:
            seg = SegmentoTranscricao(
                n=int(lm["n"]), falante=lm["falante"], inicio=lm["inicio"], texto=lm["texto"]
            )
            linhas.append(Linha(lm["trn"], seg))
    return contexto, linhas
