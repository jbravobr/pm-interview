"""Custo de LLM por sessão de entrevista e por projeto, somado dos eventos `llm.chamada` do log de auditoria.

O custo de uma chamada vem do provedor, da tabela de preços ou fica desconhecido (ver
`estudio.llm.precos`). Cada linha do resumo mostra o pior caso entre as chamadas somadas: com uma
chamada `desconhecido`, o total é um piso, não o custo inteiro. `sem_preco` conta essas chamadas.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from estudio.domain.models import EventoAuditoria, UsoLLM
from estudio.store.auditoria import ACAO_LLM, LogAuditoria

Origem = Literal["provedor", "tabela", "desconhecido"]
ACAO_ANALISAR = "entrevista.analisar"
TAREFAS_ANALISE = frozenset(
    {"requisitos", "processos", "sequencias", "workflows", "jornadas", "perguntas", "glossario"}
)
_GRAVIDADE: dict[str, int] = {"provedor": 0, "tabela": 1, "desconhecido": 2}


class LinhaCusto(BaseModel):
    model_config = ConfigDict(frozen=True)

    chave: str  # "total", a tarefa, o modelo ou a entrevista
    chamadas: int = 0
    falhas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_cache_leitura: int = 0
    tokens_cache_escrita: int = 0
    custo_usd: float = 0.0
    custo_brl: float | None = None  # None sem taxa de câmbio configurada
    origem: Origem | None = None  # pior caso; None sem chamadas
    sem_preco: int = 0
    duracao_ms: int = 0


class ResumoCusto(BaseModel):
    model_config = ConfigDict(frozen=True)

    escopo: str  # id da entrevista, ou "projeto"
    taxa_usd_brl: float | None
    total: LinhaCusto
    por_tarefa: list[LinhaCusto]
    por_modelo: list[LinhaCusto]
    por_entrevista: list[LinhaCusto]  # só no resumo do projeto
    inicio: datetime | None = None
    fim: datetime | None = None


def _somar(chave: str, usos: list[UsoLLM], taxa: float | None) -> LinhaCusto:
    usd = round(sum(u.custo_usd for u in usos), 6)
    origem = max((u.custo_origem for u in usos), key=_GRAVIDADE.__getitem__, default=None)
    return LinhaCusto(
        chave=chave,
        chamadas=len(usos),
        falhas=sum(not u.sucesso for u in usos),
        tokens_entrada=sum(u.tokens_entrada for u in usos),
        tokens_saida=sum(u.tokens_saida for u in usos),
        tokens_cache_leitura=sum(u.tokens_cache_leitura for u in usos),
        tokens_cache_escrita=sum(u.tokens_cache_escrita for u in usos),
        custo_usd=usd,
        custo_brl=None if taxa is None else round(usd * taxa, 4),
        origem=origem,
        sem_preco=sum(u.custo_origem == "desconhecido" for u in usos),
        duracao_ms=sum(u.duracao_ms for u in usos),
    )


def _agrupar(
    pares: list[tuple[EventoAuditoria, UsoLLM]],
    chave: Callable[[EventoAuditoria, UsoLLM], str],
    taxa: float | None,
) -> list[LinhaCusto]:
    grupos: dict[str, list[UsoLLM]] = {}
    for evento, uso in pares:
        grupos.setdefault(chave(evento, uso), []).append(uso)
    linhas = [_somar(k, usos, taxa) for k, usos in grupos.items()]
    return sorted(linhas, key=lambda linha: (-linha.custo_usd, linha.chave))


def resumir(
    eventos: Iterable[EventoAuditoria],
    *,
    escopo: str,
    taxa_usd_brl: float | None,
    por_entrevista: bool = False,
) -> ResumoCusto:
    pares = [(e, e.uso_llm) for e in eventos if e.acao == ACAO_LLM and e.uso_llm is not None]
    return ResumoCusto(
        escopo=escopo,
        taxa_usd_brl=taxa_usd_brl,
        total=_somar("total", [u for _, u in pares], taxa_usd_brl),
        por_tarefa=_agrupar(pares, lambda e, u: u.tarefa, taxa_usd_brl),
        por_modelo=_agrupar(pares, lambda e, u: u.modelo, taxa_usd_brl),
        por_entrevista=(
            _agrupar(pares, lambda e, u: e.entrevista_id or "sem entrevista", taxa_usd_brl)
            if por_entrevista
            else []
        ),
        inicio=min((e.ts for e, _ in pares), default=None),
        fim=max((e.ts for e, _ in pares), default=None),
    )


class MediaAnalise(BaseModel):
    model_config = ConfigDict(frozen=True)

    custo_usd: float
    analises: int


def media_por_analise(eventos: Iterable[EventoAuditoria], provedor: str) -> MediaAnalise | None:
    """Custo das chamadas de análise do provedor dividido pelas análises que ele concluiu. As chamadas
    de uma análise que falhou entram no custo e não na contagem: a média fica do lado de cima."""
    custo, analises = 0.0, 0
    for e in eventos:
        if e.acao == ACAO_ANALISAR and e.detalhes.get("provedor") == provedor:
            analises += 1
        elif (
            e.acao == ACAO_LLM and (u := e.uso_llm) and u.provedor == provedor and u.tarefa in TAREFAS_ANALISE
        ):
            custo += u.custo_usd
    return MediaAnalise(custo_usd=round(custo / analises, 4), analises=analises) if analises else None


class Custos:
    def __init__(self, log: LogAuditoria, taxa_usd_brl: float | None = None):
        self._log = log
        self._taxa = taxa_usd_brl

    def resumo_entrevista(self, entrevista_id: str) -> ResumoCusto:
        eventos = self._log.consultar(acao=ACAO_LLM, entrevista_id=entrevista_id)
        return resumir(eventos, escopo=entrevista_id, taxa_usd_brl=self._taxa)

    def resumo_projeto(self) -> ResumoCusto:
        eventos = self._log.consultar(acao=ACAO_LLM)
        return resumir(eventos, escopo="projeto", taxa_usd_brl=self._taxa, por_entrevista=True)
