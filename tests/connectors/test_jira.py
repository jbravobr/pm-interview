from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from estudio.connectors._conteudo import adf_para_texto
from estudio.connectors._http import Basica, Portador
from estudio.connectors.base import ItemTrabalho, ResultadoBusca
from estudio.connectors.jira import JiraConector
from estudio.domain.models import Requisito

from .apoio import Servidor, basic, cliente, ok

URL = "https://banco.atlassian.net"


def jira_cloud(s: Servidor, projetos_busca: tuple[str, ...] = ()) -> JiraConector:
    return JiraConector(
        cliente(s, Basica("ana@banco.com", SecretStr("api-token"))), URL, projetos_busca=projetos_busca
    )


def test_busca_cloud_usa_search_jql_e_extrai_texto_do_adf() -> None:
    descricao = {
        "type": "doc",
        "version": 1,
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Mostrar limite pré-aprovado no app"}]}
        ],
    }
    s = Servidor(
        ok(
            {
                "issues": [
                    {
                        "id": "1",
                        "key": "CRED-101",
                        "fields": {"summary": "Limite PJ", "description": descricao},
                    }
                ]
            }
        )
    )

    resultados = jira_cloud(s, projetos_busca=("CRED",)).buscar("Qual é o limite pré-aprovado?", 5)

    pedido = s.requisicoes[0]
    assert pedido.method == "GET"
    assert pedido.url.path == "/rest/api/3/search/jql"
    assert pedido.headers["authorization"] == basic("ana@banco.com", "api-token")
    assert pedido.url.params["jql"] == (
        'project in (CRED) AND (text ~ "limite" OR text ~ "pré" OR text ~ "aprovado") ORDER BY updated DESC'
    )
    assert pedido.url.params["maxResults"] == "5"
    assert resultados == [
        ResultadoBusca(
            "jira",
            "CRED-101 Limite PJ",
            "Mostrar limite pré-aprovado no app",
            f"{URL}/browse/CRED-101",
            "CRED-101",
        )
    ]


def test_publicar_busca_rotulo_antes_e_cria_com_adf(requisito: Requisito) -> None:
    s = Servidor(ok({"issues": []}), ok({"id": "10010", "key": "CRED-200"}, 201))

    item = jira_cloud(s).publicar_requisito(requisito, "CRED")

    busca, criacao = s.requisicoes
    assert busca.method == "GET"
    assert busca.url.params["jql"] == 'project = "CRED" AND labels = "req-RF-0001" ORDER BY created ASC'
    assert criacao.method == "POST"
    assert criacao.url.path == "/rest/api/3/issue"
    campos = s.corpo(1)["fields"]
    assert campos["project"] == {"key": "CRED"}
    assert campos["issuetype"] == {"name": "Story"}
    assert campos["labels"] == ["req-RF-0001"]
    assert campos["summary"] == "RF-0001 Exibir limite pré-aprovado PJ"
    adf = campos["description"]
    assert (adf["type"], adf["version"]) == ("doc", 1)
    assert {"paragraph", "table", "heading", "bulletList"} <= {n["type"] for n in adf["content"]}
    assert {
        "type": "heading",
        "attrs": {"level": 3},
        "content": [{"type": "text", "text": "Critérios de aceite"}],
    } in (adf["content"])
    assert "Dado cliente PJ com limite" in adf_para_texto(adf)
    assert 'TRN-0001 §3: "o cliente precisa ver o limite no app"' in adf_para_texto(adf)
    assert item == ItemTrabalho("CRED-200", f"{URL}/browse/CRED-200")


def test_publicar_atualiza_issue_existente_sem_tocar_em_rotulos(requisito: Requisito) -> None:
    s = Servidor(
        ok({"issues": [{"id": "1", "key": "CRED-150", "fields": {"summary": "antigo"}}]}), httpx.Response(204)
    )

    item = jira_cloud(s).publicar_requisito(requisito, "CRED")

    assert [q.method for q in s.requisicoes] == ["GET", "PUT"]
    assert s.requisicoes[1].url.path == "/rest/api/3/issue/CRED-150"
    assert set(s.corpo(1)["fields"]) == {"summary", "description"}
    assert item.ref_externa == "CRED-150"


def test_datacenter_usa_api_v2_bearer_e_wiki_markup(requisito: Requisito) -> None:
    s = Servidor(ok({"issues": []}), ok({"key": "CRED-7"}, 201))
    jira = JiraConector(
        cliente(s, Portador(SecretStr("pat-dc"))), "https://jira.banco.local/", implantacao="datacenter"
    )

    item = jira.publicar_requisito(requisito, "CRED")

    assert s.requisicoes[0].url.path == "/rest/api/2/search"
    assert s.requisicoes[1].url.path == "/rest/api/2/issue"
    assert s.requisicoes[1].headers["authorization"] == "Bearer pat-dc"
    descricao = s.corpo(1)["fields"]["description"]
    assert isinstance(descricao, str)
    assert "h3. Critérios de aceite\n\n* Dado cliente PJ" in descricao
    assert "||Campo||Valor||" in descricao
    assert item.url == "https://jira.banco.local/browse/CRED-7"


def test_chave_de_projeto_invalida_nao_chega_ao_jql(requisito: Requisito) -> None:
    s = Servidor()

    with pytest.raises(ValueError, match="chave de projeto"):
        jira_cloud(s).publicar_requisito(requisito, 'CRED" OR project = "RH')

    assert s.requisicoes == []


def test_consulta_so_com_palavras_vazias_nao_chama_o_jira() -> None:
    s = Servidor()

    assert jira_cloud(s).buscar("qual é o de que", 5) == []
    assert s.requisicoes == []


def test_busca_entrega_descricao_longa_inteira_sem_corte() -> None:
    texto = "Alçada do comitê. " + "Regra de exceção do rating. " * 20 + "Rating E ou pior sobe uma alçada."
    assert len(texto) > 280
    adf = {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": texto}]}],
    }
    s = Servidor(
        ok({"issues": [{"id": "1", "key": "CRED-7", "fields": {"summary": "Alçadas", "description": adf}}]})
    )

    (resultado,) = jira_cloud(s).buscar("alçada do rating", 5)

    assert resultado.trecho == texto
