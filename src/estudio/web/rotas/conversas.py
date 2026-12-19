from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse, Response

from estudio.domain.models import (
    Enquadramento,
    Entrevista,
    ProcessoBPMN,
    Segmento,
    StatusConversa,
    TipoEntrevista,
    Usuario,
)
from estudio.domain.states import CONVERSA, TransicaoInvalida, maquina
from estudio.pipeline.conversa import Conversa, exigir_ilustravel, exigir_versao
from estudio.servicos import CRIAR, AcessoNegado, Estudio, Ocupado, expira_em, permitido
from estudio.store.conversas import ConversaIlegivel
from estudio.store.workspace import NaoEncontrado
from estudio.tarefas import PedidoTurno, Resultado, SituacaoTurno, UltimoTurno
from estudio.web.apresentacao import ROTULOS_ETAPAS, TEXTOS_DA_CONVERSA
from estudio.web.base import (
    EntrevistaId,
    EstudioDep,
    ProjetoId,
    UsuarioDep,
    campos,
    exigir_projeto_livre,
    ir,
    pagina,
    url_tarefa,
)
from estudio.web.conversa_visao import em_rodadas
from estudio.web.formularios import Descarte, Enquadrar, Fala, NovaConversa, Versao, skills
from estudio.web.rotas.entrevistas import (
    ETAPAS,
    propor_skill_em_segundo_plano,
    propor_verdades_em_segundo_plano,
    resultado_da_analise,
)

router = APIRouter(prefix="/projetos/{projeto_id}")

# O que a conversa encerrada dispara em cada tipo de entrevista.
EVENTO_DO_FIM = {
    TipoEntrevista.NEGOCIO: "analisar_conversa",
    TipoEntrevista.FUNDACAO: "propor_verdades_da_conversa",
    TipoEntrevista.SKILL: "propor_skill_da_conversa",
}


def _evento_do_fim(ent: Entrevista) -> str:
    return EVENTO_DO_FIM[ent.tipo]


def _base(projeto_id: str, entrevista_id: str) -> str:
    return f"/projetos/{projeto_id}/entrevistas/{entrevista_id}"


def _conversa(projeto_id: str, entrevista_id: str) -> str:
    return _base(projeto_id, entrevista_id) + "/conversa"


def _chave(projeto_id: str, entrevista_id: str) -> str:
    return f"{projeto_id}/{entrevista_id}"


_AGUARDE = "Aguarde o entrevistador terminar a resposta antes de enviar outra coisa."


class Situacao(StrEnum):
    LIVRE = "livre"
    OCUPADO = "ocupado"
    SEM_RESPOSTA = "sem_resposta"


@dataclass(frozen=True)
class Vez:
    situacao: Situacao
    versao: str
    ultimo: UltimoTurno | None
    falhou: UltimoTurno | None = None


def _vez(estado: UltimoTurno | None, c: Conversa) -> Vez:
    versao = f"{c.versao}:{estado.situacao.value if estado else ''}"
    if estado is not None and estado.ativo:
        return Vez(Situacao.OCUPADO, versao, estado)
    falhou = estado is not None and estado.situacao is SituacaoTurno.FALHOU and estado.versao == c.versao
    situacao = Situacao.SEM_RESPOSTA if c.aguardando else Situacao.LIVRE
    return Vez(situacao, versao, estado, estado if falhou else None)


def expirar(app: FastAPI) -> None:
    for e in app.state.estudio.expirar_conversas(ocupado(app)):
        app.state.conversas.limpar(_chave(e.projeto_id, e.entrevista_id))


def ocupado(app: FastAPI) -> Ocupado:
    def conferir(projeto_id: str, entrevista_id: str) -> bool:
        turno = app.state.conversas.estado(_chave(projeto_id, entrevista_id))
        return app.state.tarefas.ativa(projeto_id) is not None or (turno is not None and turno.ativo)

    return conferir


def _versao_registrada(estudio: Estudio, projeto_id: str, entrevista_id: str) -> str:
    try:
        return estudio.versao_registrada(projeto_id, entrevista_id)
    except ConversaIlegivel:
        return ""


def _exigir_vez(request: Request, projeto_id: str, entrevista_id: str) -> None:
    estado = request.app.state.conversas.estado(_chave(projeto_id, entrevista_id))
    if estado is not None and estado.ativo:
        raise TransicaoInvalida(_AGUARDE)


def _responder(
    request: Request,
    usuario: Usuario,
    estudio: Estudio,
    projeto_id: str,
    entrevista_id: str,
    versao: str | None = None,
) -> None:
    if versao is None:
        versao = estudio.conversa(projeto_id, entrevista_id).versao
    if not request.app.state.conversas.submeter(
        _chave(projeto_id, entrevista_id),
        lambda: estudio.responder_conversa(usuario, projeto_id, entrevista_id, versao),
        pedido=PedidoTurno.RESPOSTA,
        versao=versao,
    ):
        raise TransicaoInvalida(
            "O entrevistador já está trabalhando nesta conversa. O que você enviou ficou gravado: "
            "peça a resposta de novo quando ele terminar."
        )


def _analisar(
    request: Request, usuario: Usuario, estudio: Estudio, projeto_id: str, entrevista_id: str
) -> Response:
    def trabalho() -> Resultado:
        analise = estudio.analisar_conversa(usuario, projeto_id, entrevista_id)
        return resultado_da_analise(analise, _base(projeto_id, entrevista_id))

    t = request.app.state.tarefas.submeter(
        tipo="analisar_conversa",
        titulo=f"Análise da conversa de {entrevista_id}",
        usuario=usuario.login,
        projeto_id=projeto_id,
        entrevista_id=entrevista_id,
        etapas=[(chave, ROTULOS_ETAPAS[chave]) for chave in ETAPAS["analisar_conversa"]],
        trabalho=trabalho,
    )
    return ir(url_tarefa(t.id))


_TRABALHO_DO_FIM = {
    TipoEntrevista.NEGOCIO: _analisar,
    TipoEntrevista.FUNDACAO: propor_verdades_em_segundo_plano,
    TipoEntrevista.SKILL: propor_skill_em_segundo_plano,
}


def _depois_do_fim(
    request: Request, usuario: Usuario, estudio: Estudio, projeto_id: str, entrevista_id: str
) -> Response:
    tipo = estudio.workspace(projeto_id).ler_entrevista(entrevista_id).tipo
    return _TRABALHO_DO_FIM[tipo](request, usuario, estudio, projeto_id, entrevista_id)


@router.post("/conversas")
def nova(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovaConversa = campos(request, NovaConversa)
    entrevista = estudio.iniciar_conversa(usuario, projeto_id, f.intencao, skills=skills(request.state.form))
    _responder(request, usuario, estudio, projeto_id, entrevista.id)
    return ir(_conversa(projeto_id, entrevista.id) + "#fala")


@router.post("/entrevistas/{entrevista_id}/ciclos")
def ciclo(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovaConversa = campos(request, NovaConversa)
    anterior = estudio.workspace(projeto_id).ler_entrevista(entrevista_id)
    do_projeto = {
        TipoEntrevista.FUNDACAO: estudio.criar_fundacao,
        TipoEntrevista.SKILL: estudio.mudar_skill,
    }.get(anterior.tipo)
    if do_projeto:
        entrevista = do_projeto(
            usuario,
            projeto_id,
            entrevistados=anterior.entrevistados,
            data=estudio.relogio().date().isoformat(),
            ciclo_de=entrevista_id,
        )
        estudio.abrir_conversa(usuario, projeto_id, entrevista.id, f.intencao)
    else:
        entrevista = estudio.iniciar_conversa(
            usuario, projeto_id, f.intencao, ciclo_de=entrevista_id, skills=skills(request.state.form)
        )
    _responder(request, usuario, estudio, projeto_id, entrevista.id)
    return ir(_conversa(projeto_id, entrevista.id) + "#fala")


@router.post("/entrevistas/{entrevista_id}/conversa/iniciar")
def iniciar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_vez(request, projeto_id, entrevista_id)
    f: NovaConversa = campos(request, NovaConversa)
    estudio.abrir_conversa(usuario, projeto_id, entrevista_id, f.intencao)
    _responder(request, usuario, estudio, projeto_id, entrevista_id)
    return ir(_conversa(projeto_id, entrevista_id) + "#fala")


@router.get("/entrevistas/{entrevista_id}/conversa")
def conversa(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    formato: Annotated[Literal["json"] | None, Query()] = None,
    ilustracao: Annotated[int | None, Query(ge=1, le=999)] = None,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    chave = _chave(projeto_id, entrevista_id)
    turno = request.app.state.conversas.estado(chave)
    pode_descartar_agora = "descartar_conversa" in maquina(ent).eventos(ent.status, usuario.papeis)
    versao_registrada = (
        _versao_registrada(estudio, projeto_id, entrevista_id)
        if formato is None and pode_descartar_agora
        else ""
    )
    try:
        c, ilegivel = estudio.conversa(projeto_id, entrevista_id), None
    except ConversaIlegivel as e:
        c, ilegivel = Conversa(), str(e)
    depois = request.app.state.conversas.estado(chave)
    vez = _vez(depois if depois is not None and depois.ativo else turno, c)
    if formato == "json":
        return JSONResponse({"versao": vez.versao, "esperando": vez.situacao is Situacao.OCUPADO})
    eventos = CONVERSA.eventos(c.status, usuario.papeis)
    tarefa_ativa = request.app.state.tarefas.ativa(projeto_id)
    livre = vez.situacao is Situacao.LIVRE
    numero = min(ilustracao or len(c.ilustracoes), len(c.ilustracoes))
    escolhida = c.ilustracoes[numero - 1] if numero else None
    pode_descartar = vez.situacao is not Situacao.OCUPADO and pode_descartar_agora
    return pagina(
        request,
        "conversa.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "c": c,
            "rodadas": em_rodadas(c),
            "ilegivel": ilegivel,
            "temas": estudio.temas_da_conversa(projeto_id, entrevista_id, c),
            "expira_em": expira_em(c, ent, estudio.prazo_conversa),
            "vez": vez,
            "base": _base(projeto_id, entrevista_id),
            "conversa": _conversa(projeto_id, entrevista_id),
            "segmentos": list(Segmento),
            "tarefa_ativa": tarefa_ativa,
            "pode_iniciar": not c.turnos and "conversar" in maquina(ent).eventos(ent.status, usuario.papeis),
            "pode_enquadrar": livre and c.proposta is not None and "confirmar_enquadramento" in eventos,
            "pode_falar": livre and "falar" in eventos,
            "pode_ilustrar": vez.situacao is not Situacao.OCUPADO
            and c.ilustravel
            and permitido(usuario, CRIAR),
            "ilustracao": escolhida,
            "numero_ilustracao": numero,
            "notacao": _notacao(escolhida.diagrama) if escolhida else "",
            "pode_encerrar": livre and c.propoe_encerrar and "encerrar" in eventos,
            "pode_pedir": vez.situacao is Situacao.SEM_RESPOSTA and permitido(usuario, CRIAR),
            "pode_descartar": pode_descartar,
            "versao_registrada": versao_registrada if pode_descartar else "",
            "pode_analisar": c.status is StatusConversa.SUFICIENTE
            and tarefa_ativa is None
            and _evento_do_fim(ent) in maquina(ent).eventos(ent.status, usuario.papeis),
            "textos": TEXTOS_DA_CONVERSA[ent.tipo],
        },
    )


@router.post("/entrevistas/{entrevista_id}/conversa/enquadramento")
def enquadramento(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_vez(request, projeto_id, entrevista_id)
    f: Enquadrar = campos(request, Enquadrar)
    estudio.confirmar_enquadramento(
        usuario, projeto_id, entrevista_id, Enquadramento(**f.model_dump(exclude={"versao"})), f.versao
    )
    _responder(request, usuario, estudio, projeto_id, entrevista_id)
    return ir(_conversa(projeto_id, entrevista_id) + "#fala")


@router.post("/entrevistas/{entrevista_id}/conversa/falas")
def falar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    _exigir_vez(request, projeto_id, entrevista_id)
    f: Fala = campos(request, Fala)
    c = estudio.falar(usuario, projeto_id, entrevista_id, f.texto, f.versao)
    _responder(request, usuario, estudio, projeto_id, entrevista_id, c.versao)
    return ir(_conversa(projeto_id, entrevista_id) + "#fala")


def _notacao(diagrama: object) -> str:
    return "bpmn" if isinstance(diagrama, ProcessoBPMN) else "mmd"


@router.post("/entrevistas/{entrevista_id}/conversa/ilustrar")
def ilustrar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    _exigir_vez(request, projeto_id, entrevista_id)
    if not permitido(usuario, CRIAR):
        raise AcessoNegado("só a área conversa com o entrevistador")
    f: Versao = campos(request, Versao)
    c = estudio.conversa(projeto_id, entrevista_id)
    exigir_versao(c, f.versao)
    exigir_ilustravel(c)
    if not request.app.state.conversas.submeter(
        _chave(projeto_id, entrevista_id),
        lambda: estudio.ilustrar_conversa(usuario, projeto_id, entrevista_id, f.versao),
        pedido=PedidoTurno.ILUSTRACAO,
        versao=f.versao,
    ):
        raise TransicaoInvalida(_AGUARDE)
    return ir(_conversa(projeto_id, entrevista_id) + "#fala")


@router.get("/entrevistas/{entrevista_id}/conversa/ilustracoes/{numero}/fonte")
def fonte_ilustracao(
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    numero: Annotated[int, PathParam(ge=1, le=999)],
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ilustracoes = estudio.conversa(projeto_id, entrevista_id).ilustracoes
    if numero > len(ilustracoes):
        raise NaoEncontrado(f"a conversa de {entrevista_id} tem {len(ilustracoes)} diagrama(s)")
    diagrama = ilustracoes[numero - 1].diagrama
    midia = "application/xml" if _notacao(diagrama) == "bpmn" else "text/plain"
    return Response(estudio.renderizar(diagrama).fonte, media_type=f"{midia}; charset=utf-8")


@router.post("/entrevistas/{entrevista_id}/conversa/responder")
def pedir_de_novo(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    if not permitido(usuario, CRIAR):
        raise AcessoNegado("só a área conversa com o entrevistador")
    _exigir_vez(request, projeto_id, entrevista_id)
    f: Versao = campos(request, Versao)
    c = estudio.conversa(projeto_id, entrevista_id)
    exigir_versao(c, f.versao)
    if not c.aguardando:
        raise TransicaoInvalida("Nenhuma fala espera a resposta do entrevistador.")
    _responder(request, usuario, estudio, projeto_id, entrevista_id, f.versao)
    return ir(_conversa(projeto_id, entrevista_id) + "#fala")


@router.post("/entrevistas/{entrevista_id}/conversa/encerrar")
def encerrar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_vez(request, projeto_id, entrevista_id)
    f: Versao = campos(request, Versao)
    estudio.encerrar_conversa(usuario, projeto_id, entrevista_id, f.versao)
    return _depois_do_fim(request, usuario, estudio, projeto_id, entrevista_id)


@router.post("/entrevistas/{entrevista_id}/conversa/descartar")
def descartar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_vez(request, projeto_id, entrevista_id)
    f: Descarte = campos(request, Descarte)
    estudio.descartar_conversa(usuario, projeto_id, entrevista_id, f.motivo, ocupado(request.app), f.versao)
    request.app.state.conversas.limpar(_chave(projeto_id, entrevista_id))
    return ir(_conversa(projeto_id, entrevista_id))


@router.post("/entrevistas/{entrevista_id}/conversa/analisar")
def analisar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    ent = estudio.workspace(projeto_id).ler_entrevista(entrevista_id)
    maquina(ent).disparar(ent.status, _evento_do_fim(ent), usuario.papeis)
    if estudio.conversa(projeto_id, entrevista_id).status is not StatusConversa.SUFICIENTE:
        raise TransicaoInvalida(
            "A conversa ainda não terminou: a análise começa quando você concorda em encerrar."
        )
    return _depois_do_fim(request, usuario, estudio, projeto_id, entrevista_id)
