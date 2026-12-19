"""Peças comuns das rotas: ids validados na fronteira, dependências, renderização e avisos."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import jinja2
from fastapi import Depends, Request
from fastapi import Path as PathParam
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ValidationError
from starlette.datastructures import FormData

from estudio.config import DESCRITORES_CONEXAO
from estudio.config.metadados import nome_da_fonte
from estudio.domain.models import Usuario
from estudio.servicos import Estudio
from estudio.tarefas import Executor, TarefaEmAndamento
from estudio.web import apresentacao
from estudio.web.auth import token_csrf, usuario_da_sessao
from estudio.web.seguranca import CAMPO_CSRF

ProjetoId = Annotated[str, PathParam(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
EntrevistaId = Annotated[str, PathParam(pattern=r"^ENT-\d{4}$")]
RequisitoId = Annotated[str, PathParam(pattern=r"^(RF|RNF|RN)-\d{4}$")]
DiagramaId = Annotated[str, PathParam(pattern=r"^(PRC|SEQ|WFL|JOR)-\d{4}$")]
DecisaoId = Annotated[str, PathParam(pattern=r"^DEC-\d{4}$")]
VerdadeId = Annotated[str, PathParam(pattern=r"^VRD-\d{4}$")]
PerguntaId = Annotated[str, PathParam(pattern=r"^PRG-\d{4}$")]
Sha = Annotated[str, PathParam(pattern=r"^[0-9a-f]{7,40}$")]
REV = r"^(HEAD|[0-9a-f]{7,40})$"
PERGUNTA = r"^PRG-\d{4}$"
SPRITE = "/static/vendor/lucide/icones.svg"

_DIR = Path(__file__).parent
templates = Jinja2Templates(
    env=jinja2.Environment(
        loader=jinja2.FileSystemLoader(_DIR / "templates"),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
)
templates.env.globals.update(
    rotulo=apresentacao.rotulo,
    markdown=apresentacao.markdown,
    externo=apresentacao.externo,
    icone=lambda status: apresentacao.ICONES_PERGUNTA.get(status, ""),
    icone_de=apresentacao.icone_de,
    ciclo_entrevista=apresentacao.ciclo_entrevista,
    abas_da_entrevista=apresentacao.abas_entrevista,
    sprite=SPRITE,
    campo_csrf=CAMPO_CSRF,
    origem_custo=apresentacao.ORIGEM_CUSTO,
    texto_envio=apresentacao.texto_envio,
)
templates.env.filters.update(
    milhar=apresentacao.milhar,
    nome_da_fonte=nome_da_fonte,
    usd=apresentacao.usd,
    brl=apresentacao.brl,
    duracao_ms=apresentacao.duracao_ms,
)


class NaoAutenticado(Exception):
    pass


def estudio(request: Request) -> Estudio:
    return request.app.state.estudio


_NAO_LIDO = object()


def usuario_da_requisicao(request: Request) -> Usuario | None:
    """Lido uma vez por requisição: a rota e a página veem a mesma pessoa."""
    usuario = getattr(request.state, "usuario", _NAO_LIDO)
    if usuario is _NAO_LIDO:
        usuario = usuario_da_sessao(request.session, request.app.state.autenticacao)
        request.state.usuario = usuario
    return usuario  # type: ignore[return-value]


def usuario_atual(request: Request) -> Usuario:
    usuario = usuario_da_requisicao(request)
    if usuario is None:
        raise NaoAutenticado
    return usuario


def tarefas(request: Request) -> Executor:
    return request.app.state.tarefas


EstudioDep = Annotated[Estudio, Depends(estudio)]
UsuarioDep = Annotated[Usuario, Depends(usuario_atual)]
TarefasDep = Annotated[Executor, Depends(tarefas)]


def exigir_projeto_livre(request: Request, projeto_id: str) -> None:
    """Escrita síncrona num projeto com tarefa em andamento esperaria minutos pela trava do workspace.
    Em vez de prender a requisição, recusa com a mensagem de quem está rodando e desde quando."""
    if (outra := request.app.state.tarefas.ativa(projeto_id)) is not None:
        raise TarefaEmAndamento(outra)


def url_tarefa(tarefa_id: str) -> str:
    return f"/tarefas/{tarefa_id}"


def campos(request: Request, modelo: type[BaseModel]) -> Any:
    """Formulário já lido pela proteção CSRF, validado num modelo tipado."""
    form: FormData = request.state.form
    dados = {k: v for k, v in form.items() if isinstance(v, str) and k != CAMPO_CSRF}
    return modelo.model_validate(dados)


def avisar(request: Request, texto: str, tipo: str = "sucesso") -> None:
    request.session.setdefault("avisos", []).append({"texto": texto, "tipo": tipo})
    request.session["avisos"] = request.session["avisos"][-5:]


def ir(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def pagina(
    request: Request, nome: str, contexto: dict[str, Any] | None = None, status: int = 200
) -> HTMLResponse:
    usuario = usuario_da_requisicao(request)
    base = {
        "usuario": usuario,
        "llm": apresentacao.selo_llm(request.app.state.estudio.llm.info) if usuario else None,
        "csrf": token_csrf(request.session),
        "avisos": request.session.pop("avisos", []),
        "projeto": None,
        "secao": "",
    }
    return templates.TemplateResponse(request, nome, {**base, **(contexto or {})}, status_code=status)


def destinos_publicacao(estudio: Estudio) -> dict[str, str]:
    """Rótulo do rastreador e da wiki em uso, lidos da configuração (tela de Configurações e `ESTUDIO_*`)."""
    if estudio.configuracao is None:
        return {"rastreador": "não configurado", "wiki": "não configurada"}
    visao = estudio.configuracao.visao()
    return {
        papel: DESCRITORES_CONEXAO[tipo].rotulo if tipo in DESCRITORES_CONEXAO else tipo
        for papel, tipo in (("rastreador", visao.rastreador), ("wiki", visao.wiki))
    }


def mensagens_validacao(e: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in erro['loc']) or 'formulário'}: {erro['msg']}" for erro in e.errors()[:6]
    )
