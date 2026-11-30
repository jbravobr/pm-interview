"""Auditoria por projeto e global, perguntas e respostas da entrevista e custo de LLM."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from fastapi import APIRouter, Request
from fastapi.responses import Response

from estudio.config import ConfiguracaoNegada
from estudio.domain.models import Papel, Usuario
from estudio.servicos import Estudio
from estudio.store.auditoria import ErroAuditoria, LogAuditoria, exportar_csv
from estudio.store.custos import ResumoCusto
from estudio.web.auditoria_visao import (
    ORIGENS_RESPOSTA,
    PASSO,
    Integridade,
    VisaoAuditoria,
    agrupar_respostas,
    composicao_tokens,
    contar_origens,
    filtros_da_query,
    href_evidencia,
    montar_visao,
    participacao,
    periodo,
    por_custo,
    rotulo_tarefa,
)
from estudio.web.base import EntrevistaId, EstudioDep, ProjetoId, UsuarioDep, pagina

router = APIRouter()


def _admin(usuario: Usuario) -> bool:
    return Papel.ADMIN in usuario.papeis


def _exigir_admin(usuario: Usuario) -> None:
    if not _admin(usuario):
        raise ConfiguracaoNegada(f"{usuario.login} não pode ver a auditoria global: só o papel admin")


def _visao(
    estudio: Estudio, log: LogAuditoria, query: Mapping[str, str], *, com_entrevista: bool
) -> VisaoAuditoria:
    """A integridade sai sempre; os eventos, só se o arquivo se lê. Arquivo ilegível vira selo, não 500."""
    filtros, erros = filtros_da_query(query, com_entrevista=com_entrevista)
    r = log.verificar_integridade()
    integridade = Integridade(r.ok, r.linhas, r.primeira_quebrada, r.motivo)
    try:
        todos = log.eventos()
        filtrados = log.consultar(**filtros.consulta())  # type: ignore[arg-type]
    except ErroAuditoria as e:
        integridade = replace(integridade, ok=False, legivel=False, motivo=integridade.motivo or str(e))
        todos, filtrados = [], []
    return montar_visao(todos, filtrados, integridade, filtros, erros, estudio.relogio().date())


def _contexto_auditoria(visao: VisaoAuditoria, base: str) -> dict[str, object]:
    i = visao.integridade
    return {
        "visao": visao,
        "base": base,
        "passo": PASSO,
        "csv": f"{base}.csv?{visao.filtros.query(limite=PASSO)}".rstrip("?"),
        "mais": f"{base}?{visao.filtros.query(limite=visao.filtros.limite + PASSO)}",
        "ir_quebrada": (
            f"{base}?limite={visao.limite_quebrada}#linha-{i.linha}" if visao.limite_quebrada else None
        ),
    }


def _csv(
    request: Request, estudio: Estudio, log: LogAuditoria, nome: str, *, com_entrevista: bool
) -> Response:
    filtros, _ = filtros_da_query(request.query_params, com_entrevista=com_entrevista)
    try:
        eventos = log.consultar(**filtros.consulta())  # type: ignore[arg-type]
    except ErroAuditoria as e:
        detalhe = f"{e}. A exportação volta quando a linha for corrigida; a página de auditoria mostra onde."
        contexto = {"status": 409, "titulo": "O log de auditoria não pôde ser lido", "detalhe": detalhe}
        return pagina(request, "erro.html", contexto, 409)
    dia = estudio.relogio().strftime("%Y%m%d")
    return Response(
        # BOM e ponto e vírgula: o Excel em pt-BR abre com os acentos certos e já em colunas.
        "\ufeff" + exportar_csv(eventos, delimitador=";"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}-{dia}.csv"'},
    )


# ---------- auditoria do projeto ----------


@router.get("/projetos/{projeto_id}/auditoria")
def auditoria(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    visao = _visao(estudio, estudio.auditoria(projeto_id), request.query_params, com_entrevista=True)
    return pagina(
        request,
        "auditoria.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "auditoria",
            "escopo": "projeto",
            "entrevistas": {e.id: e.titulo for e in ws.listar_entrevistas()},
            **_contexto_auditoria(visao, f"/projetos/{projeto_id}/auditoria"),
        },
    )


@router.get("/projetos/{projeto_id}/auditoria.csv")
def auditoria_csv(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    estudio.workspace(projeto_id)
    return _csv(
        request, estudio, estudio.auditoria(projeto_id), f"auditoria-{projeto_id}", com_entrevista=True
    )


# ---------- auditoria global (só admin) ----------


@router.get("/configuracoes/auditoria")
def auditoria_global(request: Request, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    _exigir_admin(usuario)
    visao = _visao(estudio, estudio.auditoria_global(), request.query_params, com_entrevista=False)
    return pagina(
        request,
        "auditoria.html",
        {
            "secao": "configuracoes",
            "escopo": "global",
            "entrevistas": {},
            **_contexto_auditoria(visao, "/configuracoes/auditoria"),
        },
    )


@router.get("/configuracoes/auditoria.csv")
def auditoria_global_csv(request: Request, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    _exigir_admin(usuario)
    return _csv(request, estudio, estudio.auditoria_global(), "auditoria-global", com_entrevista=False)


# ---------- perguntas e respostas da entrevista ----------


@router.get("/projetos/{projeto_id}/entrevistas/{entrevista_id}/respostas")
def respostas(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    entrevista = ws.ler_entrevista(entrevista_id)
    erro_log = None
    try:
        registros = estudio.perguntas_e_respostas(projeto_id, entrevista_id)
    except ErroAuditoria as e:
        registros, erro_log = [], str(e)
    return pagina(
        request,
        "respostas.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": entrevista,
            "perguntas": agrupar_respostas(registros),
            "origens": contar_origens(registros),
            "rotulos_origem": ORIGENS_RESPOSTA,
            "registros": len(registros),
            "erro_log": erro_log,
            "href_evidencia": lambda evidencia: href_evidencia(projeto_id, evidencia),
        },
    )


# ---------- custo ----------


def _contexto_custo(
    resumo: ResumoCusto | None, titulos: Mapping[str, str], projeto_id: str
) -> dict[str, object]:
    if resumo is None:
        return {"resumo": None}
    total = resumo.total
    return {
        "resumo": resumo,
        "por_custo": por_custo(total),
        "tarefas": participacao(resumo.por_tarefa, total, rotulo_tarefa),
        "modelos": participacao(resumo.por_modelo, total),
        "entrevistas": participacao(
            resumo.por_entrevista,
            total,
            lambda k: f"{k} · {titulos[k]}" if k in titulos else k,
            lambda k: f"/projetos/{projeto_id}/entrevistas/{k}/custo" if k in titulos else None,
        ),
        "partes_tokens": composicao_tokens(total),
        "periodo": periodo(resumo.inicio, resumo.fim),
    }


def _ler_custo(ler: Callable[[], ResumoCusto]) -> tuple[ResumoCusto | None, str | None]:
    try:
        return ler(), None
    except ErroAuditoria as e:
        return None, str(e)


@router.get("/projetos/{projeto_id}/custo")
def custo_projeto(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    ws = estudio.workspace(projeto_id)
    resumo, erro_log = _ler_custo(lambda: estudio.custo_projeto(projeto_id))
    titulos = {e.id: e.titulo for e in ws.listar_entrevistas()}
    return pagina(
        request,
        "custo.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "custo",
            "escopo": "projeto",
            "admin": _admin(usuario),
            "erro_log": erro_log,
            **_contexto_custo(resumo, titulos, projeto_id),
        },
    )


@router.get("/projetos/{projeto_id}/entrevistas/{entrevista_id}/custo")
def custo_entrevista(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    entrevista = ws.ler_entrevista(entrevista_id)
    resumo, erro_log = _ler_custo(lambda: estudio.custo_entrevista(projeto_id, entrevista_id))
    return pagina(
        request,
        "custo.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "escopo": "entrevista",
            "e": entrevista,
            "admin": _admin(usuario),
            "erro_log": erro_log,
            **_contexto_custo(resumo, {}, projeto_id),
        },
    )
