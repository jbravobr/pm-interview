"""Custo pela web: KPIs em US$ e em R$ só com taxa, selo de estimativa e tabelas por tarefa, modelo e entrevista."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from estudio.domain.models import Papel, UsoLLM, Usuario
from estudio.store.auditoria import log_do_projeto

from .conftest import Navegador

ANA = Usuario(login="ana", nome="Ana Analista", papeis=frozenset({Papel.ANALISTA}))
ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
QUANDO = datetime(2026, 11, 24, 13, 0, tzinfo=UTC)


def _chamada(app, projeto: str, entrevista: str, tarefa: str, modelo: str, usd: float, **uso) -> None:
    log = log_do_projeto(app.state.estudio.workspace(projeto), lambda: QUANDO)
    sucesso = uso.get("sucesso", True)
    log.registrar(
        "ana",
        "llm.chamada",
        projeto=projeto,
        entrevista_id=entrevista,
        alvo=tarefa,
        detalhes={"tarefa": tarefa, "sucesso": sucesso},
        uso_llm=UsoLLM(
            provedor="anthropic", modelo=modelo, tarefa=tarefa, prompt_versao="1", custo_usd=usd,
            **{"custo_origem": "tabela", **uso},
        ),
    )  # fmt: skip


@pytest.fixture
def projeto(app) -> str:
    estudio = app.state.estudio
    p = estudio.criar_projeto(ANA, nome="Crédito PJ", descricao="x", segmento="PJ", produtos=["giro"])
    for titulo in ("Renovação de giro", "Antecipação"):
        estudio.criar_entrevista(
            ANA, p.id, titulo=titulo, area="Crédito PJ", entrevistados=["Fábio"], produto="giro",
            segmento="PJ", data="2026-11-20",
        )  # fmt: skip
    _chamada(app, p.id, "ENT-0001", "requisitos", "claude-opus-5-5", 0.60,
             tokens_entrada=10000, tokens_saida=2000, duracao_ms=3000)  # fmt: skip
    _chamada(app, p.id, "ENT-0001", "processos", "claude-opus-5-5", 0.30,
             tokens_entrada=5000, tokens_saida=1000, duracao_ms=2000, sucesso=False)  # fmt: skip
    _chamada(app, p.id, "ENT-0002", "perguntas", "claude-sonnet-5", 0.10,
             tokens_entrada=4000, tokens_saida=500, tokens_cache_leitura=1000, duracao_ms=1000)  # fmt: skip
    return p.id


def test_sem_taxa_mostra_so_dolar_e_avisa(nav: Navegador, projeto):
    nav.entrar("ana")
    r = nav.get(f"/projetos/{projeto}/custo")
    assert r.status_code == 200
    assert "Total em US$" in r.text and "US$ 1,00" in r.text
    assert "R$" not in r.text and "Total em R$" not in r.text
    assert "Valores só em dólar" in r.text and "Peça à administração" in r.text
    assert 'href="/configuracoes/custos"' not in r.text, "link de configuração só para admin"


def test_admin_sem_taxa_ganha_o_link_para_a_configuracao(nav: Navegador, projeto):
    nav.entrar("admin")
    r = nav.get(f"/projetos/{projeto}/custo")
    assert 'href="/configuracoes/custos"' in r.text and "Definir a taxa" in r.text


def test_com_taxa_mostra_reais(nav: Navegador, app, projeto):
    app.state.estudio.configuracao.definir_taxa_usd_brl(ADMIN, 5.5)
    nav.entrar("ana")
    r = nav.get(f"/projetos/{projeto}/custo")
    assert "Total em R$" in r.text and "R$ 5,50" in r.text and "câmbio US$ 1 = R$ 5,50" in r.text
    assert "R$ 3,30" in r.text, "linha de requisitos em reais"
    assert "Valores só em dólar" not in r.text


def test_origem_tabela_e_estimativa(nav: Navegador, projeto):
    nav.entrar("ana")
    r = nav.get(f"/projetos/{projeto}/custo")
    assert "Estimativa pela tabela de preços" in r.text and "Estes valores são estimativa" in r.text
    assert "Custo estimado" in r.text


def test_chamada_sem_preco_vira_estimativa_parcial(nav: Navegador, app, projeto):
    _chamada(app, projeto, "ENT-0002", "glossario", "modelo-novo", 0.0, custo_origem="desconhecido",
             tokens_entrada=300, tokens_saida=40)  # fmt: skip
    nav.entrar("ana")
    r = nav.get(f"/projetos/{projeto}/custo")
    assert "Estimativa parcial: 1 chamada sem preço" in r.text
    assert "1 chamada ficou sem preço" in r.text and "o total é um piso" in r.text


def test_custo_do_provedor_nao_e_estimativa(nav: Navegador, app):
    p = app.state.estudio.criar_projeto(
        ANA, nome="Cartões PF", descricao="x", segmento="PF", produtos=["cartão"]
    )
    _chamada(app, p.id, "ENT-0001", "requisitos", "claude-opus-5-5", 0.42, custo_origem="provedor",
             tokens_entrada=1000, tokens_saida=100)  # fmt: skip
    nav.entrar("ana")
    r = nav.get(f"/projetos/{p.id}/custo")
    assert "Informado pelo provedor" in r.text and "Custo informado pelo provedor" in r.text
    assert "Estes valores são estimativa" not in r.text and "Custo estimado" not in r.text


def test_tabelas_por_tarefa_modelo_e_entrevista(nav: Navegador, projeto):
    nav.entrar("ana")
    html = nav.get(f"/projetos/{projeto}/custo").text
    tarefas = html.split('id="custo-tarefas"', 1)[1].split("</table>", 1)[0]
    assert "Requisitos" in tarefas and "Processos BPMN" in tarefas and "Perguntas para a área" in tarefas
    assert "60,0%" in tarefas and "1 falha" in tarefas
    modelos = html.split('id="custo-modelos"', 1)[1].split("</table>", 1)[0]
    assert "claude-opus-5-5" in modelos and "claude-sonnet-5" in modelos and "90,0%" in modelos
    entrevistas = html.split('id="custo-entrevistas"', 1)[1].split("</table>", 1)[0]
    assert f'href="/projetos/{projeto}/entrevistas/ENT-0001/custo"' in entrevistas
    assert "ENT-0001 · Renovação de giro" in entrevistas
    assert "Participação no custo" in html
    assert "2 com resposta" in html, "3 chamadas, 1 falha"
    assert "19.000" in html, "tokens de entrada somados"


def test_custo_da_entrevista(nav: Navegador, projeto):
    nav.entrar("ana")
    url = f"/projetos/{projeto}/entrevistas/ENT-0002/custo"
    r = nav.get(url)
    assert r.status_code == 200
    assert f'href="{url}" aria-current="page"' in r.text
    assert "Custo da entrevista" in r.text and "US$ 0,10" in r.text and "US$ 1,00" not in r.text
    assert "claude-sonnet-5" in r.text and "claude-opus-5-5" not in r.text
    assert 'id="custo-entrevistas"' not in r.text
    assert "1.000 lidos" in r.text, "tokens de cache"


def test_entrevista_sem_chamadas_explica_o_vazio(nav: Navegador, app, projeto):
    app.state.estudio.criar_entrevista(
        ANA, projeto, titulo="Sem análise", area="PJ", entrevistados=[], produto="giro", segmento="PJ",
        data="2026-11-21",
    )  # fmt: skip
    nav.entrar("ana")
    r = nav.get(f"/projetos/{projeto}/entrevistas/ENT-0003/custo")
    assert r.status_code == 200 and "Nenhuma chamada ao modelo ainda" in r.text
    assert nav.get(f"/projetos/{projeto}/entrevistas/ENT-0099/custo").status_code == 404
