from __future__ import annotations

import re
from collections.abc import Callable
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import FormData, UploadFile

from estudio.domain.models import (
    Aceite,
    Entrevista,
    NaturezaPergunta,
    Pergunta,
    PropostaSkill,
    PropostaVerdades,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoEntrevista,
    Usuario,
)
from estudio.domain.states import maquina
from estudio.pipeline.analisar import Analise
from estudio.pipeline.desfecho import diferencas, sha256
from estudio.pipeline.ingest import EXTENSOES
from estudio.pipeline.questionamento import RESPONDIDAS, progresso, trava
from estudio.prompts import ACEITE
from estudio.servicos import (
    ANTES_DA_ANALISE,
    CRIAR,
    EVENTO_ALTERAR,
    RESPONDER,
    AcessoNegado,
    Arquivo,
    AvaliacaoInvalida,
    DesfechoConfirmado,
    DesfechoMontado,
    DesfechoSemImpressao,
    EstadoEnvio,
    Estudio,
    ciclo_seguinte,
    permitido,
    por_chat,
)
from estudio.store.workspace import NaoEncontrado, Workspace
from estudio.tarefas import Resultado
from estudio.web.apresentacao import (
    PARTICIPOU,
    ROTULOS_ETAPAS,
    SECOES_DA_SKILL,
    SKILL_VAZIA,
    arvore,
    escolha_do_rascunho,
    evidencia_href,
    itens_bloqueio,
    linhas_diff,
    passos_entrevista,
    texto_envio,
)
from estudio.web.base import (
    PERGUNTA,
    EntrevistaId,
    EstudioDep,
    PerguntaId,
    ProjetoId,
    UsuarioDep,
    avisar,
    campos,
    destinos_publicacao,
    exigir_projeto_livre,
    ir,
    pagina,
    url_tarefa,
)
from estudio.web.formularios import Devolver, Publicar, skills

router = APIRouter(prefix="/projetos/{projeto_id}/entrevistas/{entrevista_id}")
_PERGUNTA = re.compile(PERGUNTA)

ETAPAS: dict[str, tuple[str, ...]] = {
    "analisar": (
        "requisitos",
        "processos",
        "sequencias",
        "workflows",
        "jornadas",
        "perguntas",
        "sugerir_rnf",
        "glossario",
        "gravar",
    ),
    "iniciar_questionamento": ("resolver_fato", "gravar"),
    "responder": ("incorporar_resposta", "materializar_rnf", "avaliar_impacto", "resolver_fato", "gravar"),
    "avaliar_alteracao": ("avaliar_impacto",),
    "confirmar_alteracao": ("incorporar_resposta", "materializar_rnf", "resolver_fato", "gravar"),
    "publicar": ("publicar", "gravar"),
    "aceitar": (*ACEITE, "gravar"),
    "enviar": ("enviar",),
}
ETAPAS["analisar_conversa"] = ETAPAS["analisar"]
ETAPAS["propor_verdades"] = ("verdades", "gravar")
ETAPAS["propor_skill"] = ("skill_projeto", "gravar")
# O evento do aceite formal em cada tipo de entrevista.
EVENTO_ACEITE = {
    TipoEntrevista.NEGOCIO: "aceitar",
    TipoEntrevista.FUNDACAO: "aceitar_verdades",
    TipoEntrevista.SKILL: "aceitar_skill",
}
# Onde o aceite e o envio dele aparecem: a fundação e a de skill mostram os dois na própria tela da entrevista.
_TELA_DO_ACEITE = {
    TipoEntrevista.NEGOCIO: "/aceitar",
    TipoEntrevista.FUNDACAO: "#verdades",
    TipoEntrevista.SKILL: "#skill",
}
_LER_PROPOSTA: dict[TipoEntrevista, Callable[[Workspace, str], PropostaVerdades | PropostaSkill]] = {
    TipoEntrevista.FUNDACAO: Workspace.ler_proposta_verdades,
    TipoEntrevista.SKILL: Workspace.ler_proposta_skill,
}
REENVIAR = "Tentar o envio de novo"
ESPERA_OCUPADO_S = 15


class ResumoAnalise(BaseModel):
    model_config = ConfigDict(extra="ignore")

    requisitos: dict[str, int] = {}
    diagramas: dict[str, int] = {}
    perguntas: int = 0
    lacunas_tecnicas: int = 0
    glossario: int = 0
    descartes: int = 0
    correcoes_de_fonte: int = 0
    falhas_de_tarefa: list[str] = []

    @property
    def total_requisitos(self) -> int:
        return sum(self.requisitos.values())

    @property
    def total_diagramas(self) -> int:
        return sum(self.diagramas.values())


def resultado_da_analise(analise: Analise, base: str) -> Resultado:
    r = analise.resultado
    diagramas = len(r.processos) + len(r.sequencias) + len(r.workflows) + len(r.jornadas)
    return Resultado(
        f"Análise concluída: {len(r.requisitos)} requisitos, {diagramas} diagramas e {len(r.perguntas)} perguntas.",
        base + "#relatorio",
        {"requisitos": len(r.requisitos), "diagramas": diagramas, "perguntas": len(r.perguntas)},
    )


def _base(projeto_id: str, entrevista_id: str) -> str:
    return f"/projetos/{projeto_id}/entrevistas/{entrevista_id}"


def _portao(estudio: Estudio, ws: Workspace, ent: Entrevista, usuario: Usuario) -> dict[str, object]:
    em_questionamento = ent.status is StatusEntrevista.EM_QUESTIONAMENTO
    bloqueios = estudio.bloqueios(ws, ent) if em_questionamento else []
    return {
        "em_questionamento": em_questionamento,
        "bloqueios": itens_bloqueio(bloqueios, ws.slug),
        "pode_confirmar": em_questionamento
        and "confirmar_entendimento" in maquina(ent).eventos(ent.status, usuario.papeis)
        and not bloqueios,
    }


def _aceite(ws: Workspace, ent: Entrevista) -> Aceite | None:
    if ent.status is not StatusEntrevista.ACEITA:
        return None
    try:
        return ws.ler_aceite(ent.id)
    except NaoEncontrado:
        return None


def _exigir_evento(ws: Workspace, entrevista_id: str, evento: str, usuario: Usuario) -> Entrevista:
    e = ws.ler_entrevista(entrevista_id)
    maquina(e).disparar(e.status, evento, usuario.papeis)
    return e


def _em_segundo_plano(
    request: Request,
    usuario: Usuario,
    projeto_id: str,
    entrevista_id: str,
    tipo: str,
    titulo: str,
    trabalho: Callable[[], Resultado],
    *,
    cancelavel: bool = True,
) -> Response:
    t = request.app.state.tarefas.submeter(
        tipo=tipo,
        titulo=titulo,
        usuario=usuario.login,
        projeto_id=projeto_id,
        entrevista_id=entrevista_id,
        etapas=[(chave, ROTULOS_ETAPAS[chave]) for chave in ETAPAS[tipo]],
        trabalho=trabalho,
        cancelavel=cancelavel,
    )
    return ir(url_tarefa(t.id))


@router.get("")
def entrevista(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    eventos = maquina(ent).eventos(ent.status, usuario.papeis)
    perguntas = estudio.com_rascunhos(projeto_id, ws.listar_perguntas(entrevista_id))
    try:
        relatorio = ws.ler_texto(f"entrevistas/{entrevista_id}/analise.md")
    except NaoEncontrado:
        relatorio = None
    analises = estudio.auditoria(projeto_id).consultar(
        acao="entrevista.analisar", entrevista_id=entrevista_id
    )
    negocio = ent.tipo is TipoEntrevista.NEGOCIO
    requisitos = estudio.requisitos_da_entrevista(ws, ent) if negocio else []
    questionando = ent.status is StatusEntrevista.EM_QUESTIONAMENTO
    sem_dona = estudio.requisitos_sem_dona(ws, ent) if "aceitar" in eventos else []
    aceite = EVENTO_ACEITE[ent.tipo]
    participou = aceite in eventos and bool(estudio.onde_participou(ws, ent, usuario.login))
    proposta = _proposta(ws, ent)
    vazia = aceite in eventos and isinstance(proposta, PropostaSkill) and not proposta.skill.itens
    if participou or vazia:
        eventos.remove(aceite)
    transcricoes = ws.listar_transcricoes(entrevista_id)
    if "carregar_transcricao" in eventos and por_chat(transcricoes):
        eventos.remove("carregar_transcricao")
    entrevistas = ws.listar_entrevistas()
    seguinte = ciclo_seguinte(entrevista_id, entrevistas)
    if "novo_ciclo" in eventos and seguinte:
        eventos.remove("novo_ciclo")
    pode_enviar = "enviar" in eventos
    if pode_enviar and not negocio:  # o aceite e o envio já estão nesta tela
        eventos.remove("enviar")
    return pagina(
        request,
        "entrevista.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": _base(projeto_id, entrevista_id),
            "passos": passos_entrevista(
                eventos, questionando, not (questionando and estudio.bloqueios(ws, ent))
            ),
            "motivo_aceite": PARTICIPOU if participou else SKILL_VAZIA if vazia else "",
            "sem_dona": sem_dona,
            "pode_carregar": "carregar_transcricao" in eventos,
            "pode_ciclo": "novo_ciclo" in eventos,
            "ciclo_seguinte": seguinte,
            "aceitos": ",".join(f".{x}" for x in sorted(EXTENSOES)),
            "limite_mb": estudio.limite_upload // (1024 * 1024),
            "limite_bytes": estudio.limite_upload,
            "max_arquivos": request.app.state.cfg_web.max_arquivos,
            "relatorio": relatorio,
            "analise": analises[-1] if analises else None,
            "resumo": ResumoAnalise.model_validate(analises[-1].detalhes) if analises else None,
            "transcricoes": transcricoes,
            "requisitos": requisitos,
            "por_status": {s: sum(r.status is s for r in requisitos) for s in StatusRequisito},
            "progresso": progresso(perguntas),
            "rotulos_etapas": ROTULOS_ETAPAS,
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
            "media_analise": estudio.media_por_analise(),
            "skills": estudio.skills_para_escolher(projeto_id),
            "skills_marcadas": estudio.skills_da_entrevista(ent).ids,
            "skills_travadas": ent.status not in ANTES_DA_ANALISE,
            "pode_trocar_skills": negocio
            and ent.status in ANTES_DA_ANALISE
            and permitido(usuario, CRIAR),
            "negocio": negocio,
            "proposta": proposta,
            "verdades_aceitas": [v for v in ws.listar_verdades() if v.entrevista_id == ent.id],
            "secoes_da_skill": SECOES_DA_SKILL,
            "dona_da_transcricao": {t: e.id for e in entrevistas for t in e.transcricoes},
            "envio": estudio.situacao_envio(projeto_id, entrevista_id)
            if not negocio and _aceite(ws, ent)
            else None,
            "envio_automatico": estudio.repositorio().push_no_aceite,
            "pode_enviar": pode_enviar,
        },
    )


def _proposta(ws: Workspace, ent: Entrevista) -> PropostaVerdades | PropostaSkill | None:
    ler = _LER_PROPOSTA.get(ent.tipo)
    if ler is None:
        return None
    try:
        return ler(ws, ent.id)
    except NaoEncontrado:
        return None


def propor_verdades_em_segundo_plano(
    request: Request, usuario: Usuario, estudio: Estudio, projeto_id: str, entrevista_id: str
) -> Response:
    def trabalho() -> Resultado:
        p = estudio.propor_verdades(usuario, projeto_id, entrevista_id)
        return Resultado(
            f"Proposta pronta: {len(p.verdades)} verdade(s) para o aceite, {len(p.revogadas)} a revogar e "
            f"{len(p.descartes)} descartada(s).",
            _base(projeto_id, entrevista_id) + "#verdades",
            {"verdades": len(p.verdades), "revogadas": len(p.revogadas), "descartes": len(p.descartes)},
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "propor_verdades",
        f"Verdades propostas por {entrevista_id}",
        trabalho,
    )


@router.post("/verdades/propor")
def propor_verdades(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_evento(estudio.workspace(projeto_id), entrevista_id, "propor_verdades", usuario)
    return propor_verdades_em_segundo_plano(request, usuario, estudio, projeto_id, entrevista_id)


@router.post("/verdades/aceitar")
def aceitar_verdades(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    r = estudio.aceitar_verdades(usuario, projeto_id, entrevista_id)
    avisar(
        request,
        f"Verdades aceitas, com a tag {r.aceite.tag}. Elas valem para as próximas análises do projeto. "
        + texto_envio(r.envio, estudio.repositorio().push_no_aceite),
        "alerta" if r.envio.estado is EstadoEnvio.FALHOU else "sucesso",
    )
    return ir(_base(projeto_id, entrevista_id))


def propor_skill_em_segundo_plano(
    request: Request, usuario: Usuario, estudio: Estudio, projeto_id: str, entrevista_id: str
) -> Response:
    def trabalho() -> Resultado:
        p = estudio.propor_skill(usuario, projeto_id, entrevista_id)
        return Resultado(
            f"Proposta pronta: skill {p.skill.nome} {p.skill.versao} com {len(p.skill.itens)} item(ns) para o aceite, "
            f"{len(p.retirados)} a retirar e {len(p.descartes)} descartado(s).",
            _base(projeto_id, entrevista_id) + "#skill",
            {"itens": len(p.skill.itens), "retirados": len(p.retirados), "descartes": len(p.descartes)},
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "propor_skill",
        f"Skill proposta por {entrevista_id}",
        trabalho,
    )


@router.post("/skill/propor")
def propor_skill(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_evento(estudio.workspace(projeto_id), entrevista_id, "propor_skill", usuario)
    return propor_skill_em_segundo_plano(request, usuario, estudio, projeto_id, entrevista_id)


@router.post("/skill/aceitar")
def aceitar_skill(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    r = estudio.aceitar_skill(usuario, projeto_id, entrevista_id)
    avisar(
        request,
        f"Skill aceita, com a tag {r.aceite.tag}. As entrevistas deste projeto já podem escolhê-la. "
        + texto_envio(r.envio, estudio.repositorio().push_no_aceite),
        "alerta" if r.envio.estado is EstadoEnvio.FALHOU else "sucesso",
    )
    return ir(_base(projeto_id, entrevista_id) + "#skill")


@router.post("/skills")
def trocar_skills(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    estudio.definir_skills(usuario, projeto_id, entrevista_id, skills(request.state.form))
    avisar(request, "Skills da entrevista atualizadas.")
    return ir(_base(projeto_id, entrevista_id) + "#skills")


@router.post("/transcricoes")
def carregar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    enviados = [u for u in request.state.form.getlist("arquivos") if isinstance(u, UploadFile) and u.filename]
    # Ler um byte além do limite basta para a ingestão recusar o arquivo grande sem carregá-lo inteiro.
    arquivos = [Arquivo(u.filename or "", u.file.read(estudio.limite_upload + 1)) for u in enviados]
    transcricoes = estudio.carregar_transcricoes(usuario, projeto_id, entrevista_id, arquivos)
    pii = sum(t.pii_removidas for t in transcricoes)
    avisar(
        request,
        f"{len(transcricoes)} transcrição(ões) carregada(s): {', '.join(t.id for t in transcricoes)}. "
        f"{pii} dado(s) pessoal(is) removido(s) antes de gravar.",
    )
    return ir(_base(projeto_id, entrevista_id) + "#transcricoes")


@router.post("/analisar")
def analisar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_evento(estudio.workspace(projeto_id), entrevista_id, "analisar", usuario)

    def trabalho() -> Resultado:
        analise = estudio.analisar_entrevista(usuario, projeto_id, entrevista_id)
        return resultado_da_analise(analise, _base(projeto_id, entrevista_id))

    return _em_segundo_plano(
        request, usuario, projeto_id, entrevista_id, "analisar", f"Análise de {entrevista_id}", trabalho
    )


@router.post("/questionamento/iniciar")
def iniciar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    _exigir_evento(estudio.workspace(projeto_id), entrevista_id, "iniciar_questionamento", usuario)

    def trabalho() -> Resultado:
        rodada = estudio.iniciar_questionamento(usuario, projeto_id, entrevista_id)
        return Resultado(
            f"Rodada {rodada.numero} aberta com {len(rodada.perguntas)} pergunta(s).",
            _base(projeto_id, entrevista_id) + "/questionamento",
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "iniciar_questionamento",
        f"Início do questionamento de {entrevista_id}",
        trabalho,
    )


@router.get("/questionamento")
def questionamento(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    aba: Annotated[str, Query(pattern=r"^(atual|anteriores)$")] = "atual",
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    perguntas = estudio.com_rascunhos(projeto_id, ws.listar_perguntas(entrevista_id))
    atual = max((p.rodada or 0 for p in perguntas), default=0)
    na_rodada = (StatusPergunta.ABERTA, StatusPergunta.RESPONDIDA)
    da_rodada = [p for p in perguntas if atual and p.rodada == atual and p.status in na_rodada]
    rodada_aberta = any(p.status is StatusPergunta.ABERTA for p in da_rodada)
    anteriores: dict[int, list[Pergunta]] = {}
    for p in sorted(perguntas, key=lambda p: (p.rodada or 0, p.id)):
        if p.status is StatusPergunta.DESCARTADA or (rodada_aberta and p.rodada == atual):
            continue
        if p.rodada or p.status in RESPONDIDAS:  # sem rodada: fato resolvido antes da rodada 1
            anteriores.setdefault(p.rodada or 0, []).append(p)
    base = _base(projeto_id, entrevista_id)
    fatos = [
        (
            p,
            evidencia_href(
                p.evidencia, f"/projetos/{projeto_id}/evidencias?url={quote(p.evidencia or '', safe='')}"
            ),
        )
        for p in perguntas
        if p.status is StatusPergunta.RESOLVIDA_POR_FONTE
    ]
    em_questionamento = ent.status is StatusEntrevista.EM_QUESTIONAMENTO
    return pagina(
        request,
        "questionamento.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": base,
            "atual": atual,
            "da_rodada": da_rodada,
            "abertas": [p for p in da_rodada if p.status is StatusPergunta.ABERTA],
            "anteriores": sorted(anteriores.items(), reverse=True),
            "aba": aba,
            "suspensas": [p for p in perguntas if p.status is StatusPergunta.SUSPENSA],
            "lacunas": [
                p
                for p in perguntas
                if p.natureza is NaturezaPergunta.TECNICA and p.status is StatusPergunta.ABERTA
            ],
            "progresso": progresso(perguntas),
            "pela_area": sum(p.status is StatusPergunta.RESPONDIDA for p in perguntas),
            "rascunhos": {p.id: escolha_do_rascunho(p) for p in da_rodada},
            "fatos": fatos,
            "respondidas": RESPONDIDAS,
            "pode_alterar": EVENTO_ALTERAR in maquina(ent).eventos(ent.status, usuario.papeis),
            "pode_responder": em_questionamento and permitido(usuario, RESPONDER),
            **_portao(estudio, ws, ent, usuario),
            "fronteira_vazia": em_questionamento and not any(trava(p) for p in perguntas),
            "tem_questionario": atual > 0
            and f"questionarios/{entrevista_id}-rodada-{atual:02d}.md" in ws.arquivos(),
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
            "custo_entrevista": estudio.custo_entrevista(projeto_id, entrevista_id).total,
        },
    )


@router.post("/questionamento/responder")
def responder(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    if not permitido(usuario, RESPONDER):
        raise AcessoNegado("só a área de negócio responde às perguntas")
    respostas = _respostas(request.state.form)
    if not respostas:
        raise ValueError("escolha a resposta de pelo menos uma pergunta antes de enviar")
    perguntas = estudio.workspace(projeto_id).listar_perguntas(entrevista_id)
    rodada = max((p.rodada or 0 for p in perguntas), default=0)

    def trabalho() -> Resultado:
        nova = estudio.responder_perguntas(usuario, projeto_id, entrevista_id, respostas)
        registradas = f"{len(respostas)} resposta(s) registrada(s) como decisão."
        if nova:
            registradas += f" Rodada {nova.numero} aberta com {len(nova.perguntas)} pergunta(s)."
        return Resultado(registradas, _base(projeto_id, entrevista_id) + "/questionamento")

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "responder",
        f"Respostas da rodada {rodada} de {entrevista_id}",
        trabalho,
    )


def _respostas(form: FormData) -> dict[str, str]:
    """Campos escolha-PRG-NNNN ("sim", número da opção ou "outra") e texto-PRG-NNNN, validados."""
    respostas: dict[str, str] = {}
    for chave, escolha in form.items():
        if not chave.startswith("escolha-") or not isinstance(escolha, str):
            continue
        pid = chave.removeprefix("escolha-")
        if not _PERGUNTA.match(pid):
            raise ValueError(f"pergunta inválida: {pid!r}")
        if escolha == "outra":
            texto = str(form.get(f"texto-{pid}", "")).strip()
            if not texto:
                raise ValueError(f"{pid}: escreva a resposta ou escolha outra opção")
            respostas[pid] = texto[:2000]
        elif escolha == "sim" or escolha.isdigit():
            respostas[pid] = escolha
        else:
            raise ValueError(f"{pid}: escolha inválida")
    return respostas


def _pergunta(ws: Workspace, entrevista_id: str, pergunta_id: str) -> Pergunta:
    p = ws.ler_pergunta(pergunta_id)
    if p.entrevista_id != entrevista_id:
        raise NaoEncontrado(pergunta_id)
    return p


@router.post("/perguntas/{pergunta_id}/rascunho")
def rascunho(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    pergunta_id: PerguntaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    """Autosave da tela de questionamento, por fetch e sendBeacon. Responde JSON, sem redirecionar."""
    _pergunta(estudio.workspace(projeto_id), entrevista_id, pergunta_id)
    if (outra := request.app.state.tarefas.ativa(projeto_id)) is not None:
        motivo = (
            f"Rascunho não salvo ainda: o projeto está ocupado com “{outra.titulo}”. "
            f"O texto continua nesta página; nova tentativa em {ESPERA_OCUPADO_S} s."
        )
        return JSONResponse({"gravado": False, "espera_s": ESPERA_OCUPADO_S, "motivo": motivo})
    form = request.state.form
    texto = str(form.get("texto", ""))
    r = estudio.salvar_rascunho(usuario, projeto_id, pergunta_id, texto, forcar=form.get("forcar") == "1")
    return JSONResponse({"gravado": r.gravado, "espera_s": r.espera_s})


@router.get("/arvore")
def arvore_decisao(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    no: Annotated[str | None, Query(pattern=PERGUNTA)] = None,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    perguntas = estudio.com_rascunhos(projeto_id, ws.listar_perguntas(entrevista_id))
    sel = next((p for p in perguntas if p.id == no), None)
    if no and sel is None:
        raise NaoEncontrado(no)
    painel = None
    if sel is not None:
        por_id = {q.id: q for q in perguntas}
        afetados = [estudio.ler_item(ws, i) for i in sel.afeta]
        painel = {
            "decisoes": sorted(
                (d for d in ws.listar_decisoes() if d.pergunta_id == sel.id), key=lambda d: d.id
            ),
            "afetados": [a for a in afetados if a is not None],
            "aguarda": [d for d in sel.depende_de if d in por_id and trava(por_id[d])],
        }
    return pagina(
        request,
        "arvore.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": _base(projeto_id, entrevista_id),
            "grupos": arvore(perguntas),
            "sel": sel,
            "painel": painel,
            "progresso": progresso(perguntas),
            "respondidas": RESPONDIDAS,
            "pode_alterar": EVENTO_ALTERAR in maquina(ent).eventos(ent.status, usuario.papeis),
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
        },
    )


@router.get("/perguntas/{pergunta_id}/alterar")
def alterar_tela(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    pergunta_id: PerguntaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    avaliacao: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_-]{16,64}$")] = None,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    p = _pergunta(ws, entrevista_id, pergunta_id)
    av = estudio.avaliacao(usuario, projeto_id, avaliacao) if avaliacao else None
    if av is not None and av.pergunta.id != p.id:
        raise AvaliacaoInvalida("a avaliação é de outra pergunta")
    return pagina(
        request,
        "alterar.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": _base(projeto_id, entrevista_id),
            "p": p,
            "av": av,
            "justificativas": {v.pergunta_id: v.justificativa for v in av.impacto.veredictos} if av else {},
            "titulos": {q.id: q.titulo for q in ws.listar_perguntas(entrevista_id)},
            "pode_alterar": EVENTO_ALTERAR in maquina(ent).eventos(ent.status, usuario.papeis)
            and p.status in RESPONDIDAS,
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
        },
    )


@router.post("/perguntas/{pergunta_id}/alterar/avaliar")
def alterar_avaliar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    pergunta_id: PerguntaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    ws = estudio.workspace(projeto_id)
    _pergunta(ws, entrevista_id, pergunta_id)
    _exigir_evento(ws, entrevista_id, EVENTO_ALTERAR, usuario)
    form = request.state.form
    resposta = _respostas(form).get(pergunta_id)
    if resposta is None:
        raise ValueError(f"{pergunta_id}: escolha a nova resposta")
    motivo = str(form.get("motivo", ""))[:1000]
    if not motivo.strip():
        raise ValueError(f"{pergunta_id}: informe o motivo da alteração")
    base = _base(projeto_id, entrevista_id)

    def trabalho() -> Resultado:
        av = estudio.avaliar_alteracao(usuario, projeto_id, pergunta_id, resposta, motivo)
        prev = av.previsao
        return Resultado(
            f"Impacto avaliado: {len(prev.reabertas)} reaberta(s), {len(prev.mantidas)} mantida(s), "
            f"{len(prev.suspensas)} suspensa(s) e {len(av.impacto.novas)} nova(s). Confira e confirme.",
            f"{base}/perguntas/{pergunta_id}/alterar?avaliacao={av.token}",
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "avaliar_alteracao",
        f"Impacto da alteração de {pergunta_id}",
        trabalho,
    )


@router.post("/perguntas/{pergunta_id}/alterar/confirmar")
def alterar_confirmar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    pergunta_id: PerguntaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    token = str(request.state.form.get("avaliacao", ""))
    av = estudio.avaliacao(usuario, projeto_id, token)
    if av.pergunta.id != pergunta_id or av.entrevista_id != entrevista_id:
        raise AvaliacaoInvalida("a avaliação é de outra pergunta")

    def trabalho() -> Resultado:
        r = estudio.confirmar_alteracao(usuario, projeto_id, token)
        partes = [f"Resposta de {pergunta_id} alterada ({r.decisao.id})."]
        if r.cascata.reabertas:
            partes.append(f"Reabertas: {', '.join(r.cascata.reabertas)}.")
        if r.cascata.suspensas:
            partes.append(f"Suspensas: {', '.join(r.cascata.suspensas)}.")
        if r.novas:
            partes.append(f"Novas: {', '.join(n.id for n in r.novas)}.")
        if r.revisados:
            partes.append(f"Voltaram a rascunho: {', '.join(r.revisados)}.")
        if r.rejeitados:
            partes.append(f"Rejeitados: {', '.join(r.rejeitados)}.")
        if r.rodada:
            partes.append(f"Rodada {r.rodada.numero} aberta.")
        return Resultado(
            " ".join(partes), f"{_base(projeto_id, entrevista_id)}/arvore?no={pergunta_id}#painel"
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "confirmar_alteracao",
        f"Alteração da resposta de {pergunta_id}",
        trabalho,
    )


@router.get("/questionamento/rodadas/{numero}")
def questionario(
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    numero: Annotated[int, Path(ge=1, le=99)],
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    nome = f"{entrevista_id}-rodada-{numero:02d}.md"
    texto = estudio.workspace(projeto_id).ler_texto(f"questionarios/{nome}")
    return Response(
        texto,
        media_type="text/markdown; charset=utf-8",
        headers={"content-disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/confirmar")
def confirmar_tela(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    base = _base(projeto_id, entrevista_id)
    desfecho = estudio.desfecho(ws, ent)
    return pagina(
        request,
        "confirmar.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": base,
            "desfecho": desfecho,
            "desfecho_sha256": sha256(desfecho),
            **_portao(estudio, ws, ent, usuario),
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
        },
    )


@router.post("/confirmar")
def confirmar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    estudio.confirmar_entendimento(usuario, projeto_id, entrevista_id, _desfecho_da_tela(request))
    avisar(request, "Entendimento compartilhado confirmado. A entrevista segue para o aceite.")
    return ir(_base(projeto_id, entrevista_id))


@router.post("/reabrir")
def reabrir(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    estudio.reabrir_questionamento(usuario, projeto_id, entrevista_id)
    avisar(request, "Questionamento reaberto.")
    return ir(_base(projeto_id, entrevista_id) + "/questionamento")


@router.get("/aceitar")
def aceitar_tela(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    eventos = maquina(ent).eventos(ent.status, usuario.papeis)
    participou = "aceitar" in eventos and bool(estudio.onde_participou(ws, ent, usuario.login))
    desfecho = estudio.desfecho_do_aceite(ws, ent)
    mudancas, diff = [], []
    if ent.status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO:
        match desfecho:
            case DesfechoConfirmado(mudancas=[_, *_]):
                mudancas = desfecho.mudancas
                diff = diferencas(desfecho.texto, estudio.desfecho(ws, ent))
            case DesfechoSemImpressao():
                diff = desfecho.diff
    aceite = _aceite(ws, ent)
    return pagina(
        request,
        "aceitar.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": _base(projeto_id, entrevista_id),
            "desfecho": desfecho.texto,
            "desfecho_sha256": sha256(desfecho.texto),
            "montado": isinstance(desfecho, DesfechoMontado),
            "mudancas": [(m, _href_do_item(projeto_id, m.id)) for m in mudancas],
            "divergencia": linhas_diff("\n".join(diff)),
            "pode_aceitar": "aceitar" in eventos and not participou and not desfecho.divergencias,
            "motivo_aceite": PARTICIPOU if participou else "",
            "pode_devolver": "devolver" in eventos,
            "sem_dona": estudio.requisitos_sem_dona(ws, ent) if "aceitar" in eventos else [],
            "requisitos": [
                r
                for r in estudio.requisitos_da_entrevista(ws, ent)
                if r.status is not StatusRequisito.REJEITADO
            ],
            "aceite": aceite,
            "proxima_tag": ws.proxima_tag_aceite(entrevista_id),
            "diagramas": [ws.ler_diagrama(d) for d in aceite.diagramas] if aceite else [],
            "envio": estudio.situacao_envio(projeto_id, entrevista_id) if aceite else None,
            "envio_automatico": estudio.repositorio().push_no_aceite,
            "pode_enviar": "enviar" in eventos,
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
        },
    )


def _desfecho_da_tela(request: Request) -> str | None:
    return str(request.state.form.get("desfecho", "")) or None


def _href_do_item(projeto_id: str, item_id: str) -> str:
    return f"/projetos/{projeto_id}/{'decisoes' if item_id.startswith('DEC-') else 'requisitos'}/{item_id}"


@router.post("/devolver")
def devolver(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    form = request.state.form
    f = Devolver.model_validate(
        {"motivo": form.get("motivo", ""), "afeta": [v for v in form.getlist("afeta") if isinstance(v, str)]}
    )
    p = estudio.devolver(usuario, projeto_id, entrevista_id, f.motivo, f.afeta)
    avisar(
        request,
        f"Entrevista devolvida à área: a pergunta {p.id} abriu a rodada {p.rodada} do questionamento. "
        "O aceite volta quando a área responder e confirmar de novo.",
    )
    return ir(_base(projeto_id, entrevista_id))


@router.post("/aceitar")
def aceitar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    visto = _desfecho_da_tela(request)
    estudio.verificar_aceite(usuario, projeto_id, entrevista_id, visto)
    tela = _base(projeto_id, entrevista_id) + "/aceitar"

    def trabalho() -> Resultado:
        r = estudio.aceitar(usuario, projeto_id, entrevista_id, visto)
        a = r.aceite
        return Resultado(
            f"Entrevista aceita: {len(r.aprovados)} requisito(s) aprovado(s), {len(a.diagramas)} diagrama(s) "
            f"definitivo(s) e a tag {a.tag}. {texto_envio(r.envio, estudio.repositorio().push_no_aceite)}",
            tela,
            {
                "ok": r.envio.estado is not EstadoEnvio.FALHOU,
                "acao": REENVIAR,
                "tag": a.tag,
                "aprovados": r.aprovados,
                "diagramas": a.diagramas,
                "envio": r.envio.estado.value,
            },
        )

    return _em_segundo_plano(
        request, usuario, projeto_id, entrevista_id, "aceitar", f"Aceite de {entrevista_id}", trabalho
    )


@router.post("/enviar")
def enviar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    ws = estudio.workspace(projeto_id)
    _exigir_evento(ws, entrevista_id, "enviar", usuario)

    def trabalho() -> Resultado:
        envio = estudio.enviar(usuario, projeto_id, entrevista_id)
        return Resultado(
            texto_envio(envio),
            _base(projeto_id, entrevista_id) + _TELA_DO_ACEITE[ws.ler_entrevista(entrevista_id).tipo],
            {"ok": envio.estado is not EstadoEnvio.FALHOU, "acao": REENVIAR, "envio": envio.estado.value},
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "enviar",
        f"Envio de {entrevista_id} ao repositório remoto",
        trabalho,
        cancelavel=False,
    )


@router.get("/publicar")
def publicar_tela(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    requisitos = estudio.requisitos_da_entrevista(ws, ent)
    return pagina(
        request,
        "publicar.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "base": _base(projeto_id, entrevista_id),
            "pode_publicar": "publicar" in maquina(ent).eventos(ent.status, usuario.papeis),
            "aprovados": [r for r in requisitos if r.status is StatusRequisito.APROVADO],
            "publicados": [r for r in requisitos if r.publicacoes],
            "pendentes": [r for r in requisitos if r.status is StatusRequisito.RASCUNHO],
            "chave": request.app.state.cfg_web.chave_rastreador,
            "destinos": destinos_publicacao(estudio),
            "tarefa_ativa": request.app.state.tarefas.ativa(projeto_id),
        },
    )


@router.post("/publicar")
def publicar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: Publicar = campos(request, Publicar)
    _exigir_evento(estudio.workspace(projeto_id), entrevista_id, "publicar", usuario)

    def trabalho() -> Resultado:
        pub = estudio.publicar(usuario, projeto_id, entrevista_id, chave_rastreador=f.chave_rastreador)
        return Resultado(
            f"{len(pub.requisitos)} requisito(s) publicado(s) no rastreador e na wiki. "
            f"{texto_envio(pub.envio, estudio.repositorio().push_no_aceite)}",
            _base(projeto_id, entrevista_id) + "/publicar",
            {"requisitos": pub.requisitos, "envio": pub.envio.estado.value},
        )

    return _em_segundo_plano(
        request,
        usuario,
        projeto_id,
        entrevista_id,
        "publicar",
        f"Publicação de {entrevista_id}",
        trabalho,
        cancelavel=False,
    )
