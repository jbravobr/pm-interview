"""Adaptador `/chat/completions` com `response_format` json_schema.

Serve para Microsoft Foundry (`https://<recurso>.services.ai.azure.com/openai/v1`), Azure OpenAI
(`https://<recurso>.openai.azure.com/openai/v1`), OpenAI (`https://api.openai.com/v1`) e Ollama
(`http://localhost:11434/v1`). `strict` fica desligado: o modo estrito exige todos os campos em
`required`, e os modelos do contrato têm defaults. A validação acontece na fronteira, com pydantic.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx
from pydantic import SecretStr

from estudio.domain.models import UsoLLM
from estudio.llm._http import Auth, cabecalho_auth, inteiro, json_do_texto, postar
from estudio.llm.porta import ErroLLM, ErroProvedor, LLMInfo, RespostaLLM, RespostaMalformada


class OpenAICompatLLM:
    def __init__(
        self,
        modelo: str,
        api_key: SecretStr | None,
        *,
        base_url: str,
        auth: Auth = "bearer",
        usuario: str = "",
        timeout: float = 600.0,
        tentativas: int = 3,
        transport: httpx.BaseTransport | None = None,
        espera: Callable[[float], None] = time.sleep,
    ):
        self.info = LLMInfo("openai_compat", modelo)
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._cabecalhos = cabecalho_auth(auth, api_key, usuario)
        self._cliente = httpx.Client(timeout=timeout, transport=transport)
        self._tentativas = tentativas
        self._espera = espera

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        inicio = time.monotonic()
        corpo = {
            "model": self.info.modelo,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": f"saida_{tarefa}", "schema": schema, "strict": False},
            },
        }
        resposta = postar(
            self._cliente,
            self._url,
            self._cabecalhos,
            corpo,
            provedor="openai_compat",
            tentativas=self._tentativas,
            espera=self._espera,
        )
        uso = self._uso(resposta, tarefa, inicio)
        try:
            return RespostaLLM(_extrair(resposta), uso)
        except ErroLLM as e:
            e.uso = uso
            raise

    def _uso(self, resposta: dict, tarefa: str, inicio: float) -> UsoLLM:
        """`prompt_tokens` inclui os tokens lidos do cache; aqui a entrada conta só os não cacheados."""
        u = resposta.get("usage") or {}
        cache = inteiro(u.get("prompt_tokens_details"), "cached_tokens")
        return UsoLLM(
            provedor=self.info.provedor,
            modelo=self.info.modelo,
            tarefa=tarefa,
            prompt_versao="",
            tokens_entrada=max(inteiro(u, "prompt_tokens") - cache, 0),
            tokens_saida=inteiro(u, "completion_tokens"),
            tokens_cache_leitura=cache,
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )


def _extrair(resposta: dict) -> dict:
    try:
        escolha = resposta["choices"][0]
        mensagem = escolha["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise ErroProvedor("openai_compat: resposta sem choices[0].message") from e
    if mensagem.get("refusal"):
        raise ErroProvedor("openai_compat: o modelo recusou a tarefa")
    if escolha.get("finish_reason") == "length":
        raise ErroProvedor("openai_compat: resposta truncada por limite de tokens")
    conteudo = mensagem.get("content")
    if not isinstance(conteudo, str):
        raise RespostaMalformada("a resposta veio sem conteúdo textual")
    return json_do_texto(conteudo)
