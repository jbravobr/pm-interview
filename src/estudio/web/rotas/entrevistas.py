from __future__ import annotations

import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import FormData, UploadFile

from estudio.domain.models import Pergunta, StatusEntrevista, StatusPergunta, StatusRequisito
from estudio.domain.states import ENTREVISTA
from estudio.pipeline.ingest import EXTENSOES
from estudio.pipeline.questionamento import PENDENTES, RESPONDIDAS, pode_confirmar, progresso
from estudio.servicos import EVENTO_ALTERAR, RESPONDER, Arquivo, AvaliacaoInvalida, permitido
from estudio.store.workspace import NaoEncontrado, Workspace
from estudio.web.apresentacao import EVENTOS_ENTREVISTA, arvore, escolha_do_rascunho, evidencia_href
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
    aba: Annotated[str, Query(pattern=r"^(atual|anteriores)$")] = "atual",
) -> Response:
    ws = estudio.workspace(projeto_id)
    ent = ws.ler_entrevista(entrevista_id)
    perguntas = ws.listar_perguntas(entrevista_id)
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
            "progresso": progresso(perguntas),
            "rascunhos": {p.id: escolha_do_rascunho(p) for p in da_rodada},
            "fatos": fatos,
            "respondidas": RESPONDIDAS,
            "pode_alterar": EVENTO_ALTERAR in ENTREVISTA.eventos(ent.status, usuario.papeis),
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
    respostas = _respostas(request.state.form)
    nova = estudio.responder_perguntas(usuario, projeto_id, entrevista_id, respostas)
    registradas = f"{len(respostas)} resposta(s) registrada(s) como decisão."
    if nova:
        avisar(request, f"{registradas} Rodada {nova.numero} aberta com {len(nova.perguntas)} pergunta(s).")
    else:
        avisar(request, registradas)
    return ir(_base(projeto_id, entrevista_id) + "/questionamento")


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
    perguntas = ws.listar_perguntas(entrevista_id)
    sel = next((p for p in perguntas if p.id == no), None)
    if no and sel is None:
        raise NaoEncontrado(no)
    painel = None
    if sel is not None:
        status = {q.id: q.status for q in perguntas}
        afetados = [estudio.ler_item(ws, i) for i in sel.afeta]
        painel = {
            "decisoes": sorted(
                (d for d in ws.listar_decisoes() if d.pergunta_id == sel.id), key=lambda d: d.id
            ),
            "afetados": [a for a in afetados if a is not None],
            "aguarda": [d for d in sel.depende_de if status.get(d) in PENDENTES],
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
            "pode_alterar": EVENTO_ALTERAR in ENTREVISTA.eventos(ent.status, usuario.papeis),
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
            "pode_alterar": EVENTO_ALTERAR in ENTREVISTA.eventos(ent.status, usuario.papeis)
            and p.status in RESPONDIDAS,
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
    _pergunta(estudio.workspace(projeto_id), entrevista_id, pergunta_id)
    form = request.state.form
    resposta = _respostas(form).get(pergunta_id)
    if resposta is None:
        raise ValueError(f"{pergunta_id}: escolha a nova resposta")
    motivo = str(form.get("motivo", ""))[:1000]
    av = estudio.avaliar_alteracao(usuario, projeto_id, pergunta_id, resposta, motivo)
    return ir(f"{_base(projeto_id, entrevista_id)}/perguntas/{pergunta_id}/alterar?avaliacao={av.token}")


@router.post("/perguntas/{pergunta_id}/alterar/confirmar")
def alterar_confirmar(
    request: Request,
    projeto_id: ProjetoId,
    entrevista_id: EntrevistaId,
    pergunta_id: PerguntaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    token = str(request.state.form.get("avaliacao", ""))
    av = estudio.avaliacao(usuario, projeto_id, token)
    if av.pergunta.id != pergunta_id or av.entrevista_id != entrevista_id:
        raise AvaliacaoInvalida("a avaliação é de outra pergunta")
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
    if r.rodada:
        partes.append(f"Rodada {r.rodada.numero} aberta.")
    avisar(request, " ".join(partes))
    return ir(f"{_base(projeto_id, entrevista_id)}/arvore?no={pergunta_id}#painel")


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
            "destinos": destinos_publicacao(estudio),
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
