from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.domain.models import ProcessoBPMN
from estudio.store.workspace import DIAGRAMAS
from estudio.web.apresentacao import linhas_diff
from estudio.web.base import REV, DiagramaId, EstudioDep, ProjetoId, UsuarioDep, pagina

router = APIRouter(prefix="/projetos/{projeto_id}/diagramas")

TIPOS = {
    "PRC": "Processo (BPMN)",
    "SEQ": "Sequência",
    "WFL": "Workflow de estados",
    "JOR": "Jornada",
}
_MIDIA = {"bpmn": "application/xml", "mmd": "text/plain"}
_MARCA_EXPLICACAO = "\n## Explicação\n"


@router.get("")
def lista(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    diagramas = ws.listar_diagramas()
    grupos = [
        (rotulo, [d for d in diagramas if d.id.startswith(prefixo)]) for prefixo, rotulo in TIPOS.items()
    ]
    return pagina(
        request,
        "diagramas.html",
        {"projeto": ws.ler_projeto(), "secao": "diagramas", "grupos": [(g, ds) for g, ds in grupos if ds]},
    )


@router.get("/{diagrama_id}")
def detalhe(
    request: Request,
    projeto_id: ProjetoId,
    diagrama_id: DiagramaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    a: Annotated[str, Query(pattern=REV)] = "",
    b: Annotated[str, Query(pattern=REV)] = "",
) -> Response:
    ws = estudio.workspace(projeto_id)
    modelo = ws.ler_diagrama(diagrama_id)
    pasta = DIAGRAMAS[diagrama_id[:3]][0]
    md = ws.ler_texto(f"{pasta}/{diagrama_id}.md")
    explicacao = md.split(_MARCA_EXPLICACAO, 1)[1] if _MARCA_EXPLICACAO in md else md
    canonico = f"{pasta}/{diagrama_id}.json"
    historico = ws.historico(canonico)
    if not (a and b) and len(historico) > 1:
        a, b = historico[1].sha, historico[0].sha
    base = f"/projetos/{projeto_id}/diagramas/{diagrama_id}"
    return pagina(
        request,
        "diagrama.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "diagramas",
            "d": modelo,
            "tipo": TIPOS[diagrama_id[:3]],
            "notacao": _extensao(modelo),
            "fonte_url": f"{base}/fonte",
            "base": base,
            "explicacao": explicacao,
            "historico": historico,
            "a": a,
            "b": b,
            "canonico": canonico,
            "diff": linhas_diff(ws.diff(canonico, a, b)) if a and b and a != b else [],
        },
    )


@router.get("/{diagrama_id}/fonte")
def fonte(
    projeto_id: ProjetoId,
    diagrama_id: DiagramaId,
    usuario: UsuarioDep,
    estudio: EstudioDep,
    baixar: Annotated[bool, Query()] = False,
) -> Response:
    ws = estudio.workspace(projeto_id)
    extensao = _extensao(ws.ler_diagrama(diagrama_id))
    nome = f"{diagrama_id}.{extensao}"
    texto = ws.ler_texto(f"{DIAGRAMAS[diagrama_id[:3]][0]}/{nome}")
    cabecalhos = {"content-disposition": f'attachment; filename="{nome}"'} if baixar else {}
    return Response(texto, media_type=f"{_MIDIA[extensao]}; charset=utf-8", headers=cabecalhos)


def _extensao(modelo: object) -> str:
    return "bpmn" if isinstance(modelo, ProcessoBPMN) else "mmd"
