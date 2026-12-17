from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.domain.models import CategoriaRNF, Segmento, StatusRequisito, TipoRequisito
from estudio.domain.states import REQUISITO
from estudio.store.workspace import NaoEncontrado, Workspace
from estudio.web import painel
from estudio.web.apresentacao import EVENTOS_REQUISITO, linhas_diff, metrica, passos_gherkin, rotulo
from estudio.web.base import (
    REV,
    EstudioDep,
    ProjetoId,
    RequisitoId,
    UsuarioDep,
    avisar,
    campos,
    exigir_projeto_livre,
    ir,
    pagina,
)
from estudio.web.formularios import Evento

router = APIRouter(prefix="/projetos/{projeto_id}/requisitos")
Filtro = Annotated[str, Query(max_length=80)]


def _decisoes_de_sugestao(ws: Workspace) -> set[str]:
    sugeridas = {p.id for p in ws.listar_perguntas() if p.rnf_sugerido}
    return {d.id for d in ws.listar_decisoes() if d.pergunta_id in sugeridas}


def _entrevista_de(ws: Workspace) -> dict[str, str]:
    """transcrição -> entrevista, para o link da fonte cair no segmento âncora da transcrição."""
    return {t: e.id for e in ws.listar_entrevistas() for t in e.transcricoes}


@router.get("")
def lista(
    request: Request,
    projeto_id: ProjetoId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    tipo: Filtro = "",
    status: Filtro = "",
    segmento: Filtro = "",
    produto: Filtro = "",
) -> Response:
    filtros = {
        "tipo": TipoRequisito(tipo) if tipo else None,
        "status": StatusRequisito(status) if status else None,
        "segmento": Segmento(segmento) if segmento else None,
        "produto": produto or None,
    }
    ws = estudio.workspace(projeto_id)
    todos = ws.listar_requisitos()
    requisitos = [
        r
        for r in todos
        if all(valor is None or getattr(r, campo) == valor for campo, valor in filtros.items())
    ]
    projeto = ws.ler_projeto()
    return pagina(
        request,
        "requisitos.html",
        {
            "projeto": projeto,
            "secao": "requisitos",
            "requisitos": requisitos,
            "total": len(todos),
            "por_status": painel.requisitos_por_status(todos, projeto_id),
            "filtros": {"tipo": tipo, "status": status, "segmento": segmento, "produto": produto},
            "tipos": list(TipoRequisito),
            "status_lista": list(StatusRequisito),
            "segmentos": list(Segmento),
            "produtos": sorted({*projeto.produtos, *(r.produto for r in todos)}),
        },
    )


@router.get("/nao-funcionais")
def nao_funcionais(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    ws = estudio.workspace(projeto_id)
    rnfs = [r for r in ws.listar_requisitos() if r.tipo is TipoRequisito.NAO_FUNCIONAL]
    de_sugestao = _decisoes_de_sugestao(ws)
    grupos = [
        (categoria, [(r, metrica(r)) for r in rnfs if r.categoria_rnf is categoria])
        for categoria in CategoriaRNF
    ]
    return pagina(
        request,
        "nao_funcionais.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "rnf",
            "grupos": [(c, itens) for c, itens in grupos if itens],
            "total": len(rnfs),
            "sem_metrica": sum(1 for r in rnfs if metrica(r) is None),
            "sugeridos": {r.id for r in rnfs if de_sugestao & set(r.decisoes)},
            "entrevista_de": _entrevista_de(ws),
            "passos": passos_gherkin,
        },
    )


@router.get("/{requisito_id}")
def detalhe(
    request: Request,
    projeto_id: ProjetoId,
    requisito_id: RequisitoId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    a: Annotated[str, Query(pattern=REV)] = "",
    b: Annotated[str, Query(pattern=REV)] = "",
) -> Response:
    ws = estudio.workspace(projeto_id)
    r = ws.ler_requisito(requisito_id)
    caminho = f"requisitos/{requisito_id}.md"
    historico = ws.historico(caminho)
    if not (a and b) and len(historico) > 1:
        a, b = historico[1].sha, historico[0].sha
    decisoes = []
    for d in r.decisoes:
        try:
            decisoes.append(ws.ler_decisao(d))
        except NaoEncontrado:
            continue
    existentes = {q.id for q in ws.listar_requisitos()}
    eventos = [ev for ev in REQUISITO.eventos(r.status, usuario.papeis) if ev in EVENTOS_REQUISITO]
    travada = estudio.rejeicao_travada(ws, r) if "rejeitar" in eventos else None
    if travada:
        eventos.remove("rejeitar")
    return pagina(
        request,
        "requisito.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "rnf" if r.tipo is TipoRequisito.NAO_FUNCIONAL else "requisitos",
            "r": r,
            "sugerido": bool(_decisoes_de_sugestao(ws) & set(r.decisoes)),
            "metrica": metrica(r) if r.tipo is TipoRequisito.NAO_FUNCIONAL else None,
            "entrevista_de": _entrevista_de(ws),
            "passos": passos_gherkin,
            "decisoes": decisoes,
            "verdades": [ws.ler_verdade(v) for v in r.verdades],
            "conflitos": [(c, c in existentes) for c in r.conflitos],
            "eventos": [(ev, EVENTOS_REQUISITO[ev]) for ev in eventos],
            "travada": travada,
            "historico": historico,
            "a": a,
            "b": b,
            "diff": linhas_diff(ws.diff(caminho, a, b)) if a and b and a != b else [],
        },
    )


@router.post("/{requisito_id}/transicoes")
def transicionar(
    request: Request,
    projeto_id: ProjetoId,
    requisito_id: RequisitoId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: Evento = campos(request, Evento)
    r = estudio.transicionar_requisito(usuario, projeto_id, requisito_id, f.evento)
    avisar(request, f"{r.id} agora está {rotulo(r.status).lower()}.")
    return ir(f"/projetos/{projeto_id}/requisitos/{requisito_id}")
