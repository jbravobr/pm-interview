"""POST JSON com retry em 429/5xx e falha de rede. Nunca registra cabeçalhos nem corpo."""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Literal

import httpx
from pydantic import SecretStr

from estudio.llm.porta import ErroProvedor, RespostaMalformada

log = logging.getLogger(__name__)

Auth = Literal["x-api-key", "api-key", "bearer", "basic"]
_TOKEN = re.compile(r"(sk-|Bearer\s+|Basic\s+)[A-Za-z0-9*._+/=-]+")


def cabecalho_auth(modo: Auth, chave: SecretStr | None, usuario: str = "") -> dict[str, str]:
    """`basic`: a chave é a senha, e vai com o usuário em `Authorization: Basic base64(usuário:senha)`."""
    if chave is None:
        return {}
    valor = chave.get_secret_value()
    if modo == "basic":
        return {"Authorization": "Basic " + base64.b64encode(f"{usuario}:{valor}".encode()).decode()}
    return {
        "x-api-key": {"x-api-key": valor},
        "api-key": {"api-key": valor},
        "bearer": {"Authorization": f"Bearer {valor}"},
    }[modo]


def postar(
    cliente: httpx.Client,
    url: str,
    cabecalhos: dict[str, str],
    corpo: dict,
    *,
    provedor: str,
    tentativas: int,
    espera: Callable[[float], None] = time.sleep,
) -> dict:
    for tentativa in range(1, tentativas + 1):
        ultima = tentativa == tentativas
        try:
            r = cliente.post(url, headers=cabecalhos, json=corpo)
        except httpx.TransportError as e:
            if ultima:
                raise ErroProvedor(f"{provedor}: falha de rede ({type(e).__name__})") from e
            log.warning(
                "%s: falha de rede (%s), tentativa %d/%d", provedor, type(e).__name__, tentativa, tentativas
            )
            espera(_atraso(tentativa, None))
            continue
        if (r.status_code == 429 or r.status_code >= 500) and not ultima:
            log.warning("%s: HTTP %d, tentativa %d/%d", provedor, r.status_code, tentativa, tentativas)
            espera(_atraso(tentativa, r.headers.get("retry-after")))
            continue
        if r.is_error:
            raise ErroProvedor(f"{provedor}: HTTP {r.status_code}: {_resumo(r)}", status=r.status_code)
        try:
            return r.json()
        except json.JSONDecodeError as e:
            raise ErroProvedor(f"{provedor}: corpo da resposta não é JSON") from e
    raise AssertionError("inalcançável")


def _atraso(tentativa: int, retry_after: str | None) -> float:
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after), 60.0)
    return min(2.0 ** (tentativa - 1), 30.0)


def _resumo(r: httpx.Response) -> str:
    try:
        erro = r.json().get("error", {})
        texto = erro.get("message", "") if isinstance(erro, dict) else str(erro)
    except (json.JSONDecodeError, AttributeError):
        texto = r.text
    return sem_token(texto)[:300]


def sem_token(texto: str) -> str:
    """Tira chaves `sk-...` e tokens Bearer de um texto que vai para mensagem de erro ou log."""
    return _TOKEN.sub(r"\1[redigido]", texto)


def json_do_texto(texto: str) -> dict:
    """Converte o conteúdo textual do modelo em dict, tolerando cerca ```json."""
    limpo = texto.strip()
    if limpo.startswith("```"):
        limpo = limpo.split("\n", 1)[1] if "\n" in limpo else ""
        limpo = limpo.rsplit("```", 1)[0]
    try:
        dado = json.loads(limpo)
    except json.JSONDecodeError as e:
        raise RespostaMalformada(f"a resposta não é JSON válido: {e.msg} (posição {e.pos})") from e
    if not isinstance(dado, dict):
        raise RespostaMalformada("a resposta deve ser um objeto JSON")
    return dado


def inteiro(dado: object, chave: str) -> int:
    """Contagem de tokens do bloco `usage`; ausente ou inválida vale 0."""
    valor = dado.get(chave) if isinstance(dado, dict) else None
    return valor if isinstance(valor, int) and valor >= 0 else 0
