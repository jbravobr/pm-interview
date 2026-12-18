"""Entrevista de skill do projeto (F7): a proposta dos itens da skill a partir da transcrição.

`propor` pede ao LLM só o que muda sobre a versão vigente e confere cada trecho na transcrição: item ou tema sem
trecho verificado é descartado, e a troca que ele faria não acontece. O item vigente que a fala não cita continua. A
proposta guarda a skill inteira, como ela fica depois do aceite.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from estudio.domain.models import Entrevista, ItemSkill, PropostaSkill, SkillProjeto, Transcricao
from estudio.llm import LLM, LLMInfo, gerar_validado
from estudio.pipeline.analisar import contexto_entrevista
from estudio.pipeline.fontes import IndiceTranscricoes, fontes_verificadas
from estudio.pipeline.fundacao import erros_da_troca
from estudio.pipeline.tarefas import SaidaSkill
from estudio.prompts import SelecaoSkills, carregar, montar_usuario


def _numerados(vigente: SkillProjeto | None) -> dict[str, ItemSkill]:
    return {f"I{n}": i for n, i in enumerate(vigente.itens if vigente else [], start=1)}


def contexto_vigente(vigente: SkillProjeto | None) -> list[dict]:
    """Os itens da versão vigente, com o id que a saída do LLM usa para trocá-los."""
    return [
        {"id": i, "secao": item.secao.value, "texto": item.texto} for i, item in _numerados(vigente).items()
    ]


def proxima_versao(vigente: SkillProjeto | None) -> str:
    if vigente is None:
        return "1.0.0"
    maior, menor, _ = vigente.versao.split(".")
    return f"{maior}.{int(menor) + 1}.0"


@dataclass(frozen=True)
class Proposta:
    proposta: PropostaSkill
    versao_prompt: str
    llm: LLMInfo


def propor(
    entrevista: Entrevista,
    transcricoes: Sequence[Transcricao],
    llm: LLM,
    *,
    dominio: str | SelecaoSkills,
    vigente: SkillProjeto | None,
) -> Proposta:
    alvo = entrevista.skill_alvo
    assert alvo is not None  # só a máquina da entrevista de skill tem o evento que chega aqui
    prompt = carregar("skill_projeto", dominio)
    versao = proxima_versao(vigente)
    vigentes = _numerados(vigente)
    contexto = {
        **contexto_entrevista(entrevista, transcricoes),
        "skill": {"nome": alvo.nome, "versao": versao},
        "itens_vigentes": contexto_vigente(vigente),
    }
    saida = gerar_validado(
        llm,
        "skill_projeto",
        prompt.texto,
        montar_usuario(contexto, transcricoes),
        SaidaSkill,
        lambda s: erros_da_troca(
            [i.substitui for i in s.itens if i.substitui] + s.retirados, vigentes, "um item vigente da skill"
        ),
    )
    indice = IndiceTranscricoes(transcricoes)
    trocas: dict[str, ItemSkill] = {}  # o id do vigente -> o item que entra no lugar dele
    novos: list[ItemSkill] = []
    descartes: list[str] = []
    for i in saida.itens:
        fontes = fontes_verificadas(indice, i.fontes)
        if not fontes:
            descartes.append(f"{i.texto}: nenhum trecho citado existe na transcrição")
            continue
        item = ItemSkill(secao=i.secao, texto=i.texto, fontes=fontes)
        if i.substitui:
            trocas[i.substitui] = item
        else:
            novos.append(item)
    skill = SkillProjeto(
        id=alvo.id,
        nome=alvo.nome,
        versao=versao,
        entrevista_id=entrevista.id,
        itens=[*(trocas.get(i, item) for i, item in vigentes.items() if i not in saida.retirados), *novos],
    )
    proposta = PropostaSkill(
        skill=skill,
        retirados=[item.texto for i, item in vigentes.items() if i in trocas or i in saida.retirados],
        descartes=descartes,
    )
    return Proposta(proposta, prompt.versao, llm.info)
