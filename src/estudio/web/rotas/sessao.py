from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from estudio.web.auth import (
    ANONIMO,
    Autenticacao,
    LoginInvalido,
    Redirecionar,
    abrir_sessao,
    id_sessao,
)
from estudio.web.base import avisar, ir, pagina, usuario_da_requisicao

log = logging.getLogger("estudio.web")
router = APIRouter()


def _auth(request: Request) -> Autenticacao:
    return request.app.state.autenticacao


def _registrar(request: Request, acao: str, usuario: str, detalhes: Mapping[str, object]) -> None:
    """Falha ao gravar o evento não derruba o login nem a saída: o erro vai para o log da aplicação."""
    try:
        request.app.state.registrar_evento(acao, usuario, detalhes)
    except Exception:
        log.exception("evento %s de %s não foi gravado na auditoria", acao, usuario)


@router.get("/entrar")
def entrar(request: Request) -> Response:
    if usuario_da_requisicao(request):
        return ir("/projetos")
    passo = _auth(request).iniciar(request.session)
    if isinstance(passo, Redirecionar):
        return ir(passo.url)
    return pagina(request, "login.html", {"usuarios": passo.usuarios})


@router.post("/entrar")
def concluir_login(request: Request) -> Response:
    form = {k: v for k, v in request.state.form.items() if isinstance(v, str)}
    return _concluir(request, form)


@router.get("/auth/callback")
def retorno_provedor(request: Request) -> Response:
    """Retorno do provedor de identidade. Sem provedor externo, como no sandbox, a rota não existe."""
    if _auth(request).origem_externa is None:
        raise HTTPException(404)
    return _concluir(request, dict(request.query_params))


def _concluir(request: Request, parametros: Mapping[str, str]) -> Response:
    try:
        entrada = _auth(request).concluir(request.session, parametros)
    except LoginInvalido as e:
        _registrar(request, "auth.login_falhou", e.login or ANONIMO, {"motivo": str(e)})
        raise
    abrir_sessao(request.session, entrada.identidade, timedelta(hours=request.app.state.cfg_web.sessao_horas))
    usuario = entrada.usuario
    papeis = sorted(p.value for p in usuario.papeis)
    _registrar(request, "auth.login", usuario.login, {"papeis": papeis, "sessao": id_sessao(request.session)})
    avisar(request, f"Você entrou como {usuario.nome}.")
    return ir("/projetos")


@router.post("/sair")
def sair(request: Request) -> Response:
    """Limpa a sessão local antes de tudo; depois manda ao fim de sessão do provedor, se houver."""
    if usuario := usuario_da_requisicao(request):
        _registrar(request, "auth.logout", usuario.login, {"sessao": id_sessao(request.session)})
    request.session.clear()
    return ir(_auth(request).url_saida())


async def login_recusado(request: Request, e: LoginInvalido) -> Response:
    log.info("%s %s -> %d %s: %s", request.method, request.url.path, e.status, type(e).__name__, e)
    contexto = {"status": e.status, "titulo": e.titulo, "detalhe": str(e), "entrar_de_novo": True}
    return pagina(request, "erro.html", contexto, e.status)
