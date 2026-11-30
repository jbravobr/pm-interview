"""Diagramas definitivos do aceite.

Saem do desfecho da entrevista (`estudio.pipeline.desfecho.selecionar`): os requisitos vivos, as decisões vigentes,
os fatos resolvidos pelas fontes e o glossário. A transcrição fica de fora; os diagramas que já existem entram só
como ilustração, cada tipo na tarefa do seu tipo. Mesma porta `gerar_json`, mesmo modelo de saída e mesmo
renderizador da análise.

Falha fechada: a tarefa que falha (provedor, saída inválida depois da nova tentativa) propaga, e o aceite não
acontece. Os ids são provisórios até `numerar`, que roda sob a trava do workspace, como na análise.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from estudio.llm import LLM, gerar_validado
from estudio.pipeline.analisar import PREFIXO_DIAGRAMA, Diagrama, contexto_entrevista
from estudio.pipeline.desfecho import Desfecho
from estudio.pipeline.tarefas import DIAGRAMAS as SAIDAS
from estudio.prompts import ACEITE, carregar, montar_usuario
from estudio.store.workspace import DIAGRAMAS as PASTAS

_CLASSE = dict(PASTAS.values())
# Do requisito, o modelo lê o texto final. As fontes ficam de fora: são trechos da transcrição.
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


def gerar(d: Desfecho, ilustracoes: Sequence[Diagrama], llm: LLM, *, dominio: str) -> list[Diagrama]:
    """Uma chamada por tipo de diagrama. Devolve os diagramas com os ids provisórios da resposta."""
    base = contexto(d)
    gerados: list[Diagrama] = []
    for tarefa, tipo in ACEITE.items():
        do_tipo = [i.model_dump(mode="json") for i in ilustracoes if isinstance(i, _CLASSE[tipo])]
        usuario = montar_usuario({**base, "ilustracoes": do_tipo})
        saida = gerar_validado(llm, tarefa, carregar(tarefa, dominio).texto, usuario, SAIDAS[tipo])
        gerados += getattr(saida, tipo)
    return gerados


def numerar(
    gerados: Sequence[Diagrama], requisitos: Iterable[str], proximo: Callable[[str], str]
) -> list[Diagrama]:
    """Ids definitivos, e só as referências a requisitos do desfecho: o diagrama não aponta para fora dele."""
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
