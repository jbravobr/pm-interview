"""Servidor HTTP local de repositórios Git para os testes: o `git http-backend` atrás de uma checagem do header.

Guarda o `Authorization` de cada requisição em `recebidos`. Sem o header esperado, responde 401. Com ele, repassa a
requisição ao `git http-backend` (CGI), que serve `ls-remote`, fetch e push dos repositórios bare em `raiz`.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


@dataclass
class ServidorGit:
    raiz: Path
    esperado: str
    base: str = ""
    recebidos: list[str | None] = field(default_factory=list)

    def url(self, nome: str) -> str:
        return f"{self.base}/{nome}"

    def criar(self, nome: str) -> Path:
        destino = self.raiz / nome
        subprocess.run(["git", "init", "-q", "--bare", str(destino)], check=True)
        return destino


class _Repasse(BaseHTTPRequestHandler):
    server: _Http

    def log_message(self, *_: object) -> None:
        pass

    def do_GET(self) -> None:
        self._servir()

    def do_POST(self) -> None:
        self._servir()

    def _corpo(self) -> bytes:
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            partes = []
            while (tamanho := int(self.rfile.readline().strip() or b"0", 16)) > 0:
                partes.append(self.rfile.read(tamanho))
                self.rfile.readline()
            self.rfile.readline()
            return b"".join(partes)
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _servir(self) -> None:
        dono = self.server.dono
        autorizacao = self.headers.get("Authorization")
        dono.recebidos.append(autorizacao)
        if autorizacao != dono.esperado:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="teste"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        corpo = self._corpo()
        caminho, _, consulta = self.path.partition("?")
        env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_PROJECT_ROOT": str(dono.raiz),
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": caminho,
            "QUERY_STRING": consulta,
            "REQUEST_METHOD": self.command,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(corpo)),
            "REMOTE_USER": "teste",
            "REMOTE_ADDR": "127.0.0.1",
        }
        for cabecalho, variavel in (
            ("Content-Encoding", "HTTP_CONTENT_ENCODING"),
            ("Git-Protocol", "HTTP_GIT_PROTOCOL"),
        ):
            if valor := self.headers.get(cabecalho):
                env[variavel] = valor
        saida = subprocess.run(
            ["git", "http-backend"], input=corpo, capture_output=True, env=env, check=False
        ).stdout
        separador = b"\r\n\r\n" if b"\r\n\r\n" in saida else b"\n\n"
        cabeca, _, resto = saida.partition(separador)
        status, cabecalhos = 200, []
        for linha in cabeca.decode("latin-1").splitlines():
            nome, _, valor = linha.partition(":")
            if nome.lower() == "status":
                status = int(valor.split()[0])
            elif nome:
                cabecalhos.append((nome, valor.strip()))
        self.send_response(status)
        for nome, valor in cabecalhos:
            self.send_header(nome, valor)
        self.send_header("Content-Length", str(len(resto)))
        self.end_headers()
        self.wfile.write(resto)


class _Http(ThreadingHTTPServer):
    dono: ServidorGit


@contextmanager
def servidor_git(raiz: Path, esperado: str) -> Iterator[ServidorGit]:
    raiz.mkdir(parents=True, exist_ok=True)
    http = _Http(("127.0.0.1", 0), _Repasse)
    dono = ServidorGit(raiz, esperado, f"http://127.0.0.1:{http.server_address[1]}")
    http.dono = dono
    fio = threading.Thread(target=http.serve_forever, daemon=True)
    fio.start()
    try:
        yield dono
    finally:
        http.shutdown()
        http.server_close()
        fio.join(5)


@contextmanager
def servidor_fixo(status: int, corpo: bytes = b"", cabecalhos: dict[str, str] | None = None) -> Iterator[str]:
    """Responde a todo pedido com o mesmo status, corpo e cabeçalhos. Devolve a base `http://127.0.0.1:<porta>`."""

    class Fixo(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

        def do_GET(self) -> None:
            self.send_response(status)
            for nome, valor in (cabecalhos or {}).items():
                self.send_header(nome, valor)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        do_POST = do_GET

    http = ThreadingHTTPServer(("127.0.0.1", 0), Fixo)
    fio = threading.Thread(target=http.serve_forever, daemon=True)
    fio.start()
    try:
        yield f"http://127.0.0.1:{http.server_address[1]}"
    finally:
        http.shutdown()
        http.server_close()
        fio.join(5)
