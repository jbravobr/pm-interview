from __future__ import annotations

import base64
import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from estudio.connectors.base import CausaErro, ErroConector

log = logging.getLogger("estudio.connectors")


class Autenticacao(Protocol):
    def cabecalhos(self) -> dict[str, str]: ...


@dataclass(frozen=True)
class Basica:
    """Basic auth: e-mail + API token (Atlassian Cloud) ou usuário vazio + PAT (Azure DevOps)."""

    usuario: str
    segredo: SecretStr

    def cabecalhos(self) -> dict[str, str]:
        credencial = f"{self.usuario}:{self.segredo.get_secret_value()}".encode()
        return {"Authorization": "Basic " + base64.b64encode(credencial).decode()}


@dataclass(frozen=True)
class Portador:
    token: SecretStr

    def cabecalhos(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token.get_secret_value()}"}


@dataclass(frozen=True)
class PoliticaRetry:
    tentativas: int = 4
    base_s: float = 0.5
    teto_s: float = 30.0

    def espera(self, tentativa: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return retry_after
        return min(self.teto_s, self.base_s * 2**tentativa)


@dataclass(frozen=True)
class Resposta:
    status: int
    corpo: Any
    cabecalhos: Mapping[str, str] = field(default_factory=dict)


_AUSENTE: Any = object()
_MARGEM_RENOVACAO_TOKEN_S = 60.0
_IDEMPOTENTES = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})
_REPETIVEIS_SE_IDEMPOTENTE = frozenset({500, 502, 503, 504})
_CAUSA_POR_STATUS = {
    203: CausaErro.AUTENTICACAO,  # Azure DevOps devolve 203 + página de login quando o PAT é inválido
    401: CausaErro.AUTENTICACAO,
    403: CausaErro.AUTENTICACAO,
    404: CausaErro.NAO_ENCONTRADO,
    410: CausaErro.NAO_ENCONTRADO,
    429: CausaErro.LIMITE_TAXA,
}


def causa_do_status(status: int) -> CausaErro:
    if status in _CAUSA_POR_STATUS:
        return _CAUSA_POR_STATUS[status]
    return CausaErro.INDISPONIVEL if status >= 500 else CausaErro.RESPOSTA_INVALIDA


class ClienteHttp:
    def __init__(
        self,
        conector: str,
        auth: Autenticacao,
        *,
        timeout_s: float = 30.0,
        retry: PoliticaRetry | None = None,
        transporte: httpx.BaseTransport | None = None,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self.conector = conector
        self._auth = auth
        self._retry = retry or PoliticaRetry()
        self._dormir = dormir
        self._http = httpx.Client(
            timeout=timeout_s,
            transport=transporte,
            headers={"Accept": "application/json", "User-Agent": "estudio-requisitos/0.1"},
        )

    def requisitar(
        self,
        metodo: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        dados: Mapping[str, str] | None = None,
        cabecalhos: Mapping[str, str] | None = None,
        idempotente: bool = False,
    ) -> Resposta:
        repetir_falhas = metodo in _IDEMPOTENTES or idempotente
        alvo = _host_e_caminho(url)
        for tentativa in range(self._retry.tentativas):
            ultima = tentativa == self._retry.tentativas - 1
            try:
                r = self._http.request(
                    metodo,
                    url,
                    params=params,
                    json=json,
                    data=dados,
                    headers={**(cabecalhos or {}), **self._auth.cabecalhos()},
                )
            except httpx.TransportError as exc:
                if ultima or not repetir_falhas:
                    raise ErroConector(
                        self.conector, CausaErro.INDISPONIVEL, f"{metodo} {alvo}: {type(exc).__name__}"
                    ) from None
                self._esperar(tentativa, None, metodo, alvo, type(exc).__name__)
                continue

            if 200 <= r.status_code < 300 and r.status_code != 203:
                return Resposta(r.status_code, self._decodificar(r, metodo, alvo), _cabecalhos(r))

            repetivel = r.status_code == 429 or (
                repetir_falhas and r.status_code in _REPETIVEIS_SE_IDEMPOTENTE
            )
            if repetivel and not ultima:
                espera = self._retry.espera(tentativa, _retry_after(r))
                if espera <= self._retry.teto_s:
                    self._esperar(tentativa, espera, metodo, alvo, f"HTTP {r.status_code}")
                    continue
            raise ErroConector(
                self.conector,
                causa_do_status(r.status_code),
                f"{metodo} {alvo} -> HTTP {r.status_code}: {_resumo_erro(r)}",
                r.status_code,
            )
        raise AssertionError("inalcançável: o laço sempre retorna ou levanta")

    def exigir(self, dado: Any, *caminho: str | int) -> Any:
        valor = _seguir(dado, caminho)
        if valor is _AUSENTE:
            rota = ".".join(map(str, caminho))
            raise ErroConector(self.conector, CausaErro.RESPOSTA_INVALIDA, f"resposta sem '{rota}'")
        return valor

    def opcional(self, dado: Any, *caminho: str | int, padrao: Any = None) -> Any:
        valor = _seguir(dado, caminho)
        return padrao if valor is _AUSENTE or valor is None else valor

    def _esperar(self, tentativa: int, espera: float | None, metodo: str, alvo: str, motivo: str) -> None:
        segundos = self._retry.espera(tentativa, None) if espera is None else espera
        log.warning(
            "%s: %s %s falhou (%s); nova tentativa em %.1fs (%d/%d)",
            self.conector,
            metodo,
            alvo,
            motivo,
            segundos,
            tentativa + 2,
            self._retry.tentativas,
        )
        self._dormir(segundos)

    def _decodificar(self, r: httpx.Response, metodo: str, alvo: str) -> Any:
        if r.status_code == 204 or not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            raise ErroConector(
                self.conector,
                CausaErro.RESPOSTA_INVALIDA,
                f"{metodo} {alvo} -> HTTP {r.status_code}: corpo não é JSON",
                r.status_code,
            ) from None


class ClientCredentials:
    def __init__(
        self,
        cliente_token: ClienteHttp,
        url_token: str,
        escopo: str,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cliente = cliente_token
        self._url = url_token
        self._escopo = escopo
        self._relogio = relogio
        self._token: SecretStr | None = None
        self._expira_em = 0.0
        self._trava = threading.Lock()

    def cabecalhos(self) -> dict[str, str]:
        with self._trava:
            if self._token is None or self._relogio() >= self._expira_em:
                self._token = self._renovar()
            return {"Authorization": f"Bearer {self._token.get_secret_value()}"}

    def _renovar(self) -> SecretStr:
        r = self._cliente.requisitar(
            "POST",
            self._url,
            dados={"grant_type": "client_credentials", "scope": self._escopo},
            idempotente=True,
        )
        try:
            token = str(r.corpo["access_token"])
            validade = float(r.corpo.get("expires_in", 300))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ErroConector(
                self._cliente.conector, CausaErro.RESPOSTA_INVALIDA, "resposta de token sem access_token"
            ) from None
        self._expira_em = self._relogio() + max(0.0, validade - _MARGEM_RENOVACAO_TOKEN_S)
        return SecretStr(token)


def _seguir(dado: Any, caminho: tuple[str | int, ...]) -> Any:
    atual = dado
    for passo in caminho:
        try:
            atual = atual[passo]
        except (KeyError, IndexError, TypeError):
            return _AUSENTE
    return atual


def _host_e_caminho(url: str) -> str:
    partes = urlsplit(url)
    return f"{partes.hostname or ''}{partes.path}"


def _cabecalhos(r: httpx.Response) -> dict[str, str]:
    return {k.lower(): v for k, v in r.headers.items()}


def _retry_after(r: httpx.Response) -> float | None:
    valor = r.headers.get("Retry-After")
    if not valor:
        return None
    try:
        return max(0.0, float(valor))
    except ValueError:
        pass
    try:
        data = parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        return None
    if data.tzinfo is None:
        data = data.replace(tzinfo=UTC)
    return max(0.0, (data - datetime.now(UTC)).total_seconds())


def _resumo_erro(r: httpx.Response) -> str:
    try:
        corpo = r.json()
    except ValueError:
        return r.text[:200].strip()
    if isinstance(corpo, dict):
        for chave in ("message", "errorMessages", "errors", "error_description", "detail", "error"):
            if corpo.get(chave):
                return str(corpo[chave])[:300]
    return str(corpo)[:300]
