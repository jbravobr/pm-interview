"""Tarefas em segundo plano: página de progresso, estado em JSON para o polling e cancelamento."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse, Response

from estudio.domain.models import Papel, Usuario
from estudio.store.workspace import NaoEncontrado
from estudio.tarefas import EstadoTarefa, Tarefa
from estudio.web.apresentacao import rotulo
from estudio.web.base import EstudioDep, TarefasDep, UsuarioDep, avisar, ir, pagina, url_tarefa

router = APIRouter(prefix="/tarefas")
TarefaId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{32}$")]
RECENTE = timedelta(minutes=15)


def _admin(usuario: Usuario) -> bool:
    return Papel.ADMIN in usuario.papeis


def _dono(t: Tarefa, usuario: Usuario) -> bool:
    return t.usuario == usuario.login or _admin(usuario)


def _visivel(t: Tarefa, usuario: Usuario) -> bool:
    """Tarefa de projeto: todo logado vê, como vê o projeto. Sem projeto (teste de LLM): só o dono e o admin."""
    return t.projeto_id is not None or _dono(t, usuario)


def _obter(executor: TarefasDep, tarefa_id: str, usuario: Usuario) -> Tarefa:
    """Quem não criou a tarefa nem é admin vê o tipo, o estado e o projeto, sem o desfecho."""
    try:
        t = executor.obter(tarefa_id)
    except KeyError:
        raise NaoEncontrado(f"tarefa inexistente: {tarefa_id}") from None
    if not _visivel(t, usuario):
        raise NaoEncontrado(f"tarefa inexistente: {tarefa_id}")
    if _dono(t, usuario):
        return t
    return t.model_copy(update={"mensagem": None, "link": None, "falha": None, "resultado": {}})


def json_tarefa(t: Tarefa, usuario: Usuario, agora: datetime | None = None) -> dict[str, Any]:
    """O formato que o `tarefas.js` lê. Datas em ISO 8601 UTC; `decorrido_s` desde o início."""
    agora = agora or datetime.now(UTC)
    fim = t.terminada_em or agora
    decorrido = int((fim - (t.iniciada_em or t.criada_em)).total_seconds()) if t.iniciada_em else 0
    return {
        "id": t.id,
        "tipo": t.tipo,
        "titulo": t.titulo,
        "url": url_tarefa(t.id),
        "estado": t.estado.value,
        "estado_rotulo": rotulo(t.estado),
        "ativa": t.ativa,
        "fracao": round(t.fracao, 4),
        "etapas": [
            {"chave": e.chave, "rotulo": e.rotulo, "estado": e.estado.value, "chamadas": e.chamadas}
            for e in t.etapas
        ],
        "etapa_atual": t.etapa_atual.rotulo if t.etapa_atual else None,
        "mensagem": t.mensagem,
        "link": t.link,
        "falha": t.falha.model_dump() if t.falha else None,
        "resultado": t.resultado,
        "cancelavel": t.cancelavel and t.ativa and _dono(t, usuario),
        "cancelamento_pedido": t.cancelamento_pedido,
        "criada_em": t.criada_em.isoformat(),
        "iniciada_em": t.iniciada_em.isoformat() if t.iniciada_em else None,
        "terminada_em": t.terminada_em.isoformat() if t.terminada_em else None,
        "decorrido_s": max(decorrido, 0),
    }


@router.get("/ativas")
def ativas(usuario: UsuarioDep, executor: TarefasDep) -> Response:
    """As tarefas da pessoa: ativas e as que terminaram há pouco, para a notificação de término."""
    agora = datetime.now(UTC)
    lista = [
        t
        for t in executor.recentes_de(usuario.login, limite=20)
        if t.ativa or (t.terminada_em is not None and agora - t.terminada_em <= RECENTE)
    ]
    return JSONResponse({"tarefas": [json_tarefa(t, usuario, agora) for t in lista]})


@router.get("/{tarefa_id}")
def tarefa(
    request: Request,
    tarefa_id: TarefaId,
    usuario: UsuarioDep,
    executor: TarefasDep,
    estudio: EstudioDep,
    formato: Annotated[str, Query(pattern=r"^(html|json)$")] = "html",
) -> Response:
    t = _obter(executor, tarefa_id, usuario)
    dados = json_tarefa(t, usuario)
    if formato == "json":
        return JSONResponse(dados)
    projeto = estudio.workspace(t.projeto_id).ler_projeto() if t.projeto_id else None
    return pagina(
        request,
        "tarefa.html",
        {
            "projeto": projeto,
            "secao": "entrevistas" if t.entrevista_id else ("configuracoes" if not projeto else "visao"),
            "t": t,
            "dados": dados,
            "terminada": t.estado in (EstadoTarefa.CONCLUIDA, EstadoTarefa.FALHOU, EstadoTarefa.CANCELADA),
            "restrita": not _dono(t, usuario),
        },
    )


@router.post("/{tarefa_id}/cancelar")
def cancelar(request: Request, tarefa_id: TarefaId, usuario: UsuarioDep, executor: TarefasDep) -> Response:
    _obter(executor, tarefa_id, usuario)
    try:
        t = executor.cancelar(tarefa_id, usuario.login, _admin(usuario))
    except PermissionError as e:
        if request.headers.get("accept", "").startswith("application/json"):
            return JSONResponse({"erro": str(e)}, status_code=403)
        raise
    if request.headers.get("accept", "").startswith("application/json"):
        return JSONResponse(json_tarefa(t, usuario))
    avisar(
        request,
        "Tarefa cancelada."
        if t.estado is EstadoTarefa.CANCELADA
        else "Cancelamento pedido: vale na próxima etapa.",
        "alerta",
    )
    return ir(url_tarefa(tarefa_id))
