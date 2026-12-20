"""Verificação determinística de fontes: o trecho citado pelo LLM existe na transcrição redigida."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

from estudio.domain.models import Fonte, Requisito, SegmentoTranscricao, Transcricao

TRECHO_MIN_CARACTERES = 8
TRECHO_MIN_PALAVRAS = 3


def normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c)
    )
    return " ".join(sem_acento.split())


def _padrao(trecho: str) -> re.Pattern[str] | None:
    alvo = normalizar(trecho)
    if len(alvo) < TRECHO_MIN_CARACTERES or len(re.findall(r"\w+", alvo)) < TRECHO_MIN_PALAVRAS:
        return None
    return re.compile(rf"(?<!\w){re.escape(alvo)}(?!\w)")


def trecho_presente(trecho: str, texto: str) -> bool:
    padrao = _padrao(trecho)
    return padrao is not None and padrao.search(normalizar(texto)) is not None


@dataclass(frozen=True)
class Descarte:
    item_id: str
    titulo: str
    motivo: str


@dataclass(frozen=True)
class Verificacao:
    aceitos: list[Requisito] = field(default_factory=list)
    descartes: list[Descarte] = field(default_factory=list)
    correcoes: list[str] = field(default_factory=list)


class IndiceTranscricoes:
    def __init__(self, transcricoes: Iterable[Transcricao]):
        self._segmentos: dict[str, dict[int, tuple[SegmentoTranscricao, str]]] = {
            t.id: {s.n: (s, normalizar(s.texto)) for s in t.segmentos if not s.contexto} for t in transcricoes
        }

    def localizar(self, fonte: Fonte) -> Fonte | None:
        """Confere o trecho no segmento indicado; se não está lá, procura em qualquer segmento e corrige.

        Falha fechada: trecho que normaliza para menos de 8 caracteres ou 3 palavras não verifica, e o
        casamento exige fronteira de palavra nas duas pontas.
        """
        padrao = _padrao(fonte.trecho)
        if padrao is None:
            return None
        indicado = self._segmentos.get(fonte.transcricao_id, {}).get(fonte.segmento)
        if indicado and padrao.search(indicado[1]):
            return fonte.model_copy(update={"inicio": indicado[0].inicio})
        ordem = sorted(self._segmentos, key=lambda trn: trn != fonte.transcricao_id)
        for trn in ordem:
            for n, (seg, texto) in self._segmentos[trn].items():
                if padrao.search(texto):
                    return Fonte(transcricao_id=trn, segmento=n, trecho=fonte.trecho, inicio=seg.inicio)
        return None


def fontes_verificadas(indice: IndiceTranscricoes, fontes: Iterable[Fonte]) -> list[Fonte]:
    """As fontes cujo trecho existe na transcrição, sem repetição. Vazia quando nenhuma confere."""
    return list(dict.fromkeys(f for f in map(indice.localizar, fontes) if f is not None))


def verificar_requisitos(
    requisitos: Iterable[Requisito],
    transcricoes: Iterable[Transcricao],
    decisoes_validas: frozenset[str] = frozenset(),
    verdades_validas: frozenset[str] = frozenset(),
) -> Verificacao:
    indice = IndiceTranscricoes(transcricoes)
    resultado = Verificacao()
    for r in requisitos:
        fontes: list[Fonte] = []
        for f in r.fontes:
            achada = indice.localizar(f)
            if achada is None:
                resultado.correcoes.append(f'{r.id}: trecho não encontrado e removido: "{f.trecho}"')
            elif (achada.transcricao_id, achada.segmento) != (f.transcricao_id, f.segmento):
                resultado.correcoes.append(
                    f"{r.id}: fonte {f.transcricao_id} #{f.segmento} corrigida para "
                    f"{achada.transcricao_id} #{achada.segmento}"
                )
            if achada is not None and achada not in fontes:
                fontes.append(achada)
        decisoes = [d for d in r.decisoes if d in decisoes_validas]
        if not fontes and not decisoes:
            resultado.descartes.append(
                Descarte(
                    r.id,
                    r.titulo,
                    "nenhum trecho citado existe na transcrição e não há decisão que o sustente",
                )
            )
            continue
        resultado.aceitos.append(
            Requisito.model_validate(
                {
                    **r.model_dump(),
                    "fontes": fontes,
                    "decisoes": decisoes,
                    "verdades": [v for v in r.verdades if v in verdades_validas],
                }
            )
        )
    return resultado
