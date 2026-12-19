"""Jornada de setup: na estação do usuário, a primeira coisa é escolher o modelo de linguagem. Sem a escolha, o painel
leva ao setup e o Estúdio recusa criar projeto."""

from __future__ import annotations

import os

import pytest

from estudio.config import DESCRITORES_LLM, ConfiguracaoStore
from estudio.diagrams import renderizar
from estudio.domain.models import Segmento, Usuario
from estudio.llm import ConfiguracaoLLM
from estudio.servicos import Estudio, LLMNaoEscolhido
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

from .conftest import Navegador

ADMIN = Usuario(login="admin", nome="Administração")
SETUP = "Conecte o modelo de linguagem"


@pytest.fixture(autouse=True)
def _sem_variaveis_estudio(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in list(os.environ):
        if nome.upper().startswith("ESTUDIO_"):
            monkeypatch.delenv(nome)


@pytest.fixture
def app(tmp_path):
    store = ConfiguracaoStore(tmp_path, env_file=None)
    estudio = Estudio(
        tmp_path,
        store.montar_llm(),
        renderizar,
        store.montar_conectores(),
        dominio="bancario",
        configuracao=store,
    )
    return criar_app(
        ConfiguracaoWeb(
            _env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="ana=Ana Souza,admin=Administração"
        ),
        estudio=estudio,
    )


@pytest.fixture
def admin(nav: Navegador) -> Navegador:
    nav.entrar("admin")
    return nav


def _criar(estudio: Estudio):
    return estudio.criar_projeto(
        ADMIN, nome="Crédito PJ", descricao="Renovação", segmento=Segmento("PJ"), produtos=["capital de giro"]
    )


def test_sem_provedor_escolhido_o_painel_leva_ao_setup_e_nao_cria_projeto(app, admin):
    painel = admin.get("/projetos").text

    assert SETUP in painel
    assert 'href="/configuracoes/llm"' in painel
    assert 'id="novo-projeto"' not in painel
    with pytest.raises(LLMNaoEscolhido):
        _criar(app.state.estudio)


def test_depois_de_escolher_o_provedor_a_jornada_segue(app, admin):
    app.state.estudio.configuracao.ativar_llm(ADMIN, "fake")

    painel = admin.get("/projetos").text

    assert SETUP not in painel
    assert 'id="novo-projeto"' in painel
    assert _criar(app.state.estudio).nome == "Crédito PJ"


def test_provedor_pela_variavel_de_ambiente_conta_como_escolhido(app, monkeypatch):
    monkeypatch.setenv("ESTUDIO_LLM_PROVEDOR", "fake")

    assert app.state.estudio.configuracao.llm_escolhido()


def test_cartao_openai_oferece_chave_de_api_ou_usuario_e_senha():
    d = DESCRITORES_LLM["openai_compat"]

    assert d.campo("auth").opcoes == ["bearer", "basic"]
    assert d.campo("auth").padrao == "bearer"
    assert d.campo("usuario").tipo == "texto"
    assert d.campo("api_key").tipo == "segredo"


def test_senha_do_basic_fica_cifrada_no_arquivo(app):
    store: ConfiguracaoStore = app.state.estudio.configuracao
    store.salvar_perfil_llm(
        ADMIN,
        "openai_compat",
        campos={"base_url": "https://gateway.banco/v1", "modelo": "gpt-x", "auth": "basic", "usuario": "svc"},
        segredos={"api_key": "S3NHA-NAO-PODE-VAZAR"},
    )

    assert "S3NHA-NAO-PODE-VAZAR" not in store.arquivo.read_text(encoding="utf-8")


def test_llm_passado_ao_montar_o_estudio_conta_como_escolhido(tmp_path):
    estudio = Estudio.configurado(
        tmp_path, renderizar, dominio="bancario", llm=ConfiguracaoLLM(_env_file=None, provedor="fake")
    )

    assert estudio.llm_escolhido
    assert _criar(estudio).nome == "Crédito PJ"


def test_sem_escolha_o_provedor_padrao_tambem_tem_o_botao_de_usar(app, admin):
    padrao = app.state.estudio.configuracao.visao().llm_ativo

    tela = admin.get("/configuracoes/llm").text

    assert f'action="/configuracoes/llm/{padrao}/ativar"' in tela
