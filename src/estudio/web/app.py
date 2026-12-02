"""Aplicação web: `criar_app(cfg)` monta o Estúdio, a sessão e as proteções; `main()` serve em 127.0.0.1:8000."""

from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from estudio.config import ErroConfiguracao
from estudio.config.permissoes import Concessao
from estudio.connectors import ConfiguracaoConectores
from estudio.diagrams import renderizar
from estudio.llm import ConfiguracaoLLM
from estudio.servicos import Estudio
from estudio.tarefas import ArmazemTarefas, Executor, FalhaTarefa, FilaTurnos
from estudio.web import erros
from estudio.web.apresentacao import ROTULOS_ETAPAS
from estudio.web.auth import (
    Autenticacao,
    AutenticacaoDev,
    LoginInvalido,
    Permissoes,
    RegistrarEvento,
    sem_permissoes,
)
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb, ModoAuth, nome_dev, usuarios_dev
from estudio.web.oidc import AutenticacaoEntra, concessoes_das_regras, config_entra, regras_papel
from estudio.web.rotas import (
    auditoria,
    configuracoes,
    conversas,
    diagramas,
    entrevistas,
    historico,
    projetos,
    requisitos,
    sessao,
    tarefas,
)
from estudio.web.seguranca import CabecalhosSeguranca, LimiteCorpo, politica_csp, protegida

log = logging.getLogger("estudio.web")
INTERVALO_EXPIRACAO = timedelta(hours=1)
_ESTATICOS = Path(__file__).parent / "static"


def _autenticacao(
    cfg: ConfiguracaoWeb, cliente_idp: httpx.Client | None, permissoes: Permissoes
) -> Autenticacao:
    if cfg.modo_auth is ModoAuth.ENTRA:
        return AutenticacaoEntra(config_entra(cfg), cliente_idp or httpx.Client(timeout=10.0), permissoes)
    if not cfg.modo_dev:
        raise ConfiguracaoInvalida(
            "ESTUDIO_AUTH=dev só roda com ESTUDIO_MODO_DEV=true; fora do modo dev o login é pelo Entra ID "
            "(ESTUDIO_AUTH=entra)"
        )
    return AutenticacaoDev(usuarios_dev(cfg.usuarios_dev), permissoes, nome_dev)


def _permissoes_da_instalacao(cfg: ConfiguracaoWeb) -> list[Concessao]:
    if cfg.modo_auth is ModoAuth.ENTRA:
        return concessoes_das_regras(regras_papel(cfg.entra_papeis))
    return [
        Concessao(tipo="login", valor=u.login, papeis=u.papeis)
        for u in usuarios_dev(cfg.usuarios_dev).values()
    ]


def _permissoes_salvas(estudio: Estudio, modo: ModoAuth) -> Permissoes:
    store = estudio.configuracao
    if store is None:
        return sem_permissoes

    def ler() -> Sequence[Concessao]:
        try:
            return store.permissoes(modo=modo.value)
        except ErroConfiguracao as e:
            log.error("permissões salvas ilegíveis; o login segue só com as da instalação: %s", e)
            return ()

    return ler


def _falha(e: BaseException) -> FalhaTarefa:
    status, titulo, detalhe = erros.descrever(e)
    return FalhaTarefa(status=status, titulo=titulo, detalhe=detalhe)


def _expirar_conversas(estudio: Estudio, tarefas: Executor, parar: threading.Event) -> None:
    def ocupado(projeto_id: str) -> bool:
        return tarefas.ativa(projeto_id) is not None

    while True:
        try:
            estudio.expirar_conversas(ocupado)
        except Exception:
            log.exception("a expiração das conversas falhou; tenta de novo na próxima volta")
        if parar.wait(INTERVALO_EXPIRACAO.total_seconds()):
            return


@asynccontextmanager
async def _ciclo(app: FastAPI) -> AsyncIterator[None]:
    app.state.tarefas.iniciar()
    app.state.conversas.iniciar()
    app.state.parar_expiracao = threading.Event()
    app.state.expiracao = threading.Thread(
        target=_expirar_conversas,
        args=(app.state.estudio, app.state.tarefas, app.state.parar_expiracao),
        name="estudio-expira-conversas",
        daemon=True,
    )
    app.state.expiracao.start()
    yield
    app.state.parar_expiracao.set()
    app.state.conversas.encerrar()
    app.state.tarefas.encerrar()
    app.state.expiracao.join(5.0)


def _na_auditoria_global(estudio: Estudio) -> RegistrarEvento:
    def registrar(acao: str, usuario: str, detalhes: Mapping[str, object]) -> None:
        estudio.auditoria_global().registrar(usuario, acao, detalhes=dict(detalhes))

    return registrar


def criar_app(
    cfg: ConfiguracaoWeb | None = None,
    *,
    estudio: Estudio | None = None,
    llm: ConfiguracaoLLM | None = None,
    conectores: ConfiguracaoConectores | None = None,
    cliente_idp: httpx.Client | None = None,
    registrar_evento: RegistrarEvento | None = None,
) -> FastAPI:
    """`cliente_idp` fala com o Entra ID (testes passam um transporte falso). `registrar_evento` recebe os eventos
    `auth.*` das rotas de sessão; sem ele, os eventos vão para a auditoria global (`Estudio.auditoria_global`).

    Sem `llm` e `conectores`, o LLM, as fontes, o rastreador e a wiki vêm da configuração salva pela tela de
    Configurações (`estudio.config.ConfiguracaoStore`), com as variáveis `ESTUDIO_*` por cima."""
    cfg = cfg or ConfiguracaoWeb()
    estudio = estudio or Estudio.configurado(
        cfg.dados,
        renderizar,
        dominio=cfg.dominio,
        llm=llm,
        conectores=conectores,
        prazo_conversa=timedelta(days=cfg.conversa_prazo_dias),
    )
    autenticacao = _autenticacao(cfg, cliente_idp, _permissoes_salvas(estudio, cfg.modo_auth))
    externo = autenticacao.origem_externa
    if cfg.secret_key is None:
        log.warning("ESTUDIO_SECRET_KEY ausente: chave de sessão aleatória; as sessões caem ao reiniciar")
    chave = cfg.secret_key.get_secret_value() if cfg.secret_key else secrets.token_urlsafe(48)

    app = FastAPI(
        title="Estúdio de Requisitos",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(protegida(cfg.max_arquivos, configuracoes.CAMPOS_POR_ROTA))],
        lifespan=_ciclo,
    )
    app.state.estudio = estudio
    app.state.autenticacao = autenticacao
    app.state.registrar_evento = registrar_evento or _na_auditoria_global(estudio)
    app.state.cfg_web = cfg
    app.state.permissoes_base = _permissoes_da_instalacao(cfg)
    # Análise, rodada de respostas, alteração, publicação e teste de LLM rodam aqui, fora da requisição.
    app.state.tarefas = Executor(
        ArmazemTarefas(cfg.dados / "tarefas"), trabalhadores=2, rotulos=ROTULOS_ETAPAS, descrever=_falha
    )
    app.state.conversas = FilaTurnos(trabalhadores=2, descrever=_falha)

    for modulo in (
        sessao,
        projetos,
        entrevistas,
        conversas,
        requisitos,
        diagramas,
        historico,
        tarefas,
        configuracoes,
        auditoria,
    ):
        app.include_router(modulo.router)
    app.mount("/static", StaticFiles(directory=_ESTATICOS), name="static")
    # O navegador pede /favicon.ico por conta própria (num JSON aberto direto, por exemplo); sem isso, 404 no console.
    app.add_api_route(
        "/favicon.ico", lambda: RedirectResponse("/static/favicon.svg", 301), include_in_schema=False
    )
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
