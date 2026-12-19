"""Controles de segurança da camada web."""

from __future__ import annotations

import base64
import json
import re
from importlib import import_module
from pkgutil import iter_modules

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from estudio.connectors import ConfiguracaoConectores
from estudio.llm import ConfiguracaoLLM
from estudio.web import rotas
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb, usuarios_dev
from estudio.web.seguranca import CSP

from .conftest import Navegador, token

CSP_PEDIDA = (
    "default-src 'self'",
    "script-src 'self'",
    "object-src 'none'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
)


@pytest.fixture
def projeto(nav: Navegador) -> str:
    nav.entrar("ana")
    r = nav.post("/projetos", {"nome": "Seguro", "segmento": "PF"}, follow_redirects=False)
    return r.headers["location"].rsplit("/", 1)[1]


@pytest.fixture
def entrevista(nav: Navegador, projeto: str) -> str:
    dados = {
        "titulo": "Teste",
        "area": "Cartões",
        "produto": "cartão",
        "segmento": "PF",
        "data": "2026-11-20",
    }
    r = nav.post(f"/projetos/{projeto}/entrevistas", dados, follow_redirects=False)
    return r.headers["location"].rsplit("/", 1)[1]


def test_cabecalhos_de_seguranca_em_paginas_estaticos_e_erros(nav: Navegador):
    for url in ("/entrar", "/static/css/estudio.css", "/nao-existe"):
        r = nav.get(url)
        assert r.headers["content-security-policy"] == CSP
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "same-origin"
        assert r.headers["x-frame-options"] == "DENY"
    assert all(d in CSP.split("; ") for d in CSP_PEDIDA)
    assert "'unsafe-inline'" not in CSP.split("script-src")[1].split(";")[0]
    assert nav.get("/entrar").headers["cache-control"] == "no-store"
    assert nav.get("/nao-existe").status_code == 404


def test_cookie_de_sessao_assinado_httponly_e_samesite_strict(app):
    cliente = TestClient(app)
    cookie = cliente.get("/entrar").headers["set-cookie"].lower()
    assert cookie.startswith("estudio_sessao=") and "httponly" in cookie and "samesite=strict" in cookie
    valor = cliente.cookies["estudio_sessao"]
    cliente.cookies.set("estudio_sessao", valor[:-4] + ("AAAA" if not valor.endswith("AAAA") else "BBBB"))
    assert cliente.get("/projetos", follow_redirects=False).headers["location"] == "/entrar"


def test_sem_login_vai_para_entrar(nav: Navegador):
    r = nav.get("/projetos", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/entrar")


def test_post_sem_csrf_ou_com_csrf_errado_e_recusado(nav: Navegador, projeto: str, app):
    antes = len(app.state.estudio.listar_projetos())
    for dados in (
        {"nome": "Sem token", "segmento": "PF"},
        {"nome": "Token errado", "segmento": "PF", "csrf": "x" * 43},
    ):
        r = nav.c.post("/projetos", data=dados)
        assert r.status_code == 403 and "Formulário expirado" in r.text and "Traceback" not in r.text
    assert len(app.state.estudio.listar_projetos()) == antes
    anonimo = TestClient(app)
    assert anonimo.post("/entrar", data={"login": "admin"}).status_code == 403
    assert (
        anonimo.post("/entrar", data={"login": "admin", "csrf": token(nav.get("/projetos").text)}).status_code
        == 403
    )


def test_acao_fora_de_hora_recebe_409_amigavel(nav: Navegador, projeto: str, entrevista: str):
    nav.entrar("carla")
    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/analisar")
    assert r.status_code == 409 and "Ação não permitida agora" in r.text and "Traceback" not in r.text


def test_extensao_proibida_e_recusada_sem_gravar(nav: Navegador, projeto: str, entrevista: str, app):
    ws = app.state.estudio.workspace(projeto)
    commits = len(ws.historico())
    arquivos = [
        ("arquivos", ("boa.txt", b"Ana: o sistema precisa avisar o gerente.", "text/plain")),
        ("arquivos", ("planilha.exe", b"MZ\x90\x00", "application/octet-stream")),
    ]
    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/transcricoes", files=arquivos)
    assert r.status_code == 400 and "Arquivo recusado" in r.text and "extensão não permitida" in r.text
    assert len(ws.historico()) == commits and ws.ler_entrevista(entrevista).transcricoes == []


def test_arquivo_acima_do_limite_e_recusado(nav: Navegador, projeto: str, entrevista: str, app):
    limite = app.state.estudio.limite_upload
    grande = [("arquivos", ("grande.txt", b"a" * (limite + 10), "text/plain"))]
    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/transcricoes", files=grande)
    assert r.status_code == 400 and "excede o limite" in r.text
    corpo = app.state.cfg_web.max_arquivos * limite + 2 * 1024 * 1024
    r = nav.c.post(
        f"/projetos/{projeto}/entrevistas/{entrevista}/transcricoes",
        content=b"x" * corpo,
        headers={"content-type": "multipart/form-data; boundary=x"},
    )
    assert r.status_code == 413 and r.headers["content-security-policy"] == CSP


def test_path_traversal_e_ids_invalidos_sao_recusados(nav: Navegador, projeto: str):
    for params in (
        {"caminho": "../../../../Windows/win.ini"},
        {"caminho": "../../pyproject.toml"},
        {"caminho": ".git/config"},
        {"caminho": "../pyproject.toml", "diff": "true"},
        {"caminho": "AGENTS.md", "rev": "--output=x"},
    ):
        r = nav.get(f"/projetos/{projeto}/arquivo", params=params)
        assert 400 <= r.status_code < 500, params
        assert "[project]" not in r.text and "[core]" not in r.text and "Traceback" not in r.text
    for url in (
        "/projetos/..%2F..%2Fsrc/requisitos",
        f"/projetos/{projeto}/requisitos/..%2F..%2Fprojeto",
        f"/projetos/{projeto}/requisitos/RF-1",
        f"/projetos/{projeto}/diagramas/XYZ-0001",
        f"/projetos/{projeto}/entrevistas/ENT-0001%2F..%2F..",
        "/static/../app.py",
        "/static/..%2Fapp.py",
    ):
        r = nav.get(url)
        assert 400 <= r.status_code < 500, url
        assert "def criar_app" not in r.text and "Traceback" not in r.text


def test_texto_do_usuario_sai_escapado(nav: Navegador):
    nav.entrar("ana")
    r = nav.post(
        "/projetos",
        {
            "nome": "<script>alert(1)</script> XSS",
            "segmento": "PF",
            "descricao": "<img src=x onerror=alert(2)>",
        },
    )
    assert r.status_code == 200
    assert "<script>alert(1)" not in r.text and "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    assert "<img src=x" not in r.text


def test_formulario_invalido_vira_400_com_campos(nav: Navegador, projeto: str):
    r = nav.post(f"/projetos/{projeto}/entrevistas", {"titulo": "x", "segmento": "ZZ", "data": "ontem"})
    assert r.status_code == 400 and "Dados inválidos" in r.text and "data" in r.text


def test_segredo_obrigatorio_fora_do_modo_dev(tmp_path, monkeypatch):
    monkeypatch.delenv("ESTUDIO_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError, match="ESTUDIO_SECRET_KEY é obrigatório"):
        ConfiguracaoWeb(_env_file=None, modo_dev=False)
    with pytest.raises(ValidationError, match="32 caracteres"):
        ConfiguracaoWeb(_env_file=None, modo_dev=False, secret_key="curta")
    cfg = ConfiguracaoWeb(_env_file=None, modo_dev=False, secret_key="k" * 40, dados=tmp_path)
    with pytest.raises(ConfiguracaoInvalida, match="Entra ID"):
        criar_app(
            cfg, llm=ConfiguracaoLLM(provedor="fake"), conectores=ConfiguracaoConectores(_env_file=None)
        )


def test_usuarios_dev_configuraveis(monkeypatch):
    usuarios = usuarios_dev("ana=Ana Souza, dora")
    assert {u.login: u.nome for u in usuarios.values()} == {"ana": "Ana Souza", "dora": "Dora"}
    monkeypatch.setattr("getpass.getuser", lambda: "Maria Silva")
    assert [(u.login, u.nome) for u in usuarios_dev("").values()] == [("maria-silva", "Maria Silva")]
    for ruim in ("Ana Maria=Ana", ","):
        with pytest.raises(ConfiguracaoInvalida):
            usuarios_dev(ruim)


def test_login_com_usuario_inexistente_e_recusado(nav: Navegador):
    tok = token(nav.get("/entrar").text)
    r = nav.c.post("/entrar", data={"login": "mallory", "csrf": tok})
    assert r.status_code == 400 and "Login inválido" in r.text
    assert nav.get("/projetos", follow_redirects=False).status_code == 303


def test_erro_de_configuracao_nao_ecoa_segredo():
    with pytest.raises(ValidationError) as erro:
        ConfiguracaoWeb(_env_file=None, modo_dev=False, secret_key="segredo-curto-xyz")
    assert "segredo-curto-xyz" not in str(erro.value)
    with pytest.raises(ValidationError) as erro:
        ConfiguracaoLLM(provedor="anthropic", api_key="sk-segredo-llm", timeout="lento")
    assert "sk-segredo-llm" not in str(erro.value)


ROTAS = [
    (m, r.path)
    for mod in iter_modules(rotas.__path__)
    for r in import_module(f"{rotas.__name__}.{mod.name}").router.routes
    for m in sorted(r.methods)
]
PUBLICAS = {
    ("GET", "/"),
    ("GET", "/entrar"),
    ("GET", "/auth/callback"),
    ("POST", "/entrar"),
    ("POST", "/sair"),
}
IDS = {
    "projeto_id": "seguro",
    "entrevista_id": "ENT-0001",
    "requisito_id": "RF-0001",
    "diagrama_id": "PRC-0001",
    "decisao_id": "DEC-0001",
    "verdade_id": "VRD-0001",
    "pergunta_id": "PRG-0001",
    "sha": "0" * 40,
    "tarefa_id": "0" * 32,
    "tipo": "fake",
    "numero": "1",
}


def test_toda_rota_exige_sessao_e_todo_post_exige_csrf(app):
    assert len(ROTAS) > 80
    for metodo, caminho in ROTAS:
        url = re.sub(r"\{(\w+)\}", lambda m: IDS[m[1]], caminho)
        c = TestClient(app)
        if metodo == "POST":
            assert c.post(url, follow_redirects=False).status_code == 403, url
        if (metodo, caminho) in PUBLICAS:
            continue
        c.get("/entrar")
        csrf = json.loads(base64.b64decode(c.cookies["estudio_sessao"].split(".")[0]))["csrf"]
        r = c.request(metodo, url, headers={"x-csrf-token": csrf}, follow_redirects=False)
        assert (r.status_code, r.headers.get("location")) == (303, "/entrar"), (metodo, url)
