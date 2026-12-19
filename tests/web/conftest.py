from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from estudio.connectors import ConfiguracaoConectores
from estudio.llm import ConfiguracaoLLM
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"
_CSRF = re.compile(r'name="csrf" value="([^"]+)"')


class Navegador:
    """Cliente que guarda a sessão e manda o token CSRF da página, como o navegador faria."""

    def __init__(self, cliente: TestClient):
        self.c = cliente
        self.token = ""

    def entrar(self, login: str) -> None:
        self.c.cookies.clear()
        self.token = token(self.c.get("/entrar").text)
        r = self.c.post("/entrar", data={"login": login, "csrf": self.token}, follow_redirects=False)
        assert r.status_code == 303, r.text
        self.token = token(self.c.get("/projetos").text)

    def get(self, url: str, **kw):
        return self.c.get(url, **kw)

    def post(self, url: str, data: dict | None = None, files=None, **kw):
        return self.c.post(url, data={"csrf": self.token, **(data or {})}, files=files, **kw)


def token(html: str) -> str:
    m = _CSRF.search(html)
    assert m, "página sem token CSRF"
    return m.group(1)


@pytest.fixture(autouse=True)
def _pessoas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "ESTUDIO_USUARIOS_DEV", "ana=Ana Souza,bruno=Bruno Lima,carla=Carla Dias,admin=Administração"
    )


@pytest.fixture
def app(tmp_path):
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True)
    return criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )


@pytest.fixture
def nav(app) -> Navegador:
    return Navegador(TestClient(app))
