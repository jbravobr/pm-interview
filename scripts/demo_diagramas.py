"""Grava os diagramas de exemplo em data/demo_diagramas/ para inspeção visual.

Para cada exemplo bancário escreve a notação (.bpmn ou .mmd), a explicação (.md) e uma prévia (.html) que
desenha o diagrama com o bpmn-js ou o Mermaid vendorizados no repositório, sem rede. A prévia mostra no topo
"OK" ou o erro do renderizador.

Uso: uv run python scripts/demo_diagramas.py [pasta_destino]
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

from estudio.diagrams import renderizar
from estudio.diagrams.exemplos import TODOS

RAIZ = Path(__file__).resolve().parents[1]
VENDOR = RAIZ / "src" / "estudio" / "web" / "static" / "vendor"

_BPMN = """<link rel="stylesheet" href="{vendor}/bpmn-js/diagram-js.css">
<link rel="stylesheet" href="{vendor}/bpmn-js/bpmn-js.css">
<div id="diagrama" style="width:100%;height:92vh"></div>
<script src="{vendor}/bpmn-js/bpmn-navigated-viewer.production.min.js"></script>
<script>
const visor = new BpmnJS({{container: "#diagrama"}});
visor.importXML({fonte})
  .then(r => {{
    visor.get("canvas").zoom("fit-viewport");
    status("OK; avisos do bpmn-js: " + JSON.stringify(r.warnings.map(w => w.message)));
  }})
  .catch(e => status("ERRO " + e.message));
</script>"""

_MERMAID = """<div id="diagrama"></div>
<script src="{vendor}/mermaid/mermaid.min.js"></script>
<script>
mermaid.initialize({{startOnLoad: false, securityLevel: "strict"}});
mermaid.render("svg-diagrama", {fonte})
  .then(r => {{ document.getElementById("diagrama").innerHTML = r.svg; status("OK"); }})
  .catch(e => status("ERRO " + e.message));
</script>"""


def _pagina(titulo: str, extensao: str, fonte: str) -> str:
    corpo = (_BPMN if extensao == ".bpmn" else _MERMAID).format(
        vendor=VENDOR.as_uri(), fonte=json.dumps(fonte).replace("</", "<\\/")
    )
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{html.escape(titulo)}</title>
<style>body{{margin:0;font-family:sans-serif;background:#fff}} #status{{margin:4px 8px;font:12px monospace}}</style>
</head><body><pre id="status">PENDENTE</pre>
<script>function status(t) {{ document.getElementById("status").textContent = t; }}</script>
{corpo}
</body></html>
"""


def main(destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for fabrica in TODOS:
        modelo = fabrica()
        artefatos = renderizar(modelo)
        base = destino / modelo.id
        if artefatos.extensao == ".mmd":
            figura = f"```mermaid\n{artefatos.fonte.rstrip()}\n```"
        else:
            figura = f"Diagrama BPMN: [{modelo.id}.bpmn]({modelo.id}.bpmn) (prévia em [{modelo.id}.html]({modelo.id}.html))"
        partes = [
            f"# {modelo.id} — {modelo.titulo}",
            "",
            figura,
            "",
            "## Explicação",
            "",
            artefatos.explicacao_md,
        ]
        if artefatos.erros:
            partes += ["## Avisos do verificador", "", *(f"- {e}" for e in artefatos.erros)]
        arquivos = {
            artefatos.extensao: artefatos.fonte,
            ".md": "\n".join(partes),
            ".html": _pagina(modelo.titulo, artefatos.extensao, artefatos.fonte),
        }
        for sufixo, conteudo in arquivos.items():
            base.with_suffix(sufixo).write_text(conteudo, encoding="utf-8", newline="\n")
        situacao = f"{len(artefatos.erros)} aviso(s)" if artefatos.erros else "sem avisos"
        print(f"{modelo.id}: {base.with_suffix(artefatos.extensao).name}, .md, .html ({situacao})")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "data" / "demo_diagramas")
