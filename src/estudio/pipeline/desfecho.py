from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import unified_diff
from typing import Literal, NamedTuple

from estudio.domain.models import (
    Decisao,
    Entrevista,
    Pergunta,
    Requisito,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    TipoRequisito,
)
from estudio.store.workspace import linha, tabela

_TIPOS = {
    TipoRequisito.FUNCIONAL: ("Funcionais", "Funcional"),
    TipoRequisito.NAO_FUNCIONAL: ("Não funcionais", "Não funcional"),
    TipoRequisito.REGRA_NEGOCIO: ("Regras de negócio", "Regra de negócio"),
}


@dataclass(frozen=True)
class Desfecho:
    entrevista: Entrevista
    requisitos: list[Requisito]
    rejeitados: list[Requisito]
    decisoes: list[Decisao]
    fatos: list[Pergunta]
    glossario: list[TermoGlossario]


def selecionar(
    entrevista: Entrevista,
    requisitos: Sequence[Requisito],
    perguntas: Sequence[Pergunta],
    decisoes: Sequence[Decisao],
    glossario: Sequence[TermoGlossario],
) -> Desfecho:
    da_entrevista = {p.id for p in perguntas}
    fontes = {entrevista.id} | {d.id for d in decisoes if d.pergunta_id in da_entrevista}
    ordenados = sorted(requisitos, key=lambda r: r.id)
    return Desfecho(
        entrevista,
        [r for r in ordenados if r.status is not StatusRequisito.REJEITADO],
        [r for r in ordenados if r.status is StatusRequisito.REJEITADO],
        sorted((d for d in decisoes if d.vigente and d.pergunta_id in da_entrevista), key=lambda d: d.id),
        [p for p in sorted(perguntas, key=lambda p: p.id) if p.status is StatusPergunta.RESOLVIDA_POR_FONTE],
        [t for t in sorted(glossario, key=lambda t: t.termo.casefold()) if t.fonte in fontes],
    )


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


Impressao = dict[str, str]


def impressao(d: Desfecho) -> Impressao:
    itens = [
        *(
            r.model_dump(mode="json", exclude={"status", "publicacoes"})
            for r in (*d.requisitos, *d.rejeitados)
        ),
        *(x.model_dump(mode="json") for x in d.decisoes),
    ]
    return {i["id"]: sha256(json.dumps(i, ensure_ascii=False, sort_keys=True)) for i in itens}


class Mudanca(NamedTuple):
    id: str
    como: Literal["mudou", "entrou", "saiu"]

    def __str__(self) -> str:
        return f"{self.id} {self.como}"


def mudancas(confirmada: Mapping[str, str], atual: Mapping[str, str]) -> list[Mudanca]:
    return [
        Mudanca(i, "saiu" if i not in atual else "entrou" if i not in confirmada else "mudou")
        for i in sorted(confirmada.keys() | atual.keys())
        if confirmada.get(i) != atual.get(i)
    ]


def diferencas(gravado: str, atual: str, limite: int = 20) -> list[str]:
    linhas = list(unified_diff(gravado.splitlines(), atual.splitlines(), lineterm="", n=0))[2:]
    mudaram = [linha for linha in linhas if not linha.startswith("@@")]
    if len(mudaram) <= limite:
        return mudaram
    return [*mudaram[:limite], f"… e mais {len(mudaram) - limite} linha(s)"]


def desfecho_md(
    entrevista: Entrevista,
    requisitos: Sequence[Requisito],
    perguntas: Sequence[Pergunta],
    decisoes: Sequence[Decisao],
    glossario: Sequence[TermoGlossario],
) -> str:
    return escrever(selecionar(entrevista, requisitos, perguntas, decisoes, glossario))


def escrever(d: Desfecho) -> str:
    entrevista = d.entrevista
    pessoas = linha(", ".join(e.nome for e in entrevista.entrevistados)) or "a área"
    linhas = [
        f"# Desfecho da entrevista {entrevista.id} — {linha(entrevista.titulo)}",
        "",
        (
            f"- **Área:** {linha(entrevista.area)} · **Produto:** {linha(entrevista.produto)} · "
            f"**Segmento:** {entrevista.segmento.value}"
        ),
        f"- **Entrevista de** {linha(entrevista.data)} com {pessoas}",
        "",
        (
            "Confirmar o entendimento compartilhado é concordar com este desfecho. O aceite de engenharia ou "
            "arquitetura aprova de uma vez os requisitos em rascunho listados aqui; os rejeitados ficam de fora."
        ),
        "",
        "## Requisitos",
    ]
    for tipo, (secao, _) in _TIPOS.items():
        linhas += [
            "",
            f"### {secao}",
            "",
            tabela(
                ["Id", "Título", "Prioridade", "Critérios de aceite"],
                [
                    [r.id, r.titulo, r.prioridade.value, sum(1 for c in r.criterios_aceite if c.strip())]
                    for r in d.requisitos
                    if r.tipo is tipo
                ],
            ),
        ]
    linhas += [
        "",
        "### Rejeitados",
        "",
        tabela(
            ["Id", "Tipo", "Título"],
            [[r.id, _TIPOS[r.tipo][1], r.titulo] for r in d.rejeitados],
        ),
        "",
        "## Conteúdo dos requisitos",
    ]
    for tipo in _TIPOS:
        for r in d.requisitos:
            if r.tipo is tipo:
                linhas += ["", *_conteudo(r)]
    if not d.requisitos:
        linhas += ["", "_Nenhum._"]
    linhas += [
        "",
        "## Decisões vigentes",
        "",
        tabela(
            ["Id", "Pergunta", "Decisão"],
            [[x.id, f"{x.pergunta_id}: {x.titulo}", x.decisao] for x in d.decisoes],
        ),
        "",
        "## Fatos resolvidos pelas fontes",
        "",
        tabela(
            ["Pergunta", "Resposta", "Evidência"],
            [[f"{p.id}: {p.titulo}", p.resposta or "", p.evidencia or ""] for p in d.fatos],
        ),
        "",
        "## Glossário",
        "",
        tabela(
            ["Termo", "Definição", "Fonte"],
            [[t.termo, t.definicao, t.fonte] for t in d.glossario],
        ),
    ]
    return "\n".join(linhas) + "\n"


def _conteudo(r: Requisito) -> list[str]:
    tipo = _TIPOS[r.tipo][1] + (f" ({r.categoria_rnf.value})" if r.categoria_rnf else "")
    atributos = [
        (
            f"- **Tipo:** {tipo} · **Prioridade:** {r.prioridade.value} · **Segmento:** {r.segmento.value} · "
            f"**Produto:** {linha(r.produto)}"
        ),
        f"- **Ator:** {linha(r.ator)}" + (f" · **Jornada:** {linha(r.jornada)}" if r.jornada else ""),
    ]
    listas = [
        ("Dados", r.dados),
        ("Regulatório", r.regulatorio),
        ("Decisões", r.decisoes),
        ("Possíveis conflitos", r.conflitos),
    ]
    atributos += [
        f"- **{nome}:** {'; '.join(linha(v) for v in valores)}" for nome, valores in listas if valores
    ]
    criterios = [c for c in r.criterios_aceite if c.strip()]
    return [
        f"### {r.id} — {linha(r.titulo)}",
        "",
        *atributos,
        "",
        linha(r.descricao),
        "",
        "**Critérios de aceite**",
        "",
        *([f"{n}. {linha(c)}" for n, c in enumerate(criterios, start=1)] or ["_Nenhum._"]),
    ]
