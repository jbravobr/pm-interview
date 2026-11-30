"""Agregações do painel inicial e da visão do projeto: contagens por status e por tipo, perguntas pendentes,
custo de LLM do mês e a geometria do gráfico de colunas. Funções puras sobre listas de modelos; a rota só lê
os workspaces e entrega o resultado ao template."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from estudio.domain.models import (
    Entrevista,
    EventoAuditoria,
    Pergunta,
    Projeto,
    Requisito,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
)
from estudio.store.auditoria import ACAO_LLM
from estudio.store.custos import LinhaCusto, resumir
from estudio.web.apresentacao import rotulo

# Classe de série de cada valor, na ordem em que o gráfico desenha. A rampa segue o ciclo de vida; o
# rejeitado sai da rampa; os tipos são categorias. As classes valem nos dois temas (estudio.css).
SERIE_ENTREVISTA: dict[StatusEntrevista, str] = {
    s: f"serie-ciclo-{k}" for k, s in enumerate(StatusEntrevista, start=1)
}
SERIE_REQUISITO: dict[StatusRequisito, str] = {
    StatusRequisito.RASCUNHO: "serie-ciclo-1",
    StatusRequisito.EM_REVISAO: "serie-ciclo-2",
    StatusRequisito.VALIDADO: "serie-ciclo-3",
    StatusRequisito.APROVADO: "serie-ciclo-4",
    StatusRequisito.PUBLICADO: "serie-ciclo-6",
    StatusRequisito.REJEITADO: "serie-negativa",
}
SERIE_TIPO: dict[TipoRequisito, str] = {
    TipoRequisito.FUNCIONAL: "serie-cat-1",
    TipoRequisito.NAO_FUNCIONAL: "serie-cat-2",
    TipoRequisito.REGRA_NEGOCIO: "serie-cat-3",
}


@dataclass(frozen=True)
class Fatia:
    """Uma barra ou um segmento: os macros `barra_empilhada` e `barras_h` leem rotulo, valor, classe e href."""

    chave: str
    rotulo: str
    valor: int
    classe: str
    href: str | None = None


@dataclass(frozen=True)
class Distribuicao:
    """Contagem por valor de um enum, com todos os valores na ordem do gráfico (zeros inclusive)."""

    fatias: list[Fatia]

    @property
    def total(self) -> int:
        return sum(f.valor for f in self.fatias)

    def __getitem__(self, chave: str) -> int:
        return next((f.valor for f in self.fatias if f.chave == chave), 0)

    def __iter__(self) -> Iterator[Fatia]:
        return iter(self.fatias)


def _distribuicao(
    valores: Iterable[StrEnum], series: Mapping[StrEnum, str], filtro: tuple[str, str] | None
) -> Distribuicao:
    """`filtro`: (URL da lista, parâmetro) para cada fatia levar à lista filtrada por ela."""
    contagem = Counter(valores)
    return Distribuicao(
        [
            Fatia(
                s.value,
                rotulo(s),
                contagem[s],
                classe,
                f"{filtro[0]}?{filtro[1]}={s.value}" if filtro else None,
            )
            for s, classe in series.items()
        ]
    )


def lista_requisitos(projeto_id: str) -> str:
    return f"/projetos/{projeto_id}/requisitos"


def entrevistas_por_status(entrevistas: Iterable[Entrevista]) -> Distribuicao:
    return _distribuicao((e.status for e in entrevistas), SERIE_ENTREVISTA, None)


def requisitos_por_status(requisitos: Iterable[Requisito], projeto_id: str | None = None) -> Distribuicao:
    filtro = (lista_requisitos(projeto_id), "status") if projeto_id else None
    return _distribuicao((r.status for r in requisitos), SERIE_REQUISITO, filtro)


def requisitos_por_tipo(requisitos: Iterable[Requisito], projeto_id: str | None = None) -> Distribuicao:
    filtro = (lista_requisitos(projeto_id), "tipo") if projeto_id else None
    return _distribuicao((r.tipo for r in requisitos), SERIE_TIPO, filtro)


@dataclass(frozen=True)
class Pendentes:
    abertas: int
    suspensas: int


def pendentes(perguntas: Iterable[Pergunta]) -> Pendentes:
    contagem = Counter(p.status for p in perguntas)
    return Pendentes(contagem[StatusPergunta.ABERTA], contagem[StatusPergunta.SUSPENSA])


# ---------- custo do mês ----------


@dataclass(frozen=True)
class Dia:
    dia: date
    usd: float
    chamadas: int


MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip


@dataclass(frozen=True)
class CustoMes:
    inicio: datetime
    total: LinhaCusto  # custo_brl é None sem taxa de câmbio; origem é None sem chamadas
    dias: list[Dia]  # do dia 1 até o dia de `agora`, sem buraco

    @property
    def mes(self) -> str:
        return f"{MESES[self.inicio.month - 1]} de {self.inicio.year}"


def inicio_do_mes(agora: datetime) -> datetime:
    """Primeiro instante do mês corrente em UTC: o custo do mês segue o calendário UTC, como a auditoria."""
    utc = agora.astimezone(UTC)
    return utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def custo_do_mes(eventos: Iterable[EventoAuditoria], agora: datetime, taxa: float | None) -> CustoMes:
    """Soma as chamadas ao modelo (`llm.chamada`) do mês de `agora`, no total e por dia."""
    inicio = inicio_do_mes(agora)
    hoje = agora.astimezone(UTC).date()
    do_mes = [
        (e, e.uso_llm)
        for e in eventos
        if e.acao == ACAO_LLM
        and e.uso_llm is not None
        and inicio <= e.ts
        and e.ts.astimezone(UTC).date() <= hoje
    ]
    resumo = resumir((e for e, _ in do_mes), escopo="mes", taxa_usd_brl=taxa)
    por_dia: dict[date, list[float]] = {}
    for e, uso in do_mes:
        por_dia.setdefault(e.ts.astimezone(UTC).date(), []).append(uso.custo_usd)
    dias = [inicio.date() + timedelta(days=k) for k in range((hoje - inicio.date()).days + 1)]
    return CustoMes(
        inicio,
        resumo.total,
        [Dia(d, round(sum(por_dia.get(d, [])), 6), len(por_dia.get(d, []))) for d in dias],
    )


# ---------- gráfico de colunas (SVG próprio) ----------
# As medidas são porcentagens da área do gráfico: as colunas esticam com a largura (SVG com
# preserveAspectRatio="none") e os rótulos ficam em HTML, no tamanho do texto, em qualquer largura.

OCUPACAO = 0.7  # fração de cada faixa diária ocupada pela coluna


@dataclass(frozen=True)
class Coluna:
    dia: Dia
    esquerda: float  # % da largura
    largura: float  # % da largura
    altura: float  # % da altura
    rotulo_x: bool  # o dia aparece no eixo

    @property
    def centro(self) -> float:
        return round(self.esquerda + self.largura / 2, 3)


@dataclass(frozen=True)
class Marca:
    altura: float  # % da altura
    valor: float


@dataclass(frozen=True)
class GraficoColunas:
    colunas: list[Coluna]
    marcas: list[Marca]  # linhas de grade com o valor
    maior: Coluna | None  # a coluna que leva o rótulo direto do valor


def teto(maximo: float) -> float:
    """Teto redondo do eixo: 1, 2, 2,5 ou 5 vezes uma potência de 10, igual ou acima do maior valor."""
    if maximo <= 0:
        return 0.0
    potencia = 10 ** math.floor(math.log10(maximo))
    return next(m * potencia for m in (1, 2, 2.5, 5, 10) if maximo <= m * potencia + 1e-12)


def colunas(dias: Sequence[Dia]) -> GraficoColunas:
    alto = teto(max((d.usd for d in dias), default=0.0))
    faixa = 100 / max(len(dias), 1)
    lista = [
        Coluna(
            d,
            round(k * faixa + faixa * (1 - OCUPACAO) / 2, 3),
            round(faixa * OCUPACAO, 3),
            round(100 * d.usd / alto, 3) if alto else 0.0,
            d.dia.day == 1 or d.dia.day % 5 == 0 or k == len(dias) - 1,
        )
        for k, d in enumerate(dias)
    ]
    marcas = [Marca(100 * f, alto * f) for f in (0, 0.5, 1)] if alto else []
    maior = max((c for c in lista if c.dia.usd > 0), key=lambda c: c.dia.usd, default=None)
    return GraficoColunas(lista, marcas, maior)


# ---------- painel: um resumo por projeto e o consolidado ----------


@dataclass(frozen=True)
class DadosProjeto:
    """O que a rota lê de um workspace para o painel."""

    projeto: Projeto
    entrevistas: Sequence[Entrevista]
    requisitos: Sequence[Requisito]
    perguntas: Sequence[Pergunta]
    eventos_llm: Sequence[EventoAuditoria]  # do mês corrente


@dataclass(frozen=True)
class ResumoProjeto:
    projeto: Projeto
    entrevistas: Distribuicao
    requisitos: Distribuicao  # por status, cada fatia com link para a lista filtrada do projeto
    tipos: Distribuicao
    pendentes: Pendentes
    custo_mes: LinhaCusto


@dataclass(frozen=True)
class Painel:
    projetos: list[ResumoProjeto]
    entrevistas: Distribuicao
    requisitos: Distribuicao
    tipos: Distribuicao
    pendentes: Pendentes
    custo: CustoMes


def resumir_projeto(d: DadosProjeto, agora: datetime, taxa: float | None) -> ResumoProjeto:
    pid = d.projeto.id
    return ResumoProjeto(
        d.projeto,
        entrevistas_por_status(d.entrevistas),
        requisitos_por_status(d.requisitos, pid),
        requisitos_por_tipo(d.requisitos, pid),
        pendentes(d.perguntas),
        custo_do_mes(d.eventos_llm, agora, taxa).total,
    )


def montar_painel(dados: Sequence[DadosProjeto], agora: datetime, taxa: float | None) -> Painel:
    def todos(campo: str) -> list:
        return [x for d in dados for x in getattr(d, campo)]

    return Painel(
        [resumir_projeto(d, agora, taxa) for d in dados],
        entrevistas_por_status(todos("entrevistas")),
        requisitos_por_status(todos("requisitos")),
        requisitos_por_tipo(todos("requisitos")),
        pendentes(todos("perguntas")),
        custo_do_mes(todos("eventos_llm"), agora, taxa),
    )
