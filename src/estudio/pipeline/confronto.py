from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from estudio.domain.models import (
    Confronto,
    Decisao,
    Entrevista,
    NaturezaPergunta,
    Pergunta,
    Requisito,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    Verdade,
)
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.analisar import contexto_entrevista
from estudio.pipeline.fontes import normalizar, trecho_presente
from estudio.pipeline.questionamento import NAO_SEI, Diagrama
from estudio.pipeline.tarefas import Achado, Citacao, SaidaConfrontar, TipoAchado
from estudio.prompts import SelecaoSkills, carregar, montar_usuario

MAX_PASSADAS = 2
MARCAS = {
    TipoAchado.CONTRADICAO: "regras que não valem juntas",
    TipoAchado.LACUNA: "caso sem resposta",
}
_GHERKIN = re.compile(r"^\s*Dad[oa]s?\b.+\bQuando\b.+\bEntão\b.+", re.DOTALL)
_FORA_DO_REQUISITO = {"status", "publicacoes", "fontes", "conflitos"}


@dataclass(frozen=True)
class Regras:
    requisitos: list[Requisito]
    requisitos_vigentes: list[Requisito]
    decisoes: list[Decisao]
    verdades: list[Verdade]
    fatos: list[Pergunta]
    glossario: list[TermoGlossario]
    diagramas: list[Diagrama]


@dataclass(frozen=True)
class ResultadoConfronto:
    registro: Confronto
    perguntas: list[Pergunta] = field(default_factory=list)
    requisitos: list[Requisito] = field(default_factory=list)
    descartes: list[str] = field(default_factory=list)


def impressao(regras: Regras) -> dict[str, str]:
    itens: Iterable[tuple[str, object]] = (
        *((r.id, _do_requisito(r)) for r in regras.requisitos),
        *((d.id, d.decisao) for d in regras.decisoes),
        *((p.id, p.resposta) for p in regras.fatos),
    )
    return {
        i: hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        for i, v in itens
    }


def a_conferir(anterior: Confronto | None, atual: Mapping[str, str]) -> frozenset[str] | None:
    if anterior is None:
        return frozenset(atual) or None
    if anterior.passadas >= MAX_PASSADAS:
        return None
    return frozenset(i for i, v in atual.items() if anterior.impressao.get(i) != v) or None


def liberar_passada(anterior: Confronto | None) -> Confronto | None:
    return anterior.model_copy(update={"passadas": MAX_PASSADAS - 1}) if anterior else None


def confrontar(
    entrevista: Entrevista,
    regras: Regras,
    perguntas: Sequence[Pergunta],
    llm: LLM,
    *,
    dominio: str | SelecaoSkills,
    novo_id: Callable[[], str],
) -> ResultadoConfronto | None:
    alvo = a_conferir(entrevista.confronto, impressao(regras))
    if alvo is None:
        return None
    completa = entrevista.confronto is None
    saida = gerar_validado(
        llm,
        "confrontar",
        carregar("confrontar", dominio).texto,
        montar_usuario(_contexto(entrevista, regras, perguntas, None if completa else alvo)),
        SaidaConfrontar,
    )
    textos = _textos(regras)
    descartes: list[str] = []

    feitas = {normalizar(p.titulo) for p in perguntas}
    novas: list[Pergunta] = []
    for achado in saida.achados:
        titulo = normalizar(achado.titulo)
        if motivo := _motivo_do_descarte(achado.citacoes, textos, alvo):
            descartes.append(f"{achado.titulo}: {motivo}")
        elif titulo in feitas:
            descartes.append(f"{achado.titulo}: pergunta que a área já recebeu")
        else:
            feitas.add(titulo)
            novas.append(_pergunta(achado, novo_id(), entrevista.id, regras))

    editaveis = {r.id: r for r in regras.requisitos if r.status is StatusRequisito.RASCUNHO}
    mudados: dict[str, Requisito] = {}
    for cenario in saida.cenarios:
        r = mudados.get(cenario.requisito) or editaveis.get(cenario.requisito)
        if r is None:
            descartes.append(f"cenário de {cenario.requisito}: não é requisito em rascunho da entrevista")
        elif motivo := _motivo_do_descarte(cenario.citacoes, textos, alvo):
            descartes.append(f"cenário de {cenario.requisito}: {motivo}")
        elif not _GHERKIN.search(cenario.criterio):
            descartes.append(f"cenário de {cenario.requisito}: sem Dado, Quando e Então")
        elif normalizar(cenario.criterio) not in map(normalizar, r.criterios_aceite):
            criterios = [*r.criterios_aceite, cenario.criterio.strip()]
            mudados[r.id] = r.model_copy(update={"criterios_aceite": criterios})

    depois = Regras(**{**vars(regras), "requisitos": [mudados.get(r.id, r) for r in regras.requisitos]})
    passadas = entrevista.confronto.passadas + 1 if entrevista.confronto else 1
    registro = Confronto(passadas=passadas, impressao=impressao(depois))
    return ResultadoConfronto(registro, novas, list(mudados.values()), descartes)


def _motivo_do_descarte(
    citacoes: Sequence[Citacao], textos: Mapping[str, str], alvo: frozenset[str]
) -> str | None:
    for c in citacoes:
        if c.item not in textos:
            return f"cita {c.item}, que não está no contexto"
        if not trecho_presente(c.trecho, textos[c.item]):
            return f"o trecho citado não está em {c.item}"
    if not any(c.item in alvo for c in citacoes):
        return "não cita requisito, decisão nem fato que esta passada confere"
    return None


def _pergunta(achado: Achado, pergunta_id: str, entrevista_id: str, regras: Regras) -> Pergunta:
    ids = {r.id for r in regras.requisitos}
    afeta = [c.item for c in achado.citacoes if c.item in ids]
    for d in regras.decisoes:
        if any(c.item == d.id for c in achado.citacoes):
            afeta += [i for i in d.afeta if i in ids]
    citados = "\n".join(f"- {c.item}: “{c.trecho.strip()}”" for c in achado.citacoes)
    return Pergunta(
        id=pergunta_id,
        entrevista_id=entrevista_id,
        titulo=achado.titulo,
        corpo=(
            f"**[{MARCAS[achado.tipo]}]** {achado.caso.strip()}\n\nO que o projeto diz hoje:\n\n{citados}"
        ),
        opcoes=[*dict.fromkeys(achado.opcoes), NAO_SEI],
        recomendacao=achado.recomendacao,
        natureza=NaturezaPergunta.DECISAO,
        afeta=list(dict.fromkeys(afeta)),
    )


def _do_requisito(r: Requisito) -> dict[str, object]:
    return r.model_dump(mode="json", exclude=_FORA_DO_REQUISITO)


def _do_fato(p: Pergunta) -> dict[str, object]:
    return {"id": p.id, "pergunta": p.titulo, "resposta": p.resposta, "evidencia": p.evidencia}


def _da_decisao(d: Decisao) -> dict[str, object]:
    return {"id": d.id, "pergunta": d.titulo, "decisao": d.decisao, "afeta": d.afeta}


def _contexto(
    entrevista: Entrevista, regras: Regras, perguntas: Sequence[Pergunta], mudaram: frozenset[str] | None
) -> dict[str, object]:
    return {
        **contexto_entrevista(entrevista, ()),
        "requisitos": [_do_requisito(r) for r in regras.requisitos],
        "requisitos_vigentes": [_do_requisito(r) for r in regras.requisitos_vigentes],
        "decisoes": [_da_decisao(d) for d in regras.decisoes],
        "verdades": [{"id": v.id, "texto": v.texto} for v in regras.verdades],
        "fatos": [_do_fato(p) for p in regras.fatos],
        "glossario": [{"termo": t.termo, "definicao": t.definicao} for t in regras.glossario],
        "diagramas": [d.model_dump(mode="json") for d in regras.diagramas],
        "perguntas_feitas": [
            {"titulo": p.titulo, "resposta": p.resposta}
            for p in perguntas
            if p.status is not StatusPergunta.DESCARTADA
        ],
        **({"mudaram": sorted(mudaram)} if mudaram is not None else {}),
    }


def _textos(regras: Regras) -> dict[str, str]:
    itens: Iterable[tuple[str, object]] = (
        *((r.id, _do_requisito(r)) for r in (*regras.requisitos, *regras.requisitos_vigentes)),
        *((d.id, _da_decisao(d)) for d in regras.decisoes),
        *((v.id, v.texto) for v in regras.verdades),
        *((p.id, _do_fato(p)) for p in regras.fatos),
        *((d.id, d) for d in regras.diagramas),
    )
    return {i: "\n".join(_frases(v)) for i, v in itens}


def _frases(valor: object) -> Iterable[str]:
    match valor:
        case BaseModel():
            yield from _frases(valor.model_dump(mode="json"))
        case str():
            yield valor
        case dict():
            for v in valor.values():
                yield from _frases(v)
        case list():
            for v in valor:
                yield from _frases(v)
