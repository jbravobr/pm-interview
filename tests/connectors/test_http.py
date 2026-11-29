from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr

from estudio.connectors._http import Basica, ClientCredentials
from estudio.connectors.base import CausaErro, ErroConector

from .apoio import Servidor, basic, cliente, ok

URL = "https://api.exemplo.com/recurso"


def test_repete_429_respeitando_retry_after_em_segundos() -> None:
    esperas: list[float] = []
    s = Servidor(ok({"erro": "lento"}, 429, {"Retry-After": "2"}), ok({"x": 1}))

    r = cliente(s, esperas=esperas).requisitar("GET", URL)

    assert r.corpo == {"x": 1}
    assert esperas == [2.0]
    assert len(s.requisicoes) == 2


def test_retry_after_em_data_http() -> None:
    esperas: list[float] = []
    quando = format_datetime(datetime.now(UTC) + timedelta(seconds=3), usegmt=True)
    s = Servidor(ok(None, 429, {"Retry-After": quando}), ok({"x": 1}))

    cliente(s, esperas=esperas).requisitar("GET", URL)

    assert len(esperas) == 1 and 1.0 <= esperas[0] <= 3.0


def test_post_repete_429_porque_o_servidor_nao_processou() -> None:
    s = Servidor(ok(None, 429, {"Retry-After": "1"}), ok({"id": 1}, 201))

    r = cliente(s).requisitar("POST", URL, json={"a": 1})

    assert r.status == 201
    assert [q.method for q in s.requisicoes] == ["POST", "POST"]


def test_5xx_em_get_usa_backoff_exponencial() -> None:
    esperas: list[float] = []
    s = Servidor(ok(None, 503), ok(None, 502), ok({"x": 1}))

    cliente(s, esperas=esperas).requisitar("GET", URL)

    assert esperas == [0.5, 1.0]


def test_post_nao_idempotente_nao_repete_5xx() -> None:
    s = Servidor(ok({"message": "gateway"}, 502))

    with pytest.raises(ErroConector) as erro:
        cliente(s).requisitar("POST", URL, json={})

    assert erro.value.causa is CausaErro.INDISPONIVEL
    assert len(s.requisicoes) == 1


def test_post_marcado_idempotente_repete_5xx() -> None:
    s = Servidor(ok(None, 500), ok({"ok": True}))

    r = cliente(s).requisitar("POST", URL, json={}, idempotente=True)

    assert r.corpo == {"ok": True}


def test_429_esgotado_vira_limite_taxa() -> None:
    s = Servidor(ok(None, 429), ok(None, 429))

    with pytest.raises(ErroConector) as erro:
        cliente(s, tentativas=2).requisitar("GET", URL)

    assert erro.value.causa is CausaErro.LIMITE_TAXA
    assert erro.value.status == 429


def test_retry_after_acima_do_teto_desiste_sem_esperar() -> None:
    esperas: list[float] = []
    s = Servidor(ok(None, 429, {"Retry-After": "600"}))

    with pytest.raises(ErroConector) as erro:
        cliente(s, esperas=esperas).requisitar("GET", URL)

    assert erro.value.causa is CausaErro.LIMITE_TAXA
    assert esperas == []


@pytest.mark.parametrize(
    ("status", "causa"),
    [
        (203, CausaErro.AUTENTICACAO),
        (401, CausaErro.AUTENTICACAO),
        (403, CausaErro.AUTENTICACAO),
        (404, CausaErro.NAO_ENCONTRADO),
        (400, CausaErro.RESPOSTA_INVALIDA),
        (409, CausaErro.RESPOSTA_INVALIDA),
        (500, CausaErro.INDISPONIVEL),
        (503, CausaErro.INDISPONIVEL),
    ],
)
def test_mapeia_status_http_para_causa(status: int, causa: CausaErro) -> None:
    s = Servidor(ok({"message": "detalhe do servidor"}, status))

    with pytest.raises(ErroConector) as erro:
        cliente(s, tentativas=1).requisitar("GET", URL)

    assert erro.value.causa is causa
    assert erro.value.status == status
    assert "detalhe do servidor" in erro.value.mensagem


def test_timeout_vira_indisponivel_sem_vazar_httpx() -> None:
    def estoura(requisicao: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento", request=requisicao)

    s = Servidor(estoura, estoura)

    with pytest.raises(ErroConector) as erro:
        cliente(s, tentativas=2).requisitar("GET", URL)

    assert erro.value.causa is CausaErro.INDISPONIVEL
    assert erro.value.__cause__ is None and erro.value.__suppress_context__
    assert len(s.requisicoes) == 2


def test_corpo_que_nao_e_json_vira_resposta_invalida() -> None:
    s = Servidor(httpx.Response(200, text="<html>login</html>"))

    with pytest.raises(ErroConector) as erro:
        cliente(s).requisitar("GET", URL)

    assert erro.value.causa is CausaErro.RESPOSTA_INVALIDA


def test_segredo_nunca_aparece_em_log_nem_em_erro(caplog: pytest.LogCaptureFixture) -> None:
    segredo = "SEGREDO-123"
    s = Servidor(ok(None, 503), ok({"message": "não autorizado"}, 401))
    http = cliente(s, Basica("ana@banco.com", SecretStr(segredo)), tentativas=2)

    with caplog.at_level(logging.DEBUG), pytest.raises(ErroConector) as erro:
        http.requisitar("GET", f"{URL}?cpf=12345678900")

    assert s.requisicoes[0].headers["authorization"] == basic("ana@banco.com", segredo)
    texto = caplog.text + str(erro.value)
    assert "nova tentativa" in caplog.text
    assert segredo not in texto
    assert basic("ana@banco.com", segredo).split()[1] not in texto
    nossos = " ".join(r.getMessage() for r in caplog.records if r.name == "estudio.connectors")
    assert "12345678900" not in nossos + str(erro.value)


def test_pat_azure_devops_usa_basic_com_usuario_vazio() -> None:
    assert Basica("", SecretStr("pat")).cabecalhos() == {"Authorization": basic("", "pat")}


def test_client_credentials_pede_token_e_reusa_ate_expirar() -> None:
    agora = [0.0]
    s = Servidor(
        ok({"access_token": "t1", "expires_in": 3600}),
        ok({"access_token": "t2", "expires_in": 3600}),
    )
    oauth = ClientCredentials(
        cliente(s, Basica("sp-id", SecretStr("sp-secret"))),
        "https://adb.exemplo/oidc/v1/token",
        "all-apis",
        relogio=lambda: agora[0],
    )

    assert oauth.cabecalhos() == {"Authorization": "Bearer t1"}
    assert oauth.cabecalhos() == {"Authorization": "Bearer t1"}
    agora[0] = 3600 - 59
    assert oauth.cabecalhos() == {"Authorization": "Bearer t2"}

    pedido = s.requisicoes[0]
    assert pedido.method == "POST" and pedido.url.path == "/oidc/v1/token"
    assert pedido.headers["authorization"] == basic("sp-id", "sp-secret")
    assert parse_qs(pedido.content.decode()) == {"grant_type": ["client_credentials"], "scope": ["all-apis"]}
    assert len(s.requisicoes) == 2
