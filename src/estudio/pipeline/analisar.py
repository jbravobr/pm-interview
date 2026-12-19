"""Análise de uma entrevista em duas fases.

1. `executar_tarefas`: chama o LLM por tarefa, valida na fronteira e verifica as fontes. Ids provisórios.
2. `consolidar`: determinística. Atribui ids definitivos e remapeia as referências cruzadas, remove
   ciclos entre perguntas, marca candidatos a conflito, renderiza os diagramas e escreve `analise.md`.
   Roda sob a trava do workspace, para que a alocação de ids não corra com outra operação.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import count
from typing import Protocol

from estudio.domain.models import (
    DiagramaSequencia,
    Entrevista,
    Jornada,
    Modelo,
    Pergunta,
    ProcessoBPMN,
    Requisito,
    ResultadoAnalise,
    RNFSugerido,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    TipoRequisito,
    Transcricao,
    Verdade,
    Workflow,
)
from estudio.llm import LLM, LLMInfo, SaidaInvalida, gerar_validado
from estudio.pipeline.fontes import Descarte, normalizar, verificar_requisitos
from estudio.pipeline.questionamento import da_area, pergunta_de_rnf
from estudio.pipeline.tarefas import (
    DIAGRAMAS,
    Ligacao,
    SaidaGlossario,
    SaidaPerguntas,
    SaidaRequisitos,
    SaidaSugerirRNF,
)
from estudio.prompts import SelecaoSkills, carregar, checklist, montar_usuario
from estudio.store.workspace import Artefatos

log = logging.getLogger(__name__)

Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada
LIMIAR_CONFLITO = 0.8
MAX_SUGESTOES = 5
PREFIXO_SUGERIDA = "SUG"
PREFIXO_REQUISITO = {
    TipoRequisito.FUNCIONAL: "RF",
    TipoRequisito.NAO_FUNCIONAL: "RNF",
    TipoRequisito.REGRA_NEGOCIO: "RN",
}
PREFIXO_DIAGRAMA = {ProcessoBPMN: "PRC", DiagramaSequencia: "SEQ", Workflow: "WFL", Jornada: "JOR"}


class Renderizador(Protocol):
    def __call__(self, modelo: Diagrama, /) -> Artefatos: ...


@dataclass(frozen=True)
class Falha:
    tarefa: str
    erros: list[str]


@dataclass(frozen=True)
class LigacaoPodada:
    pergunta: str
    molde: str


@dataclass(frozen=True)
class Bruto:
    """Saída da fase 1: itens validados e com fontes verificadas, ainda com ids provisórios."""

    entrevista: Entrevista
    transcricoes: list[Transcricao]
    requisitos: list[Requisito]
    diagramas: list[Diagrama]
    perguntas: list[Pergunta]
    ligacoes: list[Ligacao]
    sugestoes: list[RNFSugerido]
    glossario: list[TermoGlossario]
    descartes: list[Descarte]
    correcoes: list[str]
    falhas: list[Falha]
    podas: list[LigacaoPodada]
    versoes_prompt: dict[str, str]
    llm: LLMInfo


@dataclass(frozen=True)
class Analise:
    resultado: ResultadoAnalise
    artefatos: dict[str, Artefatos]
    conflitos: list[tuple[str, str, float]]
    avisos: list[str]
    relatorio_md: str


def contexto_entrevista(entrevista: Entrevista, transcricoes: Sequence[Transcricao]) -> dict:
    return {
        "entrevista_id": entrevista.id,
        "titulo": entrevista.titulo,
        "area": entrevista.area,
        "produto": entrevista.produto,
        "segmento": entrevista.segmento.value,
        "entrevistados": [
            {"nome": e.nome, "cargo": e.cargo, "area": e.area} for e in entrevista.entrevistados
        ],
        "data": entrevista.data,
        "transcricoes": [t.id for t in transcricoes],
    }


def renumerar_provisorios(saida: SaidaRequisitos, ocupados: Collection[str]) -> SaidaRequisitos:
    usados = {*ocupados, *(i for r in saida.requisitos for i in (r.id, *r.conflitos))}
    mapa: dict[str, str] = {}
    for r in saida.requisitos:
        if r.id in ocupados and r.id not in mapa:
            prefixo = r.id.rsplit("-", 1)[0]
            mapa[r.id] = next(i for n in count(1) if (i := f"{prefixo}-{n:04d}") not in usados)
            usados.add(mapa[r.id])
    return saida.model_copy(
        update={
            "requisitos": [
                r.model_copy(
                    update={"id": mapa.get(r.id, r.id), "conflitos": [mapa.get(c, c) for c in r.conflitos]}
                )
                for r in saida.requisitos
            ]
        }
    )


def erros_das_ligacoes(saida: SaidaPerguntas, vigentes: Collection[str]) -> list[str]:
    perguntas = {p.id for p in saida.perguntas}
    return [
        *(
            f"ligacoes.{i}.pergunta: {lig.pergunta} não está entre as perguntas desta resposta"
            for i, lig in enumerate(saida.ligacoes)
            if lig.pergunta not in perguntas
        ),
        *(
            f"ligacoes.{i}.vigentes: {v} não está em requisitos_vigentes"
            for i, lig in enumerate(saida.ligacoes)
            for v in lig.vigentes
            if v not in vigentes
        ),
    ]


def podar_ligacoes(
    saida: SaidaPerguntas, vigentes: Collection[str]
) -> tuple[SaidaPerguntas, list[LigacaoPodada]]:
    perguntas = {p.id for p in saida.perguntas}
    validas: list[Ligacao] = []
    podas: list[LigacaoPodada] = []
    for lig in saida.ligacoes:
        ficam = [v for v in lig.vigentes if v in vigentes]
        fora = list(dict.fromkeys(v for v in lig.vigentes if v not in vigentes))
        if lig.pergunta not in perguntas:
            molde = (
                f"ligação de {lig.pergunta} (id provisório) descartada: a pergunta não está nesta resposta"
            )
            podas.append(LigacaoPodada(lig.pergunta, molde))
        elif not ficam:
            molde = f"ligação de {{pergunta}} descartada: {', '.join(fora)} fora de requisitos_vigentes"
            podas.append(LigacaoPodada(lig.pergunta, molde))
        else:
            podas += [
                LigacaoPodada(
                    lig.pergunta,
                    f"vigente {v} descartado da ligação de {{pergunta}}: fora de requisitos_vigentes",
                )
                for v in fora
            ]
            validas.append(lig.model_copy(update={"vigentes": ficam}))
    return saida.model_copy(update={"ligacoes": validas}), podas


def contexto_vigentes(vigentes: Sequence[Requisito]) -> list[dict]:
    campos = {"id", "tipo", "titulo", "descricao", "categoria_rnf", "criterios_aceite"}
    return [r.model_dump(mode="json", include=campos) for r in vigentes]


def executar_tarefas(
    entrevista: Entrevista,
    transcricoes: Sequence[Transcricao],
    llm: LLM,
    *,
    dominio: str | SelecaoSkills,
    decisoes_validas: frozenset[str] = frozenset(),
    requisitos_vigentes: Sequence[Requisito] = (),
    rnf_vigentes: Sequence[Requisito] = (),
    recusadas: Sequence[RNFSugerido] = (),
    verdades: Sequence[Verdade] = (),
    glossario: Sequence[TermoGlossario] = (),
) -> Bruto:
    versoes: dict[str, str] = {}
    falhas: list[Falha] = []
    podas: list[LigacaoPodada] = []

    def tarefa(
        nome: str,
        modelo: type[Modelo],
        contexto: dict,
        *,
        obrigatoria: bool = False,
        verificar: Callable[[Modelo], list[str]] = lambda _: [],
        podar: Callable[[Modelo], tuple[Modelo, list[LigacaoPodada]]] | None = None,
    ) -> Modelo | None:
        """Sem requisitos não há análise: só essa tarefa propaga `SaidaInvalida`; as demais viram falha no relatório."""
        prompt = carregar(nome, dominio)
        versoes[nome] = prompt.versao
        try:
            return gerar_validado(
                llm, nome, prompt.texto, montar_usuario(contexto, transcricoes), modelo, verificar
            )
        except SaidaInvalida as e:
            if podar is not None and isinstance(e.saida, modelo):
                saida, podadas = podar(e.saida)
                podas.extend(podadas)
                return saida
            if obrigatoria:
                raise
            falhas.append(Falha(nome, e.erros))
            return None

    ctx = contexto_entrevista(entrevista, transcricoes)
    if glossario:
        ctx["glossario_do_projeto"] = [
            {"termo": t.termo, "definicao": t.definicao, "evitar": t.evitar} for t in glossario
        ]
    vigentes = {"requisitos_vigentes": contexto_vigentes(requisitos_vigentes)}
    ids_vigentes = {r.id for r in requisitos_vigentes}
    ctx_verdades = {"verdades": [{"id": v.id, "texto": v.texto} for v in verdades]} if verdades else {}
    ids_verdades = frozenset(v.id for v in verdades)
    saida = renumerar_provisorios(
        tarefa("requisitos", SaidaRequisitos, {**ctx, **vigentes, **ctx_verdades}, obrigatoria=True),
        ids_vigentes | {r.id for r in rnf_vigentes},
    )
    candidatos = [
        r.model_copy(update={"status": StatusRequisito.RASCUNHO, "publicacoes": {}}) for r in saida.requisitos
    ]
    verificacao = verificar_requisitos(candidatos, transcricoes, decisoes_validas, ids_verdades)
    ctx_itens = {
        **ctx,
        "requisitos": [{"id": r.id, "tipo": r.tipo.value, "titulo": r.titulo} for r in verificacao.aceitos],
    }

    diagramas: list[Diagrama] = []
    for nome, modelo in DIAGRAMAS.items():
        saida_d = tarefa(nome, modelo, ctx_itens)
        if saida_d is not None:
            diagramas += getattr(saida_d, nome)

    temas = checklist(dominio)
    ctx_perguntas = {
        **ctx_itens,
        "diagramas": [{"id": d.id, "titulo": d.titulo} for d in diagramas],
        **vigentes,
        "checklist": [{"id": t.id, "tema": t.texto} for t in temas],
        **ctx_verdades,
    }
    ids_temas = {t.id for t in temas}
    saida_p = tarefa(
        "perguntas",
        SaidaPerguntas,
        ctx_perguntas,
        verificar=lambda s: erros_das_ligacoes(s, ids_vigentes),
        podar=lambda s: podar_ligacoes(s, ids_vigentes),
    )
    perguntas = [
        p.model_copy(
            update={
                "entrevista_id": entrevista.id,
                "status": StatusPergunta.ABERTA,
                "rodada": None,
                "resposta": None,
                "respondida_por": None,
                "respondida_em": None,
                "evidencia": None,
                "tema": p.tema if p.tema in ids_temas else None,
                "verdade": p.verdade if p.verdade in ids_verdades else None,
            }
        )
        for p in (saida_p.perguntas if saida_p else [])
    ]
    ctx_rnf = {
        **ctx,
        "requisitos": [
            {"id": r.id, "tipo": r.tipo.value, "titulo": r.titulo, "categoria_rnf": r.categoria_rnf}
            for r in verificacao.aceitos
        ],
        "rnf_vigentes": [
            {"id": r.id, "titulo": r.titulo, "categoria_rnf": r.categoria_rnf} for r in rnf_vigentes
        ],
        "recusadas": [s.model_dump(mode="json") for s in recusadas],
        "perguntas": [p.titulo for p in perguntas],
    }
    saida_s = tarefa("sugerir_rnf", SaidaSugerirRNF, ctx_rnf)
    saida_g = tarefa("glossario", SaidaGlossario, ctx)
    termos = [
        t.model_copy(update={"fonte": entrevista.id, "cadastrado": False})
        for t in (saida_g.termos if saida_g else [])
    ]

    return Bruto(
        entrevista=entrevista,
        transcricoes=list(transcricoes),
        requisitos=verificacao.aceitos,
        diagramas=diagramas,
        perguntas=perguntas,
        ligacoes=saida_p.ligacoes if saida_p else [],
        sugestoes=saida_s.sugestoes if saida_s else [],
        glossario=termos,
        descartes=verificacao.descartes,
        correcoes=verificacao.correcoes,
        falhas=falhas,
        podas=podas,
        versoes_prompt=versoes,
        llm=llm.info,
    )


class Numerador:
    """Aloca ids sequenciais a partir do próximo livre no workspace, sem gravar nada."""

    def __init__(self, proximo_livre: Callable[[str], str]):
        self._proximo_livre = proximo_livre
        self._proximo: dict[str, int] = {}

    def __call__(self, prefixo: str) -> str:
        if prefixo not in self._proximo:
            self._proximo[prefixo] = int(self._proximo_livre(prefixo).rsplit("-", 1)[1])
        n = self._proximo[prefixo]
        self._proximo[prefixo] = n + 1
        return f"{prefixo}-{n:04d}"


def remapear_ids(
    requisitos: Sequence[Requisito],
    diagramas: Sequence[Diagrama],
    perguntas: Sequence[Pergunta],
    novo_id: Callable[[str], str],
    ligacoes: Sequence[Ligacao] = (),
    podas: Sequence[LigacaoPodada] = (),
) -> tuple[list[Requisito], list[Diagrama], list[Pergunta], list[str]]:
    """Troca ids provisórios por definitivos e remapeia todas as referências cruzadas.

    Cada família tem seu próprio mapa. Referência a item inexistente (ou descartado) sai e vira aviso.
    """
    vigentes: dict[str, list[str]] = {}
    for lig in ligacoes:
        vigentes.setdefault(lig.pergunta, []).extend(lig.vigentes)
    mapa_req: dict[str, str] = {}
    novos_req = []
    for r in requisitos:
        definitivo = novo_id(PREFIXO_REQUISITO[r.tipo])
        mapa_req.setdefault(r.id, definitivo)
        novos_req.append((definitivo, r))
    mapa_diag: dict[str, str] = {}
    novos_diag = []
    for d in diagramas:
        definitivo = novo_id(PREFIXO_DIAGRAMA[type(d)])
        mapa_diag.setdefault(d.id, definitivo)
        novos_diag.append((definitivo, d))
    mapa_prg: dict[str, str] = {}
    novas_prg = []
    for p in perguntas:
        definitivo = novo_id("PRG")
        mapa_prg.setdefault(p.id, definitivo)
        novas_prg.append((definitivo, p))

    avisos: list[str] = []

    def traduzir(dono: str, refs: Sequence[str], *mapas: dict[str, str]) -> list[str]:
        saida: list[str] = []
        for ref in refs:
            alvo = next((m[ref] for m in mapas if ref in m), None)
            if alvo is None:
                avisos.append(f"{dono}: referência a {ref} removida (item inexistente ou descartado)")
            elif alvo not in saida and alvo != dono:
                saida.append(alvo)
        return saida

    requisitos_finais = [
        r.model_copy(update={"id": novo, "conflitos": traduzir(novo, r.conflitos, mapa_req)})
        for novo, r in novos_req
    ]
    diagramas_finais = [
        d.model_copy(update={"id": novo, "requisitos": traduzir(novo, d.requisitos, mapa_req)})
        for novo, d in novos_diag
    ]
    perguntas_finais = [
        p.model_copy(
            update={
                "id": novo,
                "depende_de": traduzir(novo, p.depende_de, mapa_prg),
                "afeta": list(
                    dict.fromkeys([*traduzir(novo, p.afeta, mapa_req, mapa_diag), *vigentes.get(p.id, [])])
                ),
                "rnf_sugerido": p.rnf_sugerido.model_copy(
                    update={"motivado_por": traduzir(novo, p.rnf_sugerido.motivado_por, mapa_req)}
                )
                if p.rnf_sugerido
                else None,
            }
        )
        for novo, p in novas_prg
    ]
    avisos += [p.molde.format(pergunta=mapa_prg.get(p.pergunta)) for p in podas]
    return requisitos_finais, diagramas_finais, perguntas_finais, avisos


def quebrar_ciclos(perguntas: Sequence[Pergunta]) -> tuple[list[Pergunta], list[str]]:
    """Remove a aresta `depende_de` que fecha um ciclo; sem isso a fronteira nunca esvazia."""
    por_id = {p.id: p for p in perguntas}
    removidas: dict[str, set[str]] = {}
    estado: dict[str, int] = {}  # 1 = visitando, 2 = concluída

    def visitar(pid: str) -> None:
        estado[pid] = 1
        for dep in por_id[pid].depende_de:
            if dep not in por_id:
                continue
            if estado.get(dep) == 1:
                removidas.setdefault(pid, set()).add(dep)
            elif dep not in estado:
                visitar(dep)
        estado[pid] = 2

    for pid in por_id:
        if pid not in estado:
            visitar(pid)
    avisos = [
        f"{pid}: dependência de {dep} removida por fechar ciclo"
        for pid, deps in removidas.items()
        for dep in sorted(deps)
    ]
    finais = [
        p.model_copy(update={"depende_de": [d for d in p.depende_de if d not in removidas.get(p.id, set())]})
        if p.id in removidas
        else p
        for p in perguntas
    ]
    return finais, avisos


def detectar_conflitos(
    novos: Sequence[Requisito], existentes: Sequence[Requisito] = ()
) -> tuple[list[Requisito], list[tuple[str, str, float]]]:
    """Mesmo produto e mesmo ator com títulos muito parecidos viram candidatos a conflito.

    Entre requisitos novos, os dois lados são marcados. Contra existentes, só o novo é marcado:
    a análise de uma entrevista não reescreve artefatos de outra.
    """
    titulos = {r.id: normalizar(r.titulo) for r in [*novos, *existentes]}
    marcas: dict[str, list[str]] = {r.id: list(r.conflitos) for r in novos}
    pares: list[tuple[str, str, float]] = []
    for i, a in enumerate(novos):
        for b in [*novos[i + 1 :], *existentes]:
            if normalizar(a.produto) != normalizar(b.produto) or normalizar(a.ator) != normalizar(b.ator):
                continue
            razao = SequenceMatcher(None, titulos[a.id], titulos[b.id]).ratio()
            if razao < LIMIAR_CONFLITO:
                continue
            pares.append((a.id, b.id, round(razao, 2)))
            for x, y in ((a.id, b.id), (b.id, a.id)):
                if x in marcas and y not in marcas[x]:
                    marcas[x].append(y)
    return [r.model_copy(update={"conflitos": marcas[r.id]}) for r in novos], pares


def consolidar(
    bruto: Bruto,
    *,
    proximo_id: Callable[[str], str],
    renderizar: Renderizador,
    existentes: Sequence[Requisito] = (),
) -> Analise:
    sugeridas = [
        pergunta_de_rnf(
            f"{PREFIXO_SUGERIDA}-{i:04d}", bruto.entrevista.id, s, [p.id for p in da_area(bruto.perguntas)]
        )
        for i, s in enumerate(bruto.sugestoes[:MAX_SUGESTOES], start=1)
    ]
    provisorios = {s.id for s in sugeridas}
    do_llm = [
        p.model_copy(update={"depende_de": [d for d in p.depende_de if d not in provisorios]})
        for p in bruto.perguntas
    ]
    requisitos, diagramas, perguntas, avisos = remapear_ids(
        bruto.requisitos,
        bruto.diagramas,
        [*do_llm, *sugeridas],
        Numerador(proximo_id),
        bruto.ligacoes,
        bruto.podas,
    )
    avisos += [
        f"{s.titulo}: RNF sugerido além do limite de {MAX_SUGESTOES}, ignorado"
        for s in bruto.sugestoes[MAX_SUGESTOES:]
    ]
    perguntas, avisos_ciclo = quebrar_ciclos(perguntas)
    requisitos, conflitos = detectar_conflitos(requisitos, existentes)
    artefatos: dict[str, Artefatos] = {}
    renderizados: list[Diagrama] = []
    for d in diagramas:
        try:
            artefatos[d.id] = renderizar(d)
        except Exception as e:
            log.exception("falha ao renderizar %s", d.id)
            avisos.append(f"{d.id}: diagrama descartado; a renderização falhou ({type(e).__name__}: {e})")
            continue
        renderizados.append(d)
    resultado = ResultadoAnalise(
        requisitos=requisitos,
        processos=[d for d in renderizados if isinstance(d, ProcessoBPMN)],
        sequencias=[d for d in renderizados if isinstance(d, DiagramaSequencia)],
        workflows=[d for d in renderizados if isinstance(d, Workflow)],
        jornadas=[d for d in renderizados if isinstance(d, Jornada)],
        perguntas=perguntas,
        glossario=bruto.glossario,
    )
    avisos += avisos_ciclo
    return Analise(
        resultado, artefatos, conflitos, avisos, relatorio(bruto, resultado, artefatos, conflitos, avisos)
    )


def analisar(
    entrevista: Entrevista,
    transcricoes: Sequence[Transcricao],
    llm: LLM,
    renderizar: Renderizador,
    *,
    dominio: str | SelecaoSkills,
    proximo_id: Callable[[str], str],
    existentes: Sequence[Requisito] = (),
    decisoes_validas: frozenset[str] = frozenset(),
) -> Analise:
    bruto = executar_tarefas(
        entrevista, transcricoes, llm, dominio=dominio, decisoes_validas=decisoes_validas
    )
    return consolidar(bruto, proximo_id=proximo_id, renderizar=renderizar, existentes=existentes)


def relatorio(
    bruto: Bruto,
    r: ResultadoAnalise,
    artefatos: dict[str, Artefatos],
    conflitos: Sequence[tuple[str, str, float]],
    avisos: Sequence[str],
) -> str:
    e = bruto.entrevista
    diagramas = [*r.processos, *r.sequencias, *r.workflows, *r.jornadas]
    linhas = [
        f"# Análise {e.id} — {e.titulo}",
        "",
        f"- **Área:** {e.area} · **Produto:** {e.produto} · **Segmento:** {e.segmento.value}",
        f"- **Provedor:** {bruto.llm.provedor} · **Modelo:** {bruto.llm.modelo}",
        "- **Transcrições:** "
        + ", ".join(
            f"{t.id} ({len(t.segmentos)} segmentos, {t.pii_removidas} PII removidas)"
            for t in bruto.transcricoes
        ),
        "- **Versões de prompt:** " + ", ".join(f"`{v}`" for v in bruto.versoes_prompt.values()),
        "",
        "## Itens gerados",
        "",
        f"- Requisitos: {len(r.requisitos)}",
        f"- Diagramas: {len(diagramas)}",
        f"- Perguntas: {len(r.perguntas)}",
        f"- Termos de glossário: {len(r.glossario)}",
        "",
        "### Requisitos",
        "",
        *(f"- `{q.id}` ({q.tipo.value}, {q.prioridade.value}) {q.titulo}" for q in r.requisitos),
        "",
        "### Diagramas",
        "",
        *(f"- `{d.id}` {d.titulo}" for d in diagramas),
        "",
        "### Perguntas",
        "",
        *(
            f"- `{p.id}` ({p.natureza.value}"
            + (f", depende de {', '.join(p.depende_de)}" if p.depende_de else "")
            + f") {p.titulo}"
            for p in r.perguntas
        ),
        "",
        "## Descartados",
        "",
        *(
            [f"- `{d.item_id}` (id provisório) {d.titulo}: {d.motivo}" for d in bruto.descartes]
            or ["_Nenhum item descartado._"]
        ),
    ]
    secoes = [
        ("Correções de fonte", bruto.correcoes),
        (
            "Candidatos a conflito",
            [f"`{a}` × `{b}`: títulos parecidos ({s:.2f}), mesmo produto e ator" for a, b, s in conflitos],
        ),
        ("Avisos", list(avisos)),
        ("Avisos de renderização", [f"`{i}`: {erro}" for i, a in artefatos.items() for erro in a.erros]),
        ("Falhas de tarefa", [f"`{f.tarefa}`: {'; '.join(f.erros[:5])}" for f in bruto.falhas]),
    ]
    for titulo, itens in secoes:
        if itens:
            linhas += ["", f"## {titulo}", "", *(f"- {i}" for i in itens)]
    return "\n".join(linhas) + "\n"
