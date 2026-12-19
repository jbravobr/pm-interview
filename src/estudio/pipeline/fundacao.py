"""Entrevista de fundação (F5b): a proposta de verdades do projeto e a troca das vigentes no aceite.

`propor` pede ao LLM as verdades que a transcrição sustenta e confere cada trecho na transcrição: verdade sem
trecho verificado é descartada. Substituir ou revogar só vale para uma verdade vigente; a saída que cita outra é
recusada e pede nova tentativa. `aplicar` é determinística: numera as propostas, encerra as trocadas e diz quais
requisitos aprovados se apoiavam nelas.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from estudio.domain.models import (
    Entrevista,
    PropostaVerdades,
    Requisito,
    StatusRequisito,
    Transcricao,
    Verdade,
    VerdadeProposta,
)
from estudio.llm import LLM, LLMInfo, gerar_validado
from estudio.pipeline.analisar import contexto_entrevista
from estudio.pipeline.fontes import IndiceTranscricoes, fontes_verificadas
from estudio.pipeline.tarefas import SaidaVerdades
from estudio.prompts import SelecaoSkills, carregar, montar_usuario


def erros_da_troca(trocados: Sequence[str], vigentes: Collection[str], o_que: str) -> list[str]:
    """Só se troca o que está vigente, e uma vez só. Vale para as verdades e para os itens de uma skill (F7)."""
    ids = list(dict.fromkeys(trocados))
    erros = [f"{t}: não é {o_que}" for t in ids if t not in vigentes]
    erros += [f"{t}: aparece em mais de uma troca" for t in ids if trocados.count(t) > 1]
    return erros


@dataclass(frozen=True)
class Proposta:
    proposta: PropostaVerdades
    versao_prompt: str
    llm: LLMInfo


def propor(
    entrevista: Entrevista,
    transcricoes: Sequence[Transcricao],
    llm: LLM,
    *,
    dominio: str | SelecaoSkills,
    vigentes: Sequence[Verdade],
) -> Proposta:
    prompt = carregar("verdades", dominio)
    contexto = {
        **contexto_entrevista(entrevista, transcricoes),
        "verdades_vigentes": [{"id": v.id, "texto": v.texto} for v in vigentes],
    }
    ids = {v.id for v in vigentes}
    saida = gerar_validado(
        llm,
        "verdades",
        prompt.texto,
        montar_usuario(contexto, transcricoes),
        SaidaVerdades,
        lambda s: erros_da_troca(
            [v.substitui for v in s.verdades if v.substitui] + s.revogadas,
            ids,
            "uma verdade vigente do projeto",
        ),
    )
    indice = IndiceTranscricoes(transcricoes)
    aceitas: list[VerdadeProposta] = []
    descartes: list[str] = []
    for v in saida.verdades:
        if fontes := fontes_verificadas(indice, v.fontes):
            aceitas.append(v.model_copy(update={"fontes": fontes}))
        else:
            descartes.append(f"{v.texto}: nenhum trecho citado existe na transcrição")
    proposta = PropostaVerdades(
        entrevista_id=entrevista.id, verdades=aceitas, revogadas=saida.revogadas, descartes=descartes
    )
    return Proposta(proposta, prompt.versao, llm.info)


@dataclass(frozen=True)
class Troca:
    novas: list[Verdade]
    encerradas: list[Verdade]
    revisar: dict[str, str]  # requisito aprovado -> a verdade trocada em que ele se apoiava


def aplicar(
    proposta: PropostaVerdades,
    vigentes: Sequence[Verdade],
    requisitos: Sequence[Requisito],
    proximo_id: Callable[[str], str],
) -> Troca:
    """`proximo_id` aloca em sequência sem gravar (`analisar.Numerador`)."""
    return trocar(
        proposta.verdades, proposta.revogadas, proposta.entrevista_id, vigentes, requisitos, proximo_id
    )


def trocar(
    propostas: Sequence[VerdadeProposta],
    revogadas: Sequence[str],
    entrevista_id: str | None,
    vigentes: Sequence[Verdade],
    requisitos: Sequence[Requisito],
    proximo_id: Callable[[str], str],
) -> Troca:
    novas = [
        Verdade(
            id=proximo_id("VRD"),
            texto=v.texto,
            fontes=v.fontes,
            entrevista_id=entrevista_id,
            substitui=v.substitui,
        )
        for v in propostas
    ]
    trocadas = {v.substitui for v in propostas if v.substitui} | set(revogadas)
    encerradas = [v.model_copy(update={"vigente": False}) for v in vigentes if v.id in trocadas]
    revisar = {
        r.id: next(v for v in r.verdades if v in trocadas)
        for r in requisitos
        if r.status is StatusRequisito.APROVADO and trocadas.intersection(r.verdades)
    }
    return Troca(novas, encerradas, revisar)
