"""Desfecho da entrevista: o que a área concorda ao confirmar o entendimento e o que o aprovador aceita.

Determinístico, sem LLM: os mesmos artefatos dão o mesmo texto, byte a byte. Por isso o sha256 do texto no evento
`entrevista.confirmar` identifica o que foi concordado. A mesma seleção (`selecionar`) é a base dos diagramas
definitivos do aceite.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import unified_diff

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
    """O que o desfecho lista, já ordenado: os requisitos vivos e os rejeitados da entrevista, as decisões vigentes
    das perguntas dela, os fatos resolvidos pelas fontes e os termos que a entrevista ou as decisões dela definem."""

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
    """`requisitos` e `perguntas` são os da entrevista; `decisoes` e `glossario`, os do projeto, filtrados aqui
    pelas perguntas da entrevista."""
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


def diferencas(gravado: str, atual: str, limite: int = 20) -> list[str]:
    """As linhas que saíram (`-`) e entraram (`+`) do desfecho gravado para o de agora, sem as de contexto."""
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
