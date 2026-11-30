"""Provedor claude_code com o subprocess simulado: nenhum teste chama o CLI de verdade."""

import json
import logging
import os
import subprocess
from pathlib import Path

import pytest

from estudio.llm import ConfiguracaoLLM, ErroProvedor, RespostaMalformada, criar_llm, gerar_validado
from estudio.llm import claude_code as cc
from estudio.llm.claude_code import VARIAVEL_EXECUTAVEL, ClaudeCodeLLM, comando_base, localizar_executavel
from estudio.pipeline.tarefas import SaidaGlossario

SCHEMA = SaidaGlossario.model_json_schema()
EXE = "C:/ferramentas/claude.exe"
NO_PATH = cc.no_path  # a versão real, antes de a fixture trocá-la


def _resultado(**extra) -> dict:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": '{"termos":[]}',
        "structured_output": {"termos": []},
        "total_cost_usd": 0.010904,
        "usage": {
            "input_tokens": 2,
            "output_tokens": 52,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 1232,
        },
        "modelUsage": {
            "claude-opus-5-5": {
                "inputTokens": 2,
                "outputTokens": 52,
                "cacheReadInputTokens": 0,
                "cacheCreationInputTokens": 1232,
                "costUSD": 0.010904,
            }
        },
        **extra,
    }


class Simulado:
    def __init__(
        self, *, stdout: str = "", returncode: int = 0, stderr: str = "", erro: Exception | None = None
    ):
        self.stdout, self.returncode, self.stderr, self.erro = stdout, returncode, stderr, erro
        self.chamadas: list[tuple[list[str], dict]] = []

    def __call__(self, args, **kw):
        self.chamadas.append((args, kw))
        self.cwd_vazio = Path(kw["cwd"]).is_dir() and not any(Path(kw["cwd"]).iterdir())
        if self.erro:
            raise self.erro
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


@pytest.fixture(autouse=True)
def _executavel(monkeypatch):
    monkeypatch.delenv(VARIAVEL_EXECUTAVEL, raising=False)
    monkeypatch.setattr(cc, "no_path", lambda nome: EXE if nome == "claude" else None)


def _llm(simulado: Simulado, **kw) -> ClaudeCodeLLM:
    return ClaudeCodeLLM("claude-opus-5-5", executar=simulado, **kw)


def test_comando_validado_sem_shell_e_prompt_por_stdin(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "segredo-da-sessao-pai")
    sim = Simulado(stdout=json.dumps(_resultado()))
    r = _llm(sim, timeout=42).gerar_json("glossario", "Sistema com acentuação", "# Transcrição longa", SCHEMA)

    assert r.dados == {"termos": []}
    ((args, kw),) = sim.chamadas
    assert args == [
        EXE, "-p",
        "--model", "claude-opus-5-5",
        "--output-format", "json",
        "--json-schema", json.dumps(SCHEMA, separators=(",", ":")),
        "--tools", "",
        "--no-session-persistence",
        "--setting-sources", "",
        "--strict-mcp-config",
        "--system-prompt", "Sistema com acentuação",
    ]  # fmt: skip
    assert "# Transcrição longa" not in args and kw["input"] == "# Transcrição longa"
    assert kw["timeout"] == 42 and kw.get("shell") is None and sim.cwd_vazio
    assert "CLAUDECODE" not in kw["env"] and "CLAUDE_CODE_MESSAGING_TOKEN" not in kw["env"]


def test_uso_e_custo_informados_pelo_cli():
    uso = _llm(Simulado(stdout=json.dumps(_resultado()))).gerar_json("glossario", "s", "u", SCHEMA).uso
    assert (uso.provedor, uso.modelo, uso.tarefa) == ("claude_code", "claude-opus-5-5", "glossario")
    assert (uso.tokens_entrada, uso.tokens_saida, uso.tokens_cache_escrita) == (2, 52, 1232)
    assert (uso.custo_usd, uso.custo_origem) == (0.010904, "provedor")


def test_sem_model_usage_le_usage_e_sem_custo_e_desconhecido():
    saida = _resultado(modelUsage={})
    del saida["total_cost_usd"]
    uso = _llm(Simulado(stdout=json.dumps(saida))).gerar_json("glossario", "s", "u", SCHEMA).uso
    assert (uso.tokens_entrada, uso.tokens_saida) == (2, 52)
    assert uso.custo_origem == "desconhecido"


def test_fabrica_precifica_pela_tabela_quando_o_cli_nao_informa_custo():
    saida = _resultado(modelUsage={})
    del saida["total_cost_usd"]
    llm = criar_llm(ConfiguracaoLLM(_env_file=None, provedor="claude_code"))
    llm._padrao._executar = Simulado(stdout=json.dumps(saida))
    uso = llm.gerar_json("glossario", "s", "u", SCHEMA).uso
    assert uso.custo_origem == "tabela" and uso.custo_usd > 0


def test_is_error_vira_erro_de_provedor_com_uso_e_sem_token():
    saida = _resultado(is_error=True, result="API Error: 401 sk-ant-segredo123 invalid", api_error_status=401)
    with pytest.raises(ErroProvedor) as exc:
        _llm(Simulado(stdout=json.dumps(saida), returncode=1)).gerar_json("glossario", "s", "u", SCHEMA)
    assert exc.value.status == 401 and exc.value.uso is not None
    assert "segredo123" not in str(exc.value)


def test_sem_structured_output_tenta_o_texto_e_depois_malformada():
    texto = _resultado(structured_output=None, result='```json\n{"termos": []}\n```')
    assert _llm(Simulado(stdout=json.dumps(texto))).gerar_json("glossario", "s", "u", SCHEMA).dados == {
        "termos": []
    }
    vazio = _resultado(structured_output=None, result="")
    with pytest.raises(RespostaMalformada):
        _llm(Simulado(stdout=json.dumps(vazio))).gerar_json("glossario", "s", "u", SCHEMA)


def test_saida_que_nao_e_json_vira_erro_de_provedor():
    with pytest.raises(ErroProvedor, match="não é JSON"):
        _llm(Simulado(stdout="Not logged in", returncode=1)).gerar_json("glossario", "s", "u", SCHEMA)


def test_lista_de_mensagens_usa_o_resultado():
    lista = [{"type": "system"}, _resultado()]
    assert _llm(Simulado(stdout=json.dumps(lista))).gerar_json("glossario", "s", "u", SCHEMA).dados == {
        "termos": []
    }


def test_timeout_e_falha_ao_iniciar():
    with pytest.raises(ErroProvedor, match="sem resposta em 5 s"):
        _llm(Simulado(erro=subprocess.TimeoutExpired("claude", 5)), timeout=5).gerar_json(
            "glossario", "s", "u", SCHEMA
        )
    with pytest.raises(ErroProvedor, match="FileNotFoundError"):
        _llm(Simulado(erro=FileNotFoundError())).gerar_json("glossario", "s", "u", SCHEMA)


def test_linha_de_comando_grande_demais():
    with pytest.raises(ErroProvedor, match="limite da linha de comando"):
        _llm(Simulado(stdout="{}")).gerar_json("glossario", "x" * 40_000, "u", SCHEMA)


def test_validacao_repete_com_os_erros():
    ruim = _resultado(structured_output={"termos": [{"termo": "x"}]})
    sim = Simulado(stdout=json.dumps(ruim))
    llm = _llm(sim)
    with pytest.raises(Exception, match="saída inválida"):
        gerar_validado(llm, "glossario", "s", "u", SaidaGlossario)
    assert len(sim.chamadas) == 2 and "Erros de validação" in sim.chamadas[1][1]["input"]


def test_executavel_ausente(monkeypatch):
    monkeypatch.setattr(cc, "no_path", lambda nome: None)
    with pytest.raises(ValueError, match="não encontrado"):
        ClaudeCodeLLM()


def test_shim_cmd_do_npm_chama_o_node_direto(tmp_path, monkeypatch):
    cmd = tmp_path / "claude.cmd"
    cmd.write_text("@echo off")
    cli = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("")
    monkeypatch.setattr(cc, "no_path", lambda nome: "C:/node/node.exe" if nome == "node" else None)
    assert comando_base(str(cmd)) == ["C:/node/node.exe", str(cli)]
    cli.unlink()
    with pytest.raises(ValueError, match="cmd.exe"):
        comando_base(str(cmd))
    assert comando_base(EXE) == [EXE]


def test_provedor_padrao_segue_o_executavel(monkeypatch):
    monkeypatch.delenv("ESTUDIO_LLM_PROVEDOR", raising=False)
    assert ConfiguracaoLLM(_env_file=None).provedor == "claude_code"
    monkeypatch.setattr(cc, "no_path", lambda nome: None)
    assert ConfiguracaoLLM(_env_file=None).provedor == "fake"


def test_no_path_ignora_o_diretorio_atual_e_entradas_relativas(tmp_path, monkeypatch):
    nome = "claude.cmd" if os.name == "nt" else "claude"
    atual, relativa, instalado = tmp_path / "atual", tmp_path / "atual" / "rel", tmp_path / "bin"
    for pasta in (atual, relativa, instalado):
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / nome).write_text("plantado" if pasta != instalado else "real")
        (pasta / nome).chmod(0o755)
    monkeypatch.chdir(atual)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "rel", str(atual), str(instalado)]))
    assert NO_PATH("claude") == str((instalado / nome).resolve())
    monkeypatch.setenv("PATH", os.pathsep.join([".", "rel", str(atual)]))
    assert NO_PATH("claude") is None


def test_variavel_do_executavel_exige_caminho_absoluto_que_existe(tmp_path, monkeypatch):
    exe = tmp_path / "claude.exe"
    exe.write_text("x")
    monkeypatch.setenv(VARIAVEL_EXECUTAVEL, str(exe))
    assert localizar_executavel() == str(exe)
    for invalido in ("claude.exe", str(tmp_path / "nao-existe.exe")):
        monkeypatch.setenv(VARIAVEL_EXECUTAVEL, invalido)
        with pytest.raises(ValueError, match="caminho absoluto"):
            localizar_executavel()


def test_registra_o_executavel_uma_vez_sem_argumentos(tmp_path, monkeypatch, caplog):
    exe = tmp_path / "claude.exe"
    exe.write_text("x")
    monkeypatch.setenv(VARIAVEL_EXECUTAVEL, str(exe))
    caplog.set_level(logging.INFO, logger="estudio.llm.claude_code")
    ClaudeCodeLLM()
    ClaudeCodeLLM()
    assert [r.getMessage() for r in caplog.records] == [f"claude_code: executável {exe}"]


def test_ambiente_do_filho_so_leva_a_allowlist(monkeypatch):
    variaveis = {
        "ESTUDIO_CHAVE_CONFIG": "chave-fernet",
        "ESTUDIO_JIRA_TOKEN": "token-jira",
        "estudio_minusculo": "x",
        "ANTHROPIC_API_KEY": "sk-ant-conta",
        "CLAUDE_CONFIG_DIR": "C:/conf",
        "HTTPS_PROXY": "http://proxy:8080",
        "OUTRA_QUALQUER": "y",
        "CLAUDECODE": "1",
        "CLAUDE_CODE_MESSAGING_TOKEN": "sessao-pai",
        "CLAUDE_CODE_QUALQUER_COISA": "z",
        "ANTHROPIC_QUALQUER": "w",
    }
    for nome, valor in variaveis.items():
        monkeypatch.setenv(nome, valor)
    sim = Simulado(stdout=json.dumps(_resultado()))
    _llm(sim).gerar_json("glossario", "s", "u", SCHEMA)
    env = {k.upper(): v for k, v in sim.chamadas[0][1]["env"].items()}
    assert not [k for k in env if k.startswith("ESTUDIO_")]
    assert env["ANTHROPIC_API_KEY"] == "sk-ant-conta" and env["CLAUDE_CONFIG_DIR"] == "C:/conf"
    assert env["HTTPS_PROXY"] == "http://proxy:8080" and "PATH" in env
    fora = {"OUTRA_QUALQUER", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_TOKEN"}
    assert {*fora, "CLAUDE_CODE_QUALQUER_COISA", "ANTHROPIC_QUALQUER"}.isdisjoint(env)


def test_schema_vai_ao_cli_sem_palavras_fora_do_json_schema():
    from estudio.pipeline.questionamento import SaidaIncorporacao
    from estudio.pipeline.tarefas import SaidaSequencias

    for modelo in (SaidaSequencias, SaidaIncorporacao):
        sim = Simulado(stdout=json.dumps(_resultado(structured_output={"x": 1})))
        _llm(sim).gerar_json("sequencias", "s", "u", modelo.model_json_schema())
        enviado = json.loads(sim.chamadas[0][0][sim.chamadas[0][0].index("--json-schema") + 1])
        assert "discriminator" not in json.dumps(enviado)
        assert "oneOf" in json.dumps(enviado) and "$defs" in enviado
    campo = {
        "type": "object",
        "properties": {"discriminator": {"type": "string"}},
        "required": ["discriminator"],
    }
    sim = Simulado(stdout=json.dumps(_resultado()))
    _llm(sim).gerar_json("glossario", "s", "u", campo)
    assert json.loads(sim.chamadas[0][0][sim.chamadas[0][0].index("--json-schema") + 1]) == campo
