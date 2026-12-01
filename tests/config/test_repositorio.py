"""Repositório dos workspaces: modelo de URL validado na fronteira, credencial no cofre e auditoria da mudança."""

import base64
import json
import logging
import subprocess

import pytest
from core.servidor_git import servidor_fixo, servidor_git
from pydantic import SecretStr

from estudio.config import ConfiguracaoNegada, ErroConfiguracao
from estudio.config.repositorio import Repositorio, TrocarCredencial

from .conftest import ADMIN, AREA

AZURE = "https://dev.azure.com/minha-org/requisitos/_git/{projeto}"
TOKEN = "pat-do-azure-0a1b2c3d"


def _token(texto: str = TOKEN) -> TrocarCredencial:
    return TrocarCredencial(SecretStr(texto))


def _salvar(store, **kw):
    dados = {"provedor": "azure_repos", "modelo_url": AZURE, "push_no_aceite": True, **kw}
    return store.salvar_repositorio(ADMIN, **dados)


@pytest.mark.parametrize(
    ("modelo", "trecho"),
    [
        ("", "é obrigatório"),
        ("http://dev.azure.com/org/p/_git/{projeto}", "https://"),
        ("ftp://dev.azure.com/org/{projeto}", "https://"),
        ("file:///c:/repos/{projeto}", "https://"),
        ("https://usuario:senha@dev.azure.com/org/p/_git/{projeto}", "usuario:senha@"),
        ("https://usuario@dev.azure.com/org/p/_git/{projeto}", "usuario:senha@"),
        ("https://dev.azure.com/org/p/_git/repositorio", "{projeto}"),
        ("https://{projeto}.exemplo.com/repo.git", "nome do servidor"),
        ("https://dev.azure.com/org/{outro}/{projeto}", "só aceita {projeto}"),
        ("https://dev.azure.com/org/p/_git/{projeto}?ref=x", "?"),
        ("https://dev.azure.com/org/p/_git/{projeto} x", "espaços"),
        ("https:///org/{projeto}", "nome do servidor"),
        ("https://dev.azure.com/" + "a" * 300 + "/{projeto}", "300 caracteres"),
    ],
)
def test_modelo_de_url_invalido_e_recusado_e_nada_muda(store, modelo, trecho):
    _salvar(store, credencial=_token())
    antes = store.arquivo.read_bytes()

    with pytest.raises(ErroConfiguracao) as recusa:
        _salvar(store, modelo_url=modelo)

    assert trecho in str(recusa.value) and recusa.value.campo == "modelo_url"
    assert store.arquivo.read_bytes() == antes


@pytest.mark.parametrize(
    "modelo",
    [
        AZURE,
        "https://github.com/minha-org/{projeto}.git",
        "http://127.0.0.1:8080/{projeto}.git",
        "http://localhost/{projeto}",
    ],
)
def test_modelo_de_url_valido_monta_o_origin_de_cada_projeto(store, modelo):
    _salvar(store, modelo_url=f"  {modelo} ")

    assert store.repositorio().url("credito-pj") == modelo.replace("{projeto}", "credito-pj")


def test_credencial_fica_cifrada_e_nunca_volta_a_tela(store):
    _salvar(store, credencial=_token())

    visao = store.visao_repositorio()
    assert visao.credencial_definida is True
    assert TOKEN not in visao.model_dump_json()
    assert TOKEN not in store.arquivo.read_text(encoding="utf-8")
    assert store.repositorio().credencial.token.get_secret_value() == TOKEN

    _salvar(store)
    assert store.repositorio().credencial.token.get_secret_value() == TOKEN, "sem credencial nova, mantém"

    _salvar(store, credencial="remover")
    assert store.repositorio().credencial is None and store.visao_repositorio().credencial_definida is False


@pytest.mark.parametrize(
    ("provedor", "usuario", "esperado"),
    [
        ("azure_repos", "", f"Basic {base64.b64encode(f':{TOKEN}'.encode()).decode()}"),
        ("github", "maria-dev", f"Basic {base64.b64encode(f'maria-dev:{TOKEN}'.encode()).decode()}"),
        ("gitlab", "", f"Basic {base64.b64encode(f'oauth2:{TOKEN}'.encode()).decode()}"),
        ("generico", "svc-estudio", f"Basic {base64.b64encode(f'svc-estudio:{TOKEN}'.encode()).decode()}"),
        ("generico", "", f"Bearer {TOKEN}"),
    ],
)
def test_formato_do_header_segue_o_provedor(store, provedor, usuario, esperado):
    _salvar(store, provedor=provedor, usuario_git=usuario, credencial=_token())

    assert store.repositorio().credencial.cabecalho() == f"Authorization: {esperado}"


def test_provedor_nenhum_nao_gerencia_o_origin_e_guarda_o_push_no_aceite(store):
    assert store.repositorio() == Repositorio()

    _salvar(store, credencial=_token(), push_no_aceite=False)
    _salvar(store, provedor="nenhum", modelo_url="", push_no_aceite=False)

    r = store.repositorio()
    assert (r.provedor, r.url("credito-pj"), r.push_no_aceite) == ("nenhum", None, False)


def test_mudanca_vira_evento_com_antes_e_depois_sem_a_credencial(store):
    _salvar(store, credencial=_token())
    _salvar(
        store,
        provedor="github",
        modelo_url="https://github.com/org/{projeto}.git",
        usuario_git="maria-dev",
        push_no_aceite=False,
    )

    primeiro, segundo = [
        e for e in store.auditoria.consultar(acao="config.alterar") if e.alvo == "repositorio"
    ]
    assert primeiro.usuario == "admin"
    assert primeiro.detalhes["antes"] == {
        "provedor": "nenhum",
        "modelo_url": "",
        "usuario": "",
        "credencial": False,
        "push_no_aceite": True,
    }
    assert primeiro.detalhes["depois"]["credencial"] is True and primeiro.detalhes["credencial"] == "trocada"
    assert segundo.detalhes["antes"]["provedor"] == "azure_repos"
    assert segundo.detalhes["depois"] == {
        "provedor": "github",
        "modelo_url": "https://github.com/org/{projeto}.git",
        "usuario": "maria-dev",
        "credencial": False,
        "push_no_aceite": False,
    }
    assert segundo.detalhes["credencial"] == "descartada"
    assert TOKEN not in json.dumps([primeiro.detalhes, segundo.detalhes])


def test_so_admin_muda_o_repositorio(store):
    with pytest.raises(ConfiguracaoNegada):
        store.salvar_repositorio(AREA, provedor="azure_repos", modelo_url=AZURE, push_no_aceite=True)


def test_github_pede_o_usuario_dono_do_token(store):
    with pytest.raises(ErroConfiguracao) as recusa:
        _salvar(
            store, provedor="github", modelo_url="https://github.com/org/{projeto}.git", credencial=_token()
        )

    assert recusa.value.campo == "usuario_git" and "usuário do GitHub" in str(recusa.value)


def test_usuario_do_outro_servidor_sem_dois_pontos(store):
    with pytest.raises(ErroConfiguracao) as recusa:
        _salvar(store, provedor="generico", usuario_git="svc:x", credencial=_token())
    assert recusa.value.campo == "usuario_git"


# ---------- botão Testar: git ls-remote na URL de um projeto ----------

BASIC = "Basic " + base64.b64encode(f":{TOKEN}".encode()).decode()


@pytest.fixture
def git_local(tmp_path):
    with servidor_git(tmp_path / "servidor", BASIC) as srv:
        yield srv


def _apontar(store, srv, token=TOKEN):
    _salvar(store, modelo_url=srv.url("{projeto}.git"), credencial=_token(token))


def test_teste_acessa_o_repositorio_do_projeto(store, git_local, tmp_path):
    vazio = git_local.criar("credito-pj.git")
    _apontar(store, git_local)

    r = store.testar_repositorio(ADMIN, "credito-pj")

    assert r.ok is True and git_local.url("credito-pj.git") in r.mensagem and "vazio" in r.mensagem
    subprocess.run(["git", "init", "-q", str(tmp_path / "local")], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path / "local"), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
         "--allow-empty", "-m", "x"],
        check=True,
    )  # fmt: skip
    subprocess.run(["git", "-C", str(tmp_path / "local"), "push", "-q", str(vazio), "HEAD:main"], check=True)
    assert "1 ramo ou tag" in store.testar_repositorio(ADMIN, "credito-pj").mensagem
    (evento, _) = [e for e in store.auditoria.consultar(acao="config.testar_repositorio")]
    assert (evento.alvo, evento.detalhes["ok"]) == ("repositorio:credito-pj", True)


@pytest.mark.parametrize(
    ("provedor", "modelo", "usuario"),
    [
        ("azure_repos", "https://dev.azure.com.servidor-proprio.example/x/{projeto}", ""),
        ("azure_repos", "https://dev.azure.com:8443/minha-org/requisitos/_git/{projeto}", ""),
        ("generico", AZURE, ""),
        ("nenhum", "", ""),
    ],
    ids=["outro-host", "outra-porta", "outro-provedor", "sem-provedor"],
)
def test_trocar_servidor_ou_provedor_descarta_a_credencial_salva(store, provedor, modelo, usuario):
    _salvar(store, credencial=_token())

    resultado = store.salvar_repositorio(
        ADMIN, provedor=provedor, modelo_url=modelo, usuario_git=usuario, push_no_aceite=True
    )

    assert resultado == "descartada"
    assert store.visao_repositorio().credencial_definida is False and store.repositorio().credencial is None
    (*_, evento) = store.auditoria.consultar(acao="config.alterar")
    assert evento.detalhes["credencial"] == "descartada"


def test_testar_depois_de_trocar_o_servidor_nao_leva_o_token_ao_servidor_novo(store, git_local):
    _salvar(store, credencial=_token())
    assert _salvar(store, modelo_url=AZURE.replace("requisitos", "produtos")) == "mantida"
    assert store.repositorio().credencial.token.get_secret_value() == TOKEN

    _salvar(store, modelo_url=git_local.url("{projeto}.git"))
    store.testar_repositorio(ADMIN, "credito-pj")

    assert git_local.recebidos and BASIC not in git_local.recebidos


@pytest.mark.parametrize(
    ("caso", "causa", "trecho"),
    [
        ("token-errado", "autenticacao", "recusou a credencial"),
        ("sem-repositorio", "nao_encontrado", "não achou o repositório"),
        ("sem-servidor", "rede", "Sem conexão"),
    ],
)
def test_teste_que_falha_explica_a_causa_sem_o_token(store, git_local, caso, causa, trecho):
    git_local.criar("credito-pj.git")
    if caso == "token-errado":
        _apontar(store, git_local, token="token-que-o-servidor-recusa")
    elif caso == "sem-repositorio":
        _salvar(store, modelo_url=git_local.url("outro-{projeto}.git"), credencial=_token())
    else:
        _salvar(store, modelo_url="http://127.0.0.1:9/{projeto}.git", credencial=_token())

    r = store.testar_repositorio(ADMIN, "credito-pj")

    assert (r.ok, r.causa) == (False, causa) and trecho in r.mensagem
    assert (
        "token-que-o-servidor-recusa" not in f"{r.mensagem} {r.detalhe}"
        and TOKEN not in f"{r.mensagem} {r.detalhe}"
    )


def test_teste_mostra_so_a_causa_e_o_que_o_servidor_respondeu_fica_so_no_log(store, caplog):
    with servidor_fixo(500, b"remote-SEGREDO-INTERNO db_password=hunter2") as base:
        _salvar(store, provedor="generico", modelo_url=base + "/{projeto}.git", credencial=_token())
        with caplog.at_level(logging.WARNING):
            r = store.testar_repositorio(ADMIN, "credito-pj")

    assert (r.ok, r.causa, r.detalhe) == (False, "provedor", None)
    assert "SEGREDO-INTERNO" not in r.model_dump_json() and "log" in r.mensagem
    assert "SEGREDO-INTERNO" in caplog.text and TOKEN not in caplog.text


def test_teste_que_redireciona_diz_que_o_endereco_redireciona(store):
    with servidor_fixo(302, cabecalhos={"Location": "http://localhost:9/outro.git"}) as base:
        _salvar(store, provedor="generico", modelo_url=base + "/{projeto}.git", credencial=_token())
        r = store.testar_repositorio(ADMIN, "credito-pj")

    assert (r.ok, r.causa) == (False, "redirecionado") and "endereço final" in r.mensagem


def test_teste_sem_provedor_pede_a_configuracao(store):
    r = store.testar_repositorio(ADMIN, "credito-pj")
    assert (r.ok, r.causa) == (False, "configuracao")
    with pytest.raises(ConfiguracaoNegada):
        store.testar_repositorio(AREA, "credito-pj")


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("credencial", "abc\r\nX-Injetado: 1"),
        ("credencial", "abc\ndef"),
        ("credencial", "abc\x00def"),
        ("usuario_git", "svc\x00estudio"),
        ("usuario_git", "svc\x7festudio"),
    ],
)
def test_caractere_de_controle_na_credencial_ou_no_usuario_e_recusado(store, campo, valor):
    _salvar(store, provedor="generico", usuario_git="svc", credencial=_token())
    antes = store.arquivo.read_bytes()

    with pytest.raises(ErroConfiguracao) as recusa:
        _salvar(
            store,
            provedor="generico",
            **{
                "usuario_git": "svc",
                "credencial": _token(),
                campo: _token(valor) if campo == "credencial" else valor,
            },
        )

    assert recusa.value.campo == campo and "controle" in str(recusa.value)
    assert store.arquivo.read_bytes() == antes
