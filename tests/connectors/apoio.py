from __future__ import annotations

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import SecretStr

from estudio.connectors._http import Autenticacao, ClienteHttp, PoliticaRetry, Portador

Roteiro = httpx.Response | Callable[[httpx.Request], httpx.Response]


class Servidor:
    def __init__(self, *respostas: Roteiro) -> None:
        self._respostas = list(respostas)
        self.requisicoes: list[httpx.Request] = []

    def __call__(self, requisicao: httpx.Request) -> httpx.Response:
        self.requisicoes.append(requisicao)
        if not self._respostas:
            raise AssertionError(f"requisição inesperada: {requisicao.method} {requisicao.url}")
        r = self._respostas.pop(0)
        return r if isinstance(r, httpx.Response) else r(requisicao)

    def corpo(self, i: int) -> Any:
        return json.loads(self.requisicoes[i].content)


def ok(corpo: Any = None, status: int = 200, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=corpo, headers=headers)


def basic(usuario: str, segredo: str) -> str:
    return "Basic " + base64.b64encode(f"{usuario}:{segredo}".encode()).decode()


def cliente(
    servidor: Servidor,
    auth: Autenticacao | None = None,
    *,
    nome: str = "teste",
    tentativas: int = 4,
    esperas: list[float] | None = None,
) -> ClienteHttp:
    return ClienteHttp(
        nome,
        auth or Portador(SecretStr("tok")),
        retry=PoliticaRetry(tentativas=tentativas),
        transporte=httpx.MockTransport(servidor),
        dormir=esperas.append if esperas is not None else (lambda _s: None),
    )
