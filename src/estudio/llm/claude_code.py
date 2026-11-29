"""Claude Code em modo headless (`claude -p`) como provedor de LLM.

Usa a conta já autenticada no CLI local, sem chave de API no Estúdio. Cada chamada roda num diretório
temporário vazio, sem ferramentas, sem MCP, sem as configurações do usuário e sem gravar a sessão. O
prompt do usuário vai por stdin. O prompt de sistema e o schema vão como argumentos, numa lista e sem
shell. O CLI valida a saída contra o schema e devolve o objeto em `structured_output`.

O custo vem do próprio CLI, em `total_cost_usd`, com origem `provedor`.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from estudio.domain.models import UsoLLM
from estudio.llm._http import inteiro, json_do_texto, sem_token
from estudio.llm.porta import ErroLLM, ErroProvedor, LLMInfo, RespostaLLM, RespostaMalformada

log = logging.getLogger(__name__)

MODELO_PADRAO = "claude-opus-5-5"
EXECUTAVEIS = ("claude", "claude.cmd")
VARIAVEL_EXECUTAVEL = "ESTUDIO_CLAUDE_CODE_EXECUTAVEL"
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
# O filho recebe só o que o CLI precisa para achar a conta, a rede e as pastas do usuário. Nada de
# `ESTUDIO_*`: ali ficam a chave da configuração e os tokens dos conectores.
_AMBIENTE_PERMITIDO = frozenset(
    {
        "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",
        "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
        "TEMP", "TMP", "TMPDIR", "USER", "USERNAME", "LOGNAME", "LANG", "LC_ALL", "XDG_CONFIG_HOME",
        "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR",
    }
)  # fmt: skip
_PREFIXOS_PERMITIDOS = ("ANTHROPIC_", "CLAUDE_")
_FORA_DO_JSON_SCHEMA = frozenset({"discriminator"})

Executar = Callable[..., subprocess.CompletedProcess[str]]


def localizar_executavel() -> str | None:
    """Caminho absoluto do CLI: `ESTUDIO_CLAUDE_CODE_EXECUTAVEL`, ou `claude` e depois `claude.cmd` no PATH.

    A variável precisa trazer um caminho absoluto de um arquivo que existe; senão é `ValueError`.
    """
    definido = os.environ.get(VARIAVEL_EXECUTAVEL, "").strip()
    if definido:
        caminho = Path(definido)
        if not caminho.is_absolute() or not caminho.is_file():
            raise ValueError(f"{VARIAVEL_EXECUTAVEL} precisa ser o caminho absoluto de um arquivo que existe")
        return str(caminho)
    return next((achado for nome in EXECUTAVEIS if (achado := no_path(nome))), None)


def no_path(nome: str) -> str | None:
    """Como `shutil.which`, mas só nas entradas absolutas do PATH e nunca no diretório atual.

    No Windows, `shutil.which` procura no diretório atual antes do PATH: um `claude.cmd` plantado ali
    rodaria no lugar do CLI.
    """
    atual = Path.cwd().resolve()
    sufixos = [""]
    if os.name == "nt" and not Path(nome).suffix:
        sufixos = [e.lower() for e in os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(os.pathsep) if e]
    for entrada in os.environ.get("PATH", "").split(os.pathsep):
        if not entrada or not os.path.isabs(entrada):
            continue
        pasta = Path(entrada).resolve()
        if pasta == atual:
            continue
        for sufixo in sufixos:
            alvo = pasta / f"{nome}{sufixo}"
            if alvo.is_file() and (os.name == "nt" or os.access(alvo, os.X_OK)):
                return str(alvo)
    return None


@functools.cache
def _registrar_executavel(caminho: str) -> None:
    log.info("claude_code: executável %s", caminho)


def comando_base(executavel: str) -> list[str]:
    """Um `.cmd` do npm passaria os argumentos pelo cmd.exe, que corta o prompt na primeira quebra de
    linha e interpreta `^`, `%` e `&` do schema. Nesse caso o Estúdio chama o node com o `cli.js` direto."""
    caminho = Path(executavel)
    if caminho.suffix.lower() not in (".cmd", ".bat"):
        return [executavel]
    cli = caminho.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    node = no_path("node")
    if cli.is_file() and node:
        return [node, str(cli)]
    raise ValueError(
        f"{caminho.name} passa os argumentos pelo cmd.exe, que corrompe o prompt de sistema; "
        "instale o executável nativo do Claude Code ou informe o caminho do claude.exe"
    )


def schema_para_cli(schema: object, *, nomes: bool = False) -> object:
    """Tira as palavras-chave que não são JSON Schema, como o `discriminator` que o pydantic emite em
    uniões discriminadas. O CLI valida o schema em modo estrito e recusa a chamada inteira por causa delas.
    Os `oneOf` ficam, e o pydantic confere a saída depois. Em `properties` e `$defs` as chaves são nomes."""
    if isinstance(schema, list):
        return [schema_para_cli(v) for v in schema]
    if not isinstance(schema, dict):
        return schema
    return {
        k: schema_para_cli(v, nomes=k in ("properties", "$defs") and not nomes)
        for k, v in schema.items()
        if nomes or k not in _FORA_DO_JSON_SCHEMA
    }


class ClaudeCodeLLM:
    def __init__(
        self,
        modelo: str = MODELO_PADRAO,
        *,
        timeout: float = 600.0,
        executar: Executar = subprocess.run,
    ):
        achado = localizar_executavel()
        if achado is None:
            raise ValueError(
                "executável do Claude Code não encontrado no PATH; instale o Claude Code e faça login, "
                f"defina {VARIAVEL_EXECUTAVEL} ou escolha outro provedor"
            )
        _registrar_executavel(achado)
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
            "--json-schema", json.dumps(schema_para_cli(schema), separators=(",", ":")),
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
    return {
        k: v
        for k, v in os.environ.items()
        if (k.upper() in _AMBIENTE_PERMITIDO or k.upper().startswith(_PREFIXOS_PERMITIDOS))
        and k.upper() not in _SESSAO_PAI
    }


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
