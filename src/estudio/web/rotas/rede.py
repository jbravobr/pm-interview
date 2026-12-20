from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import Response

from estudio.web.base import EstudioDep, ProjetoId, UsuarioDep, pagina
from estudio.web.rede import TipoNo, montar_rede

router = APIRouter(prefix="/projetos/{projeto_id}/rede")

TIPOS = (
    (TipoNo.REQUISITO, "Requisitos", "Requisito"),
    (TipoNo.DECISAO, "Decisões", "Decisão"),
    (TipoNo.VERDADE, "Verdades", "Verdade"),
    (TipoNo.DIAGRAMA, "Diagramas", "Diagrama"),
    (TipoNo.PERGUNTA, "Perguntas em aberto", "Pergunta em aberto"),
)


@router.get("")
def rede(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    with ws.exclusivo():
        projeto = ws.ler_projeto()
        r = montar_rede(
            projeto_id,
            ws.listar_requisitos(),
            ws.listar_decisoes(),
            ws.listar_verdades(),
            ws.listar_diagramas(),
            ws.listar_perguntas(),
        )
    return pagina(
        request,
        "rede.html",
        {
            "projeto": projeto,
            "secao": "rede",
            "rede": r,
            "dados": json.dumps(r.dados(), ensure_ascii=False),
            "tipos": TIPOS,
            "rotulo_tipo": {tipo: singular for tipo, _, singular in TIPOS},
        },
    )
