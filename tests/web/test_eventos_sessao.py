"""Login e saída vão para a auditoria global; uma falha ao gravar o evento não derruba o login."""

from __future__ import annotations

import logging

from fastapi.testclient import TestClient

from estudio.connectors import ConfiguracaoConectores
from estudio.llm import ConfiguracaoLLM
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

from .conftest import Navegador, token


def test_login_e_saida_na_auditoria_global(nav: Navegador, app):
    nav.entrar("ana")
    r = nav.post("/sair", follow_redirects=False)
    assert r.status_code == 303

    eventos = app.state.estudio.auditoria_global().eventos()
    assert [(e.acao, e.usuario) for e in eventos] == [("auth.login", "ana"), ("auth.logout", "ana")]
    assert eventos[0].detalhes["papeis"] == ["analista"] and eventos[0].detalhes["sessao"]
    assert app.state.estudio.auditoria_global().verificar_integridade().ok


def test_falha_ao_gravar_evento_nao_derruba_login(tmp_path, caplog):
    def quebrado(acao, usuario, detalhes):
        raise OSError("disco cheio")

    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
        registrar_evento=quebrado,
    )
    cliente = TestClient(app)
    csrf = token(cliente.get("/entrar").text)
    with caplog.at_level(logging.ERROR, logger="estudio.web"):
        r = cliente.post("/entrar", data={"login": "bruno", "csrf": csrf}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/projetos")
    assert cliente.get("/projetos").status_code == 200
    assert "evento auth.login de bruno não foi gravado na auditoria" in caplog.text
