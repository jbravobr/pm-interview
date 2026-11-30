"""Gera o sprite de ícones da interface a partir do pacote npm `lucide-static` (licença ISC).

O sprite leva só os ícones da lista `ICONES`, cada um como `<symbol id="i-<nome>">`. As telas usam
`<svg><use href="/static/vendor/lucide/icones.svg#i-<nome>"></use></svg>`, sem CDN e sem script.

Para atualizar a versão ou incluir um ícone:

    npm pack lucide-static@<versão>          # numa pasta vazia, fora do repositório
    tar -xzf lucide-static-<versão>.tgz
    uv run python scripts/gerar_icones.py <pasta>/package

Depois, atualize a linha do lucide em `src/estudio/web/static/vendor/VERSIONS.txt`.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parents[1] / "src" / "estudio" / "web" / "static" / "vendor" / "lucide"

ICONES = [
    "archive", "arrow-left", "arrow-right", "arrow-right-left", "badge-check", "ban", "bell", "book-open", "bot", "briefcase", "building-2",
    "calendar", "chart-column", "check", "chevron-down", "chevron-left", "chevron-right", "chevron-up",
    "circle-alert", "circle-check", "circle-dashed", "circle-dollar-sign", "circle-dot", "circle-help",
    "circle-pause", "circle-play", "circle-stop", "circle-x", "clock", "coins", "copy", "database", "download",
    "external-link", "eye", "eye-off", "file-archive", "file-check", "file-down", "file-text", "file-up",
    "filter", "flag", "folder-kanban", "folder-open", "folder-plus", "gauge", "git-branch", "git-commit-horizontal",
    "git-compare", "hash", "history", "hourglass", "inbox", "info", "key-round", "layout-dashboard",
    "layout-grid", "lightbulb", "link", "list", "list-checks", "list-tree", "loader-circle", "lock", "log-in", "log-out", "mail",
    "maximize", "menu", "message-circle-question", "messages-square", "milestone", "network", "notebook-text",
    "pencil", "play", "plug", "plus", "receipt", "refresh-cw", "rocket", "rotate-ccw", "route", "scale", "search",
    "send", "settings", "shield-alert", "shield-check", "sparkles", "square", "tag", "timer", "trash-2",
    "triangle-alert", "undo-2", "upload", "user", "users", "wand-sparkles", "workflow", "x", "zoom-in", "zoom-out",
]  # fmt: skip

_CORPO = re.compile(r"<svg\b[^>]*>(.*)</svg>", re.DOTALL)
_COMENTARIO = re.compile(r"<!--.*?-->", re.DOTALL)
_TRACO = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'


def simbolo(pasta: Path, nome: str) -> str:
    texto = _COMENTARIO.sub("", (pasta / "icons" / f"{nome}.svg").read_text(encoding="utf-8"))
    corpo = _CORPO.search(texto)
    if corpo is None:
        raise SystemExit(f"{nome}.svg sem elemento <svg>")
    miolo = " ".join(linha.strip() for linha in corpo.group(1).splitlines() if linha.strip())
    # O `use` externo não herda atributos da raiz do sprite: o traço vai num grupo dentro de cada símbolo.
    return f'<symbol id="i-{nome}" viewBox="0 0 24 24"><g {_TRACO}>{miolo}</g></symbol>'


def main(pacote: Path) -> None:
    versao = json.loads((pacote / "package.json").read_text(encoding="utf-8"))["version"]
    faltando = [n for n in ICONES if not (pacote / "icons" / f"{n}.svg").is_file()]
    if faltando:
        raise SystemExit(f"ícones ausentes no lucide-static {versao}: {', '.join(faltando)}")
    simbolos = "\n".join(simbolo(pacote, n) for n in sorted(ICONES))
    sprite = (
        f"<!-- lucide-static {versao} (ISC, ver LICENSE): subconjunto gerado por scripts/gerar_icones.py -->\n"
        '<svg xmlns="http://www.w3.org/2000/svg">\n'
        f"{simbolos}\n</svg>\n"
    )
    DESTINO.mkdir(parents=True, exist_ok=True)
    (DESTINO / "icones.svg").write_text(sprite, encoding="utf-8", newline="\n")
    shutil.copyfile(pacote / "LICENSE", DESTINO / "LICENSE")
    print(f"{len(ICONES)} ícones do lucide-static {versao} em {DESTINO / 'icones.svg'}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("uso: python scripts/gerar_icones.py <pasta do pacote lucide-static>")
    main(Path(sys.argv[1]))
