from __future__ import annotations

import pytest

from estudio.connectors._texto import normalizar, palavras_originais, termos_normalizados, trecho


@pytest.mark.parametrize(
    "texto",
    ["Alçada de Crédito", "ﬁnanciamento", "İstanbul", "é", "́", "cnpj_raiz", "R$ 5 mi 💳", ""],
)
def test_normalizar_devolve_um_caractere_por_caractere_de_entrada(texto: str) -> None:
    assert len(normalizar(texto)) == len(texto)


def test_normalizar_tira_acento_caixa_e_sublinhado() -> None:
    assert normalizar("Alçada_PJ É") == "alcada pj e"


def test_palavras_originais_mantem_grafia_e_tira_vazias_e_repetidas() -> None:
    assert palavras_originais("Qual é a alçada da Alcada PJ?") == ["alçada", "PJ"]


def test_termos_normalizados() -> None:
    assert termos_normalizados("Qual é a Alçada PJ?") == ["alcada", "pj"]


def test_trecho_recorta_o_texto_original_em_volta_do_termo() -> None:
    texto = "ﬁ" * 200 + " a alçada regional decide " + "x" * 200

    recorte = trecho(texto, termos_normalizados("alçada"), tamanho=60)

    assert "alçada regional decide" in recorte
    assert recorte.startswith("…") and recorte.endswith("…")
