from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from estudio.web.auth import Autenticacao, Redirecionar, abrir_sessao, usuario_da_sessao
from estudio.web.base import avisar, ir, pagina

router = APIRouter()


def _auth(request: Request) -> Autenticacao:
    return request.app.state.autenticacao


@router.get("/entrar")
def entrar(request: Request) -> Response:
    if usuario_da_sessao(request.session):
        return ir("/projetos")
    passo = _auth(request).iniciar(request.session)
    if isinstance(passo, Redirecionar):
        return ir(passo.url)
    return pagina(request, "login.html", {"usuarios": passo.usuarios})


@router.post("/entrar")
def concluir_login(request: Request) -> Response:
    form = {k: v for k, v in request.state.form.items() if isinstance(v, str)}
    usuario = _auth(request).concluir(request.session, form)
    abrir_sessao(request.session, usuario)
    avisar(request, f"Você entrou como {usuario.nome}.")
    return ir("/projetos")


@router.get("/entrar/retorno")
def retorno_provedor(request: Request) -> Response:
    """Retorno do provedor de identidade (Entra ID OIDC). No sandbox não é usado."""
    usuario = _auth(request).concluir(request.session, dict(request.query_params))
    abrir_sessao(request.session, usuario)
    return ir("/projetos")


@router.post("/sair")
def sair(request: Request) -> Response:
    request.session.clear()
    return ir("/entrar")
