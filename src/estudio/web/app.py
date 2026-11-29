"""Aplicação web: `criar_app(cfg)` monta o Estúdio, a sessão e as proteções; `main()` serve em 127.0.0.1:8000."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from estudio.connectors import ConfiguracaoConectores
from estudio.diagrams import renderizar
from estudio.llm import ConfiguracaoLLM
from estudio.servicos import Estudio
from estudio.web import erros
from estudio.web.auth import Autenticacao, AutenticacaoDev, LoginInvalido, RegistrarEvento, sem_registro
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb, ModoAuth, usuarios_dev
from estudio.web.oidc import AutenticacaoEntra, config_entra
from estudio.web.rotas import diagramas, entrevistas, historico, projetos, requisitos, sessao
from estudio.web.seguranca import CabecalhosSeguranca, LimiteCorpo, politica_csp, protegida

log = logging.getLogger("estudio.web")
_ESTATICOS = Path(__file__).parent / "static"


def _autenticacao(cfg: ConfiguracaoWeb, cliente_idp: httpx.Client | None) -> Autenticacao:
    if cfg.modo_auth is ModoAuth.ENTRA:
        return AutenticacaoEntra(config_entra(cfg), cliente_idp or httpx.Client(timeout=10.0))
    if not cfg.modo_dev:
        raise ConfiguracaoInvalida(
            "ESTUDIO_AUTH=dev só roda com ESTUDIO_MODO_DEV=true; fora do modo dev o login é pelo Entra ID "
            "(ESTUDIO_AUTH=entra)"
        )
    return AutenticacaoDev(usuarios_dev(cfg.usuarios_dev))


def criar_app(
    cfg: ConfiguracaoWeb | None = None,
    *,
    estudio: Estudio | None = None,
    llm: ConfiguracaoLLM | None = None,
    conectores: ConfiguracaoConectores | None = None,
    cliente_idp: httpx.Client | None = None,
    registrar_evento: RegistrarEvento = sem_registro,
) -> FastAPI:
    """`cliente_idp` fala com o Entra ID (testes passam um transporte falso); `registrar_evento` recebe os eventos
    `auth.*` das rotas de sessão (veja `estudio.web.auth.sem_registro`)."""
    cfg = cfg or ConfiguracaoWeb()
    conectores = conectores or ConfiguracaoConectores()
    estudio = estudio or Estudio.configurado(cfg.dados, renderizar, llm=llm, conectores=conectores)
    autenticacao = _autenticacao(cfg, cliente_idp)
    externo = autenticacao.origem_externa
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
    app.state.registrar_evento = registrar_evento
    app.state.cfg_web = cfg
    app.state.destinos = {"rastreador": conectores.rastreador, "wiki": conectores.wiki}

    for modulo in (sessao, projetos, entrevistas, requisitos, diagramas, historico):
        app.include_router(modulo.router)
    app.mount("/static", StaticFiles(directory=_ESTATICOS), name="static")
    erros.registrar(app)
    app.add_exception_handler(LoginInvalido, sessao.login_recusado)  # depois de erros: status vem da exceção

    # A última camada adicionada fica por fora: cabeçalhos envolvem tudo, inclusive o 413 e o 500.
    app.add_middleware(
        SessionMiddleware,
        secret_key=chave,
        session_cookie="estudio_sessao",
        max_age=int(timedelta(hours=cfg.sessao_horas).total_seconds()),
        # O retorno do provedor é navegação vinda de outro site: com Strict o cookie não chega e o state se perde.
        same_site="lax" if externo else "strict",
        https_only=not cfg.modo_dev,
    )
    app.add_middleware(LimiteCorpo, limite=cfg.max_arquivos * estudio.limite_upload + 1024 * 1024)
    app.add_middleware(CabecalhosSeguranca, hsts=not cfg.modo_dev, csp=politica_csp(externo))
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # a URL de busca leva a pergunta na query string
    cfg = ConfiguracaoWeb()
    uvicorn.run(criar_app(cfg), host=cfg.host, port=cfg.porta, server_header=False, proxy_headers=False)


if __name__ == "__main__":
    main()
