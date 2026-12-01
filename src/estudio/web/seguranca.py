"""Controles de fronteira HTTP: cabeçalhos de segurança, limite de corpo e CSRF em todo POST."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from starlette.datastructures import FormData
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from estudio.web.auth import csrf_confere

log = logging.getLogger("estudio.web")

CAMPO_CSRF = "csrf"
CABECALHO_CSRF = "x-csrf-token"
METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS"})
MAX_CAMPOS = 200

_DIRETIVAS = (
    "default-src 'self'",
    "script-src 'self'",
    # mermaid e bpmn-js gravam <style> e atributos style no SVG que desenham; sem isso o diagrama sai sem forma.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
)


def politica_csp(destino_formulario: str | None = None) -> str:
    """Com login externo, `form-action` aceita o provedor: o POST /sair responde 303 ao end_session_endpoint,
    e o navegador aplica `form-action` também ao redirecionamento."""
    form_action = " ".join(filter(None, ("form-action 'self'", destino_formulario)))
    return "; ".join((*_DIRETIVAS, form_action))


CSP = politica_csp()
CABECALHOS = {
    "content-security-policy": CSP,
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "x-frame-options": "DENY",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
}


class CsrfInvalido(Exception):
    pass


class CorpoGrande(Exception):
    pass


class CabecalhosSeguranca:
    """Põe os cabeçalhos em toda resposta, inclusive estáticos e erros. Página dinâmica não vai para cache.

    Erro não tratado vira 500 genérico aqui dentro, para a resposta também levar os cabeçalhos; o stack trace
    vai só para o log.
    """

    def __init__(self, app: ASGIApp, *, hsts: bool, csp: str = CSP):
        self.app = app
        self.hsts = hsts
        self.cabecalhos = {**CABECALHOS, "content-security-policy": csp}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        estatico = scope["path"].startswith("/static/")
        iniciada = False

        async def enviar(mensagem: Message) -> None:
            nonlocal iniciada
            if mensagem["type"] == "http.response.start":
                iniciada = True
                cabecalhos = [
                    (k, v) for k, v in mensagem.get("headers", []) if k.decode().lower() not in CABECALHOS
                ]
                cabecalhos += [(k.encode(), v.encode()) for k, v in self.cabecalhos.items()]
                if not estatico:
                    cabecalhos.append((b"cache-control", b"no-store"))
                if self.hsts:
                    cabecalhos.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                mensagem["headers"] = cabecalhos
            await send(mensagem)

        try:
            await self.app(scope, receive, enviar)
        except Exception:
            log.exception("erro inesperado em %s %s", scope.get("method"), scope["path"])
            if iniciada:
                raise
            await _responder(enviar, 500, _PAGINA_500)


class LimiteCorpo:
    """Recusa com 413 o corpo acima do limite, pelo Content-Length ou contando os bytes que chegam."""

    def __init__(self, app: ASGIApp, *, limite: int):
        self.app = app
        self.limite = limite

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declarado = dict(scope.get("headers", [])).get(b"content-length")
        if declarado is not None and declarado.isdigit() and int(declarado) > self.limite:
            await _responder(send, 413, f"Envio acima do limite de {self.limite // (1024 * 1024)} MB.")
            return
        recebido = 0

        async def receber() -> Message:
            nonlocal recebido
            mensagem = await receive()
            if mensagem["type"] == "http.request":
                recebido += len(mensagem.get("body", b""))
                if recebido > self.limite:
                    raise CorpoGrande(f"corpo da requisição acima de {self.limite} bytes")
            return mensagem

        await self.app(scope, receber, send)


_PAGINA_500 = (
    '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Erro inesperado</title>'
    '<h1>Erro inesperado</h1><p>A operação não foi concluída. Volte à <a href="/projetos">lista de projetos</a>.</p>'
)


async def _responder(send: Send, status: int, texto: str) -> None:
    corpo = texto.encode()
    tipo = b"text/html; charset=utf-8" if texto.startswith("<!doctype") else b"text/plain; charset=utf-8"
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", tipo),
                (b"content-length", str(len(corpo)).encode()),
                *((k.encode(), v.encode()) for k, v in CABECALHOS.items()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": corpo})


def protegida(max_arquivos: int, campos_por_rota: Mapping[str, int] | None = None):
    """Dependência global: todo POST lê o formulário com limites e confere o token CSRF da sessão. Uma rota de
    formulário maior que `MAX_CAMPOS` declara o próprio limite em `campos_por_rota`."""
    limites = dict(campos_por_rota or {})

    async def proteger(request: Request) -> None:
        if request.method in METODOS_SEGUROS:
            return
        campos = limites.get(request.url.path, MAX_CAMPOS)
        form: FormData = await request.form(max_files=max_arquivos, max_fields=campos)
        enviado = request.headers.get(CABECALHO_CSRF) or form.get(CAMPO_CSRF)
        if not isinstance(enviado, str) or not csrf_confere(request.session, enviado):
            raise CsrfInvalido("token CSRF ausente ou inválido")
        request.state.form = form

    return proteger
