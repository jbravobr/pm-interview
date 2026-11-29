"""Medição de texto e escapes compartilhados pelos diagramas.

A largura por caractere é uma estimativa conservadora (maior ou igual à real) da Arial, a fonte padrão do
bpmn-js. Superestimar faz a quebra de linha produzir pelo menos tantas linhas quanto o navegador, então a
caixa reservada para o texto sempre o contém.
"""

from __future__ import annotations

import math
import unicodedata

# Avanço de cada caractere na Arial, em unidades de 1/2048 em (tabela hmtx da fonte). Letra acentuada usa
# a letra base; qualquer outro caractere usa o mais largo da tabela. A margem de 2% cobre arredondamento.
_UNIDADES: dict[str, int] = {
    **dict.fromkeys("'", 391),
    **dict.fromkeys("ijl", 455),
    **dict.fromkeys("|", 532),
    **dict.fromkeys(" !,./:;I[\\]ft", 569),
    **dict.fromkeys("()-r`", 682),
    **dict.fromkeys("{}", 684),
    **dict.fromkeys('"', 727),
    **dict.fromkeys("ºª", 758),
    **dict.fromkeys("*", 797),
    **dict.fromkeys("^", 961),
    **dict.fromkeys("Jcksvxyz", 1024),
    **dict.fromkeys("0123456789#$?_abdeghnopquL€–", 1139),
    **dict.fromkeys("+<=>~", 1196),
    **dict.fromkeys("FTZ", 1251),
    **dict.fromkeys("&ABEKPSVXY", 1366),
    **dict.fromkeys("CDHNRUw", 1479),
    **dict.fromkeys("GOQ", 1593),
    **dict.fromkeys("mM", 1706),
    **dict.fromkeys("%", 1821),
    **dict.fromkeys("W", 1933),
    **dict.fromkeys("—…", 2048),
}
_MAIS_LARGO = 2079  # @
_MARGEM = 1.02

ROTULO_EXTERNO_FONTE = 11
ROTULO_EXTERNO_LARGURA = 90
ROTULO_EXTERNO_LINHA = 14


def _unidades(c: str) -> int:
    largura = _UNIDADES.get(c)
    if largura is None:
        largura = _UNIDADES.get(unicodedata.normalize("NFD", c)[:1], _MAIS_LARGO)
    return largura


def largura_texto(texto: str, fonte: float) -> float:
    return sum(_unidades(c) for c in texto) * fonte / 2048 * _MARGEM


def quebrar(texto: str, largura_max: float, fonte: float) -> list[str]:
    """Quebra gulosa por palavra, como o diagram-js; palavra maior que a linha é cortada por caractere."""
    linhas: list[str] = []
    atual = ""
    for palavra in texto.split():
        candidata = f"{atual} {palavra}" if atual else palavra
        if largura_texto(candidata, fonte) <= largura_max:
            atual = candidata
            continue
        if atual:
            linhas.append(atual)
        atual = ""
        for c in palavra:
            if atual and largura_texto(atual + c, fonte) > largura_max:
                linhas.append(atual)
                atual = ""
            atual += c
    if atual:
        linhas.append(atual)
    return linhas


def encurtar(texto: str, largura: float, fonte: float, linhas: int) -> str:
    """Corta com reticências o que não cabe em `linhas` linhas de `largura` px."""

    def cabe(candidato: str) -> bool:
        return len(quebrar(candidato, largura, fonte)) <= linhas

    if cabe(texto):
        return texto
    corte = len(texto)
    while corte and not cabe(texto[:corte].rstrip() + "…"):
        corte -= 1
    return texto[:corte].rstrip() + "…"


def medir_rotulo(texto: str) -> tuple[int, int] | None:
    """Caixa (largura, altura) de um rótulo externo do bpmn-js: fonte 11px quebrada em 90px."""
    linhas = quebrar(texto, ROTULO_EXTERNO_LARGURA, ROTULO_EXTERNO_FONTE)
    if not linhas:
        return None
    if len(linhas) == 1:
        largura = math.ceil(largura_texto(linhas[0], ROTULO_EXTERNO_FONTE)) + 2
    else:
        largura = ROTULO_EXTERNO_LARGURA
    return largura, len(linhas) * ROTULO_EXTERNO_LINHA


def limpar(texto: str) -> str:
    """Uma linha só, sem caracteres de controle nem de formatação invisível."""
    return "".join(c for c in " ".join(texto.split()) if c.isprintable())


_MARKDOWN = str.maketrans(
    {
        "\\": "\\\\",
        "`": "\\`",
        "*": "\\*",
        "_": "\\_",
        "[": "\\[",
        "]": "\\]",
        "|": "\\|",
        "<": "&lt;",
        ">": "&gt;",
        "&": "&amp;",
    }
)


def md(texto: str) -> str:
    """Texto do LLM seguro para Markdown e para célula de tabela."""
    return limpar(texto).translate(_MARKDOWN)
