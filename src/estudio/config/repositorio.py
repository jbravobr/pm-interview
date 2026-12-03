"""Formato do header por provedor (todos `Authorization: Basic base64(usuario:token)`):

- Azure Repos: usuário vazio, `:PAT`. https://learn.microsoft.com/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate
- GitHub: o usuário do GitHub e o token no lugar da senha; sem usuário, o GitHub recusa. `x-access-token` é o
  usuário do token de instalação de GitHub App, não do token pessoal. Seção "Using a personal access token on the
  command line" de https://docs.github.com/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens
- GitLab: "qualquer texto não vazio" como usuário, o token como senha.
  https://docs.gitlab.com/user/profile/personal_access_tokens/
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr

from estudio.config.cofre import ErroConfiguracao
from estudio.store.workspace import SLUG, CredencialGit

ProvedorGit = Literal["nenhum", "azure_repos", "github", "gitlab", "generico"]
MudancaCredencial = Literal["mantida", "trocada", "removida", "descartada"]
MARCADOR = "{projeto}"
MAX_MODELO = 300
_LOCAIS = {"localhost", "127.0.0.1", "::1"}
_PORTAS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class TrocarCredencial:
    token: SecretStr


# O que fazer com a credencial salva: manter, remover ou trocar pela nova.
AcaoCredencial = Literal["manter", "remover"] | TrocarCredencial


@dataclass(frozen=True)
class UsuarioPedido:
    """O usuário vem da tela. Sem `obrigatorio`, a credencial sem usuário vai como `Bearer`."""

    obrigatorio: bool


@dataclass(frozen=True)
class DescritorGit:
    rotulo: str
    exemplo: str
    usuario: str | UsuarioPedido
    credencial: str
    documentacao: str


PROVEDORES_GIT: dict[str, DescritorGit] = {
    "azure_repos": DescritorGit(
        "Azure Repos",
        "https://dev.azure.com/minha-organizacao/meu-projeto/_git/{projeto}",
        "",
        "Um token de acesso pessoal (PAT) com a permissão Code: Read & write.",
        "https://learn.microsoft.com/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate",
    ),
    "github": DescritorGit(
        "GitHub",
        "https://github.com/minha-organizacao/{projeto}.git",
        UsuarioPedido(obrigatorio=True),
        "Um token de acesso (fine-grained) com a permissão Contents: Read and write.",
        "https://docs.github.com/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens",
    ),
    "gitlab": DescritorGit(
        "GitLab",
        "https://gitlab.com/meu-grupo/{projeto}.git",
        "oauth2",
        "Um token de acesso com o escopo write_repository.",
        "https://docs.gitlab.com/user/profile/personal_access_tokens/",
    ),
    "generico": DescritorGit(
        "Outro servidor (https)",
        "https://git.minha-empresa.com.br/requisitos/{projeto}.git",
        UsuarioPedido(obrigatorio=False),
        "O token ou a senha de uma conta que possa ler e gravar nos repositórios.",
        "",
    ),
}


@dataclass(frozen=True)
class Repositorio:
    provedor: ProvedorGit = "nenhum"
    modelo: str = ""
    credencial: CredencialGit | None = None
    push_no_aceite: bool = True

    def url(self, projeto: str) -> str | None:
        if self.provedor == "nenhum" or not self.modelo:
            return None
        if not SLUG.match(projeto):
            raise ErroConfiguracao(f"projeto inválido: {projeto!r}")
        return self.modelo.replace(MARCADOR, projeto)


def credencial(provedor: str, token: str, usuario: str) -> CredencialGit:
    fixo = PROVEDORES_GIT[provedor].usuario
    if isinstance(fixo, str):
        return CredencialGit("Basic", SecretStr(token), fixo)
    return (
        CredencialGit("Basic", SecretStr(token), usuario)
        if usuario
        else CredencialGit("Bearer", SecretStr(token))
    )


def sem_controle(texto: str, campo: str, nome: str) -> str:
    """O texto vai para um header HTTP: CR, LF ou outro caractere de controle abriria um header novo."""
    if any(ord(c) < 32 or ord(c) == 127 for c in texto):
        raise ErroConfiguracao(
            f"{nome} não pode ter caractere de controle, como quebra de linha", campo=campo
        )
    return texto


def servidor(modelo: str) -> tuple[str, str, int] | None:
    """Esquema, host e porta do modelo: a origem a que o header da credencial vai."""
    if not modelo:
        return None
    partes = urlsplit(modelo)
    return partes.scheme, (partes.hostname or "").lower(), partes.port or _PORTAS.get(partes.scheme, 0)


def validar_modelo(texto: str) -> str:
    modelo = texto.strip()

    def recusar(motivo: str) -> ErroConfiguracao:
        return ErroConfiguracao(f"o endereço do repositório {motivo}", campo="modelo_url")

    if not modelo:
        raise recusar(f"é obrigatório; use, por exemplo, {PROVEDORES_GIT['azure_repos'].exemplo}")
    if len(modelo) > MAX_MODELO:
        raise recusar(f"passa de {MAX_MODELO} caracteres")
    if any(c.isspace() or ord(c) < 32 for c in modelo):
        raise recusar("não pode ter espaços")
    try:
        partes = urlsplit(modelo)
        porta = partes.port
    except ValueError:
        raise recusar("não é uma URL válida") from None
    local = partes.hostname in _LOCAIS
    if partes.scheme != "https" and not (partes.scheme == "http" and local):
        raise recusar("precisa começar com https:// (http:// só para localhost, em testes)")
    if "@" in partes.netloc:
        raise recusar(
            "não pode levar usuário nem senha (como usuario:senha@); a credencial vai no campo próprio, guardada cifrada"
        )
    if not partes.hostname or porta == 0:
        raise recusar("precisa do nome do servidor, como dev.azure.com")
    if "{" in partes.netloc or "}" in partes.netloc:
        raise recusar(f"precisa de {MARCADOR} no caminho, não no nome do servidor")
    if partes.query or partes.fragment:
        raise recusar("não pode ter ? nem #")
    if MARCADOR not in partes.path:
        raise recusar(f"precisa de {MARCADOR} no caminho, onde entra o nome de cada projeto")
    if modelo.replace(MARCADOR, "").count("{") or modelo.replace(MARCADOR, "").count("}"):
        raise recusar(f"só aceita {MARCADOR} entre chaves")
    return modelo
