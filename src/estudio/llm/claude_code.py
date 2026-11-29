"""Claude Code em modo headless (`claude -p`) como provedor de LLM.

Usa a conta já autenticada no CLI local, sem chave de API no Estúdio. Cada chamada roda num diretório
temporário vazio, sem ferramentas, sem MCP, sem as configurações do usuário e sem gravar a sessão. O
prompt do usuário vai por stdin. O prompt de sistema e o schema vão como argumentos, numa lista e sem
shell. O CLI valida a saída contra o schema e devolve o objeto em `structured_output`.

O custo vem do próprio CLI, em `total_cost_usd`, com origem `provedor`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from estudio.domain.models import UsoLLM
from estudio.llm._http import inteiro, json_do_texto, sem_token
from estudio.llm.porta import ErroLLM, ErroProvedor, LLMInfo, RespostaLLM, RespostaMalformada

MODELO_PADRAO = "claude-opus-5-5"
EXECUTAVEIS = ("claude", "claude.cmd")
# O Windows corta a linha de comando em 32.767 caracteres.
LIMITE_LINHA_COMANDO = 32_000
# Variáveis que ligariam o processo filho à sessão do Claude Code que roda o Estúdio, se houver uma.
_SESSAO_PAI = (
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_EFFORT",
    "CLAUDE_PID",
)

Executar = Callable[..., subprocess.CompletedProcess[str]]


def localizar_executavel(caminho: str = "") -> str | None:
    """Caminho do CLI: o informado, ou `claude` e depois `claude.cmd` no PATH."""
    if caminho:
        return shutil.which(caminho)
    return next((achado for nome in EXECUTAVEIS if (achado := shutil.which(nome))), None)


def comando_base(executavel: str) -> list[str]:
    """Um `.cmd` do npm passaria os argumentos pelo cmd.exe, que corta o prompt na primeira quebra de
    linha e interpreta `^`, `%` e `&` do schema. Nesse caso o Estúdio chama o node com o `cli.js` direto."""
    caminho = Path(executavel)
    if caminho.suffix.lower() not in (".cmd", ".bat"):
        return [executavel]
    cli = caminho.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    node = shutil.which("node")
    if cli.is_file() and node:
        return [node, str(cli)]
    raise ValueError(
        f"{caminho.name} passa os argumentos pelo cmd.exe, que corrompe o prompt de sistema; "
        "instale o executável nativo do Claude Code ou informe o caminho do claude.exe"
    )


class ClaudeCodeLLM:
    def __init__(
        self,
        modelo: str = MODELO_PADRAO,
        *,
        executavel: str = "",
        timeout: float = 600.0,
        executar: Executar = subprocess.run,
    ):
        achado = localizar_executavel(executavel)
        if achado is None:
            raise ValueError(
                f"executável do Claude Code não encontrado: {executavel or 'claude'}; "
                "instale o Claude Code e faça login, ou escolha outro provedor"
            )
        self.info = LLMInfo("claude_code", modelo)
        self._comando = comando_base(achado)
        self._timeout = timeout
        self._executar = executar

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        args = [
            *self._comando,
            "-p",
            "--model", self.info.modelo,
            "--output-format", "json",
            "--json-schema", json.dumps(schema, separators=(",", ":")),
            "--tools", "",
            "--no-session-persistence",
            "--setting-sources", "",
            "--strict-mcp-config",
            "--system-prompt", sistema,
        ]  # fmt: skip
        if len(subprocess.list2cmdline(args)) > LIMITE_LINHA_COMANDO:
            raise ErroProvedor("claude_code: prompt de sistema e schema passam do limite da linha de comando")
        inicio = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="estudio-claude-") as vazio:
            try:
                r = self._executar(
                    args,
                    input=usuario,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=vazio,
                    env=_ambiente(),
                    timeout=self._timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as e:
                raise ErroProvedor(f"claude_code: sem resposta em {self._timeout:.0f} s") from e
            except OSError as e:
                raise ErroProvedor(f"claude_code: falha ao iniciar o CLI ({type(e).__name__})") from e
        saida = _resultado(r)
        uso = self._uso(saida, tarefa, inicio)
        try:
            return RespostaLLM(_extrair(saida, r.returncode), uso)
        except ErroLLM as e:
            e.uso = uso
            raise

    def _uso(self, saida: dict, tarefa: str, inicio: float) -> UsoLLM:
        """`modelUsage` acumula todos os turnos por modelo; sem ele, vale o bloco `usage`."""
        por_modelo = {m: u for m, u in (saida.get("modelUsage") or {}).items() if isinstance(u, dict)}
        if por_modelo:
            blocos = list(por_modelo.values())
            chaves = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
            modelo = max(por_modelo, key=lambda m: por_modelo[m].get("costUSD") or 0)
        else:
            blocos = [saida.get("usage") or {}]
            chaves = (
                "input_tokens",
                "output_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            )
            modelo = self.info.modelo
        entrada, saida_, leitura, escrita = (sum(inteiro(b, c) for b in blocos) for c in chaves)
        custo = saida.get("total_cost_usd")
        informado = isinstance(custo, int | float) and not isinstance(custo, bool) and custo >= 0
        return UsoLLM(
            provedor=self.info.provedor,
            modelo=modelo,
            tarefa=tarefa,
            prompt_versao="",
            tokens_entrada=entrada,
            tokens_saida=saida_,
            tokens_cache_leitura=leitura,
            tokens_cache_escrita=escrita,
            custo_usd=round(float(custo), 8) if informado else 0.0,
            custo_origem="provedor" if informado else "desconhecido",
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )


def _ambiente() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _SESSAO_PAI}


def _resultado(r: subprocess.CompletedProcess[str]) -> dict:
    try:
        saida = json.loads(r.stdout)
    except json.JSONDecodeError:
        detalhe = sem_token(" ".join((r.stderr or r.stdout or "").split()))[:200]
        raise ErroProvedor(f"claude_code: saída não é JSON (código {r.returncode}): {detalhe}") from None
    if isinstance(saida, list):  # com --verbose o CLI devolve a lista de mensagens
        saida = next((m for m in reversed(saida) if isinstance(m, dict) and m.get("type") == "result"), None)
    if not isinstance(saida, dict):
        raise ErroProvedor("claude_code: saída sem o objeto de resultado")
    return saida


def _extrair(saida: dict, codigo: int) -> dict:
    if saida.get("is_error") or saida.get("subtype") != "success" or codigo != 0:
        motivo = saida.get("subtype") or f"código {codigo}"
        texto = saida.get("result") if isinstance(saida.get("result"), str) else ""
        status = saida.get("api_error_status")
        raise ErroProvedor(
            f"claude_code: {motivo}: {sem_token(' '.join(texto.split()))[:200]}",
            status=status if isinstance(status, int) else None,
        )
    dados = saida.get("structured_output")
    if isinstance(dados, dict):
        return dados
    texto = saida.get("result")
    if isinstance(texto, str) and texto.strip():
        return json_do_texto(texto)
    raise RespostaMalformada("o Claude Code respondeu sem structured_output")
