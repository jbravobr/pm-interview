from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from estudio.domain.models import (
    Decisao,
    Diagrama,
    NaturezaPergunta,
    Pergunta,
    Requisito,
    StatusRequisito,
    Verdade,
)
from estudio.pipeline.questionamento import PENDENTES
from estudio.web.apresentacao import rotulo


class TipoNo(StrEnum):
    REQUISITO = "requisito"
    DECISAO = "decisao"
    VERDADE = "verdade"
    DIAGRAMA = "diagrama"
    PERGUNTA = "pergunta"


class TipoLigacao(StrEnum):
    ALTERA = "altera"
    REVOGA = "revoga"
    AFETA = "afeta"
    SUSTENTA = "sustenta"
    CONFLITA = "conflita"
    SUBSTITUI = "substitui"
    REPRESENTA = "representa"
    INDEFINE = "indefine"
    DEPENDE = "depende"
    QUESTIONA = "questiona"


class Relacao(NamedTuple):
    vista_da_origem: str
    vista_do_destino: str


RELACOES: dict[TipoLigacao, Relacao] = {
    TipoLigacao.ALTERA: Relacao("altera", "alterado por"),
    TipoLigacao.REVOGA: Relacao("tira do escopo", "tirado do escopo por"),
    TipoLigacao.AFETA: Relacao("afeta", "afetado por"),
    TipoLigacao.SUSTENTA: Relacao("sustenta", "apoia-se em"),
    TipoLigacao.CONFLITA: Relacao("possível conflito com", "possível conflito com"),
    TipoLigacao.SUBSTITUI: Relacao("substitui", "substituída por"),
    TipoLigacao.REPRESENTA: Relacao("representa", "representado em"),
    TipoLigacao.INDEFINE: Relacao("deixa em aberto", "em aberto por"),
    TipoLigacao.DEPENDE: Relacao("depende de", "condiciona"),
    TipoLigacao.QUESTIONA: Relacao("questiona", "questionada por"),
}


@dataclass(frozen=True)
class No:
    id: str
    tipo: TipoNo
    titulo: str
    situacao: str
    em_vigor: bool
    url: str | None


@dataclass(frozen=True)
class Ligacao:
    origem: str
    destino: str
    tipo: TipoLigacao


@dataclass(frozen=True)
class Vizinho:
    relacao: str
    no: No


@dataclass(frozen=True)
class Rede:
    nos: tuple[No, ...]
    ligacoes: tuple[Ligacao, ...]

    @property
    def total_de_soltos(self) -> int:
        return len({n.id for n in self.nos} - {i for x in self.ligacoes for i in (x.origem, x.destino)})

    def vizinhos(self, id_: str) -> list[Vizinho]:
        por_id = {n.id: n for n in self.nos}
        saida = [
            Vizinho(RELACOES[x.tipo].vista_da_origem, por_id[x.destino])
            for x in self.ligacoes
            if x.origem == id_
        ]
        entrada = [
            Vizinho(RELACOES[x.tipo].vista_do_destino, por_id[x.origem])
            for x in self.ligacoes
            if x.destino == id_
        ]
        return saida + entrada

    def dados(self) -> dict[str, list[dict[str, object]]]:
        return {
            "nos": [
                {"id": n.id, "tipo": n.tipo.value, "titulo": n.titulo, "em_vigor": n.em_vigor}
                for n in self.nos
            ],
            "ligacoes": [
                {
                    "origem": x.origem,
                    "destino": x.destino,
                    "tipo": x.tipo.value,
                    "relacao": RELACOES[x.tipo].vista_da_origem,
                }
                for x in self.ligacoes
            ],
        }


def montar_rede(
    projeto_id: str,
    requisitos: Sequence[Requisito],
    decisoes: Sequence[Decisao],
    verdades: Sequence[Verdade],
    diagramas: Sequence[Diagrama] = (),
    perguntas: Sequence[Pergunta] = (),
) -> Rede:
    raiz = f"/projetos/{projeto_id}"
    pendentes = [p for p in perguntas if p.status in PENDENTES]
    nos = (
        *(
            No(
                r.id,
                TipoNo.REQUISITO,
                r.titulo,
                rotulo(r.status),
                r.status is not StatusRequisito.REJEITADO,
                f"{raiz}/requisitos/{r.id}",
            )
            for r in requisitos
        ),
        *(
            No(d.id, TipoNo.DECISAO, d.titulo, _vigencia(d.vigente), d.vigente, f"{raiz}/decisoes/{d.id}")
            for d in decisoes
        ),
        *(
            No(
                v.id,
                TipoNo.VERDADE,
                v.texto,
                _vigencia(v.vigente),
                v.vigente,
                f"{raiz}#verdades" if v.vigente else None,
            )
            for v in verdades
        ),
        *(No(d.id, TipoNo.DIAGRAMA, d.titulo, "Atual", True, f"{raiz}/diagramas/{d.id}") for d in diagramas),
        *(
            No(p.id, TipoNo.PERGUNTA, p.titulo, _pendencia(p), True, f"{raiz}/perguntas/{p.id}")
            for p in pendentes
        ),
    )
    ids = {n.id for n in nos}
    todas = (
        *_ligacoes(requisitos, decisoes, verdades),
        *(Ligacao(d.id, r, TipoLigacao.REPRESENTA) for d in diagramas for r in dict.fromkeys(d.requisitos)),
        *_ligacoes_das_perguntas(pendentes, perguntas),
    )
    ligacoes = tuple(x for x in todas if {x.origem, x.destino} <= ids)
    return Rede(nos, ligacoes)


def _vigencia(vigente: bool) -> str:
    return "Vigente" if vigente else "Fora de vigor"


def _pendencia(p: Pergunta) -> str:
    return rotulo(p.status) + (", lacuna técnica" if p.natureza is NaturezaPergunta.TECNICA else "")


def _ligacoes_das_perguntas(
    pendentes: Sequence[Pergunta], perguntas: Sequence[Pergunta]
) -> Iterable[Ligacao]:
    na_rede = {p.id: p.id if p.status in PENDENTES else p.decisao_id for p in perguntas}
    for p in pendentes:
        yield from (Ligacao(p.id, i, TipoLigacao.INDEFINE) for i in dict.fromkeys(p.afeta))
        dependencias = dict.fromkeys(na_rede.get(i) for i in p.depende_de)
        yield from (Ligacao(p.id, i, TipoLigacao.DEPENDE) for i in dependencias if i)
        if p.verdade:
            yield Ligacao(p.id, p.verdade, TipoLigacao.QUESTIONA)


def _ligacoes(
    requisitos: Sequence[Requisito], decisoes: Sequence[Decisao], verdades: Sequence[Verdade]
) -> Iterable[Ligacao]:
    efeitos: dict[tuple[str, str], TipoLigacao] = {}
    for d in decisoes:
        efeitos |= {(d.id, r): TipoLigacao.REVOGA for r in d.revoga}
    for r in requisitos:
        for d_id in r.decisoes:
            efeitos.setdefault((d_id, r.id), TipoLigacao.ALTERA)
    for d in decisoes:
        for r_id in d.afeta:
            efeitos.setdefault((d.id, r_id), TipoLigacao.AFETA)
    yield from (Ligacao(origem, destino, tipo) for (origem, destino), tipo in efeitos.items())

    yield from (Ligacao(v, r.id, TipoLigacao.SUSTENTA) for r in requisitos for v in dict.fromkeys(r.verdades))
    pares = dict.fromkeys(tuple(sorted((r.id, c))) for r in requisitos for c in r.conflitos if c != r.id)
    yield from (Ligacao(a, b, TipoLigacao.CONFLITA) for a, b in pares)
    yield from (
        Ligacao(x.id, x.substitui, TipoLigacao.SUBSTITUI) for x in (*decisoes, *verdades) if x.substitui
    )
