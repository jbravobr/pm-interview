"""Questionamento com a área, adaptado de mattpocock/skills (grilling, to-questionnaire, domain-modeling).

As perguntas formam uma árvore por `depende_de`. A fronteira são as abertas com dependências resolvidas.
Cada rodada mostra a fronteira inteira, numerada, com recomendação; "sim" aceita a recomendação.
Pergunta de fato é resolvida pelas fontes de conhecimento quando possível; sem resultado, vira decisão
marcada. Cada resposta humana gera uma `Decisao` e novas versões dos itens afetados.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from estudio.domain.models import (
    Decisao,
    DiagramaSequencia,
    Entrevista,
    Jornada,
    NaturezaPergunta,
    Pergunta,
    ProcessoBPMN,
    Requisito,
    StatusPergunta,
    TermoGlossario,
    Usuario,
    Workflow,
)
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.fontes import normalizar
from estudio.pipeline.tarefas import SaidaIncorporacao, SaidaResolverFato
from estudio.prompts import carregar, montar_usuario

log = logging.getLogger(__name__)

Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada
MARCA_FATO_NAO_ENCONTRADO = "fato não encontrado nas fontes"
RESPOSTAS_SIM = frozenset({"sim", "s", "ok", "aceito", "de acordo", "concordo"})
_TEMAS = {
    "RF": "Requisitos funcionais",
    "RNF": "Requisitos não funcionais",
    "RN": "Regras de negócio",
    "PRC": "Processos",
    "SEQ": "Sequências",
    "WFL": "Ciclos de vida",
    "JOR": "Jornadas",
}
_DIAGRAMAS = {
    "processos": ProcessoBPMN,
    "sequencias": DiagramaSequencia,
    "workflows": Workflow,
    "jornadas": Jornada,
}


class ResultadoBusca(Protocol):
    fonte: str
    titulo: str
    trecho: str
    url: str | None
    ref: str | None


class FonteConhecimento(Protocol):
    def buscar(self, consulta: str, limite: int) -> Sequence[ResultadoBusca]: ...


class PerguntaFechada(ValueError):
    pass


@dataclass(frozen=True)
class Rodada:
    numero: int
    perguntas: list[Pergunta]


@dataclass(frozen=True)
class Incorporacao:
    requisitos: list[Requisito]
    diagramas: list[Diagrama]
    glossario: list[TermoGlossario]
    ignorados: list[str]


def fronteira(perguntas: Sequence[Pergunta]) -> list[Pergunta]:
    status = {p.id: p.status for p in perguntas}
    return [
        p
        for p in perguntas
        if p.status is StatusPergunta.ABERTA
        and all(
            status.get(dep, StatusPergunta.RESPONDIDA) is not StatusPergunta.ABERTA for dep in p.depende_de
        )
    ]


def nova_rodada(perguntas: Sequence[Pergunta]) -> tuple[Rodada, list[Pergunta]]:
    """Numera a próxima rodada e marca nela toda a fronteira. Rodada vazia quando a fronteira está vazia."""
    numero = max((p.rodada or 0 for p in perguntas), default=0) + 1
    na_rodada = {p.id for p in fronteira(perguntas)}
    if not na_rodada:
        return Rodada(numero, []), list(perguntas)
    atualizadas = [p.model_copy(update={"rodada": numero}) if p.id in na_rodada else p for p in perguntas]
    return Rodada(numero, [p for p in atualizadas if p.id in na_rodada]), atualizadas


def pode_confirmar(perguntas: Sequence[Pergunta]) -> bool:
    """Portão de confirmação: fronteira vazia e nenhuma pergunta aberta."""
    return not fronteira(perguntas) and all(p.status is not StatusPergunta.ABERTA for p in perguntas)


def resolver_fatos(
    perguntas: Sequence[Pergunta],
    fontes: Sequence[FonteConhecimento],
    llm: LLM,
    *,
    agora: datetime | None = None,
    limite: int = 5,
) -> list[Pergunta]:
    """Resolve pelas fontes as perguntas de fato da fronteira, até não restar fato na fronteira."""
    agora = agora or datetime.now(UTC)
    atuais = list(perguntas)
    while alvos := [p for p in fronteira(atuais) if p.natureza is NaturezaPergunta.FATO]:
        resolvidas = {p.id: _resolver_fato(p, fontes, llm, agora, limite) for p in alvos}
        atuais = [resolvidas.get(p.id, p) for p in atuais]
    return atuais


def _resolver_fato(
    p: Pergunta, fontes: Sequence[FonteConhecimento], llm: LLM, agora: datetime, limite: int
) -> Pergunta:
    resultados: list[ResultadoBusca] = []
    for fonte in fontes:
        try:
            resultados += fonte.buscar(p.titulo, limite)
        except Exception as e:  # noqa: BLE001 — uma fonte fora do ar não bloqueia o questionamento
            log.warning("busca de %s falhou em %s: %s", p.id, type(fonte).__name__, type(e).__name__)
    if resultados:
        prompt = carregar("resolver_fato")
        contexto = {
            "pergunta": {"id": p.id, "titulo": p.titulo, "corpo": p.corpo},
            "resultados": [
                {"fonte": r.fonte, "titulo": r.titulo, "trecho": r.trecho, "url": r.url, "ref": r.ref}
                for r in resultados
            ],
        }
        saida = gerar_validado(
            llm, "resolver_fato", prompt.texto, montar_usuario(contexto), SaidaResolverFato
        )
        evidencias = {r.url for r in resultados if r.url} | {r.ref for r in resultados if r.ref}
        if saida.resolvida and saida.resposta.strip() and saida.evidencia in evidencias:
            return p.model_copy(
                update={
                    "status": StatusPergunta.RESOLVIDA_POR_FONTE,
                    "resposta": saida.resposta,
                    "evidencia": saida.evidencia,
                    "respondida_por": "sistema",
                    "respondida_em": agora,
                }
            )
    return p.model_copy(
        update={"natureza": NaturezaPergunta.DECISAO, "corpo": f"**[{MARCA_FATO_NAO_ENCONTRADO}]** {p.corpo}"}
    )


def aceita_recomendacao(resposta: str) -> bool:
    return normalizar(resposta).strip(" .!") in RESPOSTAS_SIM


def responder(
    pergunta: Pergunta, resposta: str, usuario: Usuario, *, decisao_id: str, agora: datetime | None = None
) -> tuple[Pergunta, Decisao]:
    """Registra a resposta humana. "sim" aceita a recomendação; um número escolhe a opção correspondente."""
    if pergunta.status is not StatusPergunta.ABERTA:
        raise PerguntaFechada(f"{pergunta.id} não está aberta ({pergunta.status.value})")
    texto = resposta.strip()
    if not texto:
        raise ValueError(f"{pergunta.id}: resposta vazia")
    aceita = aceita_recomendacao(texto)
    if aceita:
        decidido = pergunta.recomendacao
    elif texto.isdigit() and 1 <= int(texto) <= len(pergunta.opcoes):
        decidido = pergunta.opcoes[int(texto) - 1]
    else:
        decidido = texto
    agora = agora or datetime.now(UTC)
    respondida = pergunta.model_copy(
        update={
            "status": StatusPergunta.RESPONDIDA,
            "resposta": decidido,
            "respondida_por": usuario.login,
            "respondida_em": agora,
        }
    )
    origem = "Recomendação aceita pela área." if aceita else "Resposta da área."
    afeta = f" Itens afetados: {', '.join(pergunta.afeta)}." if pergunta.afeta else ""
    decisao = Decisao(
        id=decisao_id,
        titulo=pergunta.titulo,
        contexto=pergunta.corpo,
        decisao=decidido,
        alternativas=[o for o in pergunta.opcoes if o != decidido],
        consequencias=origem + afeta,
        pergunta_id=pergunta.id,
        decidido_por=usuario.login,
        decidido_em=agora,
        afeta=pergunta.afeta,
    )
    return respondida, decisao


def incorporar(decisao: Decisao, itens_afetados: Sequence[Requisito | Diagrama], llm: LLM) -> Incorporacao:
    """Gera as novas versões dos itens afetados e os termos de glossário que a decisão fixa.

    Fronteira: só itens recebidos voltam; id, tipo, fontes e status ficam os originais; a decisão entra
    em `decisoes` de cada requisito alterado; conflitos só podem sair, nunca entrar.
    """
    originais = {i.id: i for i in itens_afetados}
    requisitos = [i for i in itens_afetados if isinstance(i, Requisito)]
    contexto = {
        "decisao": decisao.model_dump(mode="json"),
        "requisitos": [r.model_dump(mode="json") for r in requisitos],
        **{
            nome: [d.model_dump(mode="json") for d in itens_afetados if isinstance(d, tipo)]
            for nome, tipo in _DIAGRAMAS.items()
        },
    }
    prompt = carregar("incorporar_resposta")
    saida = gerar_validado(
        llm, "incorporar_resposta", prompt.texto, montar_usuario(contexto), SaidaIncorporacao
    )

    ignorados: list[str] = []
    novos_requisitos: list[Requisito] = []
    for r in saida.requisitos:
        orig = originais.get(r.id)
        if not isinstance(orig, Requisito):
            ignorados.append(f"{r.id}: não estava entre os itens afetados")
            continue
        novos_requisitos.append(
            Requisito.model_validate(
                {
                    **r.model_dump(),
                    "tipo": orig.tipo,
                    "categoria_rnf": orig.categoria_rnf,
                    "status": orig.status,
                    "fontes": orig.fontes,
                    "decisoes": list(dict.fromkeys([*orig.decisoes, decisao.id])),
                    "conflitos": [c for c in r.conflitos if c in orig.conflitos],
                }
            )
        )
    novos_diagramas: list[Diagrama] = []
    for nome in _DIAGRAMAS:
        for d in getattr(saida, nome):
            orig = originais.get(d.id)
            if type(orig) is not type(d):
                ignorados.append(f"{d.id}: não estava entre os itens afetados")
                continue
            novos_diagramas.append(
                d.model_copy(update={"requisitos": [x for x in d.requisitos if x in orig.requisitos]})
            )
    glossario = [t.model_copy(update={"fonte": decisao.id}) for t in saida.glossario]
    return Incorporacao(novos_requisitos, novos_diagramas, glossario, ignorados)


def questionario_md(rodada: Rodada, entrevista: Entrevista, *, de: str, para: str) -> str:
    """Exporta a rodada no formato to-questionnaire, para resposta assíncrona."""
    temas: dict[str, list[tuple[int, Pergunta]]] = {}
    for i, p in enumerate(rodada.perguntas, start=1):
        prefixo = p.afeta[0].split("-")[0] if p.afeta else ""
        temas.setdefault(_TEMAS.get(prefixo, "Geral"), []).append((i, p))
    linhas = [
        f"# Questionário — {entrevista.titulo} — rodada {rodada.numero:02d}",
        "",
        "## Propósito",
        "",
        (
            f"Fechar as dúvidas que restaram da entrevista {entrevista.id} ({entrevista.area}, {entrevista.produto}) "
            "antes de confirmar o entendimento e publicar os requisitos."
        ),
        "",
        "## De / Para",
        "",
        f"- **De:** {de}",
        f"- **Para:** {para}",
        "",
        "## Contexto",
        "",
        (
            f"Entrevista de {entrevista.data} com {', '.join(entrevista.entrevistados) or 'a área'}. "
            f"Esta rodada traz {len(rodada.perguntas)} pergunta(s) cujas dependências já foram respondidas. "
            "As respostas podem abrir uma nova rodada."
        ),
        "",
        "## Como responder",
        "",
        "- Escreva a resposta na linha que começa com `>`, logo abaixo de cada pergunta.",
        "- Responda **sim** para aceitar a recomendação como está.",
        "- Para escolher uma opção, escreva o número dela.",
        "- Se não souber, escreva quem sabe.",
    ]
    for tema, itens in temas.items():
        linhas += ["", f"## {tema}"]
        for i, p in itens:
            linhas += ["", f"### {i}. {p.titulo} (`{p.id}`)", "", p.corpo]
            if p.opcoes:
                linhas += ["", "Opções:", "", *(f"{n}. {o}" for n, o in enumerate(p.opcoes, start=1))]
            if p.afeta:
                linhas += ["", f"Afeta: {', '.join(p.afeta)}"]
            linhas += ["", f"**Recomendação:** {p.recomendacao}", "", "> "]
    linhas += ["", "## Algo mais?", "", "Há algo que não perguntamos e que muda o entendimento?", "", "> "]
    return "\n".join(linhas) + "\n"
