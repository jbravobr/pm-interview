"""Configuração `ESTUDIO_LLM_*` e fábrica por registro de provedores."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from estudio.llm._http import Auth
from estudio.llm.anthropic import AnthropicLLM
from estudio.llm.fake import LLMFake
from estudio.llm.openai_compat import OpenAICompatLLM
from estudio.llm.porta import LLM

MODELO_ANTHROPIC_PADRAO = "claude-opus-5-5"


class ConfiguracaoLLM(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ESTUDIO_LLM_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    provedor: str = "fake"
    modelo: str = ""
    base_url: str = ""
    api_key: SecretStr | None = None
    auth: Auth | None = None
    timeout: float = 600.0
    tentativas: int = 3
    max_tokens: int = 16000


def _anthropic(c: ConfiguracaoLLM) -> LLM:
    if c.api_key is None:
        raise ValueError("ESTUDIO_LLM_API_KEY é obrigatória para o provedor anthropic")
    return AnthropicLLM(
        c.modelo or MODELO_ANTHROPIC_PADRAO,
        c.api_key,
        base_url=c.base_url or "https://api.anthropic.com",
        auth=c.auth or "x-api-key",
        timeout=c.timeout,
        tentativas=c.tentativas,
        max_tokens=c.max_tokens,
    )


def _openai_compat(c: ConfiguracaoLLM) -> LLM:
    if not c.modelo or not c.base_url:
        raise ValueError("ESTUDIO_LLM_MODELO e ESTUDIO_LLM_BASE_URL são obrigatórios para openai_compat")
    return OpenAICompatLLM(
        c.modelo,
        c.api_key,
        base_url=c.base_url,
        auth=c.auth or "bearer",
        timeout=c.timeout,
        tentativas=c.tentativas,
    )


REGISTRO: dict[str, Callable[[ConfiguracaoLLM], LLM]] = {
    "fake": lambda c: LLMFake(),
    "anthropic": _anthropic,
    "openai_compat": _openai_compat,
}


def criar_llm(config: ConfiguracaoLLM | None = None) -> LLM:
    config = config or ConfiguracaoLLM()
    fabrica = REGISTRO.get(config.provedor)
    if fabrica is None:
        raise ValueError(f"provedor de LLM desconhecido: {config.provedor!r}; opções: {sorted(REGISTRO)}")
    return fabrica(config)
