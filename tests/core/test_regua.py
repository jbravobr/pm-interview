"""A régua de construibilidade: o script conta a tabela de lacunas que o agente escreve, sem confiar na soma dele."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from estudio.llm.fake import LLMFake
from estudio.llm.porta import RespostaLLM

_REGUA = Path(__file__).resolve().parents[2] / "scripts" / "regua"


def _script(nome: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"regua_{nome}", _REGUA / f"{nome}.py")
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


regua = _script("medir")
gerador = _script("gerar")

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


# As células `artefato` são as dos relatórios reais de docs/medicoes: a marca `(aberta)` é do agente, e ele a põe
# em umas linhas e em outras não.
COM_PERGUNTAS = """\
## Lacunas

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|
| 1 | De onde vêm os dados do cliente | tecnico | bloqueia | PRG-0011 (aberta) |
| 4 | Fonte do rating da última concessão | tecnico | bloqueia | RF-0002; PRG-0013 |
| 5 | Meta de 3 s com cache | tecnico | supoe | RNF-0002; PRG-0011; PRG-0013 (abertas) |
| 7 | Em qual sistema o contrato é assinado | tecnico | bloqueia | RN-0009; PRC-0002 etapa 27 |
| 6 | Como o rating muda a alçada | negocio | bloqueia | RN-0002; PRG-0001 (aberta); desfecho.md |
| 6 | Quem decide no lugar do gerente geral | negocio | supoe | PRG-0002 |
| 2 | Lista do Simples | negocio-vago | bloqueia | PRG-0099 (aberta) |
| 2 | A PRG-0011 não diz o formato dos anexos | tecnico | supoe | RF-0003 |
"""


def _workspace(pasta: Path, **perguntas: str) -> Path:
    (pasta / "perguntas").mkdir(parents=True)
    (pasta / "projeto.yaml").write_text("id: capital-de-giro-pj\n", encoding="utf-8")
    for pergunta, status in perguntas.items():
        (pasta / "perguntas" / f"{pergunta.replace('_', '-')}.yaml").write_text(
            f"id: {pergunta.replace('_', '-')}\ntitulo: 'status: aberta?'\nstatus: {status}\n",
            encoding="utf-8",
        )
    return pasta


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    return _workspace(
        tmp_path / "ws",
        PRG_0001="resolvida_por_fonte",
        PRG_0002="suspensa",
        PRG_0011="aberta",
        PRG_0013="aberta",
    )


def _medir(monkeypatch: pytest.MonkeyPatch, *args: object) -> None:
    monkeypatch.setattr(sys, "argv", ["medir.py", *map(str, args)])
    regua.main()


def test_registrada_e_a_que_cita_pergunta_que_o_workspace_tem_aberta(ws: Path) -> None:
    registradas = regua.registradas(regua.ler_lacunas(COM_PERGUNTAS), regua.perguntas_abertas(ws))

    assert [x.lacuna for x in registradas] == [
        "De onde vêm os dados do cliente",
        "Fonte do rating da última concessão",
        "Meta de 3 s com cache",
    ]


def test_recontar_com_o_workspace_grava_total_e_registradas(
    ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "relatorio.md").write_text(COM_PERGUNTAS, encoding="utf-8")

    _medir(monkeypatch, "--contar", tmp_path / "relatorio.md", "--repo", ws, "--saida", tmp_path)

    gravado = json.loads((tmp_path / "contagem.json").read_text(encoding="utf-8"))
    assert (gravado["total"], gravado["bloqueia"]) == (8, 5)
    assert gravado["por_classe"]["tecnico"] == {"bloqueia": 3, "supoe": 2}
    assert (gravado["registradas"]["total"], gravado["registradas"]["bloqueia"]) == (3, 2)
    assert gravado["registradas"]["por_classe"]["tecnico"] == {"bloqueia": 2, "supoe": 1}
    assert gravado["registradas"]["por_classe"]["negocio"] == {"bloqueia": 0, "supoe": 0}
    saida = capsys.readouterr().out
    assert "| tecnico | 5 | 3 | 2 | 3 | 2 | 1 |" in saida
    assert "| **total** | **8** | **5** | **3** | **3** | **2** | **1** |" in saida


def test_recontar_sem_o_workspace_nao_afirma_que_a_lacuna_e_registrada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "relatorio.md").write_text(COM_PERGUNTAS, encoding="utf-8")

    _medir(monkeypatch, "--contar", tmp_path / "relatorio.md", "--saida", tmp_path)

    gravado = json.loads((tmp_path / "contagem.json").read_text(encoding="utf-8"))
    assert gravado["total"] == 8
    assert gravado["registradas"] is None
    saida = capsys.readouterr().out
    assert "| tecnico | 5 | 3 | 2 |\n" in saida
    assert "não conferidas" in saida


def test_a_medicao_confere_as_perguntas_no_clone_medido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pergunta pode ser respondida no projeto depois da medição: vale o estado do clone que o agente leu."""
    projeto = _workspace(tmp_path / "projeto", PRG_0011="respondida")

    def agente(repo: Path, saida: Path, modelo: str) -> str:
        _workspace(saida / "ws", PRG_0011="aberta")
        return COM_PERGUNTAS

    monkeypatch.setattr(regua, "_rodar_agente", agente)

    _medir(monkeypatch, "--repo", projeto, "--saida", tmp_path / "saida")

    gravado = json.loads((tmp_path / "saida" / "contagem.json").read_text(encoding="utf-8"))
    assert gravado["registradas"]["total"] == 2


def test_pasta_que_nao_e_workspace_e_erro_e_nao_zero_registradas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "relatorio.md").write_text(COM_PERGUNTAS, encoding="utf-8")

    with pytest.raises(SystemExit, match="workspace"):
        _medir(monkeypatch, "--contar", tmp_path / "relatorio.md", "--repo", tmp_path)


def test_gerador_chega_ao_aceite_com_o_llm_fake_e_imprime_o_custo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """O fake custa zero, e um zero não prova a soma: aqui cada chamada dele custa US$ 0,25."""
    chamadas = []
    original = LLMFake.gerar_json

    def com_custo(self: LLMFake, tarefa: str, *args: object) -> RespostaLLM:
        resposta = original(self, tarefa, *args)
        chamadas.append(tarefa)
        return replace(resposta, uso=resposta.uso.model_copy(update={"custo_usd": 0.25}))

    monkeypatch.setattr(LLMFake, "gerar_json", com_custo)
    monkeypatch.setattr(sys, "argv", ["gerar.py", "--dados", str(tmp_path / "dados"), "--provedor", "fake"])

    gerador.main()

    impresso = json.loads(capsys.readouterr().out)
    ws = Path(impresso["workspace"])
    assert ws == tmp_path / "dados" / "workspaces" / "capital-de-giro-pj"
    assert chamadas
    assert impresso["custo_usd"] == 0.25 * len(chamadas)
    tag = subprocess.run(
        ["git", "-C", str(ws), "log", "-1", "--format=%D", "aceite/ENT-0001"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "HEAD" in tag and "tag: aceite/ENT-0001" in tag
    # O mesmo workspace, escrito pelo Estúdio, é o que a régua lê: a lacuna técnica do fake segue aberta nele.
    assert regua.perguntas_abertas(ws)
