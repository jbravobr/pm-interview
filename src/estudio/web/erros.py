"""Exceção vira página amigável com status 4xx/5xx, sem stack trace. O detalhe técnico fica só no log."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from estudio.config import ConfiguracaoNegada, ErroConfiguracao
from estudio.connectors import ErroConector
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ErroLLM
from estudio.pipeline.ingest import ArquivoInvalido
from estudio.pipeline.questionamento import PerguntaFechada
from estudio.servicos import (
    AcessoNegado,
    AvaliacaoInvalida,
    ConfirmacaoBloqueada,
    DesfechoDesatualizado,
    DesfechoDivergente,
    LLMNaoEscolhido,
    ProjetoMudou,
)
from estudio.store.auditoria import CadeiaQuebrada
from estudio.store.conversas import ConversaAdulterada, ConversaIlegivel
from estudio.store.workspace import CaminhoInvalido, ErroWorkspace, NaoEncontrado
from estudio.tarefas import TarefaEmAndamento
from estudio.web.auth import LoginInvalido
from estudio.web.base import NaoAutenticado, ir, mensagens_validacao, pagina
from estudio.web.seguranca import CorpoGrande, CsrfInvalido

log = logging.getLogger("estudio.web")

# Ordem da MRO decide: a classe mais específica ganha. `None` como mensagem: texto fixo, sem o detalhe.
_MAPA: dict[type[BaseException], tuple[int, str, str | None]] = {
    CsrfInvalido: (403, "Formulário expirado", "Recarregue a página e envie de novo."),
    AcessoNegado: (403, "Acesso negado", ""),
    LLMNaoEscolhido: (409, "Conecte o modelo de linguagem primeiro", ""),
    ConfiguracaoNegada: (
        403,
        "Configuração restrita à administração",
        "Só o papel admin vê e muda a configuração e a auditoria global. Peça a quem administra o Estúdio.",
    ),
    ErroConfiguracao: (400, "Configuração inválida", ""),
    TarefaEmAndamento: (409, "Já há uma tarefa em andamento neste projeto", ""),
    TransicaoInvalida: (409, "Ação não permitida agora", ""),
    ConfirmacaoBloqueada: (409, "O portão de confirmação ainda tem bloqueios", ""),
    DesfechoDivergente: (409, "O desfecho mudou depois da confirmação", ""),
    DesfechoDesatualizado: (409, "O desfecho mudou desde que a tela foi aberta", ""),
    PerguntaFechada: (409, "Pergunta já respondida", ""),
    ConversaAdulterada: (
        409,
        "A conversa não confere com a auditoria",
        "O arquivo da conversa mudou fora do Estúdio depois de gravado. A análise não roda sobre ele.",
    ),
    ConversaIlegivel: (409, "Conversa ilegível", ""),
    CadeiaQuebrada: (409, "A auditoria do projeto não confere", ""),
    AvaliacaoInvalida: (409, "Avaliação vencida ou desatualizada", ""),
    NaoEncontrado: (404, "Não encontrado", "O item pedido não existe neste projeto."),
    CaminhoInvalido: (400, "Endereço inválido", "O caminho ou a revisão pedida não é válida."),
    ArquivoInvalido: (400, "Arquivo recusado", ""),
    LoginInvalido: (400, "Login inválido", ""),
    CorpoGrande: (413, "Envio grande demais", ""),
    ErroConector: (502, "Serviço externo indisponível", ""),
    ErroLLM: (502, "Falha no modelo de linguagem", "Tente de novo em instantes."),
    ProjetoMudou: (
        409,
        "O projeto mudou durante a tarefa",
        (
            "Outra operação gravou no projeto enquanto esta rodava. Nada desta tarefa foi gravado: rode de novo. "
            "Os rascunhos continuam salvos."
        ),
    ),
    ErroWorkspace: (409, "Conflito no repositório do projeto", "Recarregue a página e tente de novo."),
    PermissionError: (403, "Acesso negado", ""),
    ValidationError: (400, "Dados inválidos", ""),
    ValueError: (400, "Dados inválidos", ""),
}


def _detalhe(e: BaseException, fixo: str | None) -> str:
    if fixo:
        return fixo
    if isinstance(e, ValidationError):
        return mensagens_validacao(e)
    if isinstance(e, ErroConector):
        return f"{e.conector}: {e.mensagem}"
    return str(e)[:400]


def descrever(e: BaseException) -> tuple[int, str, str]:
    """Status, título e detalhe amigáveis de uma exceção de domínio. Fora do mapa: 500 genérico."""
    linha = next((_MAPA[c] for c in type(e).__mro__ if c in _MAPA), None)
    if linha is None:
        return 500, "Erro inesperado", "A operação não foi concluída. O detalhe técnico ficou no log."
    status, titulo, fixo = linha
    return status, titulo, _detalhe(e, fixo)


def _erro(request: Request, status: int, titulo: str, detalhe: str) -> Response:
    return pagina(request, "erro.html", {"status": status, "titulo": titulo, "detalhe": detalhe}, status)


def registrar(app: FastAPI) -> None:
    @app.exception_handler(NaoAutenticado)
    async def _login(request: Request, e: NaoAutenticado) -> Response:
        return ir("/entrar")

    @app.exception_handler(RequestValidationError)
    async def _parametros(request: Request, e: RequestValidationError) -> Response:
        campos = sorted({str(erro["loc"][-1]) for erro in e.errors()})
        return _erro(request, 400, "Endereço ou dados inválidos", f"Verifique: {', '.join(campos)}.")

    @app.exception_handler(HTTPException)
    async def _http(request: Request, e: HTTPException) -> Response:
        titulo = {404: "Página não encontrada", 405: "Método não permitido"}.get(
            e.status_code, "Requisição inválida"
        )
        detalhe = e.detail if isinstance(e.detail, str) and e.status_code < 500 else ""
        return _erro(request, e.status_code, titulo, detalhe)

    async def _dominio(request: Request, e: Exception) -> Response:
        # O Starlette escolhe o handler pela MRO; `descrever` faz a mesma busca para achar a linha do mapa.
        status, titulo, detalhe = descrever(e)
        log.info("%s %s -> %d %s: %s", request.method, request.url.path, status, type(e).__name__, e)
        return _erro(request, status, titulo, detalhe)

    for classe in _MAPA:
        app.add_exception_handler(classe, _dominio)
