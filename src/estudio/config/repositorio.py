"""Repositório remoto dos workspaces: provedor, modelo de URL com `{projeto}` e o formato da credencial de cada um.

O modelo de URL é validado aqui, na fronteira: só `https://` (`http://` só em localhost), sem usuário e senha no
endereço, e com `{projeto}` no caminho. O slug do projeto já vem validado por `SLUG`.

Formato do header por provedor (todos `Authorization: Basic base64(usuario:token)`):

- Azure Repos: usuário vazio, `:PAT`. https://learn.microsoft.com/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate
- GitHub: usuário `x-access-token`, o token como senha.
  https://docs.github.com/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation
- GitLab: "qualquer texto não vazio" como usuário, o token como senha.
  https://docs.gitlab.com/user/profile/personal_access_tokens/
- Outro servidor: o usuário informado na tela (`Basic`) ou, sem usuário, `Bearer token`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr

from estudio.config.cofre import ErroConfiguracao
from estudio.store.workspace import SLUG, CredencialGit

ProvedorGit = Literal["nenhum", "azure_repos", "github", "gitlab", "generico"]
MARCADOR = "{projeto}"
_LOCAIS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class DescritorGit:
    rotulo: str
    exemplo: str
    usuario: str | None  # usuário fixo do Basic; None: vem da tela (outro servidor)
    credencial: str  # o que gerar no provedor, para quem não é técnico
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
        "x-access-token",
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
        None,
        "O token ou a senha de uma conta que possa ler e gravar nos repositórios.",
        "",
    ),
}


@dataclass(frozen=True)
class Repositorio:
    """O repositório remoto resolvido: o que o aceite e o envio usam. `modelo` vazio: provedor nenhum."""

    provedor: ProvedorGit = "nenhum"
    modelo: str = ""
    credencial: CredencialGit | None = None
    push_no_aceite: bool = True

    def url(self, projeto: str) -> str | None:
        """O `origin` gerenciado do projeto, ou `None` sem provedor: o Estúdio não mexe no origin."""
        if self.provedor == "nenhum" or not self.modelo:
            return None
        if not SLUG.match(projeto):
            raise ErroConfiguracao(f"projeto inválido: {projeto!r}")
        return self.modelo.replace(MARCADOR, projeto)


def credencial(provedor: str, token: str, usuario: str) -> CredencialGit:
    fixo = PROVEDORES_GIT[provedor].usuario
    if fixo is not None:
        return CredencialGit("Basic", SecretStr(token), fixo)
    return (
        CredencialGit("Basic", SecretStr(token), usuario)
        if usuario
        else CredencialGit("Bearer", SecretStr(token))
    )


def validar_modelo(texto: str) -> str:
    """O modelo de URL como vai para o `origin`. Recusa com uma frase que diz o que corrigir."""
    modelo = texto.strip()

    def recusar(motivo: str) -> ErroConfiguracao:
        return ErroConfiguracao(f"o endereço do repositório {motivo}", campo="modelo_url")

    if not modelo:
        raise recusar(f"é obrigatório; use, por exemplo, {PROVEDORES_GIT['azure_repos'].exemplo}")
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
