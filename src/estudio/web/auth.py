"""Porta de autenticação e sessão.

O login é uma conversa em dois passos, igual para o sandbox e para o banco:

1. `iniciar(sessao)` diz o que mostrar: a lista de usuários de desenvolvimento (`Escolher`) ou o redirecionamento
   ao provedor de identidade (`Redirecionar`).
2. `concluir(sessao, parametros)` recebe o formulário de escolha ou o retorno do provedor e devolve o `Usuario`.

`AutenticacaoDev` é o sandbox. `estudio.web.oidc.AutenticacaoEntra` é o Microsoft Entra ID por OpenID Connect, com
retorno em `GET /auth/callback`. `ESTUDIO_AUTH` escolhe entre os dois (`estudio.web.app._autenticacao`).
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

from pydantic import ValidationError

from estudio.config.permissoes import Concessao
from estudio.domain.models import Usuario

Sessao = MutableMapping[str, Any]
_CHAVE_USUARIO = "usuario"
_CHAVE_CSRF = "csrf"
_CHAVE_ID = "sid"
_CHAVE_EXPIRA = "expira"

ANONIMO = "anonimo"
RegistrarEvento = Callable[[str, str, Mapping[str, object]], None]
# As permissões salvas na tela de Configurações, lidas a cada login: a mudança vale no próximo login da pessoa.
Permissoes = Callable[[], Sequence[Concessao]]


def sem_permissoes() -> Sequence[Concessao]:
    return ()


def sem_registro(acao: str, usuario: str, detalhes: Mapping[str, object]) -> None:
    """Gancho padrão dos eventos de login: não grava nada.

    As rotas de sessão chamam `registrar_evento(acao, usuario, detalhes)` com `auth.login`, `auth.login_falhou` e
    `auth.logout`. `usuario` é o login, ou `ANONIMO` quando a falha vem antes de saber quem é. Para gravar no log
    de auditoria, passe outra função em `criar_app(registrar_evento=...)`; sem ela, `criar_app` grava na auditoria
    global. Uma exceção dela vai para o log da aplicação e não derruba o login.
    """


class LoginInvalido(Exception):
    """Login recusado. `status` e `titulo` escolhem a página de erro; `login` identifica a pessoa, se já se sabe."""

    status = 400
    titulo = "Login inválido"

    def __init__(self, mensagem: str, *, login: str | None = None):
        super().__init__(mensagem)
        self.login = login


class SemAcesso(LoginInvalido):
    status = 403
    titulo = "Sem acesso ao Estúdio"


class ProvedorIndisponivel(LoginInvalido):
    status = 502
    titulo = "Entra ID indisponível"


@dataclass(frozen=True)
class Escolher:
    usuarios: list[Usuario]


@dataclass(frozen=True)
class Redirecionar:
    url: str


class Autenticacao(Protocol):
    # Origem do provedor de identidade externo; `None` no login local. Decide cookie, CSP e a rota de retorno.
    origem_externa: str | None

    def iniciar(self, sessao: Sessao) -> Escolher | Redirecionar: ...

    def concluir(self, sessao: Sessao, parametros: Mapping[str, str]) -> Usuario: ...

    def url_saida(self) -> str: ...


class AutenticacaoDev:
    """Sandbox: a pessoa escolhe um dos usuários de `ESTUDIO_USUARIOS_DEV` ou um login incluído nas permissões."""

    origem_externa = None

    def __init__(
        self,
        usuarios: Mapping[str, Usuario],
        permissoes: Permissoes = sem_permissoes,
        nome: Callable[[str], str] = str,
    ):
        self._usuarios = dict(usuarios)
        self._permissoes = permissoes
        self._nome = nome

    def _todos(self) -> dict[str, Usuario]:
        todos = dict(self._usuarios)
        for c in self._permissoes():
            atual = todos.get(c.valor) or Usuario(login=c.valor, nome=self._nome(c.valor), papeis=frozenset())
            todos[c.valor] = atual.model_copy(update={"papeis": atual.papeis | c.papeis})
        return todos

    def iniciar(self, sessao: Sessao) -> Escolher:
        return Escolher(list(self._todos().values()))

    def concluir(self, sessao: Sessao, parametros: Mapping[str, str]) -> Usuario:
        usuario = self._todos().get(parametros.get("login", ""))
        if usuario is None:
            raise LoginInvalido("usuário de desenvolvimento desconhecido")
        return usuario

    def url_saida(self) -> str:
        return "/entrar"


def token_csrf(sessao: Sessao) -> str:
    if _CHAVE_CSRF not in sessao:
        sessao[_CHAVE_CSRF] = secrets.token_urlsafe(32)
    return sessao[_CHAVE_CSRF]


def csrf_confere(sessao: Sessao, enviado: str | None) -> bool:
    esperado = sessao.get(_CHAVE_CSRF)
    return bool(esperado and enviado) and secrets.compare_digest(str(esperado), str(enviado))


def abrir_sessao(sessao: Sessao, usuario: Usuario, duracao: timedelta) -> None:
    """Login regenera a sessão: apaga o que havia antes (inclusive o `state` do OIDC), troca o identificador e o
    token CSRF, e marca o fim absoluto. Um token visto antes do login não vale depois dele."""
    sessao.clear()
    sessao[_CHAVE_USUARIO] = usuario.model_dump(mode="json")
    sessao[_CHAVE_ID] = secrets.token_urlsafe(16)
    sessao[_CHAVE_CSRF] = secrets.token_urlsafe(32)
    sessao[_CHAVE_EXPIRA] = int(time.time() + duracao.total_seconds())


def id_sessao(sessao: Sessao) -> str | None:
    return sessao.get(_CHAVE_ID)


def usuario_da_sessao(sessao: Sessao) -> Usuario | None:
    """O cookie se renova a cada resposta; `expira` é o limite absoluto, contado do login."""
    dado = sessao.get(_CHAVE_USUARIO)
    if dado is None:
        return None
    if sessao.get(_CHAVE_EXPIRA, 0) <= time.time():
        sessao.clear()
        return None
    try:
        return Usuario.model_validate(dado)
    except ValidationError:
        sessao.clear()
        return None
