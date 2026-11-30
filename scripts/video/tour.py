"""Orquestra o vídeo do tour: narração, verificação da narração, gravação, montagem e verificação final.

Cada passo roda no seu ambiente: o narrar.py, o asr.py e o montar.py com dependências extras via `uv run --with`,
fora do pyproject, e o gravar.py no ambiente do projeto, que já tem o Playwright e o próprio Estúdio.

Uso:
    uv run python scripts/video/tour.py            # gravação real, com o Claude Code: custa de US$ 3 a 6
    uv run python scripts/video/tour.py --fake     # ensaio com o LLM de demonstração, sem custo
    uv run python scripts/video/tour.py --de montar  # recomeça de um passo: narrar, asr, gravar, montar, conferir

A gravação real grava o vídeo em docs/video/ e as imagens do manual em docs/manual/img/, com o INDICE.md. O ensaio
grava tudo em data/video/ensaio/ e não toca em docs/.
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
    "png": ["pyoxipng"],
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


def indice(fotos_json: Path, pasta: Path) -> None:
    """INDICE.md das imagens do manual, para quem escreve o manual achar a tela certa."""
    fotos = json.loads(fotos_json.read_text(encoding="utf-8"))
    papeis = {"ana": "ana (analista)", "bruno": "bruno (área de negócio)", "carla": "carla (aprovadora)",
              "admin": "admin", "": "sem login"}  # fmt: skip
    linhas = [
        "# Índice das imagens do manual",
        "",
        (
            "O `scripts/video/gravar.py` captura estas imagens no mesmo percurso que grava o vídeo "
            "`docs/video/estudio-de-requisitos-tour.mp4`. O percurso usa a aplicação real e o Claude Opus."
        ),
        "",
        "As imagens seguem estas convenções:",
        "",
        "- Desktop: 3840x2160 pixels. O viewport é de 1920x1080, com escala 2.",
        "- Celular: 1170x2532 pixels. O viewport é de 390x844, com escala 3. O nome termina em `-celular`.",
        "- Tema escuro: o nome termina em `-escuro`.",
        "- Cursor: nunca aparece.",
        "- Notificações passageiras: ficam fora, salvo nas imagens que as mostram de propósito.",
        "- Armazenamento: os PNG ficam no Git LFS. Se um PNG abrir como texto, rode `git lfs pull`.",
        "",
        "| Arquivo | O que mostra | Tela ou rota | Papel logado | Passo do fluxo |",
        "| --- | --- | --- | --- | --- |",
    ]
    for f in fotos:
        rota = f["tela"].replace("|", "%7C")
        linhas.append(
            f"| [`{f['arquivo']}`]({f['arquivo']}) | {f['mostra']} | `{rota}` | {papeis.get(f['papel'], f['papel'])} "
            f"| {f['passo']} |"
        )
    (pasta / "INDICE.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"INDICE.md com {len(fotos)} imagens em {pasta}")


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
        manual, dados = gravacao / "manual", RAIZ / "data" / "ensaio-video"
    else:
        gravacao, montagem = RAIZ / "data" / "video" / "gravacao", RAIZ / "data" / "video" / "montagem"
        docs, manual, dados = (
            RAIZ / "docs" / "video",
            RAIZ / "docs" / "manual" / "img",
            RAIZ / "data" / "demo-video",
        )
    passos = PASSOS[PASSOS.index(o.de) :]

    if "narrar" in passos:
        uv("narrar.py", extras=EXTRAS["narrar"])
    if "asr" in passos:
        uv("asr.py", "cenas", str(narracao), extras=EXTRAS["asr"])
    if "gravar" in passos:
        extra = ["--fake"] if o.fake else []
        uv(
            "gravar.py",
            "--limpar",
            "--dados",
            str(dados),
            "--saida",
            str(gravacao),
            "--manual",
            str(manual),
            *extra,
        )
        if not o.fake:
            pngs = [str(p) for p in sorted(manual.glob("*.png"))]
            codigo = "import sys, oxipng\nfor p in sys.argv[1:]: oxipng.optimize(p, level=4, strip=oxipng.StripChunks.safe())"
            subprocess.run(["uv", "run", "--no-project", "--with", "pyoxipng", "python", "-c", codigo, *pngs],
                           cwd=RAIZ, check=True)  # fmt: skip
        indice(gravacao / "fotos.json", manual)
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
