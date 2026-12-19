"""Orquestra o vídeo do tour: narração, verificação da narração, gravação, montagem e verificação final.

Cada passo roda no seu ambiente: o narrar.py, o asr.py e o montar.py com dependências extras via `uv run --with`,
fora do pyproject, e o gravar.py no ambiente do projeto, que já tem o Playwright e o próprio Estúdio.

Uso:
    uv run python scripts/video/tour.py            # gravação real, com o Claude Code: veja o custo no docs/video/README.md
    uv run python scripts/video/tour.py --fake     # ensaio com o LLM de demonstração, sem custo
    uv run python scripts/video/tour.py --de montar  # recomeça de um passo: narrar, asr, gravar, montar, conferir

A gravação real grava o vídeo em docs/video/. O ensaio grava tudo em data/video/ensaio/ e não toca em docs/. As
imagens do manual saem de outro script, o scripts/capturar_manual.py.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
AQUI = Path(__file__).parent
PASSOS = ["narrar", "asr", "gravar", "montar", "conferir"]
EXTRAS = {
    "narrar": ["piper-tts", "pyyaml"],
    "asr": ["faster-whisper", "numpy", "pyyaml"],
    "montar": ["numpy", "pillow", "pyyaml"],
}


def uv(script: str, *args: str, extras: list[str] | None = None) -> None:
    cmd = ["uv", "run"]
    if extras is not None:
        cmd += ["--no-project"] + [x for e in extras for x in ("--with", e)]
    cmd += ["python", str(AQUI / script), *args]
    print(f"\n$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=RAIZ, check=True, env={**os.environ, "PYTHONUTF8": "1"})


def quadros_por_cena(mp4: Path, cenas_json: Path, destino: Path) -> None:
    """Um quadro do meio de cada cena, para conferir que a tela bate com a narração."""
    destino.mkdir(parents=True, exist_ok=True)
    for k, c in enumerate(json.loads(cenas_json.read_text(encoding="utf-8"))["cenas"], start=1):
        t = c["inicio"] + min(max(4.0, (c["fim"] - c["inicio"]) / 2), c["fim"] - c["inicio"] - 0.2)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1",
             str(destino / f"{k:02d}-{c['id']}.png")],
            check=True,
        )  # fmt: skip
    print(f"Quadros por cena em {destino}")


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--fake", action="store_true", help="ensaio com o LLM de demonstração, sem custo")
    args.add_argument("--de", choices=PASSOS, default="narrar", help="recomeça deste passo")
    o = args.parse_args()
    voz = yaml.safe_load((AQUI / "roteiro.yaml").read_text(encoding="utf-8"))["voz"]
    narracao = RAIZ / "data" / "video" / "narracao" / voz
    if o.fake:
        gravacao, montagem, docs = (
            RAIZ / "data" / "video" / "ensaio" / p for p in ("gravacao", "montagem", "docs")
        )
        dados = RAIZ / "data" / "ensaio-video"
    else:
        gravacao, montagem = RAIZ / "data" / "video" / "gravacao", RAIZ / "data" / "video" / "montagem"
        docs, dados = RAIZ / "docs" / "video", RAIZ / "data" / "demo-video"
    passos = PASSOS[PASSOS.index(o.de) :]

    if "narrar" in passos:
        uv("narrar.py", extras=EXTRAS["narrar"])
    if "asr" in passos:
        uv("asr.py", "cenas", str(narracao), extras=EXTRAS["asr"])
    if "gravar" in passos:
        extra = ["--fake"] if o.fake else []
        uv("gravar.py", "--limpar", "--dados", str(dados), "--saida", str(gravacao), *extra)
    if "montar" in passos:
        uv("montar.py", "--gravacao", str(gravacao), "--saida", str(montagem), "--docs", str(docs),
           extras=EXTRAS["montar"])  # fmt: skip
    if "conferir" in passos:
        mp4 = docs / "estudio-de-requisitos-tour.mp4"
        quadros_por_cena(mp4, montagem / "cenas.json", montagem / "quadros-cena")
        uv("asr.py", "final", str(mp4), str(montagem / "cenas.json"), extras=EXTRAS["asr"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
