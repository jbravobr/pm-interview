from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from estudio.connectors._http import Portador
from estudio.connectors.base import CausaErro, ErroConector
from estudio.connectors.databricks import (
    ConsultaDatabricks,
    DatabricksConector,
    SqlBloqueado,
    SqlSomenteLeitura,
    TabelaSql,
    espera_sql,
)

from .apoio import Servidor, cliente, ok

HOST = "https://adb-123.azuredatabricks.net"

PROPOSTAS = {
    "full_name": "main.credito.propostas",
    "comment": "Propostas de crédito PJ",
    "columns": [
        {"name": "alcada_aprovacao", "type_text": "string", "comment": "Alçada que decidiu a proposta"},
        {"name": "valor", "type_text": "decimal(18,2)"},
    ],
}
PARAMETROS = {"full_name": "main.credito.parametros", "comment": "Parâmetros de taxa", "columns": []}


def databricks(s: Servidor, **kw: Any) -> DatabricksConector:
    return DatabricksConector(cliente(s, Portador(SecretStr("dapi-x"))), HOST, **kw)


def _sucesso(colunas: list[str], linhas: list[list[str]], ident: str = "st-1") -> dict[str, object]:
    return {
        "statement_id": ident,
        "status": {"state": "SUCCEEDED"},
        "manifest": {"schema": {"columns": [{"name": c} for c in colunas]}, "truncated": False},
        "result": {"data_array": linhas},
    }


def test_unity_catalog_lista_por_catalogo_e_esquema_com_paginacao_e_filtra() -> None:
    s = Servidor(ok({"tables": [PARAMETROS], "next_page_token": "p2"}), ok({"tables": [PROPOSTAS]}))

    resultados = databricks(s, esquemas=["main.credito"]).buscar("Qual alçada decide?", 5)

    primeira, segunda = s.requisicoes
    assert (primeira.method, primeira.url.path) == ("GET", "/api/2.1/unity-catalog/tables")
    assert dict(primeira.url.params) == {
        "catalog_name": "main",
        "schema_name": "credito",
        "max_results": "100",
    }
    assert segunda.url.params["page_token"] == "p2"
    assert primeira.headers["authorization"] == "Bearer dapi-x"
    assert [r.ref for r in resultados] == ["main.credito.propostas"]
    assert "alcada_aprovacao (string): Alçada que decidiu a proposta" in resultados[0].trecho
    assert resultados[0].url == f"{HOST}/explore/data/main/credito/propostas"


@pytest.mark.parametrize(
    ("consulta", "esperado"),
    [
        ("propostas", ["main.credito.propostas"]),
        ("taxa", ["main.credito.parametros"]),
        ("valor", ["main.credito.propostas"]),
        ("decidiu", ["main.credito.propostas"]),
        ("garantia", []),
    ],
)
def test_filtro_por_nome_comentario_e_colunas(consulta: str, esperado: list[str]) -> None:
    s = Servidor(ok({"tables": [PROPOSTAS, PARAMETROS]}))

    assert [r.ref for r in databricks(s, esquemas=["main.credito"]).buscar(consulta, 5)] == esperado


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM crm.clientes_pj",
        "select count(*) from credito.propostas where status = 'APROVADA';",
        "WITH t AS (SELECT * FROM credito.propostas) SELECT status, count(*) FROM t GROUP BY status",
        "DESCRIBE TABLE credito.propostas",
        "SELECT 'drop table x; -- nada' AS texto",
        "SELECT `delete` FROM t",
    ],
)
def test_sql_somente_leitura_aceito(sql: str) -> None:
    assert SqlSomenteLeitura(sql).texto == sql


@pytest.mark.parametrize(
    "sql",
    [
        "select * from t; drop table t",
        "SELECT 1; SELECT 2",
        "DELETE FROM credito.propostas",
        "WITH x AS (SELECT 1) DELETE FROM credito.propostas",
        "WITH x AS (SELECT id FROM t) MERGE INTO t USING x ON t.id = x.id WHEN MATCHED THEN DELETE",
        "SELECT 1 -- comentário\n; DROP TABLE t",
        "SELECT 1 /* ; */",
        "/* SELECT */ DROP TABLE t",
        "--SELECT\nDROP TABLE t",
        "SELECT a FROM t /* nota */",
        "SELECT a FROM t -- nota",
        "INSERT INTO t SELECT * FROM s",
        "SELECT * INTO copia FROM t",
        "SELECT 'a\\' , ' ; DROP TABLE t ; --'",
        "SELECT 'sem fim",
        "CREATE TABLE x AS SELECT 1",
        "OPTIMIZE t",
        "SHOW TABLES",
        "SET spark.sql.ansi.enabled = false",
        "(SELECT 1)",
        "",
    ],
)
def test_sql_que_nao_e_somente_leitura_e_bloqueado(sql: str) -> None:
    with pytest.raises(SqlBloqueado):
        SqlSomenteLeitura(sql)


def test_consulta_configurada_com_escrita_falha_na_validacao() -> None:
    with pytest.raises(ValidationError, match="DELETE"):
        ConsultaDatabricks(sql="WITH x AS (SELECT 1) DELETE FROM t")


def test_executa_statement_com_wait_timeout_e_polling() -> None:
    esperas: list[float] = []
    s = Servidor(
        ok({"statement_id": "st-1", "status": {"state": "PENDING"}}),
        ok({"statement_id": "st-1", "status": {"state": "RUNNING"}}),
        ok(_sucesso(["mes", "qtd"], [["2026-10", "120"], ["2026-09", "98"]])),
    )

    tabela = databricks(s, warehouse_id="wh-1", dormir=esperas.append).executar(
        SqlSomenteLeitura("SELECT mes, qtd FROM x")
    )

    envio = s.requisicoes[0]
    assert (envio.method, envio.url.path) == ("POST", "/api/2.0/sql/statements")
    corpo = s.corpo(0)
    assert corpo["warehouse_id"] == "wh-1"
    assert corpo["statement"] == "SELECT mes, qtd FROM x"
    assert (corpo["wait_timeout"], corpo["on_wait_timeout"]) == ("25s", "CONTINUE")
    assert (corpo["disposition"], corpo["format"]) == ("INLINE", "JSON_ARRAY")
    assert [q.url.path for q in s.requisicoes[1:]] == ["/api/2.0/sql/statements/st-1"] * 2
    assert esperas == [2.0, 2.0]
    assert tabela == TabelaSql(("mes", "qtd"), (("2026-10", "120"), ("2026-09", "98")), False)


def test_statement_com_falha_vira_resposta_invalida() -> None:
    s = Servidor(
        ok({"statement_id": "st-2", "status": {"state": "FAILED", "error": {"message": "TABLE_NOT_FOUND"}}})
    )

    with pytest.raises(ErroConector, match="TABLE_NOT_FOUND") as erro:
        databricks(s, warehouse_id="wh").executar(SqlSomenteLeitura("SELECT 1"))

    assert erro.value.causa is CausaErro.RESPOSTA_INVALIDA


def test_statement_que_excede_o_tempo_e_cancelado() -> None:
    s = Servidor(
        ok({"statement_id": "st-3", "status": {"state": "PENDING"}}),
        ok({"statement_id": "st-3", "status": {"state": "RUNNING"}}),
        ok({"statement_id": "st-3", "status": {"state": "RUNNING"}}),
        ok({}),
    )

    esperas: list[float] = []

    with pytest.raises(ErroConector) as erro:
        databricks(s, warehouse_id="wh", tempo_max_s=4, intervalo_s=2, dormir=esperas.append).executar(
            SqlSomenteLeitura("SELECT 1")
        )

    assert erro.value.causa is CausaErro.INDISPONIVEL
    assert esperas == [2, 2]
    cancelamento = s.requisicoes[-1]
    assert (cancelamento.method, cancelamento.url.path) == ("POST", "/api/2.0/sql/statements/st-3/cancel")


def test_busca_executa_consulta_configurada_que_cobre_a_pergunta() -> None:
    consultas = {
        "propostas_pj_por_mes": ConsultaDatabricks(
            descricao="Quantidade de propostas de crédito PJ por mês", sql="SELECT mes, qtd FROM v"
        )
    }
    s = Servidor(ok(_sucesso(["mes", "qtd"], [["2026-10", "120"]])))

    resultados = databricks(s, warehouse_id="wh", consultas=consultas).buscar(
        "Quantas propostas de crédito PJ por mês?", 3
    )

    assert s.corpo(0)["statement"] == "SELECT mes, qtd FROM v"
    assert resultados[0].ref == "consulta:propostas_pj_por_mes"
    assert resultados[0].trecho == "mes | qtd\n2026-10 | 120"


def test_busca_nao_executa_consulta_que_casa_pouco() -> None:
    consultas = {"propostas_pj_por_mes": ConsultaDatabricks(descricao="Propostas por mês", sql="SELECT 1")}
    s = Servidor()

    assert (
        databricks(s, warehouse_id="wh", consultas=consultas).buscar("alçada do comitê para propostas", 3)
        == []
    )
    assert s.requisicoes == []


def test_esquema_sem_catalogo_e_recusado() -> None:
    with pytest.raises(ValueError, match="catalogo.esquema"):
        databricks(Servidor(), esquemas=["credito"])


@pytest.mark.parametrize(("timeout_http_s", "esperado"), [(30, 25), (10, 5), (9.9, 0), (3, 0), (120, 50)])
def test_wait_timeout_termina_antes_do_timeout_http(timeout_http_s: float, esperado: int) -> None:
    assert espera_sql(timeout_http_s) == esperado


def test_tabela_com_muitas_colunas_chega_inteira_sem_corte() -> None:
    colunas = [
        {"name": f"campo_{i:02d}", "type_text": "string", "comment": f"Comentário da coluna {i}"}
        for i in range(30)
    ]
    colunas.append({"name": "rating_ultimo", "type_text": "string", "comment": "Rating que sobe a alçada"})
    tabela = {"full_name": "main.credito.alcadas", "comment": "Alçadas de crédito", "columns": colunas}
    s = Servidor(ok({"tables": [tabela]}))

    (resultado,) = databricks(s, esquemas=["main.credito"]).buscar("alçada de crédito", 5)

    assert "rating_ultimo (string): Rating que sobe a alçada" in resultado.trecho
    assert "…" not in resultado.trecho
