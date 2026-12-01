from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from estudio.llm import LLM, gerar_validado
from estudio.pipeline.analisar import PREFIXO_DIAGRAMA, Diagrama, Renderizador, contexto_entrevista
from estudio.pipeline.desfecho import Desfecho
from estudio.pipeline.tarefas import DIAGRAMAS as SAIDAS
from estudio.prompts import ACEITE, carregar, montar_usuario
from estudio.store.workspace import DIAGRAMAS as PASTAS
from estudio.store.workspace import Artefatos

_CLASSE = dict(PASTAS.values())
_REQUISITO = {
    "id",
    "tipo",
    "categoria_rnf",
    "titulo",
    "descricao",
    "ator",
    "jornada",
    "prioridade",
    "criterios_aceite",
    "dados",
    "regulatorio",
    "decisoes",
}
_DECISAO = {"id", "pergunta_id", "titulo", "decisao", "consequencias", "afeta"}


def contexto(d: Desfecho) -> dict:
    return {
        **contexto_entrevista(d.entrevista, ()),
        "requisitos": [r.model_dump(mode="json", include=_REQUISITO) for r in d.requisitos],
        "decisoes": [x.model_dump(mode="json", include=_DECISAO) for x in d.decisoes],
        "fatos": [{"pergunta": p.titulo, "resposta": p.resposta, "evidencia": p.evidencia} for p in d.fatos],
        "glossario": [{"termo": t.termo, "definicao": t.definicao, "evitar": t.evitar} for t in d.glossario],
    }


def falhas(renderizados: Iterable[tuple[str, Artefatos]]) -> list[str]:
    return [f"{rotulo}: {'; '.join(a.erros) or 'sem notação'}" for rotulo, a in renderizados if not a.fonte]


def gerar(
    d: Desfecho, ilustracoes: Sequence[Diagrama], llm: LLM, *, dominio: str, renderizar: Renderizador
) -> list[Diagrama]:
    base = contexto(d)
    gerados: list[Diagrama] = []
    for tarefa, tipo in ACEITE.items():
        do_tipo = [i.model_dump(mode="json") for i in ilustracoes if isinstance(i, _CLASSE[tipo])]
        usuario = montar_usuario({**base, "ilustracoes": do_tipo})
        saida = gerar_validado(
            llm,
            tarefa,
            carregar(tarefa, dominio).texto,
            usuario,
            SAIDAS[tipo],
            lambda s, tipo=tipo: falhas((x.id, renderizar(x)) for x in getattr(s, tipo)),
        )
        gerados += getattr(saida, tipo)
    return gerados


def numerar(
    gerados: Sequence[Diagrama], requisitos: Iterable[str], proximo: Callable[[str], str]
) -> list[Diagrama]:
    validos = set(requisitos)
    return [
        d.model_copy(
            update={
                "id": proximo(PREFIXO_DIAGRAMA[type(d)]),
                "requisitos": [r for r in dict.fromkeys(d.requisitos) if r in validos],
            }
        )
        for d in gerados
    ]
