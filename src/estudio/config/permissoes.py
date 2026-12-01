"""Permissões: quem recebe área, aprovador e administração.

No login de desenvolvimento, por login. No login pelo Entra ID, por grupo (ID do objeto do grupo), por pessoa (ID do
objeto do usuário, o claim `oid`) ou por app role (o claim `roles`). As permissões desta tela somam-se às da
instalação (`ESTUDIO_USUARIOS_DEV` ou `ESTUDIO_ENTRA_PAPEIS`), que só mudam por variável de ambiente: o admin da
instalação nunca perde o acesso por uma configuração salva aqui.

A tabela de transições não é configurável. A regra de separação do aceite vale para todos, inclusive admin.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from estudio.config.cofre import ErroConfiguracao
from estudio.domain.models import Papel

TipoQuem = Literal["login", "grupo", "usuario", "app_role"]
ModoLogin = Literal["dev", "entra"]

QUEM_POR_MODO: dict[str, tuple[TipoQuem, ...]] = {
    "dev": ("login",),
    "entra": ("grupo", "usuario", "app_role"),
}
ROTULOS_QUEM: dict[str, str] = {
    "login": "Login",
    "grupo": "Grupo do Entra ID",
    "usuario": "Pessoa do Entra ID",
    "app_role": "App role",
}
ROTULOS_PAPEL: dict[Papel, str] = {
    Papel.AREA: "Área",
    Papel.APROVADOR: "Aprovador",
    Papel.ADMIN: "Administração",
}
_LOGIN = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_GUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
_APP_ROLE = re.compile(r"^[^\s,=]{1,120}$")
_NOME_DO_MODO = {"dev": "no login de desenvolvimento", "entra": "no login pelo Entra ID"}
_SEM_PAPEL = {
    Papel.ADMIN: "ninguém mais abriria as Configurações",
    Papel.APROVADOR: "ninguém poderia aceitar nem devolver uma entrevista",
}


class Concessao(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tipo: TipoQuem
    valor: str
    papeis: frozenset[Papel]

    def resumo(self) -> dict[str, object]:
        return {"tipo": self.tipo, "valor": self.valor, "papeis": sorted(p.value for p in self.papeis)}


def do_modo(concessoes: Sequence[Concessao], modo: str) -> list[Concessao]:
    return [c for c in concessoes if c.tipo in QUEM_POR_MODO[modo]]


def _valor(c: Concessao, linha: int, modo: str) -> str:
    def recusar(motivo: str) -> ErroConfiguracao:
        return ErroConfiguracao(f"linha {linha}: {motivo}", campo=f"linha-{linha}")

    if c.tipo not in QUEM_POR_MODO[modo]:
        opcoes = ", ".join(ROTULOS_QUEM[t].lower() for t in QUEM_POR_MODO[modo])
        raise recusar(f"{_NOME_DO_MODO[modo]}, use {opcoes}")
    valor = c.valor.strip()
    if not valor:
        raise recusar(f"preencha {ROTULOS_QUEM[c.tipo].lower()}, ou desmarque os papéis")
    if c.tipo == "login" and not _LOGIN.match(valor := valor.lower()):
        raise recusar("o login usa letras minúsculas, números e hífen, como maria-silva")
    if c.tipo in ("grupo", "usuario") and not _GUID.match(valor := valor.lower()):
        raise recusar(
            "informe o ID do objeto, um código como 0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0 copiado do portal do Entra ID"
        )
    if c.tipo == "app_role" and not _APP_ROLE.match(valor):
        raise recusar("o valor do app role vai sem espaços, como Estudio.Aprovador")
    if not c.papeis:
        raise recusar("marque pelo menos um papel, ou remova a linha")
    return valor


def validar(
    concessoes: Sequence[Concessao],
    *,
    modo: str,
    base: Sequence[Concessao],
    linhas: Sequence[int] | None = None,
) -> list[Concessao]:
    """As concessões do modo, normalizadas. Recusa a que deixaria o Estúdio sem admin ou sem aprovador, contando as
    da instalação (`base`). `linhas`: o número de cada concessão na tela, para a mensagem de erro."""
    validas: list[Concessao] = []
    vistos: set[tuple[str, str]] = set()
    for linha, c in zip(linhas or range(1, len(concessoes) + 1), concessoes, strict=True):
        valor = _valor(c, linha, modo)
        if (c.tipo, valor) in vistos:
            raise ErroConfiguracao(
                f"linha {linha}: {valor} aparece em mais de uma linha", campo=f"linha-{linha}"
            )
        vistos.add((c.tipo, valor))
        validas.append(c.model_copy(update={"valor": valor}))
    presentes = {p for c in [*base, *validas] for p in c.papeis}
    for papel, consequencia in _SEM_PAPEL.items():
        if papel not in presentes:
            raise ErroConfiguracao(
                f"Ninguém ficaria com o papel {ROTULOS_PAPEL[papel]}: {consequencia}. Dê o papel a pelo menos uma "
                "linha antes de salvar",
                campo=papel.value,
            )
    return validas
