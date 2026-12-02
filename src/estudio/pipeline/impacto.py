"""Impacto de uma resposta alterada sobre os galhos que dependem dela.

`avaliar_impacto` pede ao LLM um `VeredictoImpacto` para cada descendente com resposta e valida a saída
na fronteira: veredicto fora do conjunto é ignorado, e descendente sem veredicto é reaberto, porque
falhar fechado é mais seguro. `aplicar_impacto` é determinística: reabre o que o veredicto manda
reabrir, suspende os descendentes com resposta de toda pergunta pendente e devolve à resposta a
suspensa que pode ser mantida.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from estudio.domain.models import Pergunta, Requisito, StatusEntrevista, StatusPergunta, VeredictoImpacto
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.questionamento import COM_RESPOSTA, PENDENTES, reabrir
from estudio.pipeline.tarefas import SaidaAvaliacaoImpacto
from estudio.prompts import carregar, montar_usuario

MAX_NOVAS = 3
JUSTIFICATIVA_SEM_VEREDICTO = "o modelo não deu veredicto; reaberta por segurança"


@dataclass(frozen=True)
class Alteracao:
    """A troca de resposta que o LLM avalia. `motivo` é o da alteração ou o da reabertura."""

    pergunta: Pergunta
    antes: str
    depois: str
    motivo: str


@dataclass(frozen=True)
class Impacto:
    veredictos: list[VeredictoImpacto]  # um por pergunta avaliada, na ordem recebida
    novas: list[Pergunta]  # ids provisórios NOVA-NNNN; o serviço troca pelos definitivos
    ignorados: list[str]
    sem_veredicto: list[str]


@dataclass(frozen=True)
class Cascata:
    perguntas: list[Pergunta]
    reabertas: dict[str, str]  # id -> justificativa
    suspensas: list[str]  # suspensas agora, com a resposta preservada
    mantidas: list[str]
    retomadas: list[str]  # estavam suspensas e voltaram à resposta


def descendentes(perguntas: Sequence[Pergunta], pergunta_id: str) -> list[Pergunta]:
    """Dependentes diretos e indiretos, em largura, sem repetir e sem as descartadas."""
    filhos: dict[str, list[Pergunta]] = {}
    for p in perguntas:
        if p.status is not StatusPergunta.DESCARTADA:
            for dep in p.depende_de:
                filhos.setdefault(dep, []).append(p)
    vistos, saida, fila = {pergunta_id}, [], [pergunta_id]
    while fila:
        for f in filhos.get(fila.pop(0), []):
            if f.id not in vistos:
                vistos.add(f.id)
                saida.append(f)
                fila.append(f.id)
    return saida


def assinatura(
    perguntas: Sequence[Pergunta], requisitos: Sequence[Requisito], entrevista: StatusEntrevista
) -> str:
    """Muda quando muda o status da entrevista, o status de algum requisito, ou status, resposta ou dependência
    de alguma pergunta. O rascunho de resposta não conta."""
    estado = [
        entrevista.value,
        sorted(
            (p.id, p.status.value, p.resposta or "", p.decisao_id or "", list(p.depende_de))
            for p in perguntas
        ),
        sorted((r.id, r.status.value) for r in requisitos),
    ]
    return hashlib.sha256(json.dumps(estado, ensure_ascii=False).encode()).hexdigest()


def _resumo(p: Pergunta) -> dict[str, object]:
    return {
        "id": p.id,
        "titulo": p.titulo,
        "corpo": p.corpo,
        "opcoes": p.opcoes,
        "depende_de": p.depende_de,
        "status": p.status.value,
        "resposta": p.resposta,
        "respondida_por": p.respondida_por,
    }


def avaliar_impacto(
    alteracao: Alteracao,
    avaliadas: Sequence[Pergunta],
    pendentes: Sequence[Pergunta],
    requisitos: Sequence[Requisito],
    llm: LLM,
    *,
    dominio: str,
) -> Impacto:
    p = alteracao.pergunta
    contexto = {
        "pergunta_alterada": {
            **_resumo(p),
            "recomendacao": p.recomendacao,
            "resposta_anterior": alteracao.antes,
            "resposta_nova": alteracao.depois,
            "motivo": alteracao.motivo,
            "afeta": p.afeta,
        },
        "descendentes": [_resumo(d) for d in avaliadas],
        "pendentes": [{"id": d.id, "titulo": d.titulo, "depende_de": d.depende_de} for d in pendentes],
        "requisitos": [
            {"id": r.id, "titulo": r.titulo, "descricao": r.descricao, "status": r.status.value}
            for r in requisitos
        ],
    }
    prompt = carregar("avaliar_impacto", dominio)
    saida = gerar_validado(
        llm, "avaliar_impacto", prompt.texto, montar_usuario(contexto), SaidaAvaliacaoImpacto
    )
    alvo = [d.id for d in avaliadas]
    recebidos: dict[str, VeredictoImpacto] = {}
    ignorados = []
    for v in saida.veredictos:
        if v.pergunta_id not in alvo or v.pergunta_id in recebidos:
            ignorados.append(v.pergunta_id)
        else:
            recebidos[v.pergunta_id] = v
    sem = [pid for pid in alvo if pid not in recebidos]
    veredictos = [
        recebidos.get(pid)
        or VeredictoImpacto(pergunta_id=pid, acao="reabrir", justificativa=JUSTIFICATIVA_SEM_VEREDICTO)
        for pid in alvo
    ]
    conhecidos = {r.id for r in requisitos} | set(p.afeta)
    novas = [
        n.model_copy(
            update={
                "id": f"NOVA-{i:04d}",
                "entrevista_id": p.entrevista_id,
                "depende_de": [p.id],
                "afeta": [a for a in n.afeta if a in conhecidos],
                "status": StatusPergunta.ABERTA,
                "rodada": None,
                "resposta": None,
                "respondida_por": None,
                "respondida_em": None,
                "evidencia": None,
                "decisao_id": None,
                "historico": [],
                "reaberta_por": None,
                "rascunho": None,
                "rascunho_por": None,
                "rascunho_em": None,
                "rnf_sugerido": None,
            }
        )
        for i, n in enumerate(saida.novas_perguntas[:MAX_NOVAS], start=1)
    ]
    ignorados += [f"nova: {n.titulo}" for n in saida.novas_perguntas[MAX_NOVAS:]]
    return Impacto(veredictos, novas, ignorados, sem)


def _profundidade(por_id: dict[str, Pergunta]) -> dict[str, int]:
    """Distância da raiz pelo caminho mais longo: processa os ancestrais antes dos descendentes."""
    memo: dict[str, int] = {}

    def prof(pid: str, caminho: frozenset[str]) -> int:
        if pid not in memo:
            deps = [d for d in por_id[pid].depende_de if d in por_id and d not in caminho]
            memo[pid] = 1 + max((prof(d, caminho | {pid}) for d in deps), default=-1)
        return memo[pid]

    return {pid: prof(pid, frozenset()) for pid in por_id}


def aplicar_impacto(
    perguntas: Sequence[Pergunta],
    veredictos: Sequence[tuple[str, VeredictoImpacto]],
    *,
    por: str,
    agora: datetime,
) -> Cascata:
    """Aplica os veredictos de uma ou mais origens. Entre dois veredictos da mesma pergunta, reabrir vence.

    Depois, de cima para baixo nos descendentes das origens: a pergunta com resposta e um ancestral
    pendente fica suspensa; a suspensa que recebeu "manter" e não tem ancestral pendente volta à resposta.
    """
    efetivo: dict[str, tuple[str, VeredictoImpacto]] = {}
    for origem, v in veredictos:
        anterior = efetivo.get(v.pergunta_id)
        if anterior is None or (v.acao == "reabrir" and anterior[1].acao == "manter"):
            efetivo[v.pergunta_id] = (origem, v)

    por_id = {p.id: p for p in perguntas}
    reabertas: dict[str, str] = {}
    for pid, (origem, v) in efetivo.items():
        if v.acao == "reabrir" and por_id[pid].status in COM_RESPOSTA:
            por_id[pid] = reabrir(por_id[pid], origem, v.justificativa, por, agora)
            reabertas[pid] = v.justificativa

    origens = list(dict.fromkeys(o for o, _ in veredictos))
    lista = list(por_id.values())
    origem_de = {}
    for o in origens:
        for d in descendentes(lista, o):
            origem_de.setdefault(d.id, o)
    prof = _profundidade(por_id)
    suspensas, mantidas, retomadas = [], [], []
    for pid in sorted(origem_de, key=prof.__getitem__):
        p = por_id[pid]
        if p.status not in COM_RESPOSTA:
            continue
        pendente = any(por_id[d].status in PENDENTES for d in p.depende_de if d in por_id)
        if pendente:
            if p.status is not StatusPergunta.SUSPENSA:
                por_id[pid] = p.model_copy(
                    update={"status": StatusPergunta.SUSPENSA, "reaberta_por": origem_de[pid]}
                )
                suspensas.append(pid)
        elif pid in efetivo:
            if p.status is StatusPergunta.SUSPENSA:
                por_id[pid] = p.model_copy(update={"status": _status_da_resposta(p), "reaberta_por": None})
                retomadas.append(pid)
            else:
                mantidas.append(pid)
    return Cascata([por_id[p.id] for p in perguntas], reabertas, suspensas, mantidas, retomadas)


def _status_da_resposta(p: Pergunta) -> StatusPergunta:
    fonte = p.respondida_por == "sistema" and p.evidencia
    return StatusPergunta.RESOLVIDA_POR_FONTE if fonte else StatusPergunta.RESPONDIDA
