"""A régua de construibilidade: o script conta a tabela de lacunas que o agente escreve, sem confiar na soma dele."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "regua" / "medir.py"
_spec = importlib.util.spec_from_file_location("regua_medir", _SCRIPT)
assert _spec and _spec.loader
regua = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = regua
_spec.loader.exec_module(regua)

RELATORIO = """\
# Relatório

## Fatias

texto livre com | barra

## Lacunas

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|
| F1 | Stack do sistema | tecnico | bloqueia | `AGENTS.md` |
| F2 | Campos da proposta: valor \\| prazo | negocio | bloqueia | RF-0007 |
| F2 | Quem aprova exceção | `negocio` | supoe | RN-0003 |
| F4 | Motor de rating só pelo nome | negocio-vago | **bloqueia** | RF-0002 |
| F5 | Valor estava em PRG-0005 | achavel (perguntas/PRG-0005.yaml, campo `recomendacao`) | supoe | PRG-0005 |

## Contagem

| classe | total |
|---|---|
| negocio | 99 |
"""


def test_conta_por_classe_e_efeito_so_na_secao_de_lacunas() -> None:
    contagem = regua.contar(regua.ler_lacunas(RELATORIO))

    assert contagem.total == 5
    assert contagem.bloqueia == 3
    assert contagem.por_classe["negocio"] == {"bloqueia": 1, "supoe": 1}
    assert contagem.por_classe["negocio-vago"] == {"bloqueia": 1, "supoe": 0}
    assert contagem.por_classe["tecnico"] == {"bloqueia": 1, "supoe": 0}
    assert contagem.por_classe["achavel"] == {"bloqueia": 0, "supoe": 1}


def test_barra_escapada_fica_dentro_da_celula() -> None:
    lacunas = regua.ler_lacunas(RELATORIO)

    assert lacunas[1].lacuna == "Campos da proposta: valor | prazo"
    assert lacunas[1].artefato == "RF-0007"


def test_classe_desconhecida_e_erro_com_a_linha() -> None:
    texto = RELATORIO.replace("| tecnico | bloqueia |", "| infra | bloqueia |")

    with pytest.raises(regua.RelatorioInvalido, match="infra"):
        regua.ler_lacunas(texto)


def test_sem_secao_de_lacunas_e_erro() -> None:
    with pytest.raises(regua.RelatorioInvalido, match="## Lacunas"):
        regua.ler_lacunas("## Fatias\n\nnada\n")


def test_cabecalho_fora_do_contrato_e_erro() -> None:
    texto = RELATORIO.replace(
        "| fatia | lacuna | classe | bloqueia/supoe | artefato |", "| a | b | c | d | e |"
    )

    with pytest.raises(regua.RelatorioInvalido, match="cabeçalho"):
        regua.ler_lacunas(texto)


def test_classe_vale_pela_primeira_palavra_da_celula() -> None:
    assert regua.ler_lacunas(RELATORIO)[4].classe == "achavel"


def test_agente_so_le_o_clone_e_nao_roda_comando():
    """Revisão de segurança: o agente lê transcrições, que são texto de terceiros. Com `Bash(git diff:*)`, uma
    instrução plantada roda `git diff --output=<caminho>` e grava onde quiser."""
    args = regua.argumentos("prompt", "claude-opus-5-5")

    assert args[args.index("--tools") + 1] == "Read"
    assert args[args.index("--allowedTools") + 1] == "Read(./**)"
    assert not [a for a in args if "Bash" in a or "Grep" in a or "Glob" in a]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_exporta_cada_tag_de_aceite_com_o_conteudo_da_tag(tmp_path):
    repo = tmp_path / "ws"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    (repo / "requisitos").mkdir()
    (repo / "requisitos" / "RF-0001.md").write_text("na tag", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "um")
    _git(repo, "tag", "aceite/ENT-0001")
    (repo / "requisitos" / "RF-0001.md").write_text("depois da tag", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "dois")

    tags = regua.exportar_tags(repo)

    assert tags == ["aceite/ENT-0001"]
    exportado = repo / "tags" / "aceite-ENT-0001" / "requisitos" / "RF-0001.md"
    assert exportado.read_text(encoding="utf-8") == "na tag"
    assert "aceite-ENT-0001/requisitos/RF-0001.md" in (repo / "tags" / "INDICE.md").read_text(
        encoding="utf-8"
    )
