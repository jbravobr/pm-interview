"""Configuração `ESTUDIO_LLM_*` e fábrica por registro de provedores."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from estudio.llm._http import Auth
from estudio.llm.anthropic import AnthropicLLM
from estudio.llm.claude_code import ClaudeCodeLLM, localizar_executavel
from estudio.llm.fake import LLMFake
from estudio.llm.openai_compat import OpenAICompatLLM
from estudio.llm.porta import LLM, ErroLLM, LLMInfo, RespostaLLM
from estudio.llm.precos import PRECOS_PADRAO, Preco, precificar
from estudio.prompts import TAREFAS

MODELO_ANTHROPIC_PADRAO = "claude-opus-5-5"
TAREFA_TESTE = "teste_conexao"


def provedor_padrao() -> str:
    """O Claude Code local quando o executável existe; senão, o fake offline."""
    try:
        return "claude_code" if localizar_executavel() else "fake"
    except ValueError:  # ESTUDIO_CLAUDE_CODE_EXECUTAVEL inválida: o erro aparece ao montar o provedor
        return "claude_code"


class ConfiguracaoLLM(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ESTUDIO_LLM_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    provedor: str = Field(default_factory=provedor_padrao)
    modelo: str = ""
    base_url: str = ""
    api_key: SecretStr | None = None
    auth: Auth | None = None
    usuario: str = ""  # só com auth basic; a senha vai em api_key
    timeout: float = 600.0
    tentativas: int = 3
    max_tokens: int = 16000
    modelos_por_tarefa: dict[str, str] = {}

    @field_validator("modelos_por_tarefa")
    @classmethod
    def _tarefas_conhecidas(cls, v: dict[str, str]) -> dict[str, str]:
        desconhecidas = sorted(set(v) - {*TAREFAS, TAREFA_TESTE})
        if desconhecidas:
            raise ValueError(f"tarefas desconhecidas em modelos_por_tarefa: {desconhecidas}")
        return {t: m for t, m in v.items() if m.strip()}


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
    if c.auth == "basic" and (not c.usuario or c.api_key is None):
        raise ValueError("com autenticação basic, informe o usuário e a senha do gateway")
    return OpenAICompatLLM(
        c.modelo,
        c.api_key,
        base_url=c.base_url,
        auth=c.auth or "bearer",
        usuario=c.usuario,
        timeout=c.timeout,
        tentativas=c.tentativas,
    )


def _claude_code(c: ConfiguracaoLLM) -> LLM:
    return ClaudeCodeLLM(c.modelo or MODELO_ANTHROPIC_PADRAO, timeout=c.timeout)


REGISTRO: dict[str, Callable[[ConfiguracaoLLM], LLM]] = {
    "fake": lambda c: LLMFake(),
    "anthropic": _anthropic,
    "openai_compat": _openai_compat,
    "claude_code": _claude_code,
}


class LLMConfigurado:
    """Escolhe o modelo da tarefa e preenche pela tabela o custo que o provedor não informou."""

    def __init__(self, padrao: LLM, por_tarefa: Mapping[str, LLM], precos: Mapping[str, Preco]):
        self.info: LLMInfo = padrao.info
        self._padrao = padrao
        self._por_tarefa = dict(por_tarefa)
        self._precos = dict(precos)

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        llm = self._por_tarefa.get(tarefa, self._padrao)
        try:
            resposta = llm.gerar_json(tarefa, sistema, usuario, schema)
        except ErroLLM as e:
            if e.uso is not None:
                e.uso = precificar(e.uso, self._precos)
            raise
        return RespostaLLM(resposta.dados, precificar(resposta.uso, self._precos))


def criar_llm(
    config: ConfiguracaoLLM | None = None, precos: Mapping[str, Preco] | None = None
) -> LLMConfigurado:
    config = config or ConfiguracaoLLM()
    fabrica = REGISTRO.get(config.provedor)
    if fabrica is None:
        raise ValueError(f"provedor de LLM desconhecido: {config.provedor!r}; opções: {sorted(REGISTRO)}")
    padrao = fabrica(config)
    por_tarefa = {
        tarefa: fabrica(config.model_copy(update={"modelo": modelo}))
        for tarefa, modelo in config.modelos_por_tarefa.items()
        if modelo != padrao.info.modelo
    }
    return LLMConfigurado(padrao, por_tarefa, PRECOS_PADRAO if precos is None else precos)
