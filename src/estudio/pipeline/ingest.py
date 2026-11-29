"""Fronteira de upload: valida extensão e tamanho e normaliza .txt/.md/.vtt/.docx em segmentos."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

from estudio.domain.models import SegmentoTranscricao

Formato = Literal["txt", "md", "vtt", "docx"]
EXTENSOES: frozenset[str] = frozenset({"txt", "md", "vtt", "docx"})
LIMITE_BYTES = 5 * 1024 * 1024

_TEMPO = r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d+)?"
_FALA = re.compile(
    rf"^\s*(?:\[?(?P<tempo>{_TEMPO})\]?\s*[-–]?\s*)?"
    r"(?:\*{0,2}(?P<falante>[^\W\d_][^:\[\]*,.;!?<>]{0,60}?)\*{0,2}\s*:\*{0,2}\s+)?"
    r"(?P<texto>\S.*)$"
)
_TITULO_MD = re.compile(r"^\s*#{1,6}\s")
_VOZ = re.compile(r"<v(?:\.[\w.-]+)?\s+([^>]+)>")
_TAG = re.compile(r"<[^>]+>")


class ArquivoInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Lido:
    formato: Formato
    segmentos: list[SegmentoTranscricao]


def ler(nome_arquivo: str, conteudo: bytes, limite: int = LIMITE_BYTES) -> Lido:
    formato = PurePath(nome_arquivo).suffix.lower().lstrip(".")
    if formato not in EXTENSOES:
        raise ArquivoInvalido(f"extensão não permitida: '{formato}'; aceitas: {sorted(EXTENSOES)}")
    if len(conteudo) > limite:
        raise ArquivoInvalido(f"arquivo com {len(conteudo)} bytes excede o limite de {limite}")
    if formato == "docx":
        segmentos = _de_linhas(_paragrafos_docx(conteudo))
    elif formato == "vtt":
        segmentos = _de_vtt(_decodificar(conteudo))
    else:
        segmentos = _de_linhas(_decodificar(conteudo).splitlines())
    if not segmentos:
        raise ArquivoInvalido("o arquivo não tem falas")
    return Lido(formato, segmentos)  # type: ignore[arg-type]


def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def _paragrafos_docx(conteudo: bytes) -> list[str]:
    import docx

    try:
        documento = docx.Document(io.BytesIO(conteudo))
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        raise ArquivoInvalido("arquivo .docx inválido") from e
    return [p.text for p in documento.paragraphs]


def _tempo(bruto: str | None) -> str | None:
    if not bruto:
        return None
    partes = [int(p) for p in re.split(r"[.,]", bruto)[0].split(":")]
    h, m, s = ([0] * (3 - len(partes)) + partes)[-3:]
    return f"{h:02d}:{m:02d}:{s:02d}"


def _limpo(texto: str) -> str:
    return " ".join(texto.split())


def _segmento(n: int, falante: str | None, inicio: str | None, texto: str) -> SegmentoTranscricao:
    return SegmentoTranscricao(
        n=n, falante=_limpo(falante) if falante else None, inicio=inicio, texto=_limpo(texto)
    )


def _de_linhas(linhas: list[str]) -> list[SegmentoTranscricao]:
    segmentos: list[SegmentoTranscricao] = []
    for linha in linhas:
        if not linha.strip() or _TITULO_MD.match(linha):
            continue
        m = _FALA.match(linha)
        if m:
            segmentos.append(_segmento(len(segmentos) + 1, m["falante"], _tempo(m["tempo"]), m["texto"]))
    return segmentos


def _de_vtt(texto: str) -> list[SegmentoTranscricao]:
    if not texto.lstrip().startswith("WEBVTT"):
        raise ArquivoInvalido("arquivo .vtt sem cabeçalho WEBVTT")
    segmentos: list[SegmentoTranscricao] = []
    for bloco in re.split(r"\n\s*\n", texto.replace("\r\n", "\n")):
        linhas = [linha for linha in bloco.splitlines() if linha.strip()]
        i = next((k for k, linha in enumerate(linhas) if "-->" in linha), None)
        if i is None:
            continue
        corpo = " ".join(linhas[i + 1 :])
        voz = _VOZ.search(corpo)
        fala = _limpo(_TAG.sub("", corpo))
        if not fala:
            continue
        inicio = _tempo(linhas[i].split("-->")[0].strip())
        if voz:
            segmentos.append(_segmento(len(segmentos) + 1, voz.group(1), inicio, fala))
        else:
            m = _FALA.match(fala)
            segmentos.append(
                _segmento(len(segmentos) + 1, m["falante"] if m else None, inicio, m["texto"] if m else fala)
            )
    return segmentos
