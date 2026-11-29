from __future__ import annotations

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import zip_longest

from estudio.connectors.base import CausaErro, ErroConector, FonteConhecimento, ResultadoBusca

log = logging.getLogger("estudio.connectors")


@dataclass(frozen=True, slots=True)
class FalhaFonte:
    fonte: str
    causa: CausaErro
    mensagem: str


@dataclass(frozen=True, slots=True)
class ResultadoBuscaFatos:
    resultados: list[ResultadoBusca]
    falhas: list[FalhaFonte]


def buscar_em_todas(fontes: Sequence[FonteConhecimento], consulta: str, limite: int) -> ResultadoBuscaFatos:
    """Consulta as fontes em paralelo e intercala os resultados (1º de cada fonte, depois o 2º...).

    Só `ErroConector` vira falha reportada; qualquer outra exceção é defeito e sobe.
    """
    if not fontes:
        return ResultadoBuscaFatos([], [])
    with ThreadPoolExecutor(max_workers=len(fontes)) as executor:
        futuros = [executor.submit(f.buscar, consulta, limite) for f in fontes]
    listas: list[list[ResultadoBusca]] = []
    falhas: list[FalhaFonte] = []
    for fonte, futuro in zip(fontes, futuros, strict=True):
        try:
            listas.append(futuro.result())
        except ErroConector as e:
            log.warning("fonte %s falhou na busca de fatos: %s", fonte.nome, e)
            falhas.append(FalhaFonte(fonte.nome, e.causa, e.mensagem))
    intercalados = [r for rodada in zip_longest(*listas) for r in rodada if r is not None]
    return ResultadoBuscaFatos(intercalados[:limite], falhas)
