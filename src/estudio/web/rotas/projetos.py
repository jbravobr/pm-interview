from __future__ import annotations

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.connectors.fake import SEMENTES
from estudio.domain.models import Segmento, StatusRequisito, TipoRequisito
from estudio.servicos import CRIAR, permitido
from estudio.store.workspace import DIAGRAMAS, NaoEncontrado
from estudio.web.base import DecisaoId, EstudioDep, ProjetoId, UsuarioDep, avisar, campos, ir, pagina
from estudio.web.formularios import NovaEntrevista, NovoProjeto

router = APIRouter()


@router.get("/")
def inicio() -> Response:
    return ir("/projetos")


@router.get("/projetos")
def projetos(request: Request, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    return pagina(
        request,
        "projetos.html",
        {
            "projetos": estudio.listar_projetos(),
            "retomadas": estudio.retomadas(usuario),
            "pode_criar": permitido(usuario, CRIAR),
            "segmentos": list(Segmento),
            "secao": "projetos",
        },
    )


@router.post("/projetos")
def criar_projeto(request: Request, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    f: NovoProjeto = campos(request, NovoProjeto)
    projeto = estudio.criar_projeto(
        usuario, nome=f.nome, descricao=f.descricao, segmento=f.segmento, produtos=f.produtos
    )
    avisar(request, f"Projeto “{projeto.nome}” criado, com repositório Git próprio.")
    return ir(f"/projetos/{projeto.id}")


@router.get("/projetos/{projeto_id}")
def projeto(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    requisitos = ws.listar_requisitos()
    diagramas = ws.listar_diagramas()
    return pagina(
        request,
        "projeto.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "visao",
            "entrevistas": ws.listar_entrevistas(),
            "retomadas": estudio.retomadas(usuario, projeto_id),
            "por_status": Counter(r.status for r in requisitos),
            "por_tipo": Counter(r.tipo for r in requisitos),
            "status_requisito": list(StatusRequisito),
            "tipos_requisito": list(TipoRequisito),
            "total_requisitos": len(requisitos),
            "diagramas": [(d, DIAGRAMAS[d.id[:3]][0]) for d in diagramas],
            "glossario": ws.ler_glossario(),
            "decisoes": ws.listar_decisoes(),
            "commits": ws.historico()[:8],
            "pode_criar": permitido(usuario, CRIAR),
            "segmentos": list(Segmento),
        },
    )


@router.post("/projetos/{projeto_id}/entrevistas")
def criar_entrevista(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    f: NovaEntrevista = campos(request, NovaEntrevista)
    entrevista = estudio.criar_entrevista(
        usuario,
        projeto_id,
        titulo=f.titulo,
        area=f.area,
        entrevistados=f.entrevistados,
        produto=f.produto,
        segmento=f.segmento,
        data=f.data,
    )
    avisar(request, f"Entrevista {entrevista.id} criada. Carregue as transcrições.")
    return ir(f"/projetos/{projeto_id}/entrevistas/{entrevista.id}")


@router.get("/projetos/{projeto_id}/decisoes/{decisao_id}")
def decisao(
    request: Request, projeto_id: ProjetoId, decisao_id: DecisaoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    ws = estudio.workspace(projeto_id)
    d = ws.ler_decisao(decisao_id)
    afetados = [r for r in ws.listar_requisitos() if d.id in r.decisoes]
    return pagina(
        request,
        "decisao.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "visao",
            "d": d,
            "pergunta": ws.ler_pergunta(d.pergunta_id),
            "afetados": afetados,
        },
    )


@router.get("/projetos/{projeto_id}/evidencias")
def evidencia(
    request: Request,
    projeto_id: ProjetoId,
    url: Annotated[str, Query(pattern=r"^memoria://[A-Za-z0-9_./-]{1,200}$")],
    usuario: UsuarioDep,
    estudio: EstudioDep,
) -> Response:
    """Evidência dos conectores fake (`memoria://`): mostra o documento semente que respondeu ao fato."""
    ws = estudio.workspace(projeto_id)
    documento = next((d for d in SEMENTES if d.url == url), None)
    if documento is None:
        raise NaoEncontrado(url)
    return pagina(
        request, "evidencia.html", {"projeto": ws.ler_projeto(), "secao": "visao", "documento": documento}
    )
