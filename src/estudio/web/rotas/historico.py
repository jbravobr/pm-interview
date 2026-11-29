from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.store.workspace import NaoEncontrado
from estudio.web.apresentacao import linhas_diff
from estudio.web.base import REV, EstudioDep, ProjetoId, Sha, UsuarioDep, pagina

router = APIRouter(prefix="/projetos/{projeto_id}")
Caminho = Annotated[str, Query(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.][A-Za-z0-9_./-]*$")]


@router.get("/historico")
def historico(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    return pagina(
        request,
        "historico.html",
        {"projeto": ws.ler_projeto(), "secao": "historico", "commits": ws.historico()},
    )


@router.get("/historico/{sha}")
def commit(
    request: Request, projeto_id: ProjetoId, sha: Sha, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    ws = estudio.workspace(projeto_id)
    c = next((c for c in ws.historico() if c.sha.startswith(sha)), None)
    if c is None:
        raise NaoEncontrado(sha)
    return pagina(
        request,
        "commit.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "historico",
            "c": c,
            "alteracoes": ws.alteracoes(c.sha),
            "arquivos": ws.arquivos(c.sha),
        },
    )


@router.get("/arquivo")
def arquivo(
    request: Request,
    projeto_id: ProjetoId,
    caminho: Caminho,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    rev: Annotated[str, Query(pattern=REV)] = "HEAD",
    diff: Annotated[bool, Query()] = False,
) -> Response:
    ws = estudio.workspace(projeto_id)
    if caminho not in ws.arquivos(rev) and not diff:
        raise NaoEncontrado(f"{caminho} não existe na revisão {rev}")
    return pagina(
        request,
        "arquivo.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "historico",
            "caminho": caminho,
            "rev": rev,
            "diff": linhas_diff(ws.diff(caminho, f"{rev}~1", rev)) if diff else [],
            "conteudo": "" if diff else ws.ler_em(caminho, rev),
            "versoes": ws.historico(caminho),
        },
    )
