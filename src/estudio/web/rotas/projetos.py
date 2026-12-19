from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from estudio.connectors.fake import SEMENTES
from estudio.domain.models import Segmento, TipoEntrevista
from estudio.servicos import Estudio, slug
from estudio.store.auditoria import ACAO_LLM, ErroAuditoria
from estudio.store.custos import resumir
from estudio.store.workspace import NaoEncontrado
from estudio.web import painel
from estudio.web.base import (
    DecisaoId,
    EstudioDep,
    PerguntaId,
    ProjetoId,
    UsuarioDep,
    VerdadeId,
    avisar,
    campos,
    exigir_projeto_livre,
    ir,
    pagina,
)
from estudio.web.formularios import (
    NovaEntrevista,
    NovaSkill,
    NovaVerdade,
    NovoProjeto,
    NovoTermo,
    RemoverTermo,
    entrevistados,
    skills,
)
from estudio.web.rotas.diagramas import TIPOS

router = APIRouter()


def _taxa(estudio: Estudio) -> float | None:
    return estudio.configuracao.taxa_usd_brl() if estudio.configuracao is not None else None


@router.get("/")
def inicio() -> Response:
    return ir("/projetos")


def _chamadas_llm(request: Request, estudio: Estudio, projeto_id: str, desde: datetime | None = None) -> list:
    """Log de auditoria ilegível não derruba o painel: o custo daquele projeto fica de fora, com aviso."""
    try:
        return estudio.auditoria(projeto_id).consultar(acao=ACAO_LLM, desde=desde)
    except ErroAuditoria:
        avisar(
            request,
            f"O log de auditoria de {projeto_id} não pôde ser lido: o custo dele ficou de fora. "
            "A tela de auditoria do projeto mostra a linha com problema.",
            "alerta",
        )
        return []


@router.get("/projetos")
def projetos(request: Request, usuario: UsuarioDep, estudio: EstudioDep) -> Response:
    agora = estudio.relogio()
    desde = painel.inicio_do_mes(agora)
    dados = []
    for p in estudio.listar_projetos():
        ws = estudio.workspace(p.id)
        eventos = _chamadas_llm(request, estudio, p.id, desde)
        dados.append(
            painel.DadosProjeto(
                p, ws.listar_entrevistas(), ws.listar_requisitos(), ws.listar_perguntas(), eventos
            )
        )
    resumo = painel.montar_painel(dados, agora, _taxa(estudio))
    return pagina(
        request,
        "projetos.html",
        {
            "painel": resumo,
            "grafico": painel.colunas(resumo.custo.dias),
            "retomadas": estudio.retomadas(usuario),
            "pode_criar": estudio.llm_escolhido,
            "setup_llm": not estudio.llm_escolhido,
            "segmentos": list(Segmento),
            "secao": "painel",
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
    taxa = _taxa(estudio)
    projeto = ws.ler_projeto()
    entrevistas = ws.listar_entrevistas()
    perguntas = ws.listar_perguntas()
    eventos = _chamadas_llm(request, estudio, projeto_id)
    resumo = painel.resumir_projeto(
        painel.DadosProjeto(projeto, entrevistas, ws.listar_requisitos(), perguntas, eventos),
        estudio.relogio(),
        taxa,
    )
    diagramas = ws.listar_diagramas()
    return pagina(
        request,
        "projeto.html",
        {
            "projeto": projeto,
            "secao": "visao",
            "resumo": resumo,
            "custo_total": resumir(eventos, escopo="projeto", taxa_usd_brl=taxa).total,
            "entrevistas": entrevistas,
            "pendentes": {
                e.id: painel.pendentes(p for p in perguntas if p.entrevista_id == e.id) for e in entrevistas
            },
            "retomadas": estudio.retomadas(usuario, projeto_id),
            "conversas": estudio.conversas_em_andamento(projeto_id),
            "diagramas": [
                (rotulo, prefixo, [d for d in diagramas if d.id.startswith(prefixo)])
                for prefixo, rotulo in TIPOS.items()
            ],
            "total_diagramas": len(diagramas),
            "glossario": [(t, slug(t.termo)) for t in ws.ler_glossario()],
            "decisoes": ws.listar_decisoes(),
            "commits": ws.historico()[:8],
            "segmentos": list(Segmento),
            "skills": estudio.skills_para_escolher(projeto_id),
            "skills_padrao": estudio.skills_da_entrevista(None).ids,
            "verdades": ws.verdades_vigentes(),
            "fontes": estudio.nomes_das_fontes(),
            "skills_do_projeto": estudio.skills_do_projeto(projeto_id),
            "fundacao": next((e for e in reversed(entrevistas) if e.tipo is TipoEntrevista.FUNDACAO), None),
        },
    )


@router.post("/projetos/{projeto_id}/verdades")
def cadastrar_verdade(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovaVerdade = campos(request, NovaVerdade)
    v = estudio.cadastrar_verdade(usuario, projeto_id, f.texto, f.substitui or None)
    avisar(
        request, f"Verdade {v.id} cadastrada. O entrevistador já a respeita, também nas conversas abertas."
    )
    return ir(f"/projetos/{projeto_id}#verdades")


@router.post("/projetos/{projeto_id}/verdades/{verdade_id}/encerrar")
def encerrar_verdade(
    request: Request, projeto_id: ProjetoId, verdade_id: VerdadeId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    estudio.encerrar_verdade(usuario, projeto_id, verdade_id)
    avisar(request, f"{verdade_id} deixou de valer. O histórico do projeto a guarda.")
    return ir(f"/projetos/{projeto_id}#verdades")


@router.post("/projetos/{projeto_id}/glossario")
def cadastrar_termo(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovoTermo = campos(request, NovoTermo)
    t = estudio.cadastrar_termo(usuario, projeto_id, f.termo, f.definicao, f.evitar)
    avisar(request, f"“{t.termo}” está no glossário. O entrevistador já usa o termo.")
    return ir(f"/projetos/{projeto_id}#glossario")


@router.post("/projetos/{projeto_id}/glossario/remover")
def remover_termo(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: RemoverTermo = campos(request, RemoverTermo)
    estudio.remover_termo(usuario, projeto_id, f.termo)
    avisar(request, f"“{f.termo}” saiu do glossário.")
    return ir(f"/projetos/{projeto_id}#glossario")


@router.post("/projetos/{projeto_id}/fundacao")
def criar_fundacao(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    entrevista = estudio.criar_fundacao(
        usuario,
        projeto_id,
        entrevistados=entrevistados(request.state.form) or [usuario.nome],
        data=estudio.relogio().date().isoformat(),
    )
    avisar(
        request,
        f"Entrevista de fundação {entrevista.id} criada. Converse por chat ou carregue as transcrições.",
    )
    return ir(f"/projetos/{projeto_id}/entrevistas/{entrevista.id}")


@router.post("/projetos/{projeto_id}/skills")
def criar_skill(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovaSkill = campos(request, NovaSkill)
    entrevista = estudio.criar_skill(
        usuario,
        projeto_id,
        nome=f.nome,
        entrevistados=[f.entrevistado or usuario.nome],
        data=estudio.relogio().date().isoformat(),
    )
    avisar(
        request,
        f"Entrevista {entrevista.id} criada para ensinar o assunto. Converse por chat ou carregue as transcrições.",
    )
    return ir(f"/projetos/{projeto_id}/entrevistas/{entrevista.id}")


@router.post("/projetos/{projeto_id}/entrevistas")
def criar_entrevista(
    request: Request, projeto_id: ProjetoId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    exigir_projeto_livre(request, projeto_id)
    f: NovaEntrevista = campos(request, NovaEntrevista)
    entrevista = estudio.criar_entrevista(
        usuario,
        projeto_id,
        titulo=f.titulo,
        area=f.area,
        entrevistados=[*f.entrevistados, *entrevistados(request.state.form)],
        produto=f.produto,
        segmento=f.segmento,
        data=f.data,
        skills=skills(request.state.form),
    )
    avisar(request, f"Entrevista {entrevista.id} criada. Carregue as transcrições.")
    return ir(f"/projetos/{projeto_id}/entrevistas/{entrevista.id}")


@router.get("/projetos/{projeto_id}/perguntas/{pergunta_id}")
def pergunta(
    projeto_id: ProjetoId, pergunta_id: PerguntaId, usuario: UsuarioDep, estudio: EstudioDep
) -> Response:
    """URL estável da pergunta: abre a árvore de decisão da entrevista dela, com a pergunta selecionada."""
    p = estudio.workspace(projeto_id).ler_pergunta(pergunta_id)
    return ir(f"/projetos/{projeto_id}/entrevistas/{p.entrevista_id}/arvore?no={p.id}#painel")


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
            "secao": "glossario",
            "d": d,
            "pergunta": ws.ler_pergunta(d.pergunta_id),
            "afetados": afetados,
            "substituta": next((x for x in ws.listar_decisoes() if x.substitui == d.id), None),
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
