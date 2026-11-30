"""Custo por entrevista e por projeto, somado dos eventos `llm.chamada`."""

import threading
from datetime import UTC, datetime

import pytest

from estudio.domain.models import UsoLLM
from estudio.store.auditoria import LogAuditoria
from estudio.store.custos import Custos, MediaAnalise, media_por_analise, resumir


def _uso(tarefa: str, modelo: str, usd: float, origem: str, **campos) -> UsoLLM:
    return UsoLLM(
        provedor="claude_code",
        modelo=modelo,
        tarefa=tarefa,
        prompt_versao="v",
        tokens_entrada=1000,
        tokens_saida=100,
        custo_usd=usd,
        custo_origem=origem,
        **campos,
    )


@pytest.fixture
def log(tmp_path):
    log = LogAuditoria(
        tmp_path / "eventos.jsonl", threading.RLock(), lambda: datetime(2026, 11, 29, tzinfo=UTC)
    )
    chamadas = [
        ("ENT-0001", _uso("requisitos", "claude-opus-5-5", 0.30, "provedor")),
        ("ENT-0001", _uso("requisitos", "claude-opus-5-5", 0.20, "provedor", tokens_cache_leitura=50)),
        ("ENT-0001", _uso("glossario", "claude-haiku-5-5", 0.01, "tabela")),
        ("ENT-0001", _uso("perguntas", "gpt-interno", 0.0, "desconhecido", sucesso=False)),
        ("ENT-0002", _uso("requisitos", "claude-opus-5-5", 1.00, "provedor")),
    ]
    for entrevista, uso in chamadas:
        log.registrar("ana", "llm.chamada", entrevista_id=entrevista, uso_llm=uso)
    log.registrar("ana", "entrevista.analisar", entrevista_id="ENT-0001")  # não é chamada de LLM
    return log


def test_resumo_da_entrevista_por_tarefa_e_modelo(log):
    r = Custos(log, taxa_usd_brl=5.0).resumo_entrevista("ENT-0001")
    assert r.escopo == "ENT-0001" and r.taxa_usd_brl == 5.0
    t = r.total
    assert (t.chamadas, t.falhas, t.sem_preco) == (4, 1, 1)
    assert (t.tokens_entrada, t.tokens_saida, t.tokens_cache_leitura) == (4000, 400, 50)
    assert t.custo_usd == pytest.approx(0.51) and t.custo_brl == pytest.approx(2.55)
    assert t.origem == "desconhecido"  # pior caso: o total é um piso
    assert [(linha.chave, linha.chamadas, linha.custo_usd, linha.origem) for linha in r.por_tarefa] == [
        ("requisitos", 2, 0.5, "provedor"),
        ("glossario", 1, 0.01, "tabela"),
        ("perguntas", 1, 0.0, "desconhecido"),
    ]
    assert [linha.chave for linha in r.por_modelo] == ["claude-opus-5-5", "claude-haiku-5-5", "gpt-interno"]
    assert r.por_entrevista == []


def test_resumo_do_projeto_por_entrevista_e_sem_taxa(log):
    r = Custos(log).resumo_projeto()
    assert r.total.chamadas == 5 and r.total.custo_usd == pytest.approx(1.51)
    assert r.total.custo_brl is None
    assert [(linha.chave, linha.custo_usd) for linha in r.por_entrevista] == [
        ("ENT-0002", 1.0),
        ("ENT-0001", 0.51),
    ]


def test_sem_chamadas_o_resumo_e_vazio():
    r = resumir([], escopo="ENT-0009", taxa_usd_brl=5.0)
    assert (r.total.chamadas, r.total.custo_usd, r.total.origem, r.inicio) == (0, 0.0, None, None)


def test_media_por_analise_so_do_provedor_e_das_tarefas_de_analise(log):
    assert media_por_analise(log.eventos(), "claude_code") is None, "sem análise concluída não há média"
    log.registrar(
        "ana", "llm.chamada", uso_llm=_uso("incorporar_resposta", "claude-opus-5-5", 5.0, "provedor")
    )
    for provedor in ("claude_code", "claude_code", "fake"):
        log.registrar("ana", "entrevista.analisar", detalhes={"provedor": provedor})
    assert media_por_analise(log.eventos(), "claude_code") == MediaAnalise(custo_usd=0.755, analises=2)
    assert media_por_analise(log.eventos(), "fake") == MediaAnalise(custo_usd=0.0, analises=1)
