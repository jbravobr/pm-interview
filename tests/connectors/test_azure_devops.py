from __future__ import annotations

from pydantic import SecretStr

from estudio.connectors._http import Autenticacao, Basica, Portador
from estudio.connectors.azure_devops import AzureBoardsConector, AzureWikiConector
from estudio.connectors.base import ItemTrabalho, PaginaWiki
from estudio.domain.models import Requisito

from .apoio import Servidor, basic, cliente, ok

CRITERIOS = "<ul><li>Dado cliente PJ com limite Quando abre o app Então vê o limite</li></ul>"


def boards(
    s: Servidor, auth: Autenticacao | None = None, tipo_item: str = "User Story"
) -> AzureBoardsConector:
    return AzureBoardsConector(
        cliente(s, auth or Basica("", SecretStr("pat-ado"))), "banco", "Credito PJ", tipo_item=tipo_item
    )


def wiki(s: Servidor) -> AzureWikiConector:
    return AzureWikiConector(
        cliente(s, Basica("", SecretStr("pat-ado"))), "banco", "Credito PJ", "Credito-PJ.wiki"
    )


def test_publicar_procura_tag_e_cria_user_story_com_json_patch(requisito: Requisito) -> None:
    s = Servidor(ok({"workItems": []}), ok({"id": 42}))

    item = boards(s).publicar_requisito(requisito, "Credito PJ")

    wiql, criacao = s.requisicoes
    assert (wiql.method, wiql.url.path) == ("POST", "/banco/Credito PJ/_apis/wit/wiql")
    assert wiql.url.params["api-version"] == "7.1"
    assert wiql.headers["authorization"] == basic("", "pat-ado")
    consulta = s.corpo(0)["query"]
    assert "[System.TeamProject] = 'Credito PJ'" in consulta
    assert "[System.Tags] CONTAINS 'req-RF-0001'" in consulta

    assert criacao.method == "POST"
    assert criacao.url.raw_path.startswith(b"/banco/Credito%20PJ/_apis/wit/workitems/$User%20Story?")
    assert criacao.headers["content-type"] == "application/json-patch+json"
    operacoes = s.corpo(1)
    assert {o["op"] for o in operacoes} == {"add"}
    por_campo = {o["path"]: o["value"] for o in operacoes}
    assert por_campo["/fields/System.Title"] == "RF-0001 Exibir limite pré-aprovado PJ"
    assert por_campo["/fields/System.Tags"] == "req-RF-0001"
    assert por_campo["/fields/Microsoft.VSTS.Common.AcceptanceCriteria"] == CRITERIOS
    descricao = por_campo["/fields/System.Description"]
    assert descricao.startswith("<p>O app mostra ao cliente PJ")
    assert "Critérios de aceite" not in descricao
    assert item == ItemTrabalho("42", "https://dev.azure.com/banco/Credito%20PJ/_workitems/edit/42")


def test_publicar_atualiza_o_item_mais_antigo_sem_mexer_em_tags(requisito: Requisito) -> None:
    s = Servidor(ok({"workItems": [{"id": 7}, {"id": 9}]}), ok({"id": 7}))

    item = boards(s).publicar_requisito(requisito, "Credito PJ")

    patch = s.requisicoes[1]
    assert (patch.method, patch.url.path) == ("PATCH", "/banco/Credito PJ/_apis/wit/workitems/7")
    assert patch.headers["content-type"] == "application/json-patch+json"
    assert "/fields/System.Tags" not in {o["path"] for o in s.corpo(1)}
    assert item.ref_externa == "7"


def test_tipo_de_item_configuravel_e_token_entra(requisito: Requisito) -> None:
    s = Servidor(ok({"workItems": []}), ok({"id": 1}))

    boards(s, Portador(SecretStr("jwt-entra")), tipo_item="Product Backlog Item").publicar_requisito(
        requisito, "Credito PJ"
    )

    assert s.requisicoes[1].url.raw_path.startswith(
        b"/banco/Credito%20PJ/_apis/wit/workitems/$Product%20Backlog%20Item?"
    )
    assert all(q.headers["authorization"] == "Bearer jwt-entra" for q in s.requisicoes)


def test_busca_boards_por_wiql_e_leitura_em_lote_na_ordem_do_wiql() -> None:
    s = Servidor(
        ok({"workItems": [{"id": 9}, {"id": 3}]}),
        ok(
            {
                "value": [
                    {
                        "id": 3,
                        "fields": {
                            "System.Title": "Bureau",
                            "System.Description": "<div>Consulta <b>bureau</b></div>",
                        },
                    },
                    {
                        "id": 9,
                        "fields": {
                            "System.Title": "Limite PJ",
                            "System.Description": "<p>Limite &amp; rating</p>",
                        },
                    },
                ]
            }
        ),
    )

    resultados = boards(s).buscar("limite do bureau", 5)

    consulta = s.corpo(0)["query"]
    assert "[System.TeamProject] = @project" in consulta
    assert "[System.Title] CONTAINS WORDS 'limite'" in consulta
    assert "[System.Description] CONTAINS WORDS 'bureau'" in consulta
    assert s.requisicoes[0].url.params["$top"] == "5"
    lote = s.requisicoes[1]
    assert (lote.method, lote.url.path, lote.url.params["ids"]) == (
        "GET",
        "/banco/Credito PJ/_apis/wit/workitems",
        "9,3",
    )
    assert [r.ref for r in resultados] == ["9", "3"]
    assert resultados[0].titulo == "#9 Limite PJ"
    assert resultados[0].trecho == "Limite & rating"
    assert resultados[1].trecho == "Consulta bureau"


def test_wiki_cria_pagina_sem_if_match_quando_nao_existe() -> None:
    s = Servidor(
        ok({"message": "page not found"}, 404),
        ok(
            {
                "id": 31,
                "path": "/credito-pj/RF-0001",
                "remoteUrl": "https://dev.azure.com/banco/p/_wiki/wikis/w/31",
            },
            201,
        ),
    )

    pagina = wiki(s).publicar_pagina("credito-pj/RF-0001", "RF-0001 Limite", "# Limite")

    leitura, escrita = s.requisicoes
    assert (leitura.method, leitura.url.params["path"]) == ("GET", "/credito-pj/RF-0001")
    assert escrita.method == "PUT"
    assert escrita.url.path == "/banco/Credito PJ/_apis/wiki/wikis/Credito-PJ.wiki/pages"
    assert escrita.url.params["path"] == "/credito-pj/RF-0001"
    assert escrita.url.params["comment"] == "Estúdio de Requisitos: RF-0001 Limite"
    assert "if-match" not in escrita.headers
    assert s.corpo(1) == {"content": "# Limite"}
    assert pagina == PaginaWiki("31", "https://dev.azure.com/banco/p/_wiki/wikis/w/31")


def test_wiki_atualiza_com_if_match_do_etag_lido() -> None:
    s = Servidor(ok({"id": 31, "path": "/credito-pj/RF-0001"}, headers={"ETag": '"v7"'}), ok({"id": 31}))

    pagina = wiki(s).publicar_pagina("/credito-pj/RF-0001/", "RF-0001", "novo")

    assert s.requisicoes[1].headers["if-match"] == '"v7"'
    assert pagina.url == (
        "https://dev.azure.com/banco/Credito%20PJ/_wiki/wikis/Credito-PJ.wiki?pagePath=/credito-pj/RF-0001"
    )


def test_wiki_busca_na_search_api_do_almsearch() -> None:
    s = Servidor(
        ok(
            {
                "count": 1,
                "results": [
                    {
                        "fileName": "Politica-de-Credito.md",
                        "path": "/Normas/Politica-de-Credito.md",
                        "wiki": {"name": "Credito-PJ.wiki"},
                        "hits": [{"highlights": ["limite de <highlighthit>alçada</highlighthit> regional"]}],
                    }
                ],
            }
        )
    )

    resultados = wiki(s).buscar("alçada regional", 3)

    pedido = s.requisicoes[0]
    assert pedido.method == "POST"
    assert pedido.url.host == "almsearch.dev.azure.com"
    assert pedido.url.path == "/banco/Credito PJ/_apis/search/wikisearchresults"
    assert s.corpo(0) == {"searchText": "alçada OR regional", "$skip": 0, "$top": 3, "includeFacets": False}
    resultado = resultados[0]
    assert (resultado.titulo, resultado.ref) == ("Politica de Credito", "/Normas/Politica de Credito")
    assert resultado.trecho == "limite de alçada regional"
    assert resultado.url == (
        "https://dev.azure.com/banco/Credito%20PJ/_wiki/wikis/Credito-PJ.wiki?pagePath=/Normas/Politica%20de%20Credito"
    )
