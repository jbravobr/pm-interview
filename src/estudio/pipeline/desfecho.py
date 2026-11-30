"""Desfecho da entrevista: o que a área concorda ao confirmar o entendimento e o que o aprovador aceita.

Determinístico, sem LLM: os mesmos artefatos dão o mesmo texto, byte a byte. Por isso o sha256 do texto no evento
`entrevista.confirmar` identifica o que foi concordado.
"""

from __future__ import annotations

from collections.abc import Sequence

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
from estudio.store.workspace import tabela

_TIPOS = {
    TipoRequisito.FUNCIONAL: ("Funcionais", "Funcional"),
    TipoRequisito.NAO_FUNCIONAL: ("Não funcionais", "Não funcional"),
    TipoRequisito.REGRA_NEGOCIO: ("Regras de negócio", "Regra de negócio"),
}


def desfecho_md(
    entrevista: Entrevista,
    requisitos: Sequence[Requisito],
    perguntas: Sequence[Pergunta],
    decisoes: Sequence[Decisao],
    glossario: Sequence[TermoGlossario],
) -> str:
    """`requisitos` e `perguntas` são os da entrevista; `decisoes` e `glossario`, os do projeto, filtrados aqui
    pelas perguntas da entrevista."""
    da_entrevista = {p.id for p in perguntas}
    vigentes = sorted(
        (d for d in decisoes if d.vigente and d.pergunta_id in da_entrevista), key=lambda d: d.id
    )
    fontes = {entrevista.id} | {d.id for d in decisoes if d.pergunta_id in da_entrevista}
    ordenados = sorted(requisitos, key=lambda r: r.id)
    vivos = [r for r in ordenados if r.status is not StatusRequisito.REJEITADO]
    pessoas = ", ".join(e.nome for e in entrevista.entrevistados) or "a área"
    linhas = [
        f"# Desfecho da entrevista {entrevista.id} — {entrevista.titulo}",
        "",
        (
            f"- **Área:** {entrevista.area} · **Produto:** {entrevista.produto} · "
            f"**Segmento:** {entrevista.segmento.value}"
        ),
        f"- **Entrevista de** {entrevista.data} com {pessoas}",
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
                    for r in vivos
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
            [[r.id, _TIPOS[r.tipo][1], r.titulo] for r in ordenados if r.status is StatusRequisito.REJEITADO],
        ),
        "",
        "## Decisões vigentes",
        "",
        tabela(
            ["Id", "Pergunta", "Decisão"],
            [[d.id, f"{d.pergunta_id}: {d.titulo}", d.decisao] for d in vigentes],
        ),
        "",
        "## Fatos resolvidos pelas fontes",
        "",
        tabela(
            ["Pergunta", "Resposta", "Evidência"],
            [
                [f"{p.id}: {p.titulo}", p.resposta or "", p.evidencia or ""]
                for p in sorted(perguntas, key=lambda p: p.id)
                if p.status is StatusPergunta.RESOLVIDA_POR_FONTE
            ],
        ),
        "",
        "## Glossário",
        "",
        tabela(
            ["Termo", "Definição", "Fonte"],
            [
                [t.termo, t.definicao, t.fonte]
                for t in sorted(glossario, key=lambda t: t.termo.casefold())
                if t.fonte in fontes
            ],
        ),
    ]
    return "\n".join(linhas) + "\n"
