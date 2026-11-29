"""Roda a bateria visual dos diagramas no Edge e imprime um resumo por tipo.

Cada diagrama é desenhado como na tela do Estúdio (bibliotecas vendorizadas e diagrama.js real) e medido:
linha sobre texto sem fundo opaco, texto sobre texto, fundo cobrindo texto, texto na borda ou fora da caixa,
texto sobre figura alheia, texto cortado, aresta sob rótulo de outra aresta, erro de console e, na sequência,
partes e numeração. A lista de casos é a mesma de `uv run pytest -m visual`.

Uso: uv run python scripts/verificar_visual.py [--tipo sequencia|workflow|jornada|bpmn] [--todas]

As screenshots das falhas vão para data/visual/<tipo>/<caso>.png (com --todas, as de todos os casos) e o
relatório completo para data/visual/relatorio.json. Sai com 1 se algum caso falhar e com 2 sem o Edge.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tests"))

from visual.bateria import SAIDA, EdgeAusente, Medicao, Tipo, casos, relatorio_json, rodar


def _relativo(caminho: Path | None) -> str:
    if caminho is None:
        return "—"
    try:
        return caminho.relative_to(RAIZ).as_posix()
    except ValueError:
        return str(caminho)


def _maior(medicoes: list[Medicao]) -> str:
    svgs = [s for m in medicoes for s in m.svgs]
    if not svgs:
        return "—"
    return f"{max(s['largura'] for s in svgs)} x {max(s['altura'] for s in svgs)}"


def resumo(medicoes: list[Medicao]) -> str:
    linhas = [
        "Verificação visual dos diagramas (Edge headless, bibliotecas vendorizadas, diagrama.js real)",
        "",
        f"{'Tipo':<10} {'Total':>5} {'Aprovados':>9} {'Falhas':>6}  Maior SVG (px)",
    ]
    for tipo in Tipo:
        do_tipo = [m for m in medicoes if m.caso.tipo is tipo]
        if do_tipo:
            aprovados = sum(m.ok for m in do_tipo)
            linhas.append(
                f"{tipo.value:<10} {len(do_tipo):>5} {aprovados:>9} {len(do_tipo) - aprovados:>6}  {_maior(do_tipo)}"
            )
    bpmn = [m for m in medicoes if m.caso.tipo is Tipo.BPMN]
    if bpmn:
        limpos = [m for m in bpmn if not m.avisos_verificador]
        discordam = [m.caso.rotulo for m in limpos if not m.ok]
        linhas += [
            "",
            f"BPMN: verificar_layout vazio em {len(limpos)} de {len(bpmn)}; "
            f"desses, {len(limpos) - len(discordam)} sem violação no navegador"
            + (f" (discordam: {', '.join(discordam)})" if discordam else ""),
        ]
    falhas = [m for m in medicoes if not m.ok]
    if falhas:
        linhas += ["", "Falhas:"]
        for m in falhas:
            linhas.append(
                f"  {m.caso.rotulo}: {len(m.violacoes)} violações, screenshot {_relativo(m.screenshot)}"
            )
            linhas += [f"    - {v}" for v in m.violacoes[:5]]
            if len(m.violacoes) > 5:
                linhas.append(f"    ... e mais {len(m.violacoes) - 5}")
    total = len(medicoes)
    aprovados = sum(m.ok for m in medicoes)
    linhas += [
        "",
        f"Total: {aprovados} de {total} aprovados. Relatório: {_relativo(SAIDA / 'relatorio.json')}",
    ]
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tipo", choices=[t.value for t in Tipo], help="só os casos deste tipo")
    parser.add_argument("--todas", action="store_true", help="guarda a screenshot de todos os casos")
    args = parser.parse_args(argv)
    lista = [c for c in casos() if args.tipo in (None, c.tipo.value)]
    for tipo in {c.tipo for c in lista}:
        for velha in (SAIDA / tipo.value).glob("*.png"):
            velha.unlink()
    medicoes: list[Medicao] = []
    try:
        for m in rodar(lista, guardar_todas=args.todas):
            medicoes.append(m)
            print(
                f"[{len(medicoes):>3}/{len(lista)}] {m.caso.rotulo:<28} {'ok' if m.ok else 'FALHA'}",
                flush=True,
            )
    except EdgeAusente as e:
        print(e, file=sys.stderr)
        return 2
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / "relatorio.json").write_text(relatorio_json(medicoes), encoding="utf-8")
    print()
    print(resumo(medicoes))
    return 0 if all(m.ok for m in medicoes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
