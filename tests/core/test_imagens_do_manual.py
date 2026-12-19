"""As imagens do manual: o `MANUAL.md`, o `INDICE.md` e a pasta falam das mesmas. Quem muda as telas roda
`scripts/capturar_manual.py`, e uma imagem com outro número deixaria citação quebrada ou arquivo sem uso."""

from __future__ import annotations

import re
from pathlib import Path

MANUAL = Path(__file__).parents[2] / "docs" / "manual"
NA_PASTA = {p.name for p in (MANUAL / "img").glob("*.png")}
INDICE = (MANUAL / "img" / "INDICE.md").read_text(encoding="utf-8")


def test_o_manual_cita_todas_as_imagens_da_pasta_e_so_elas():
    texto = (MANUAL / "MANUAL.md").read_text(encoding="utf-8")
    assert set(re.findall(r"img/([\w-]+\.png)", texto)) == NA_PASTA


def test_o_indice_lista_a_pasta_na_ordem_com_o_total():
    linhas = re.findall(r"^\| \[`([\w-]+\.png)`\]\(([\w-]+\.png)\) \|", INDICE, flags=re.MULTILINE)
    assert all(nome == link for nome, link in linhas)
    nomes = [nome for nome, _ in linhas]
    assert set(nomes) == NA_PASTA
    assert [int(n.split("-")[0]) for n in nomes] == list(range(1, len(NA_PASTA) + 1))
    assert f"São {len(NA_PASTA)} imagens." in INDICE
