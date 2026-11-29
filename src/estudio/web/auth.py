"""Porta de autenticação e sessão.

O login é uma conversa em dois passos, igual para o sandbox e para o banco:

1. `iniciar(sessao)` diz o que mostrar: a lista de usuários de desenvolvimento (`Escolher`) ou o redirecionamento
   ao provedor de identidade (`Redirecionar`).
2. `concluir(sessao, parametros)` recebe o formulário de escolha ou o retorno do provedor e devolve o `Usuario`.

Entra ID OIDC entra como outra implementação: `iniciar` guarda `state`, `nonce` e o verificador PKCE na sessão e
redireciona ao endpoint `authorize` do tenant; `concluir` confere o `state`, troca o `code` por tokens, valida o
`id_token` (assinatura pelo JWKS, `iss`, `aud`, `exp` e `nonce`) e mapeia `preferred_username`, `name` e o claim
`roles` (app roles com os valores de `Papel`) para `Usuario`. A rota de retorno é `GET /entrar/retorno`.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import ValidationError

from estudio.domain.models import Usuario

Sessao = MutableMapping[str, Any]
_CHAVE_USUARIO = "usuario"
_CHAVE_CSRF = "csrf"


class LoginInvalido(Exception):
    pass


@dataclass(frozen=True)
class Escolher:
    usuarios: list[Usuario]


@dataclass(frozen=True)
class Redirecionar:
    url: str


class Autenticacao(Protocol):
    def iniciar(self, sessao: Sessao) -> Escolher | Redirecionar: ...

    def concluir(self, sessao: Sessao, parametros: Mapping[str, str]) -> Usuario: ...


class AutenticacaoDev:
    """Sandbox: a pessoa escolhe um dos usuários configurados em `ESTUDIO_USUARIOS_DEV`."""

    def __init__(self, usuarios: Mapping[str, Usuario]):
        self._usuarios = dict(usuarios)

    def iniciar(self, sessao: Sessao) -> Escolher:
        return Escolher(list(self._usuarios.values()))

    def concluir(self, sessao: Sessao, parametros: Mapping[str, str]) -> Usuario:
        usuario = self._usuarios.get(parametros.get("login", ""))
        if usuario is None:
            raise LoginInvalido("usuário de desenvolvimento desconhecido")
        return usuario


def token_csrf(sessao: Sessao) -> str:
    if _CHAVE_CSRF not in sessao:
        sessao[_CHAVE_CSRF] = secrets.token_urlsafe(32)
    return sessao[_CHAVE_CSRF]


def csrf_confere(sessao: Sessao, enviado: str | None) -> bool:
    esperado = sessao.get(_CHAVE_CSRF)
    return bool(esperado and enviado) and secrets.compare_digest(str(esperado), str(enviado))


def abrir_sessao(sessao: Sessao, usuario: Usuario) -> None:
    """Login troca o token CSRF: um token visto antes do login não vale depois dele."""
    sessao.clear()
    sessao[_CHAVE_USUARIO] = usuario.model_dump(mode="json")
    sessao[_CHAVE_CSRF] = secrets.token_urlsafe(32)


def usuario_da_sessao(sessao: Sessao) -> Usuario | None:
    dado = sessao.get(_CHAVE_USUARIO)
    if dado is None:
        return None
    try:
        return Usuario.model_validate(dado)
    except ValidationError:
        sessao.clear()
        return None
