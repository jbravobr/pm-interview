from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, HttpUrl

from estudio.connectors._http import (
    Autenticacao,
    Basica,
    ClientCredentials,
    ClienteHttp,
    PoliticaRetry,
    Portador,
)
from estudio.connectors.azure_devops import AzureBoardsConector, AzureWikiConector
from estudio.connectors.base import FonteConhecimento, RastreadorTrabalho, Wiki
from estudio.connectors.config import ConfigAzdo, ConfiguracaoConectores
from estudio.connectors.confluence import ConfluenceConector
from estudio.connectors.databricks import DatabricksConector
from estudio.connectors.fake import RastreadorFake, WikiFake, fonte_fake
from estudio.connectors.jira import JiraConector

T = TypeVar("T")
FabricaHttp = Callable[[str, Autenticacao], ClienteHttp]


class ConfiguracaoInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Conectores:
    fontes: list[FonteConhecimento]
    rastreador: RastreadorTrabalho
    wiki: Wiki


@dataclass(frozen=True)
class _Contexto:
    cfg: ConfiguracaoConectores
    http: FabricaHttp


def _exigir(secao: str, modelo: BaseModel, *campos: str) -> list[Any]:
    valores = [getattr(modelo, c) for c in campos]
    faltando = [
        f"ESTUDIO_{secao}_{c}".upper() for c, v in zip(campos, valores, strict=True) if v in (None, "")
    ]
    if faltando:
        raise ConfiguracaoInvalida("faltam variáveis: " + ", ".join(faltando))
    return valores


def _url(u: HttpUrl) -> str:
    return str(u).rstrip("/")


def _jira(ctx: _Contexto) -> JiraConector:
    c = ctx.cfg.jira
    url, token = _exigir("jira", c, "url", "token")
    autenticacoes: dict[str, Callable[[], Autenticacao]] = {
        "cloud": lambda: Basica(_exigir("jira", c, "email")[0], token),
        "datacenter": lambda: Portador(token),
    }
    return JiraConector(
        ctx.http("jira", autenticacoes[c.implantacao]()),
        _url(url),
        implantacao=c.implantacao,
        tipo_issue=c.tipo_issue,
        projetos_busca=c.projetos_busca,
    )


def _confluence(ctx: _Contexto) -> ConfluenceConector:
    c = ctx.cfg.confluence
    url, email, token = _exigir("confluence", c, "url", "email", "token")
    return ConfluenceConector(
        ctx.http("confluence", Basica(email, token)),
        _url(url),
        espaco=c.espaco,
        pagina_pai_id=c.pagina_pai_id,
        espacos_busca=c.espacos_busca,
    )


def _confluence_publicacao(ctx: _Contexto) -> ConfluenceConector:
    _exigir("confluence", ctx.cfg.confluence, "espaco")
    return _confluence(ctx)


def _auth_azdo(c: ConfigAzdo) -> Autenticacao:
    if c.pat is not None:
        return Basica("", c.pat)
    if c.token_entra is not None:
        return Portador(c.token_entra)
    raise ConfiguracaoInvalida("defina ESTUDIO_AZDO_PAT ou ESTUDIO_AZDO_TOKEN_ENTRA")


def _azure_boards(ctx: _Contexto) -> AzureBoardsConector:
    c = ctx.cfg.azdo
    organizacao, projeto = _exigir("azdo", c, "organizacao", "projeto")
    return AzureBoardsConector(
        ctx.http("azure_boards", _auth_azdo(c)),
        organizacao,
        projeto,
        tipo_item=c.tipo_item,
        url_base=_url(c.url),
    )


def _azure_wiki(ctx: _Contexto) -> AzureWikiConector:
    c = ctx.cfg.azdo
    organizacao, projeto, wiki = _exigir("azdo", c, "organizacao", "projeto", "wiki")
    return AzureWikiConector(
        ctx.http("azure_wiki", _auth_azdo(c)),
        organizacao,
        projeto,
        wiki,
        url_base=_url(c.url),
        url_busca=_url(c.url_busca),
    )


def _databricks(ctx: _Contexto) -> DatabricksConector:
    c = ctx.cfg.databricks
    host = _url(_exigir("databricks", c, "host")[0])
    auth: Autenticacao
    if c.token is not None:
        auth = Portador(c.token)
    elif c.client_id and c.client_secret is not None:
        cliente_token = ctx.http("databricks", Basica(c.client_id, c.client_secret))
        auth = ClientCredentials(cliente_token, f"{host}/oidc/v1/token", "all-apis")
    else:
        raise ConfiguracaoInvalida(
            "defina ESTUDIO_DATABRICKS_TOKEN ou ESTUDIO_DATABRICKS_CLIENT_ID e ESTUDIO_DATABRICKS_CLIENT_SECRET"
        )
    if c.consultas:
        _exigir("databricks", c, "warehouse_id")
    return DatabricksConector(
        ctx.http("databricks", auth),
        host,
        esquemas=c.esquemas,
        warehouse_id=c.warehouse_id,
        consultas=c.consultas,
        timeout_http_s=ctx.cfg.timeout_s,
    )


FONTES: dict[str, Callable[[_Contexto], FonteConhecimento]] = {
    "fake": lambda ctx: fonte_fake(),
    "confluence": _confluence,
    "jira": _jira,
    "azure_wiki": _azure_wiki,
    "azure_boards": _azure_boards,
    "databricks": _databricks,
}

RASTREADORES: dict[str, Callable[[_Contexto], RastreadorTrabalho]] = {
    "fake": lambda ctx: RastreadorFake(),
    "jira": _jira,
    "azure_boards": _azure_boards,
}

WIKIS: dict[str, Callable[[_Contexto], Wiki]] = {
    "fake": lambda ctx: WikiFake(),
    "confluence": _confluence_publicacao,
    "azure_wiki": _azure_wiki,
}


def _escolher(registro: dict[str, T], nome: str, variavel: str) -> T:
    try:
        return registro[nome]
    except KeyError:
        opcoes = ", ".join(sorted(registro))
        raise ConfiguracaoInvalida(f"{variavel}={nome!r} desconhecido; opções: {opcoes}") from None


def _contexto(cfg: ConfiguracaoConectores, fabrica_http: FabricaHttp | None) -> _Contexto:
    retry = PoliticaRetry(tentativas=cfg.tentativas)

    def http_padrao(nome: str, auth: Autenticacao) -> ClienteHttp:
        return ClienteHttp(nome, auth, timeout_s=cfg.timeout_s, retry=retry)

    return _Contexto(cfg, fabrica_http or http_padrao)


def montar_conector(
    registro: dict[str, Callable[[_Contexto], T]],
    nome: str,
    cfg: ConfiguracaoConectores,
    *,
    fabrica_http: FabricaHttp | None = None,
) -> T:
    """Um conector só, de `FONTES`, `RASTREADORES` ou `WIKIS`, com a configuração dada."""
    return _escolher(registro, nome, "conector")(_contexto(cfg, fabrica_http))


def montar_conectores(
    cfg: ConfiguracaoConectores | None = None, *, fabrica_http: FabricaHttp | None = None
) -> Conectores:
    cfg = cfg or ConfiguracaoConectores()
    ctx = _contexto(cfg, fabrica_http)
    return Conectores(
        fontes=[_escolher(FONTES, nome, "ESTUDIO_FONTES")(ctx) for nome in dict.fromkeys(cfg.fontes)],
        rastreador=_escolher(RASTREADORES, cfg.rastreador, "ESTUDIO_RASTREADOR")(ctx),
        wiki=_escolher(WIKIS, cfg.wiki, "ESTUDIO_WIKI")(ctx),
    )
