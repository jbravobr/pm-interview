"""Aplicação web: `criar_app(cfg)` monta o Estúdio, a sessão e as proteções; `main()` serve em 127.0.0.1:8000."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from estudio.connectors import ConfiguracaoConectores
from estudio.diagrams import renderizar
from estudio.llm import ConfiguracaoLLM
from estudio.servicos import Estudio
from estudio.web import erros
from estudio.web.auth import Autenticacao, AutenticacaoDev
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb, usuarios_dev
from estudio.web.rotas import diagramas, entrevistas, historico, projetos, requisitos, sessao
from estudio.web.seguranca import CabecalhosSeguranca, LimiteCorpo, protegida

log = logging.getLogger("estudio.web")
_ESTATICOS = Path(__file__).parent / "static"


def _autenticacao(cfg: ConfiguracaoWeb) -> Autenticacao:
    if not cfg.modo_dev:
        raise ConfiguracaoInvalida(
            "fora do modo dev o login precisa do Entra ID OIDC, ainda não implementado "
            "(porta estudio.web.auth.Autenticacao); o login de desenvolvimento só roda com ESTUDIO_MODO_DEV=true"
        )
    return AutenticacaoDev(usuarios_dev(cfg.usuarios_dev))


def criar_app(
    cfg: ConfiguracaoWeb | None = None,
    *,
    estudio: Estudio | None = None,
    llm: ConfiguracaoLLM | None = None,
    conectores: ConfiguracaoConectores | None = None,
) -> FastAPI:
    cfg = cfg or ConfiguracaoWeb()
    conectores = conectores or ConfiguracaoConectores()
    estudio = estudio or Estudio.configurado(cfg.dados, renderizar, llm=llm, conectores=conectores)
    autenticacao = _autenticacao(cfg)
    if cfg.secret_key is None:
        log.warning("ESTUDIO_SECRET_KEY ausente: chave de sessão aleatória; as sessões caem ao reiniciar")
    chave = cfg.secret_key.get_secret_value() if cfg.secret_key else secrets.token_urlsafe(48)

    app = FastAPI(
        title="Estúdio de Requisitos",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(protegida(cfg.max_arquivos))],
    )
    app.state.estudio = estudio
    app.state.autenticacao = autenticacao
    app.state.cfg_web = cfg
    app.state.destinos = {"rastreador": conectores.rastreador, "wiki": conectores.wiki}

    for modulo in (sessao, projetos, entrevistas, requisitos, diagramas, historico):
        app.include_router(modulo.router)
    app.mount("/static", StaticFiles(directory=_ESTATICOS), name="static")
    erros.registrar(app)

    # A última camada adicionada fica por fora: cabeçalhos envolvem tudo, inclusive o 413 e o 500.
    app.add_middleware(
        SessionMiddleware,
        secret_key=chave,
        session_cookie="estudio_sessao",
        max_age=int(timedelta(hours=cfg.sessao_horas).total_seconds()),
        same_site="strict",
        https_only=not cfg.modo_dev,
    )
    app.add_middleware(LimiteCorpo, limite=cfg.max_arquivos * estudio.limite_upload + 1024 * 1024)
    app.add_middleware(CabecalhosSeguranca, hsts=not cfg.modo_dev)
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # a URL de busca leva a pergunta na query string
    cfg = ConfiguracaoWeb()
    uvicorn.run(criar_app(cfg), host=cfg.host, port=cfg.porta, server_header=False, proxy_headers=False)


if __name__ == "__main__":
    main()
