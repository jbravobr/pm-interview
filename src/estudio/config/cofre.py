"""Cifra dos segredos da configuração em repouso, com Fernet (AES-128-CBC e HMAC-SHA256).

A chave vem de `ESTUDIO_CHAVE_CONFIG`. No modo dev, sem a variável, o Estúdio gera uma chave e grava em
`<dados>/config/.chave`, com aviso no log. Fora do modo dev, a variável é obrigatória.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

log = logging.getLogger(__name__)

VARIAVEL_CHAVE = "ESTUDIO_CHAVE_CONFIG"
ARQUIVO_CHAVE = ".chave"


class ErroConfiguracao(ValueError):
    """Mensagem amigável em pt-BR. Nunca carrega o valor de um segredo.

    `campo` é o nome do campo que causou o erro, quando há um: a tela destaca esse campo.
    """

    def __init__(self, mensagem: str, *, campo: str | None = None):
        super().__init__(mensagem)
        self.campo = campo


class Cofre:
    def __init__(self, chave: bytes):
        try:
            self._fernet = Fernet(chave)
        except (ValueError, TypeError):
            raise ErroConfiguracao(
                f'{VARIAVEL_CHAVE} inválida: gere uma com `python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"`'
            ) from None

    def __repr__(self) -> str:
        return "Cofre(chave=**********)"

    def cifrar(self, valor: str) -> str:
        return self._fernet.encrypt(valor.encode("utf-8")).decode("ascii")

    def decifrar(self, token: str) -> SecretStr:
        try:
            return SecretStr(self._fernet.decrypt(token.encode("ascii")).decode("utf-8"))
        except (InvalidToken, UnicodeError, ValueError):
            raise ErroConfiguracao(
                f"um segredo salvo não abre com a chave atual; a {VARIAVEL_CHAVE} mudou? Cadastre o segredo de novo"
            ) from None

    @classmethod
    def abrir(cls, pasta: Path, *, modo_dev: bool) -> Cofre:
        definida = os.environ.get(VARIAVEL_CHAVE, "").strip()
        if definida:
            return cls(definida.encode("ascii", errors="replace"))
        if not modo_dev:
            raise ErroConfiguracao(f"{VARIAVEL_CHAVE} é obrigatória fora do modo dev")
        arquivo = pasta / ARQUIVO_CHAVE
        if arquivo.is_file():
            return cls(arquivo.read_bytes().strip())
        pasta.mkdir(parents=True, exist_ok=True)
        chave = Fernet.generate_key()
        try:
            descritor = os.open(arquivo, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:  # outro processo gerou a chave no meio do caminho
            return cls(arquivo.read_bytes().strip())
        with os.fdopen(descritor, "wb") as f:
            f.write(chave)
        log.warning(
            "chave da configuração gerada em %s, só para desenvolvimento; em produção use %s",
            arquivo,
            VARIAVEL_CHAVE,
        )
        return cls(chave)
