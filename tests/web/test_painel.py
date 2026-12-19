"""Agregações puras do painel: contagens por status e tipo, pendentes, custo do mês e geometria do gráfico."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from estudio.domain.models import (
    CategoriaRNF,
    Entrevista,
    EventoAuditoria,
    NaturezaPergunta,
    Pergunta,
    Prioridade,
    Projeto,
    Requisito,
    Segmento,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
    UsoLLM,
)
from estudio.web import painel
from estudio.web.apresentacao import ciclo_entrevista

AGORA = datetime(2026, 11, 29, 15, 0, tzinfo=UTC)


def _projeto(pid: str) -> Projeto:
    return Projeto(
        id=pid,
        nome=pid.title(),
        descricao="",
        segmento=Segmento.PJ,
        produtos=[],
        criado_por="ana",
        criado_em=AGORA,
    )


def _entrevista(n: int, status: StatusEntrevista) -> Entrevista:
    return Entrevista(
        id=f"ENT-{n:04d}",
        titulo="Rodada",
        area="Crédito",
        entrevistados=[],
        produto="capital de giro",
        segmento=Segmento.PJ,
        data="2026-11-20",
        status=status,
        transcricoes=[],
    )


def _requisito(n: int, tipo: TipoRequisito, status: StatusRequisito) -> Requisito:
    prefixo = {
        TipoRequisito.FUNCIONAL: "RF",
        TipoRequisito.NAO_FUNCIONAL: "RNF",
        TipoRequisito.REGRA_NEGOCIO: "RN",
    }
    return Requisito(
        id=f"{prefixo[tipo]}-{n:04d}",
        tipo=tipo,
        titulo="Requisito de teste",
        descricao="Descrição.",
        segmento=Segmento.PJ,
        produto="capital de giro",
        ator="Cliente",
        categoria_rnf=CategoriaRNF.DESEMPENHO if tipo is TipoRequisito.NAO_FUNCIONAL else None,
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade=Prioridade.MUST,
        status=status,
        decisoes=["DEC-0001"],
    )


def _pergunta(n: int, status: StatusPergunta) -> Pergunta:
    return Pergunta(
        id=f"PRG-{n:04d}",
        entrevista_id="ENT-0001",
        titulo="Pergunta",
        corpo="Corpo",
        recomendacao="Sim",
        natureza=NaturezaPergunta.DECISAO,
        status=status,
    )


def _chamada(ts: datetime, usd: float, origem: str = "tabela", acao: str = "llm.chamada") -> EventoAuditoria:
    uso = UsoLLM(
        provedor="fake", modelo="m", tarefa="analisar", prompt_versao="1", custo_usd=usd, custo_origem=origem
    )
    return EventoAuditoria(ts=ts, usuario="ana", acao=acao, uso_llm=uso, hash_anterior="0", hash="1")


def test_contagens_por_status_seguem_o_ciclo_e_levam_link_da_lista_filtrada():
    requisitos = [
        _requisito(1, TipoRequisito.FUNCIONAL, StatusRequisito.RASCUNHO),
        _requisito(2, TipoRequisito.FUNCIONAL, StatusRequisito.APROVADO),
        _requisito(3, TipoRequisito.NAO_FUNCIONAL, StatusRequisito.APROVADO),
        _requisito(4, TipoRequisito.REGRA_NEGOCIO, StatusRequisito.REJEITADO),
    ]
    por_status = painel.requisitos_por_status(requisitos, "credito")
    assert [f.chave for f in por_status] == [s.value for s in StatusRequisito]
    assert (por_status["aprovado"], por_status["rascunho"], por_status.total) == (2, 1, 4)
    rejeitado = next(f for f in por_status if f.chave == "rejeitado")
    assert rejeitado.classe == "serie-negativa" and rejeitado.rotulo == "Rejeitado"
    assert rejeitado.href == "/projetos/credito/requisitos?status=rejeitado"
    assert [f.classe for f in por_status] == ["serie-ciclo-1", "serie-ciclo-4", "serie-negativa"]

    por_tipo = painel.requisitos_por_tipo(requisitos, "credito")
    assert [(f.chave, f.valor, f.classe) for f in por_tipo] == [
        ("funcional", 2, "serie-cat-1"),
        ("nao_funcional", 1, "serie-cat-2"),
        ("regra_negocio", 1, "serie-cat-3"),
    ]
    assert por_tipo.fatias[1].href == "/projetos/credito/requisitos?tipo=nao_funcional"
    assert all(f.href is None for f in painel.requisitos_por_status(requisitos)), "consolidado não tem lista"


def test_entrevistas_por_etapa_usam_a_rampa_do_ciclo_inteira():
    entrevistas = [_entrevista(1, StatusEntrevista.ANALISADA), _entrevista(2, StatusEntrevista.ANALISADA)]
    dist = painel.entrevistas_por_status(entrevistas)
    assert [f.classe for f in dist] == [f"serie-ciclo-{k}" for k in (1, 2, 2, 3, 4, 5)]
    assert dist["analisada"] == 2 and dist["criada"] == 0 and dist.total == 2


def test_pendentes_contam_abertas_e_suspensas():
    perguntas = [
        _pergunta(1, StatusPergunta.ABERTA),
        _pergunta(2, StatusPergunta.ABERTA),
        _pergunta(3, StatusPergunta.SUSPENSA),
        _pergunta(4, StatusPergunta.RESPONDIDA),
    ]
    assert painel.pendentes(perguntas) == painel.Pendentes(abertas=2, suspensas=1)


def test_custo_do_mes_soma_so_o_mes_corrente_e_converte_com_taxa():
    eventos = [
        _chamada(datetime(2026, 10, 31, 23, 59, tzinfo=UTC), 9.0),  # mês anterior: fica fora
        _chamada(datetime(2026, 11, 1, 0, 0, tzinfo=UTC), 0.25),
        _chamada(datetime(2026, 11, 1, 12, 0, tzinfo=UTC), 0.5),
        _chamada(datetime(2026, 11, 28, 9, 0, tzinfo=UTC), 1.0, origem="provedor"),
        _chamada(datetime(2026, 11, 28, 9, 0, tzinfo=UTC), 7.0, acao="entrevista.criar"),  # não é chamada
    ]
    sem_taxa = painel.custo_do_mes(eventos, AGORA, None)
    assert sem_taxa.inicio == datetime(2026, 11, 1, tzinfo=UTC)
    assert sem_taxa.total.custo_usd == pytest.approx(1.75) and sem_taxa.total.custo_brl is None
    assert sem_taxa.total.chamadas == 3 and sem_taxa.total.origem == "tabela"
    assert len(sem_taxa.dias) == 29 and sem_taxa.dias[0].dia == date(2026, 11, 1)
    assert (sem_taxa.dias[0].usd, sem_taxa.dias[0].chamadas) == (pytest.approx(0.75), 2)
    assert sem_taxa.dias[27].usd == pytest.approx(1.0) and sem_taxa.dias[-1].usd == 0

    com_taxa = painel.custo_do_mes(eventos, AGORA, 5.0)
    assert com_taxa.total.custo_brl == pytest.approx(8.75)


def test_origem_do_custo_e_o_pior_caso_e_fica_vazia_sem_chamadas():
    so_provedor = [_chamada(datetime(2026, 11, 2, tzinfo=UTC), 1.0, origem="provedor")]
    assert painel.custo_do_mes(so_provedor, AGORA, None).total.origem == "provedor"
    misto = [*so_provedor, _chamada(datetime(2026, 11, 3, tzinfo=UTC), 0.0, origem="desconhecido")]
    assert painel.custo_do_mes(misto, AGORA, None).total.origem == "desconhecido"
    vazio = painel.custo_do_mes([], AGORA, 5.0)
    assert vazio.total.origem is None and vazio.total.custo_usd == 0 and len(vazio.dias) == 29


def test_teto_do_eixo_e_redondo():
    assert [painel.teto(v) for v in (0, 0.03, 0.75, 1, 1.2, 2.2, 4, 7, 12)] == [
        0,
        pytest.approx(0.05),
        1,
        1,
        2,
        2.5,
        5,
        10,
        20,
    ]


def test_colunas_cabem_na_area_e_a_maior_leva_o_rotulo():
    dias = [painel.Dia(date(2026, 11, d), usd, 1 if usd else 0) for d, usd in ((1, 0.5), (2, 0.0), (3, 2.0))]
    g = painel.colunas(dias)
    assert [(m.altura, round(m.valor, 2)) for m in g.marcas] == [(0, 0), (50, 1), (100, 2)]
    assert g.maior is not None and g.maior.dia.dia == date(2026, 11, 3)
    assert all(0 <= c.esquerda and c.esquerda + c.largura <= 100 for c in g.colunas)
    assert [c.altura for c in g.colunas] == [25, 0, 100]
    assert g.colunas[1].centro == pytest.approx(50, abs=0.01)
    assert [c.rotulo_x for c in g.colunas] == [True, False, True]
    vazio = painel.colunas([painel.Dia(date(2026, 11, 1), 0.0, 0)])
    assert vazio.maior is None and vazio.marcas == [] and vazio.colunas[0].altura == 0


def test_montar_painel_consolida_os_projetos_e_mantem_o_link_de_cada_um():
    a = painel.DadosProjeto(
        _projeto("credito"),
        [_entrevista(1, StatusEntrevista.EM_QUESTIONAMENTO)],
        [_requisito(1, TipoRequisito.FUNCIONAL, StatusRequisito.APROVADO)],
        [_pergunta(1, StatusPergunta.ABERTA)],
        [_chamada(datetime(2026, 11, 5, tzinfo=UTC), 1.0)],
    )
    b = painel.DadosProjeto(
        _projeto("cartoes"),
        [_entrevista(1, StatusEntrevista.ACEITA)],
        [_requisito(1, TipoRequisito.NAO_FUNCIONAL, StatusRequisito.APROVADO)],
        [_pergunta(1, StatusPergunta.SUSPENSA)],
        [_chamada(datetime(2026, 11, 6, tzinfo=UTC), 2.0, origem="provedor")],
    )
    p = painel.montar_painel([a, b], AGORA, None)
    assert p.entrevistas.total == 2 and p.entrevistas["em_questionamento"] == 1
    assert (p.requisitos["aprovado"], p.requisitos["rascunho"], p.tipos["nao_funcional"]) == (2, 0, 1)
    assert p.pendentes == painel.Pendentes(abertas=1, suspensas=1)
    assert p.custo.total.custo_usd == pytest.approx(3.0) and p.custo.total.origem == "tabela"
    assert [r.custo_mes.custo_usd for r in p.projetos] == [pytest.approx(1.0), pytest.approx(2.0)]
    assert p.projetos[1].requisitos.fatias[1].href == "/projetos/cartoes/requisitos?status=aprovado"


def test_conversa_e_upload_sao_portas_da_mesma_etapa_do_ciclo():
    E = StatusEntrevista
    assert ciclo_entrevista(_entrevista(1, E.EM_ENTREVISTA))[:3] == [E.CRIADA, E.EM_ENTREVISTA, E.ANALISADA]
    assert ciclo_entrevista(_entrevista(1, E.ANALISADA))[:3] == [
        E.CRIADA,
        E.TRANSCRICOES_CARREGADAS,
        E.ANALISADA,
    ]
    assert len(ciclo_entrevista(_entrevista(1, E.EM_ENTREVISTA))) == 5
    assert len(ciclo_entrevista(_entrevista(1, E.CRIADA))) == 5


def test_pendentes_da_area_nao_contam_a_lacuna_tecnica():
    pendentes = painel.pendentes(
        [_prg("PRG-0001", "tecnica"), _prg("PRG-0002"), _prg("PRG-0003", status="suspensa")]
    )
    assert pendentes == painel.Pendentes(abertas=1, suspensas=1)


def _prg(id_, natureza="decisao", status="aberta"):
    return Pergunta(
        id=id_,
        entrevista_id="ENT-0001",
        titulo="Qual?",
        corpo=".",
        recomendacao=".",
        natureza=natureza,
        status=status,
    )
