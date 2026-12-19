"""Régua de construibilidade: um agente planeja a construção a partir de um workspace aceito, e o script conta as
lacunas que ele achou.

O agente recebe só um clone do workspace e o prompt fixo `prompt.md`, sem ferramenta de escrita. Ele devolve um
relatório em Markdown com a tabela de lacunas. O script grava o relatório e conta a tabela por classe e por
efeito. A soma é do script, porque o agente erra a própria conta.

A lacuna registrada é a que o workspace já conhece: a célula `artefato` dela cita um `PRG-nnnn`, e o script acha
essa pergunta com status `aberta` no workspace medido. A citação sozinha não basta, e a marca `(aberta)` que o
agente às vezes escreve não conta.

Uso:
    uv run python scripts/regua/medir.py --repo PASTA_DO_WORKSPACE --saida PASTA [--modelo claude-opus-5-5]
    uv run python scripts/regua/medir.py --contar RELATORIO.md [--repo WORKSPACE_MEDIDO] [--saida PASTA]

A primeira forma chama o Claude Code e tem custo: uma rodada custou cerca de 5 minutos de agente. A segunda só
conta um relatório que já existe; sem `--repo`, ela não diz quais lacunas são registradas. Grava `relatorio.md`,
`contagem.json` e `uso.json` na pasta de saída.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal, get_args

import yaml

Classe = Literal["negocio", "negocio-vago", "tecnico", "achavel"]
Efeito = Literal["bloqueia", "supoe"]
CLASSES: tuple[Classe, ...] = get_args(Classe)
EFEITOS: tuple[Efeito, ...] = get_args(Efeito)
CABECALHO = ("fatia", "lacuna", "classe", "bloqueia/supoe", "artefato")
PROMPT = Path(__file__).with_name("prompt.md")
# O agente lê texto de terceiros (transcrições). Sem Bash, uma instrução plantada não roda comando, e `Read(./**)`
# limita a leitura ao clone. As tags de aceite chegam exportadas em `tags/`, com `tags/INDICE.md` no lugar de busca.
FERRAMENTAS = "Read"
PERMITIDAS = ("Read(./**)",)
_TAG_ACEITE = re.compile(r"^aceite/[A-Za-z0-9._-]+$")
_PERGUNTA = re.compile(r"\bPRG-\d{4}\b")


class RelatorioInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Lacuna:
    fatia: str
    lacuna: str
    classe: Classe
    efeito: Efeito
    artefato: str


@dataclass
class Contagem:
    total: int = 0
    bloqueia: int = 0
    por_classe: dict[str, dict[str, int]] = field(
        default_factory=lambda: {c: dict.fromkeys(EFEITOS, 0) for c in CLASSES}
    )


def _celulas(linha: str) -> list[str]:
    corpo = linha.strip()
    corpo = corpo.removeprefix("|")
    corpo = corpo[:-1] if corpo.endswith("|") and not corpo.endswith("\\|") else corpo
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", corpo)]


def _valor(celula: str) -> str:
    return celula.strip("`*_ ").lower()


def _primeira_palavra(celula: str) -> str:
    """O agente às vezes anota a célula, como `achavel (PRG-0005)`: vale a primeira palavra."""
    palavra = re.match(r"[\w-]+", _valor(celula))
    return palavra.group(0) if palavra else ""


def ler_lacunas(relatorio: str) -> list[Lacuna]:
    """Lê a tabela da seção `## Lacunas`. Texto do agente é entrada não confiável: fora do contrato, é erro."""
    secao = re.search(r"^## Lacunas[^\n]*\n(.*?)(?=^## |\Z)", relatorio, re.MULTILINE | re.DOTALL)
    if not secao:
        raise RelatorioInvalido("relatório sem a seção ## Lacunas")
    linhas = [ln for ln in secao.group(1).splitlines() if ln.strip().startswith("|")]
    if not linhas or tuple(_valor(c) for c in _celulas(linhas[0])) != CABECALHO:
        raise RelatorioInvalido(
            f"cabeçalho da tabela de lacunas fora do contrato: esperado {' | '.join(CABECALHO)}"
        )
    lacunas = []
    for linha in linhas[2:]:
        celulas = _celulas(linha)
        if len(celulas) != len(CABECALHO):
            raise RelatorioInvalido(f"linha com {len(celulas)} células, esperadas {len(CABECALHO)}: {linha}")
        fatia, lacuna, classe, efeito, artefato = celulas
        classe, efeito = _primeira_palavra(classe) or classe, _primeira_palavra(efeito) or efeito
        if _valor(classe) not in CLASSES:
            raise RelatorioInvalido(f"classe {classe!r} fora de {', '.join(CLASSES)}: {linha}")
        if _valor(efeito) not in EFEITOS:
            raise RelatorioInvalido(f"efeito {efeito!r} fora de {', '.join(EFEITOS)}: {linha}")
        lacunas.append(Lacuna(fatia, lacuna, _valor(classe), _valor(efeito), artefato.strip("` ")))  # type: ignore[arg-type]
    return lacunas


def contar(lacunas: list[Lacuna]) -> Contagem:
    contagem = Contagem()
    for lacuna in lacunas:
        contagem.total += 1
        contagem.bloqueia += lacuna.efeito == "bloqueia"
        contagem.por_classe[lacuna.classe][lacuna.efeito] += 1
    return contagem


def perguntas_abertas(ws: Path) -> frozenset[str]:
    """Os ids das perguntas com status `aberta` no workspace."""
    if not (ws / "projeto.yaml").is_file():
        raise SystemExit(f"{ws} não é um workspace: falta projeto.yaml")
    return frozenset(
        arquivo.stem
        for arquivo in (ws / "perguntas").glob("PRG-*.yaml")
        if yaml.safe_load(arquivo.read_text(encoding="utf-8"))["status"] == "aberta"
    )


def registradas(lacunas: list[Lacuna], abertas: frozenset[str]) -> list[Lacuna]:
    """As lacunas que o workspace já registra: citam em `artefato` ao menos uma pergunta aberta nele."""
    return [x for x in lacunas if not abertas.isdisjoint(_PERGUNTA.findall(x.artefato))]


def tabela(contagem: Contagem, das_registradas: Contagem | None) -> str:
    """Uma linha por classe. Sem a contagem das registradas, a tabela traz só os totais e diz que faltam."""
    partes = [contagem] if das_registradas is None else [contagem, das_registradas]
    cabecalho = ["classe", "total", "bloqueia", "supoe"]
    if das_registradas:
        cabecalho += ["registradas", "registradas bloqueia", "registradas supoe"]
    linhas = [f"| {' | '.join(cabecalho)} |", "|---" + "|---:" * (len(cabecalho) - 1) + "|"]
    for classe in CLASSES:
        efeitos = [p.por_classe[classe] for p in partes]
        numeros = [n for e in efeitos for n in (sum(e.values()), e["bloqueia"], e["supoe"])]
        linhas.append(f"| {classe} | {' | '.join(map(str, numeros))} |")
    totais = [n for p in partes for n in (p.total, p.bloqueia, p.total - p.bloqueia)]
    linhas.append(f"| **total** | {' | '.join(f'**{n}**' for n in totais)} |")
    if das_registradas is None:
        linhas += ["", "Lacunas registradas: não conferidas. Passe em --repo o workspace medido."]
    return "\n".join(linhas)


def argumentos(prompt: str, modelo: str) -> list[str]:
    """Os argumentos do `claude -p`, sem o executável."""
    return [
        "-p", prompt,
        "--model", modelo,
        "--output-format", "json",
        "--tools", FERRAMENTAS,
        "--allowedTools", *PERMITIDAS,
        "--no-session-persistence",
        "--setting-sources", "",
        "--strict-mcp-config",
    ]  # fmt: skip


def exportar_tags(clone: Path) -> list[str]:
    """Exporta cada tag `aceite/*` para `tags/<tag com / trocada por ->/` e lista os arquivos em `tags/INDICE.md`."""
    saida = subprocess.run(
        ["git", "-C", str(clone), "tag", "-l", "aceite/*"], check=True, capture_output=True, text=True
    ).stdout
    tags = sorted(t for t in saida.split() if _TAG_ACEITE.match(t))
    indice = ["# Tags de aceite exportadas", ""]
    for tag in tags:
        destino = clone / "tags" / tag.replace("/", "-")
        pacote = subprocess.run(
            ["git", "-C", str(clone), "archive", "--format=zip", tag], check=True, capture_output=True
        ).stdout
        with zipfile.ZipFile(io.BytesIO(pacote)) as z:
            z.extractall(destino)
        arquivos = sorted(p.relative_to(clone / "tags").as_posix() for p in destino.rglob("*") if p.is_file())
        indice += [f"## {tag}", "", *(f"- {a}" for a in arquivos), ""]
    (clone / "tags").mkdir(exist_ok=True)
    (clone / "tags" / "INDICE.md").write_text("\n".join(indice), encoding="utf-8")
    return tags


def _rodar_agente(repo: Path, saida: Path, modelo: str) -> str:
    from estudio.llm.claude_code import _AMBIENTE_PERMITIDO, comando_base, localizar_executavel

    executavel = localizar_executavel()
    if executavel is None:
        raise SystemExit("claude não encontrado no PATH")
    clone = saida / "ws"
    if clone.exists():
        raise SystemExit(f"{clone} já existe: escolha uma pasta de saída nova")
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    exportar_tags(clone)
    prompt = PROMPT.read_text(encoding="utf-8").split("---", 2)[2].strip()
    args = [*comando_base(executavel), *argumentos(prompt, modelo)]
    ambiente = {k: v for k, v in os.environ.items() if k in _AMBIENTE_PERMITIDO}
    feito = subprocess.run(
        args,
        cwd=clone,
        env=ambiente,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=3600,
        check=False,
    )
    if feito.returncode != 0:
        raise SystemExit(f"claude saiu com {feito.returncode}: {feito.stderr[-2000:]}")
    resposta = json.loads(feito.stdout)
    uso = {k: resposta.get(k) for k in ("total_cost_usd", "duration_ms", "num_turns", "is_error")}
    uso["modelo"] = modelo
    uso["prompt"] = PROMPT.read_text(encoding="utf-8").split("\n", 2)[1]
    (saida / "uso.json").write_text(json.dumps(uso, indent=2), encoding="utf-8")
    return str(resposta["result"])


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo",
        type=Path,
        help="workspace do projeto, um repositório Git com tags aceite/*; com --contar, o workspace medido",
    )
    parser.add_argument("--saida", type=Path, help="pasta nova para o clone, o relatório e a contagem")
    parser.add_argument("--modelo", default="claude-opus-5-5")
    parser.add_argument("--contar", type=Path, help="só conta um relatório que já existe")
    a = parser.parse_args()
    if a.contar:
        relatorio, medido = a.contar.read_text(encoding="utf-8"), a.repo
    elif a.repo and a.saida:
        a.saida.mkdir(parents=True, exist_ok=True)
        relatorio = _rodar_agente(a.repo.resolve(), a.saida.resolve(), a.modelo)
        (a.saida / "relatorio.md").write_text(relatorio, encoding="utf-8")
        medido = a.saida / "ws"
    else:
        parser.error("use --repo e --saida, ou --contar")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    lacunas = ler_lacunas(relatorio)
    contagem = contar(lacunas)
    das_registradas = contar(registradas(lacunas, perguntas_abertas(medido))) if medido else None
    if a.saida:
        gravar = {**asdict(contagem), "registradas": asdict(das_registradas) if das_registradas else None}
        (a.saida / "contagem.json").write_text(json.dumps(gravar, indent=2), encoding="utf-8")
    sys.stdout.write(tabela(contagem, das_registradas) + "\n")


if __name__ == "__main__":
    main()
