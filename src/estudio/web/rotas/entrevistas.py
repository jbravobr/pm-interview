from __future__ import annotations

import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Request
from fastapi.responses import Response
from starlette.datastructures import UploadFile

from estudio.domain.models import StatusEntrevista, StatusPergunta, StatusRequisito
from estudio.domain.states import ENTREVISTA
from estudio.pipeline.ingest import EXTENSOES
from estudio.pipeline.questionamento import pode_confirmar
from estudio.servicos import RESPONDER, Arquivo, permitido
from estudio.store.workspace import NaoEncontrado
from estudio.web.apresentacao import EVENTOS_ENTREVISTA, evidencia_href
from estudio.web.base import (
    PERGUNTA,
    EntrevistaId,
    EstudioDep,
    ProjetoId,
    UsuarioDep,
    avisar,
    campos,
    ir,
    pagina,
)
from estudio.web.formularios import Publicar

router = APIRouter(prefix="/projetos/{projeto_id}/entrevistas/{entrevista_id}")
_PERGUNTA = re.compile(PERGUNTA)


def _base(projeto_id: str, entrevista_id: str) -> str:
    return f"/projetos/{projeto_id}/entrevistas/{entrevista_id}"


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
    eventos = ENTREVISTA.eventos(ent.status, usuario.papeis)
    perguntas = ws.listar_perguntas(entrevista_id)
    try:
        relatorio = ws.ler_texto(f"entrevistas/{entrevista_id}/analise.md")
    except NaoEncontrado:
        relatorio = None
    botoes = [
        {
            "rotulo": EVENTOS_ENTREVISTA[ev][0],
            "acao": f"{_base(projeto_id, entrevista_id)}/{EVENTOS_ENTREVISTA[ev][1]}",
            "habilitado": ev != "confirmar_entendimento" or pode_confirmar(perguntas),
        }
        for ev in eventos
        if ev in EVENTOS_ENTREVISTA
    ]
    return pagina(
        request,
        "entrevista.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "entrevistas",
            "e": ent,
            "botoes": botoes,
            "pode_carregar": "carregar_transcricao" in eventos,
            "pode_publicar": "publicar" in eventos,
            "aceitos": ",".join(f".{x}" for x in sorted(EXTENSOES)),
            "limite_mb": estudio.limite_upload // (1024 * 1024),
            "max_arquivos": request.app.state.cfg_web.max_arquivos,
            "relatorio": relatorio,
            "transcricoes": ws.listar_transcricoes(entrevista_id),
            "requisitos": estudio.requisitos_da_entrevista(ws, ent),
            "perguntas": perguntas,
            "questionando": ent.status is StatusEntrevista.EM_QUESTIONAMENTO,
        },
    )


@router.post("/transcricoes")
def carregar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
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
    return ir(_base(projeto_id, entrevista_id))


@router.post("/analisar")
def analisar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    analise = estudio.analisar_entrevista(usuario, projeto_id, entrevista_id)
    r = analise.resultado
    diagramas = len(r.processos) + len(r.sequencias) + len(r.workflows) + len(r.jornadas)
    avisar(
        request,
        f"Análise concluída: {len(r.requisitos)} requisitos, {diagramas} diagramas e {len(r.perguntas)} perguntas.",
    )
    return ir(_base(projeto_id, entrevista_id) + "#relatorio")


@router.post("/questionamento/iniciar")
def iniciar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    rodada = estudio.iniciar_questionamento(usuario, projeto_id, entrevista_id)
    avisar(request, f"Rodada {rodada.numero} aberta com {len(rodada.perguntas)} pergunta(s).")
    return ir(_base(projeto_id, entrevista_id) + "/questionamento")


@router.get("/questionamento")
def questionamento(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    perguntas = ws.listar_perguntas(entrevista_id)
    atual = max((p.rodada or 0 for p in perguntas), default=0)
    na_rodada = (StatusPergunta.ABERTA, StatusPergunta.RESPONDIDA)
    da_rodada = [p for p in perguntas if atual and p.rodada == atual and p.status in na_rodada]
    decisoes = {d.pergunta_id: d.id for d in ws.listar_decisoes()}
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
            "anteriores": [
                p
                for p in perguntas
                if p.status is StatusPergunta.RESPONDIDA and p.rodada and p.rodada < atual
            ],
            "fatos": fatos,
            "decisoes": decisoes,
            "pode_responder": em_questionamento and permitido(usuario, RESPONDER),
            "pode_confirmar": em_questionamento
            and "confirmar_entendimento" in ENTREVISTA.eventos(ent.status, usuario.papeis)
            and pode_confirmar(perguntas),
            "fronteira_vazia": em_questionamento and pode_confirmar(perguntas),
            "em_questionamento": em_questionamento,
            "tem_questionario": atual > 0
            and f"questionarios/{entrevista_id}-rodada-{atual:02d}.md" in ws.arquivos(),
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
    form = request.state.form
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
    nova = estudio.responder_perguntas(usuario, projeto_id, entrevista_id, respostas)
    registradas = f"{len(respostas)} resposta(s) registrada(s) como decisão."
    if nova:
        avisar(request, f"{registradas} Rodada {nova.numero} aberta com {len(nova.perguntas)} pergunta(s).")
    else:
        avisar(request, registradas)
    return ir(_base(projeto_id, entrevista_id) + "/questionamento")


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


@router.post("/confirmar")
def confirmar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    estudio.confirmar_entendimento(usuario, projeto_id, entrevista_id)
    avisar(request, "Entendimento compartilhado confirmado. Os requisitos seguem para aprovação.")
    return ir(_base(projeto_id, entrevista_id))


@router.post("/reabrir")
def reabrir(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    estudio.reabrir_questionamento(usuario, projeto_id, entrevista_id)
    avisar(request, "Questionamento reaberto.")
    return ir(_base(projeto_id, entrevista_id) + "/questionamento")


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
            "pode_publicar": "publicar" in ENTREVISTA.eventos(ent.status, usuario.papeis),
            "aprovados": [r for r in requisitos if r.status is StatusRequisito.APROVADO],
            "publicados": [r for r in requisitos if r.publicacoes],
            "pendentes": [
                r
                for r in requisitos
                if r.status
                not in (StatusRequisito.APROVADO, StatusRequisito.PUBLICADO, StatusRequisito.REJEITADO)
            ],
            "chave": request.app.state.cfg_web.chave_rastreador,
            "destinos": request.app.state.destinos,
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
    f: Publicar = campos(request, Publicar)
    pub = estudio.publicar(usuario, projeto_id, entrevista_id, chave_rastreador=f.chave_rastreador)
    push = (
        "Repositório enviado ao remote."
        if pub.push
        else "Sem remote configurado: o repositório ficou só local."
    )
    avisar(request, f"{len(pub.requisitos)} requisito(s) publicado(s) no rastreador e na wiki. {push}")
    return ir(_base(projeto_id, entrevista_id) + "/publicar")
