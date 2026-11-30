from __future__ import annotations

import re
from collections import Counter
from itertools import groupby
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.store.workspace import Commit, NaoEncontrado
from estudio.web.apresentacao import linhas_diff
from estudio.web.base import REV, EstudioDep, ProjetoId, Sha, UsuarioDep, pagina
from estudio.web.painel import Fatia

router = APIRouter(prefix="/projetos/{projeto_id}")
Caminho = Annotated[str, Query(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.][A-Za-z0-9_./-]*$")]

# Arquivo do workspace -> tela do artefato que ele guarda. A ordem não importa: os padrões não se sobrepõem.
_ARTEFATOS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^requisitos/((?:RF|RNF|RN)-\d{4})\.md$"), "/requisitos/{0}"),
    (
        re.compile(r"^(?:processos|sequencias|workflows|jornadas)/((?:PRC|SEQ|WFL|JOR)-\d{4})\.\w+$"),
        "/diagramas/{0}",
    ),
    (re.compile(r"^decisoes/(DEC-\d{4})\.md$"), "/decisoes/{0}"),
    (re.compile(r"^perguntas/(PRG-\d{4})\.yaml$"), "/perguntas/{0}"),
    (re.compile(r"^entrevistas/(ENT-\d{4})/(?:entrevista\.yaml|analise\.md)$"), "/entrevistas/{0}"),
    (re.compile(r"^entrevistas/(ENT-\d{4})/(TRN-\d{4})\.md$"), "/entrevistas/{0}#{1}"),
]
_ALTERACAO = {
    "A": ("Criado", "sucesso", "plus"),
    "M": ("Alterado", "info", "pencil"),
    "D": ("Removido", "erro", "trash-2"),
}


def artefato_de(projeto_id: str, caminho: str) -> str | None:
    """URL da tela que mostra o artefato guardado em `caminho`, ou None para arquivo sem tela própria."""
    for padrao, destino in _ARTEFATOS:
        if m := padrao.match(caminho):
            return f"/projetos/{projeto_id}" + destino.format(*m.groups())
    return None


def operacao(c: Commit) -> str:
    """O verbo da mensagem do commit: "analisar(ENT-0001): ..." -> "analisar"."""
    return re.split(r"[(:]", c.mensagem, maxsplit=1)[0].strip() or "outro"


@router.get("/historico")
def historico(request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    ws = estudio.workspace(projeto_id)
    commits = ws.historico()
    operacoes = Counter(operacao(c) for c in commits).most_common()
    return pagina(
        request,
        "historico.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "historico",
            "commits": commits,
            "dias": [(dia, list(grupo)) for dia, grupo in groupby(commits, key=lambda c: c.data[:10])],
            "autores": Counter(c.autor for c in commits).most_common(),
            "operacoes": [Fatia(nome, nome, n, "serie-cat-1") for nome, n in operacoes],
        },
    )


@router.get("/historico/{sha}")
def commit(
    request: Request, projeto_id: ProjetoId, sha: Sha, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    ws = estudio.workspace(projeto_id)
    c = next((c for c in ws.historico() if c.sha.startswith(sha)), None)
    if c is None:
        raise NaoEncontrado(sha)
    alteracoes = ws.alteracoes(c.sha)
    return pagina(
        request,
        "commit.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "historico",
            "c": c,
            "alteracoes": [
                (
                    status,
                    caminho,
                    _ALTERACAO.get(status, (status, "", "circle-dot")),
                    artefato_de(projeto_id, caminho),
                )
                for status, caminho in alteracoes
            ],
            "contagem": Counter(status for status, _ in alteracoes),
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
    linhas = linhas_diff(ws.diff(caminho, f"{rev}~1", rev)) if diff else []
    return pagina(
        request,
        "arquivo.html",
        {
            "projeto": ws.ler_projeto(),
            "secao": "historico",
            "caminho": caminho,
            "rev": rev,
            "diff": linhas,
            "mais": sum(1 for x in linhas if x.classe == "add"),
            "menos": sum(1 for x in linhas if x.classe == "del"),
            "conteudo": "" if diff else ws.ler_em(caminho, rev),
            "versoes": ws.historico(caminho),
            "artefato": artefato_de(projeto_id, caminho),
        },
    )
