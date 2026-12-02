"""Configuração `ESTUDIO_*` da camada web."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from estudio.domain.models import Papel, Usuario
from estudio.servicos import PRAZO_CONVERSA

USUARIOS_DEV_PADRAO = "ana=area,bruno=area,carla=aprovador,admin=admin"
_NOMES = {
    "ana": "Ana Souza",
    "bruno": "Bruno Lima",
    "carla": "Carla Aprovadora",
    "admin": "Administração",
}


class ConfiguracaoInvalida(ValueError):
    pass


class ModoAuth(StrEnum):
    DEV = "dev"
    ENTRA = "entra"


class ConfiguracaoWeb(BaseSettings):
    # hide_input_in_errors: erro de validação não ecoa o valor recebido, que pode ser a ESTUDIO_SECRET_KEY.
    model_config = SettingsConfigDict(
        env_prefix="ESTUDIO_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    modo_dev: bool = True
    secret_key: SecretStr | None = None
    usuarios_dev: str = USUARIOS_DEV_PADRAO
    dados: Path = Path("data")
    dominio: str = "bancario"
    host: str = "127.0.0.1"
    porta: int = 8000
    chave_rastreador: str = "REQ"
    max_arquivos: int = 10
    sessao_horas: int = 8
    # Dias sem turno novo até a conversa do chat expirar; o padrão é `estudio.servicos.PRAZO_CONVERSA`.
    conversa_prazo_dias: int = Field(default=PRAZO_CONVERSA.days, ge=1, le=365)
    # Só por variável de ambiente, nunca pela UI: trocar o modo de autenticação pela UI seria uma escalada.
    auth: ModoAuth | None = None
    entra_tenant_id: str | None = None
    entra_client_id: str | None = None
    entra_client_secret: SecretStr | None = None
    entra_certificado: Path | None = None
    entra_redirect_uri: str | None = None
    entra_papeis: str = ""

    @property
    def modo_auth(self) -> ModoAuth:
        """Sem `ESTUDIO_AUTH`, o padrão é `dev` no modo dev e `entra` fora dele."""
        return self.auth or (ModoAuth.DEV if self.modo_dev else ModoAuth.ENTRA)

    @model_validator(mode="after")
    def _segredo_fora_do_dev(self) -> ConfiguracaoWeb:
        if self.modo_dev:
            return self
        if self.secret_key is None:
            raise ValueError("ESTUDIO_SECRET_KEY é obrigatório fora do modo dev")
        if len(self.secret_key.get_secret_value()) < 32:
            raise ValueError("ESTUDIO_SECRET_KEY precisa de pelo menos 32 caracteres")
        return self


def nome_dev(login: str) -> str:
    return _NOMES.get(login, login.capitalize())


def usuarios_dev(texto: str) -> dict[str, Usuario]:
    """`login=papel[+papel],...` vira os usuários do login de desenvolvimento."""
    usuarios: dict[str, Usuario] = {}
    for item in filter(None, (p.strip() for p in texto.split(","))):
        login, _, papeis = item.partition("=")
        try:
            usuario = Usuario(
                login=login.strip(),
                nome=nome_dev(login.strip()),
                papeis=frozenset(Papel(p.strip()) for p in papeis.split("+") if p.strip()),
            )
        except ValueError as e:
            raise ConfiguracaoInvalida(f"ESTUDIO_USUARIOS_DEV inválido em {item!r}: {e}") from None
        if not usuario.papeis:
            raise ConfiguracaoInvalida(f"ESTUDIO_USUARIOS_DEV: {login!r} sem papel")
        usuarios[usuario.login] = usuario
    if not usuarios:
        raise ConfiguracaoInvalida("ESTUDIO_USUARIOS_DEV não define nenhum usuário")
    return usuarios
