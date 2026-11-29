from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from estudio.connectors._http import Autenticacao, ClienteHttp
from estudio.connectors.azure_devops import AzureBoardsConector, AzureWikiConector
from estudio.connectors.config import ConfiguracaoConectores
from estudio.connectors.confluence import ConfluenceConector
from estudio.connectors.databricks import DatabricksConector, SqlSomenteLeitura
from estudio.connectors.fake import FonteFake, RastreadorFake, WikiFake
from estudio.connectors.jira import JiraConector
from estudio.connectors.registry import ConfiguracaoInvalida, montar_conectores

from .apoio import Servidor, basic, cliente, ok

HOST = "https://adb-123.azuredatabricks.net"


def cfg(**valores: Any) -> ConfiguracaoConectores:
    return ConfiguracaoConectores(_env_file=None, **valores)


def via(s: Servidor) -> Callable[[str, Autenticacao], ClienteHttp]:
    def fabrica(nome: str, auth: Autenticacao) -> ClienteHttp:
        return cliente(s, auth, nome=nome)

    return fabrica


def test_padrao_e_tudo_fake() -> None:
    conectores = montar_conectores(cfg())

    assert isinstance(conectores.rastreador, RastreadorFake)
    assert isinstance(conectores.wiki, WikiFake)
    assert len(conectores.fontes) == 1 and isinstance(conectores.fontes[0], FonteFake)


def test_le_variaveis_estudio_e_monta_conectores_reais(monkeypatch: pytest.MonkeyPatch) -> None:
    variaveis = {
        "ESTUDIO_RASTREADOR": "azure_boards",
        "ESTUDIO_WIKI": "confluence",
        "ESTUDIO_FONTES": "confluence, databricks,jira,azure_wiki",
        "ESTUDIO_JIRA_URL": "https://banco.atlassian.net",
        "ESTUDIO_JIRA_EMAIL": "ana@banco.com",
        "ESTUDIO_JIRA_TOKEN": "segredo-jira",
        "ESTUDIO_JIRA_PROJETOS_BUSCA": "CRED,CART",
        "ESTUDIO_CONFLUENCE_URL": "https://banco.atlassian.net",
        "ESTUDIO_CONFLUENCE_EMAIL": "ana@banco.com",
        "ESTUDIO_CONFLUENCE_TOKEN": "segredo-confluence",
        "ESTUDIO_CONFLUENCE_ESPACO": "REQ",
        "ESTUDIO_AZDO_ORGANIZACAO": "banco",
        "ESTUDIO_AZDO_PROJETO": "Credito PJ",
        "ESTUDIO_AZDO_PAT": "segredo-ado",
        "ESTUDIO_AZDO_WIKI": "Credito-PJ.wiki",
        "ESTUDIO_AZDO_TIPO_ITEM": "Product Backlog Item",
        "ESTUDIO_DATABRICKS_HOST": HOST,
        "ESTUDIO_DATABRICKS_TOKEN": "segredo-dbx",
        "ESTUDIO_DATABRICKS_ESQUEMAS": "main.crm,main.credito",
        "ESTUDIO_DATABRICKS_WAREHOUSE_ID": "wh-1",
        "ESTUDIO_DATABRICKS_CONSULTAS": '{"propostas_por_mes": {"descricao": "Propostas por mês", "sql": "SELECT 1"}}',
    }
    for nome, valor in variaveis.items():
        monkeypatch.setenv(nome, valor)

    config = ConfiguracaoConectores(_env_file=None)
    conectores = montar_conectores(config)

    assert config.fontes == ["confluence", "databricks", "jira", "azure_wiki"]
    assert config.jira.projetos_busca == ["CRED", "CART"]
    assert config.azdo.tipo_item == "Product Backlog Item"
    assert config.databricks.esquemas == ["main.crm", "main.credito"]
    assert config.databricks.consultas["propostas_por_mes"].sql == SqlSomenteLeitura("SELECT 1")
    assert not any(segredo in repr(config) for segredo in ("segredo-jira", "segredo-ado", "segredo-dbx"))
    assert isinstance(conectores.rastreador, AzureBoardsConector)
    assert isinstance(conectores.wiki, ConfluenceConector)
    assert [type(f) for f in conectores.fontes] == [
        ConfluenceConector,
        DatabricksConector,
        JiraConector,
        AzureWikiConector,
    ]


def test_sql_de_escrita_na_configuracao_falha_na_carga(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTUDIO_DATABRICKS_CONSULTAS", '{"x": {"sql": "SELECT 1; DROP TABLE t"}}')

    with pytest.raises(ValidationError, match="mais de um comando"):
        ConfiguracaoConectores(_env_file=None)


def test_nome_desconhecido_lista_as_opcoes() -> None:
    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_RASTREADOR='trello'.*azure_boards, fake, jira"):
        montar_conectores(cfg(rastreador="trello"))


def test_variaveis_obrigatorias_ausentes_sao_listadas() -> None:
    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_JIRA_URL, ESTUDIO_JIRA_TOKEN"):
        montar_conectores(cfg(rastreador="jira"))


def test_wiki_confluence_exige_espaco() -> None:
    confluence = {"url": "https://banco.atlassian.net", "email": "a@b.c", "token": "t"}

    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_CONFLUENCE_ESPACO"):
        montar_conectores(cfg(wiki="confluence", confluence=confluence))


def test_azure_devops_exige_pat_ou_token_entra() -> None:
    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_AZDO_PAT ou ESTUDIO_AZDO_TOKEN_ENTRA"):
        montar_conectores(cfg(rastreador="azure_boards", azdo={"organizacao": "banco", "projeto": "p"}))


def test_jira_cloud_usa_basic_com_email_e_token() -> None:
    s = Servidor(ok({"issues": []}))
    jira = {"url": "https://banco.atlassian.net", "email": "ana@banco.com", "token": "tk"}

    montar_conectores(cfg(fontes="jira", jira=jira), fabrica_http=via(s)).fontes[0].buscar("limite", 1)

    assert s.requisicoes[0].url.path == "/rest/api/3/search/jql"
    assert s.requisicoes[0].headers["authorization"] == basic("ana@banco.com", "tk")


def test_jira_datacenter_usa_pat_bearer() -> None:
    s = Servidor(ok({"issues": []}))
    jira = {"url": "https://jira.banco.local", "implantacao": "datacenter", "token": "pat-dc"}

    montar_conectores(cfg(fontes="jira", jira=jira), fabrica_http=via(s)).fontes[0].buscar("limite", 1)

    assert s.requisicoes[0].url.path == "/rest/api/2/search"
    assert s.requisicoes[0].headers["authorization"] == "Bearer pat-dc"


def test_databricks_oauth_m2m_busca_token_e_usa_bearer() -> None:
    s = Servidor(ok({"access_token": "oauth-tk", "expires_in": 3600}), ok({"tables": []}))
    databricks = {"host": HOST, "client_id": "sp-id", "client_secret": "sp-secret", "esquemas": "main.crm"}

    montar_conectores(cfg(fontes="databricks", databricks=databricks), fabrica_http=via(s)).fontes[0].buscar(
        "clientes", 3
    )

    token, listagem = s.requisicoes
    assert (token.method, token.url.path) == ("POST", "/oidc/v1/token")
    assert token.headers["authorization"] == basic("sp-id", "sp-secret")
    assert listagem.headers["authorization"] == "Bearer oauth-tk"


def test_databricks_com_consultas_exige_warehouse() -> None:
    databricks = {"host": HOST, "token": "t", "consultas": {"x": {"sql": "SELECT 1"}}}

    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_DATABRICKS_WAREHOUSE_ID"):
        montar_conectores(cfg(fontes="databricks", databricks=databricks))
