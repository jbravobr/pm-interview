from __future__ import annotations

import re
import unicodedata

_VAZIAS = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "e",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "num",
        "numa",
        "para",
        "pra",
        "por",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "com",
        "sem",
        "que",
        "qual",
        "quais",
        "quem",
        "como",
        "onde",
        "quando",
        "se",
        "ao",
        "aos",
        "ou",
        "mas",
        "mais",
        "menos",
        "muito",
        "ser",
        "sao",
        "foi",
        "sobre",
        "entre",
        "cada",
        "existe",
        "existem",
        "ha",
        "deve",
        "devem",
        "pode",
        "podem",
        "tem",
        "temos",
        "isso",
        "esta",
        "este",
        "essa",
        "esse",
        "estao",
        "the",
        "of",
        "and",
        "to",
    }
)


def _base(c: str) -> str:
    if c == "_":
        return " "
    decomposto = unicodedata.normalize("NFKD", c)
    letra = next((d for d in decomposto if not unicodedata.combining(d)), c)
    return letra.lower()[0]


def normalizar(texto: str) -> str:
    return "".join(_base(c) for c in texto)


def palavras_originais(consulta: str) -> list[str]:
    vistas: set[str] = set()
    saida = []
    for p in re.findall(r"\w+", consulta):
        chave = normalizar(p)
        if chave in _VAZIAS or chave in vistas:
            continue
        vistas.add(chave)
        saida.append(p)
    return saida


def termos_normalizados(consulta: str) -> list[str]:
    return [normalizar(p) for p in palavras_originais(consulta)]


def _inicio_de_palavra(termo: str) -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(termo)}")


def pontuar(termos_consulta: list[str], texto: str) -> int:
    alvo = normalizar(texto)
    return sum(1 for t in termos_consulta if _inicio_de_palavra(t).search(alvo))


def trecho(texto: str, termos_consulta: list[str], tamanho: int = 4000) -> str:
    plano = " ".join(texto.split())
    alvo = normalizar(plano)
    posicoes = [m.start() for t in termos_consulta if (m := _inicio_de_palavra(t).search(alvo))]
    inicio = max(0, min(posicoes) - tamanho // 3) if posicoes else 0
    pedaco = plano[inicio : inicio + tamanho]
    prefixo = "…" if inicio > 0 else ""
    sufixo = "…" if inicio + tamanho < len(plano) else ""
    return f"{prefixo}{pedaco}{sufixo}"
