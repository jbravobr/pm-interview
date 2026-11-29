"""Tabela de preços por modelo (USD por 1M tokens) e cálculo do custo de uma chamada.

O custo informado pelo provedor sempre vence. A tabela só preenche o custo quando o provedor não o
informa. Um preço vazio, ou um modelo fora da tabela, deixa o custo como `desconhecido`: o Estúdio não
inventa preço.

Os valores padrão dos modelos Claude são as tarifas da API da Anthropic, que valem também para o
Claude no Microsoft Foundry (referência da skill claude-api, cache de 2026-11-03). A escrita de cache
usa a tarifa da duração de 5 minutos (1,25 vez a entrada). O Haiku 5.5 usa a tarifa de prompts de até
100 mil tokens.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from estudio.domain.models import UsoLLM

_POR_MILHAO = 1_000_000


class Preco(BaseModel):
    """USD por 1M tokens. `None` quer dizer preço não informado."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    entrada: float | None = Field(default=None, ge=0)
    saida: float | None = Field(default=None, ge=0)
    cache_leitura: float | None = Field(default=None, ge=0)
    cache_escrita: float | None = Field(default=None, ge=0)


PRECOS_PADRAO: dict[str, Preco] = {
    "claude-opus-5-5": Preco(entrada=4.00, saida=20.00, cache_leitura=0.20, cache_escrita=5.00),
    "claude-sonnet-5-5": Preco(entrada=2.00, saida=10.00, cache_leitura=0.10, cache_escrita=2.50),
    "claude-haiku-5-5": Preco(entrada=0.10, saida=0.50, cache_leitura=0.01, cache_escrita=0.125),
    "claude-fable-5-2": Preco(entrada=8.00, saida=40.00, cache_leitura=0.20, cache_escrita=10.00),
}


def precificar(uso: UsoLLM, tabela: Mapping[str, Preco]) -> UsoLLM:
    """Preenche o custo pela tabela quando o provedor não o informou."""
    if uso.custo_origem == "provedor":
        return uso
    preco = tabela.get(uso.modelo)
    parcelas = [
        (uso.tokens_entrada, preco.entrada if preco else None),
        (uso.tokens_saida, preco.saida if preco else None),
        (uso.tokens_cache_leitura, preco.cache_leitura if preco else None),
        (uso.tokens_cache_escrita, preco.cache_escrita if preco else None),
    ]
    if preco is None or any(tokens and tarifa is None for tokens, tarifa in parcelas):
        return uso.model_copy(update={"custo_usd": 0.0, "custo_origem": "desconhecido"})
    custo = sum(tokens * (tarifa or 0.0) for tokens, tarifa in parcelas) / _POR_MILHAO
    return uso.model_copy(update={"custo_usd": round(custo, 6), "custo_origem": "tabela"})
