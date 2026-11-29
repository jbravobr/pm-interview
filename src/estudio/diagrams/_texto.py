"""Medição de texto e escapes compartilhados pelos diagramas.

A largura por caractere é uma estimativa conservadora (maior ou igual à real) da Arial, a fonte padrão do
bpmn-js. A quebra de linha repete o algoritmo do diagram-js, que o bpmn-js usa em todo rótulo: com a mesma
regra e larguras superestimadas, a previsão tem pelo menos tantas linhas quanto o navegador, então a caixa
reservada para o texto sempre o contém. Uma quebra só por espaço e por largura previa menos linhas do que o
bpmn-js desenha, porque ele também quebra no hífen.
"""

from __future__ import annotations

import math
import re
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


_HIFEN_SUAVE = "\u00ad"
_SEPARADORES = re.compile(r"(\s|-|\u00ad)")


def _arredondar(x: float) -> int:
    return math.floor(x + 0.5)  # Math.round do JavaScript


def _encurtar_linha(linha: str, largura: float, largura_max: float) -> str:
    """`shortenLine` do diagram-js: corta pela proporção de caracteres, de preferência num espaço ou hífen."""
    maximo = max(len(linha) * (largura_max / largura), 1)
    partes = _SEPARADORES.split(linha)
    curtas: list[str] = []
    total = 0
    if len(partes) > 1:
        for parte in partes:
            if not parte:  # o laço do diagram-js para na primeira parte vazia
                break
            if len(parte) + total >= maximo:
                if parte in ("-", _HIFEN_SUAVE) and curtas:
                    curtas.pop()
                break
            curtas.append(parte)
            total += len(parte)
    if curtas and curtas[-1] == _HIFEN_SUAVE:
        curtas[-1] = "-"
    return "".join(curtas) or linha[: max(_arredondar(maximo - 1), 1)]


def quebrar(texto: str, largura_max: float, fonte: float) -> list[str]:
    """Linhas do texto como o diagram-js as quebra (`Text.layoutText`), sem os espaços do fim de cada linha."""
    if not texto.strip():
        return []
    linhas: list[str] = []
    fila = re.split(r"\u00ad?\r?\n", texto)
    while fila:
        original = linha = fila.pop(0)
        while True:
            largura = largura_texto(linha.rstrip(), fonte) if linha else 0
            if linha in ("", " ") or largura <= largura_max or len(linha) < 2:
                break
            linha = _encurtar_linha(linha, largura, largura_max)
        if len(linha) < len(original):
            fila.insert(0, original[len(linha) :].strip())
        linhas.append(linha.rstrip())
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
