from __future__ import annotations

import io
import zipfile
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.domain.models import ProcessoBPMN
from estudio.store.workspace import DIAGRAMAS, NaoEncontrado, partes_mermaid
from estudio.web.apresentacao import linhas_diff
from estudio.web.base import REV, DiagramaId, EstudioDep, ProjetoId, UsuarioDep, pagina

router = APIRouter(prefix="/projetos/{projeto_id}/diagramas")

TIPOS = {
    "PRC": "Processo (BPMN)",
    "SEQ": "Sequência",
    "WFL": "Workflow de estados",
    "JOR": "Jornada",
}
DESCRICOES = {
    "PRC": "Quem faz o quê, em raias, do início ao fim do processo.",
    "SEQ": "A troca de mensagens entre pessoas e sistemas, na ordem em que acontece.",
    "WFL": "Os estados de uma entidade e o evento que leva de um ao outro.",
    "JOR": "A experiência do cliente por etapa, com dores e oportunidades.",
}
_MIDIA = {"bpmn": "application/xml", "mmd": "text/plain"}
_MARCA_EXPLICACAO = "\n## Explicação\n"
_DATA_ZIP = (1980, 1, 1, 0, 0, 0)  # data fixa: o mesmo conteúdo dá o mesmo .zip


@router.get("")
def lista(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    diagramas = ws.listar_diagramas()
    grupos = [
        (prefixo, rotulo, DESCRICOES[prefixo], [d for d in diagramas if d.id.startswith(prefixo)])
        for prefixo, rotulo in TIPOS.items()
    ]
    return pagina(
        request,
        "diagramas.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "diagramas",
            "grupos": [g for g in grupos if g[3]],
            "total": len(diagramas),
        },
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
    notacao = _extensao(modelo)
    fonte = ws.ler_texto(f"{pasta}/{diagrama_id}.{notacao}")
    return pagina(
        request,
        "diagrama.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "diagramas",
            "d": modelo,
            "tipo": TIPOS[diagrama_id[:3]],
            "notacao": notacao,
            "partes": len(partes_mermaid(fonte)) if notacao == "mmd" else 1,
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
    parte: Annotated[int | None, Query(ge=1, le=99)] = None,
    formato: Annotated[Literal["zip"] | None, Query()] = None,
) -> Response:
    """A notação do diagrama. Sequência em partes: `parte=k` devolve só a parte k (um diagrama completo) e
    `formato=zip` devolve um .zip com um arquivo por parte."""
    ws = estudio.workspace(projeto_id)
    extensao = _extensao(ws.ler_diagrama(diagrama_id))
    nome = f"{diagrama_id}.{extensao}"
    texto = ws.ler_texto(f"{DIAGRAMAS[diagrama_id[:3]][0]}/{nome}")
    if parte is not None or formato is not None:
        if extensao != "mmd":
            raise NaoEncontrado(f"{diagrama_id} é BPMN e não tem partes")
        partes = partes_mermaid(texto)
        if formato == "zip":
            return Response(
                _zip(diagrama_id, partes),
                media_type="application/zip",
                headers={"content-disposition": f'attachment; filename="{diagrama_id}-partes.zip"'},
            )
        if parte is not None and parte > len(partes):
            raise NaoEncontrado(f"{diagrama_id} tem {len(partes)} parte(s); a parte {parte} não existe")
        nome, texto = _nome_parte(diagrama_id, parte or 1), partes[(parte or 1) - 1]
    cabecalhos = {"content-disposition": f'attachment; filename="{nome}"'} if baixar else {}
    return Response(texto, media_type=f"{_MIDIA[extensao]}; charset=utf-8", headers=cabecalhos)


def _nome_parte(diagrama_id: str, k: int) -> str:
    return f"{diagrama_id}-parte-{k}.mmd"


def _zip(diagrama_id: str, partes: list[str]) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as z:
        for k, parte in enumerate(partes, start=1):
            info = zipfile.ZipInfo(_nome_parte(diagrama_id, k), _DATA_ZIP)
            z.writestr(info, parte.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return memoria.getvalue()


def _extensao(modelo: object) -> str:
    return "bpmn" if isinstance(modelo, ProcessoBPMN) else "mmd"
