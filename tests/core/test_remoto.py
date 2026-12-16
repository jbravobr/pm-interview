"""Credencial do repositório remoto: só no header do processo do git, nunca na URL, no `.git/config` ou no argv."""

import base64
import socket
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import SecretStr

from estudio.store import ErroWorkspace, Workspace, workspace
from estudio.store.workspace import (
    CredencialGit,
    FalhaRemota,
    Origin,
    PrazoEsgotado,
    _ambiente_git,
    listar_remoto,
)

from .apoio_auditoria import criar_auditado
from .servidor_git import servidor_git

TOKEN = "pat-do-cofre-9f8e7d"
BASIC_AZURE = "Basic " + base64.b64encode(f":{TOKEN}".encode()).decode()


@pytest.fixture
def ws(tmp_path, projeto, ana):
    w = Workspace(tmp_path / "workspaces", projeto.id)
    criar_auditado(w, projeto, ana)
    return w


def _git(diretorio, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(diretorio), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _espiar(monkeypatch, comando: str) -> list[tuple[list[str], dict[str, str]]]:
    original = subprocess.Popen
    vistos: list[tuple[list[str], dict[str, str]]] = []

    def espiao(args, **kw):
        if comando in args:
            vistos.append((list(args), dict(kw["env"])))
        return original(args, **kw)

    monkeypatch.setattr(subprocess, "Popen", espiao)
    return vistos


@pytest.mark.parametrize(
    ("credencial", "cabecalho"),
    [
        (CredencialGit("Basic", SecretStr(TOKEN)), f"Authorization: {BASIC_AZURE}"),
        (
            CredencialGit("Basic", SecretStr(TOKEN), "x-access-token"),
            "Authorization: Basic " + base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode(),
        ),
        (CredencialGit("Bearer", SecretStr(TOKEN)), f"Authorization: Bearer {TOKEN}"),
    ],
    ids=["basic-sem-usuario", "basic-com-usuario", "bearer"],
)
def test_cabecalho_da_credencial(credencial, cabecalho):
    assert credencial.cabecalho() == cabecalho
    assert TOKEN not in repr(credencial)
    assert {TOKEN, cabecalho.partition(": ")[2], cabecalho.split()[-1]} <= credencial.segredos()


def test_push_leva_a_credencial_so_no_header_do_processo(ws, tmp_path, monkeypatch):
    with servidor_git(tmp_path / "servidor", BASIC_AZURE) as srv:
        remoto = srv.criar("credito-pj.git")
        _git(ws.dir, "remote", "add", "origin", srv.url("credito-pj.git"))
        vistos = _espiar(monkeypatch, "push")

        assert ws.push(srv.url("credito-pj.git"), CredencialGit("Basic", SecretStr(TOKEN))) is True

    assert _git(remoto, "rev-parse", "main") == ws.head()
    assert srv.recebidos and set(srv.recebidos) == {BASIC_AZURE}, "todo pedido leva o header"
    ((argv, env),) = vistos
    assert not [a for a in argv if TOKEN in a or BASIC_AZURE.split()[-1] in a], argv
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("http.followRedirects", "false")
    assert env["GIT_CONFIG_KEY_0"] == f"http.{srv.base}/.extraHeader"
    assert env["GIT_CONFIG_VALUE_0"] == f"Authorization: {BASIC_AZURE}"
    configuracao = (ws.dir / ".git" / "config").read_text(encoding="utf-8")
    assert TOKEN not in configuracao and BASIC_AZURE.split()[-1] not in configuracao


def test_credencial_recusada_vira_erro_sem_o_token(ws, tmp_path):
    with servidor_git(tmp_path / "servidor", "Basic outro") as srv:
        srv.criar("credito-pj.git")
        _git(ws.dir, "remote", "add", "origin", srv.url("credito-pj.git"))

        with pytest.raises(ErroWorkspace, match="git push falhou") as falha:
            ws.push(srv.url("credito-pj.git"), CredencialGit("Basic", SecretStr(TOKEN)))

    assert TOKEN not in str(falha.value) and BASIC_AZURE.split()[-1] not in str(falha.value)


def test_configuracao_git_do_operador_no_ambiente_continua_valendo(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.proxy")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "http://proxy.interno:3128")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "http.sslCAInfo")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "/etc/ssl/ca-do-banco.pem")
    url = "https://dev.azure.com/minha-org/requisitos/_git/credito-pj"
    env = _ambiente_git(CredencialGit("Basic", SecretStr(TOKEN)), url)

    def valor(*args: str) -> str:
        r = subprocess.run(["git", "config", *args], env=env, capture_output=True, text=True, check=True)
        return r.stdout.strip()

    assert valor("--get", "http.proxy") == "http://proxy.interno:3128"
    assert valor("--get", "http.sslCAInfo") == "/etc/ssl/ca-do-banco.pem"
    assert valor("--get-urlmatch", "http.extraHeader", url) == f"Authorization: {BASIC_AZURE}"
    assert valor("--get", "http.followRedirects") == "false"


def test_listar_remoto_le_as_referencias_com_a_credencial(ws, tmp_path, monkeypatch):
    with servidor_git(tmp_path / "servidor", BASIC_AZURE) as srv:
        srv.criar("vazio.git")
        cheio = srv.criar("credito-pj.git")
        _git(ws.dir, "push", "-q", str(cheio), "main")
        vistos = _espiar(monkeypatch, "ls-remote")

        assert listar_remoto(srv.url("vazio.git"), CredencialGit("Basic", SecretStr(TOKEN))) == []
        refs = listar_remoto(srv.url("credito-pj.git"), CredencialGit("Basic", SecretStr(TOKEN)))

    assert "refs/heads/main" in refs
    for argv, env in vistos:
        assert not [a for a in argv if TOKEN in a or BASIC_AZURE.split()[-1] in a]
        assert env["GIT_CONFIG_VALUE_0"] == f"Authorization: {BASIC_AZURE}"


@contextmanager
def _redirecionador(destino: str) -> Iterator[str]:
    """Servidor em `localhost` que responde 302 a tudo, apontando para o mesmo caminho em `destino`."""

    class Redireciona(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", destino + self.path)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_GET

    http = ThreadingHTTPServer(("127.0.0.1", 0), Redireciona)
    fio = threading.Thread(target=http.serve_forever, daemon=True)
    fio.start()
    try:
        yield f"http://localhost:{http.server_address[1]}"
    finally:
        http.shutdown()
        http.server_close()
        fio.join(5)


def test_redirecionamento_para_outro_servidor_nao_leva_a_credencial(ws, tmp_path):
    credencial = CredencialGit("Basic", SecretStr(TOKEN))
    with servidor_git(tmp_path / "outro", None) as outro, _redirecionador(outro.base) as configurado:
        outro.criar("credito-pj.git")
        url = f"{configurado}/credito-pj.git"
        _git(ws.dir, "remote", "add", "origin", url)
        falhas = []
        for operacao in (lambda: listar_remoto(url, credencial), lambda: ws.push(url, credencial)):
            try:
                operacao()
            except FalhaRemota as e:
                falhas.append(e.causa)

    assert BASIC_AZURE not in outro.recebidos, "o header do servidor configurado não vai a outro servidor"
    assert falhas == ["redirecionado", "redirecionado"]


def test_prazo_esgotado_encerra_o_git_e_os_auxiliares_dele(monkeypatch):
    """Um servidor que aceita a conexão e nunca responde. No prazo, o `git-remote-http` que segura a conexão (e
    tem a credencial no ambiente) também morre: o servidor vê a conexão fechar."""
    monkeypatch.setattr(workspace, "PRAZO_PUSH_S", 2)
    with socket.create_server(("127.0.0.1", 0)) as servidor:
        url = f"http://127.0.0.1:{servidor.getsockname()[1]}/credito-pj.git"

        with pytest.raises(PrazoEsgotado):
            listar_remoto(url, CredencialGit("Bearer", SecretStr(TOKEN)))

        servidor.settimeout(5)
        conexao, _ = servidor.accept()
        with conexao:
            conexao.settimeout(5)
            try:
                while conexao.recv(4096):
                    pass
            except ConnectionResetError:
                pass


GERENCIADO = "https://dev.azure.com/minha-org/requisitos/_git/credito-pj"


def test_origin_gerenciado_segue_o_endereco_e_alinhar_de_novo_nao_muda_nada(ws):
    ws.alinhar_origin(GERENCIADO)

    assert ws.origin() == Origin(GERENCIADO, (), gerenciado=True)
    configuracao = (ws.dir / ".git" / "config").read_bytes()
    ws.alinhar_origin(GERENCIADO)
    assert (ws.dir / ".git" / "config").read_bytes() == configuracao

    outro = GERENCIADO.replace("requisitos", "produtos")
    ws.alinhar_origin(outro)
    assert ws.origin() == Origin(outro, (), gerenciado=True)

    ws.tirar_origin_gerenciado()
    assert ws.origin() is None and ws.tem_remote() is False


def test_origin_posto_a_mao_fica_sem_provedor_e_da_lugar_ao_gerenciado(ws):
    _git(ws.dir, "remote", "add", "origin", "https://user:s3nha@git.exemplo.com/x.git")
    _git(ws.dir, "remote", "set-url", "--push", "origin", "https://user:s3nha@git.exemplo.com/y.git")

    ws.tirar_origin_gerenciado()

    manual = ws.origin()
    assert manual is not None and manual.gerenciado is False and manual.com_credencial is True

    ws.alinhar_origin(GERENCIADO)

    assert ws.origin() == Origin(GERENCIADO, (), gerenciado=True)
    assert ws.origin().com_credencial is False
    assert "s3nha" not in (ws.dir / ".git" / "config").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "configuracao",
    [
        [("remote.origin.url", "https://a.exemplo/x.git"), ("remote.origin.url", "https://b.exemplo/x.git")],
        [("remote.origin.url", GERENCIADO), ("remote.origin.url", "https://b.exemplo/x.git")],
        [("remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")],
        [
            ("remote.origin.url", GERENCIADO),
            ("remote.origin.estudio", "gerenciado"),
            ("remote.origin.estudio", "x"),
        ],
    ],
    ids=["duas-urls", "duas-urls-uma-certa", "sem-url", "marca-repetida"],
)
def test_origin_com_varias_urls_ou_sem_url_vira_o_gerenciado(ws, configuracao):
    for chave, valor in configuracao:
        _git(ws.dir, "config", "--add", chave, valor)

    ws.alinhar_origin(GERENCIADO)

    assert ws.origin() == Origin(GERENCIADO, (), gerenciado=True)
    assert _git(ws.dir, "config", "--get-all", "remote.origin.url") == GERENCIADO
