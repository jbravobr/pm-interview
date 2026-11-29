"""Adaptador Messages API: api.anthropic.com ou Claude no Microsoft Foundry.

O JSON vem por tool use: uma única ferramenta cujo `input_schema` é o schema da tarefa. `tool_choice`
fica em `auto` porque Opus 5.5, Sonnet 5.5 e Fable 5.1+ recusam `tool_choice` forçado com HTTP 400;
o sistema instrui a chamada e a ausência dela conta como erro de validação (uma nova tentativa).

Foundry: `base_url=https://<recurso>.services.ai.azure.com/anthropic`, `modelo` = nome do deployment,
`auth=api-key` (chave) ou `bearer` (token Entra ID).
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx
from pydantic import SecretStr

from estudio.domain.models import UsoLLM
from estudio.llm._http import Auth, cabecalho_auth, inteiro, postar
from estudio.llm.porta import ErroLLM, ErroProvedor, LLMInfo, RespostaLLM, RespostaMalformada

VERSAO_API = "2023-06-01"


class AnthropicLLM:
    def __init__(
        self,
        modelo: str,
        api_key: SecretStr | None,
        *,
        base_url: str = "https://api.anthropic.com",
        auth: Auth = "x-api-key",
        timeout: float = 600.0,
        tentativas: int = 3,
        max_tokens: int = 16000,
        transport: httpx.BaseTransport | None = None,
        espera: Callable[[float], None] = time.sleep,
    ):
        self.info = LLMInfo("anthropic", modelo)
        self._url = base_url.rstrip("/") + "/v1/messages"
        self._cabecalhos = {"anthropic-version": VERSAO_API, **cabecalho_auth(auth, api_key)}
        self._cliente = httpx.Client(timeout=timeout, transport=transport)
        self._tentativas = tentativas
        self._max_tokens = max_tokens
        self._espera = espera

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        inicio = time.monotonic()
        ferramenta = f"saida_{tarefa}"
        corpo = {
            "model": self.info.modelo,
            "max_tokens": self._max_tokens,
            "system": f"{sistema}\n\nEntregue a resposta chamando a ferramenta `{ferramenta}` uma única vez.",
            "messages": [{"role": "user", "content": usuario}],
            "tools": [
                {
                    "name": ferramenta,
                    "description": f"Registra a saída estruturada da tarefa '{tarefa}'.",
                    "input_schema": schema,
                }
            ],
            "tool_choice": {"type": "auto"},
        }
        resposta = postar(
            self._cliente,
            self._url,
            self._cabecalhos,
            corpo,
            provedor="anthropic",
            tentativas=self._tentativas,
            espera=self._espera,
        )
        uso = self._uso(resposta, tarefa, inicio)
        try:
            return RespostaLLM(_extrair(resposta, ferramenta), uso)
        except ErroLLM as e:
            e.uso = uso
            raise

    def _uso(self, resposta: dict, tarefa: str, inicio: float) -> UsoLLM:
        u = resposta.get("usage") or {}
        return UsoLLM(
            provedor=self.info.provedor,
            modelo=self.info.modelo,
            tarefa=tarefa,
            prompt_versao="",
            tokens_entrada=inteiro(u, "input_tokens"),
            tokens_saida=inteiro(u, "output_tokens"),
            tokens_cache_leitura=inteiro(u, "cache_read_input_tokens"),
            tokens_cache_escrita=inteiro(u, "cache_creation_input_tokens"),
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )


def _extrair(resposta: dict, ferramenta: str) -> dict:
    parada = resposta.get("stop_reason")
    if parada == "refusal":
        raise ErroProvedor("anthropic: o modelo recusou a tarefa")
    if parada == "max_tokens":
        raise ErroProvedor("anthropic: resposta truncada em max_tokens")
    for bloco in resposta.get("content", []):
        if bloco.get("type") == "tool_use" and bloco.get("name") == ferramenta:
            if not isinstance(bloco.get("input"), dict):
                raise RespostaMalformada("o input da ferramenta deve ser um objeto JSON")
            return bloco["input"]
    raise RespostaMalformada(f"a resposta não chamou a ferramenta `{ferramenta}`")
