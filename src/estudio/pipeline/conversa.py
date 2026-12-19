from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import reduce
from typing import Literal

from estudio.connectors.base import FonteConhecimento
from estudio.connectors.busca_fatos import buscar_em_todas
from estudio.domain.models import (
    FALANTE_ENTREVISTADOR,
    Enquadramento,
    Entrevista,
    FatoConsultado,
    IdentidadeSkill,
    ItemRodada,
    Projeto,
    Requisito,
    SegmentoTranscricao,
    SituacaoTema,
    SkillProjeto,
    StatusConversa,
    TermoGlossario,
    TipoEntrevista,
    Transcricao,
    Turno,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
    Verdade,
    anotacao_da_rodada,
)
from estudio.domain.states import CONVERSA, TransicaoInvalida
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.analisar import Renderizador, contexto_vigentes
from estudio.pipeline.skill_projeto import contexto_vigente
from estudio.pipeline.tarefas import SaidaEntrevistar, SaidaIlustrar
from estudio.prompts import (
    ROTEIROS,
    ItemChecklist,
    SelecaoSkills,
    carregar,
    checklist,
    checklist_do_roteiro,
    montar_usuario,
)

C = StatusConversa
MAX_BUSCAS = 2  # voltas que o modelo pode dar às fontes num turno
MAX_FATOS = 30  # os mais recentes que voltam ao contexto
_PEDEM_RESPOSTA = (TurnoAbertura, TurnoEnquadramento, TurnoFala)


class TurnoForaDeOrdem(TransicaoInvalida):
    pass


@dataclass(frozen=True)
class Conhecimento:
    """O que o projeto já sabe e o entrevistador respeita em toda conversa."""

    verdades: Sequence[Verdade] = ()
    glossario: Sequence[TermoGlossario] = ()

    def contexto(self) -> dict:
        return {
            "verdades_vigentes": [{"id": v.id, "texto": v.texto} for v in self.verdades],
            "glossario": [
                {"termo": t.termo, "definicao": t.definicao, "evitar": t.evitar} for t in self.glossario
            ],
        }


@dataclass
class Pesquisa:
    """As buscas de um turno nas fontes conectadas. Guarda o que é novo em relação aos fatos da conversa."""

    fontes: Sequence[FonteConhecimento]
    anteriores: Sequence[FatoConsultado] = ()
    limite: int = 5
    novos: list[FatoConsultado] = field(default_factory=list)
    sem_resposta: list[str] = field(default_factory=list)
    _feitas: set[str] = field(default_factory=set)

    @property
    def fatos(self) -> list[FatoConsultado]:
        return [*self.anteriores, *self.novos][-MAX_FATOS:]

    def consultar(self, consultas: Iterable[str]) -> bool:
        """Se a busca mudou o que o entrevistador sabe."""
        antes = len(self.novos), len(self.sem_resposta)
        for consulta in consultas:
            chave = consulta.strip().casefold()
            if not self.fontes or chave in self._feitas:
                continue
            self._feitas.add(chave)
            busca = buscar_em_todas(self.fontes, consulta, self.limite)
            vistos = {(f.evidencia, f.trecho) for f in (*self.anteriores, *self.novos)}
            for r in busca.resultados:
                fato = FatoConsultado(
                    fonte=r.fonte, titulo=r.titulo, trecho=r.trecho, evidencia=r.url or r.ref
                )
                if fato.evidencia and (fato.evidencia, fato.trecho) not in vistos:
                    vistos.add((fato.evidencia, fato.trecho))
                    self.novos.append(fato)
            self.sem_resposta += [f.fonte for f in busca.falhas if f.fonte not in self.sem_resposta]
        return antes != (len(self.novos), len(self.sem_resposta))

    def contexto(self) -> dict:
        return {
            "fontes": {"conectadas": [f.nome for f in self.fontes], "sem_resposta": self.sem_resposta},
            "fatos": [f.model_dump(mode="json") for f in self.fatos],
        }


@dataclass(frozen=True)
class Conversa:
    turnos: tuple[Turno, ...] = ()
    status: StatusConversa = C.ENQUADRANDO

    def _ultimo(self, tipo: type) -> Turno | None:
        return next((t for t in reversed(self.turnos) if isinstance(t, tipo)), None)

    @property
    def aguardando(self) -> bool:
        ultimo = next((t for t in reversed(self.turnos) if not isinstance(t, TurnoIlustracao)), None)
        return isinstance(ultimo, _PEDEM_RESPOSTA)

    @property
    def intencao(self) -> str:
        return self.turnos[0].texto if self.turnos and isinstance(self.turnos[0], TurnoAbertura) else ""

    @property
    def proposta(self) -> Enquadramento | None:
        t = self._ultimo(TurnoProposta)
        return t.enquadramento if isinstance(t, TurnoProposta) else None

    @property
    def enquadramento(self) -> Enquadramento | None:
        t = self._ultimo(TurnoEnquadramento)
        return t.enquadramento if isinstance(t, TurnoEnquadramento) else None

    @property
    def ultima_pergunta(self) -> TurnoPergunta | None:
        t = self._ultimo(TurnoPergunta)
        return t if isinstance(t, TurnoPergunta) else None

    @property
    def levantado(self) -> list[str]:
        return self.ultima_pergunta.levantado if self.ultima_pergunta else []

    @property
    def cobertura(self) -> dict[str, SituacaoTema]:
        return self.ultima_pergunta.cobertura if self.ultima_pergunta else {}

    @property
    def fatos(self) -> list[FatoConsultado]:
        return [f for t in self.turnos if isinstance(t, TurnoPergunta) for f in t.fatos]

    @property
    def propoe_encerrar(self) -> bool:
        return (
            self.status is C.ELICITANDO
            and not self.aguardando
            and self.ultima_pergunta is not None
            and self.ultima_pergunta.propoe_encerrar
        )

    @property
    def falas_da_pessoa(self) -> list[TurnoAbertura | TurnoFala]:
        return [t for t in self.turnos if isinstance(t, TurnoAbertura | TurnoFala)]

    @property
    def ilustravel(self) -> bool:
        return self.status is C.ELICITANDO

    @property
    def ilustracoes(self) -> list[TurnoIlustracao]:
        return [t for t in self.turnos if isinstance(t, TurnoIlustracao)]

    @property
    def ultima_atividade(self) -> datetime | None:
        return self.turnos[-1].ts if self.turnos else None

    @property
    def versao(self) -> str:
        if not self.turnos:
            return "0"
        abertura = hashlib.sha256(self.turnos[0].model_dump_json().encode()).hexdigest()[:16]
        return f"{len(self.turnos)}-{abertura}"


def _exigir(condicao: bool, motivo: str) -> None:
    if not condicao:
        raise TurnoForaDeOrdem(motivo)


_EVENTO: dict[type, str] = {
    TurnoEnquadramento: "confirmar_enquadramento",
    TurnoFala: "falar",
    TurnoEncerramento: "encerrar",
}


def exigir_versao(c: Conversa, versao: str | None) -> None:
    _exigir(
        versao is None or versao == c.versao,
        "a conversa mudou desde que a página foi aberta: nada foi gravado. Recarregue a página para ver a "
        "conversa atual",
    )


def exigir_ilustravel(c: Conversa) -> None:
    _exigir(c.ilustravel, "a ilustração só entra durante a entrevista")


def aplicar(c: Conversa, turno: Turno) -> Conversa:
    evento = _EVENTO.get(type(turno))
    try:
        status = CONVERSA.destino(c.status, evento) if evento else c.status
    except TransicaoInvalida as e:
        raise TurnoForaDeOrdem(str(e)) from e
    match turno:
        case TurnoAbertura():
            _exigir(not c.turnos, "a conversa já foi aberta")
        case TurnoProposta():
            _exigir(
                c.status is C.ENQUADRANDO and c.aguardando, "o enquadramento só é proposto depois da intenção"
            )
        case TurnoPergunta():
            _exigir(
                c.status is C.ELICITANDO and c.aguardando,
                "o entrevistador só pergunta depois da fala da pessoa",
            )
        case TurnoIlustracao():
            exigir_ilustravel(c)
        case TurnoEnquadramento():
            _exigir(
                c.proposta is not None and not c.aguardando, "confirme o enquadramento depois da proposta"
            )
        case TurnoFala():
            _exigir(not c.aguardando, "aguarde a resposta do entrevistador antes de falar de novo")
        case TurnoEncerramento():
            _exigir(c.propoe_encerrar, "a conversa só encerra quando o entrevistador propõe e você concorda")
    return Conversa((*c.turnos, turno), status)


def conversa_de(turnos: Iterable[Turno]) -> Conversa:
    return reduce(aplicar, turnos, Conversa())


def _projeto(p: Projeto) -> dict:
    return {"nome": p.nome, "descricao": p.descricao, "segmento": p.segmento.value, "produtos": p.produtos}


def historico(c: Conversa) -> list[dict]:
    itens = []
    for t in c.turnos:
        match t:
            case TurnoAbertura() | TurnoFala():
                itens.append({"de": "pessoa", "texto": t.texto})
            case TurnoPergunta():
                itens.append({"de": "entrevistador", "texto": t.texto})
            case TurnoIlustracao():
                itens.append({"de": "entrevistador", "texto": f"[diagrama mostrado: {t.legenda}]"})
    return itens


def enquadrar(
    llm: LLM,
    c: Conversa,
    projeto: Projeto,
    entrevista: Entrevista,
    *,
    dominio: str,
    vigentes: Sequence[Requisito] = (),
    conhecimento: Conhecimento = Conhecimento(),
) -> Enquadramento:
    contexto = {
        **conhecimento.contexto(),
        "intencao": c.intencao,
        "projeto": _projeto(projeto),
        "entrevista": {"titulo": entrevista.titulo, "area": entrevista.area, "produto": entrevista.produto},
        "requisitos_vigentes": contexto_vigentes(vigentes),
    }
    prompt = carregar("enquadrar", dominio)
    return gerar_validado(llm, "enquadrar", prompt.texto, montar_usuario(contexto), Enquadramento)


def _contexto_da_conversa(c: Conversa, projeto: Projeto) -> dict:
    enquadramento = c.enquadramento
    return {
        "intencao": c.intencao,
        "enquadramento": enquadramento.model_dump(mode="json") if enquadramento else {},
        "projeto": _projeto(projeto),
        "historico": historico(c),
        "levantado": c.levantado,
    }


def temas_da(c: Conversa, base: Sequence[ItemChecklist]) -> tuple[ItemChecklist, ...]:
    """Os temas próprios da necessidade, do enquadramento confirmado, e depois os das skills."""
    proprios = c.enquadramento.temas if c.enquadramento else []
    return (*(ItemChecklist(f"necessidade#{n}", t) for n, t in enumerate(proprios, start=1)), *base)


def situacao_dos_temas(
    c: Conversa, temas: Sequence[ItemChecklist]
) -> list[tuple[ItemChecklist, SituacaoTema | Literal["pendente"]]]:
    cobertura = c.cobertura
    return [(t, cobertura.get(t.id, "pendente")) for t in temas]


def cobertura_somada(c: Conversa, s: SaidaEntrevistar) -> dict[str, SituacaoTema]:
    """A cobertura da conversa com a desta resposta por cima: um tema não volta a pendente."""
    return {**c.cobertura, **{t.item: t.situacao for t in s.cobertura}}


def _verificar_cobertura(
    c: Conversa, temas: Sequence[ItemChecklist]
) -> Callable[[SaidaEntrevistar], list[str]]:
    ids = {t.id for t in temas}

    def verificar(s: SaidaEntrevistar) -> list[str]:
        erros = [
            f"cobertura: o tema {t.item!r} não está no checklist" for t in s.cobertura if t.item not in ids
        ]
        if s.basta:
            somada = cobertura_somada(c, s)
            erros += [
                f"basta: o tema {t.id} ({t.texto}) ainda está pendente; pergunte sobre ele ou marque nao_sabe ou nao_se_aplica"
                for t in temas
                if t.id not in somada
            ]
        return erros

    return verificar


def entrevistar(
    llm: LLM,
    c: Conversa,
    projeto: Projeto,
    *,
    dominio: str | SelecaoSkills,
    vigentes: Sequence[Requisito] = (),
    conhecimento: Conhecimento = Conhecimento(),
    pesquisa: Pesquisa | None = None,
) -> SaidaEntrevistar:
    contexto = {**conhecimento.contexto(), "requisitos_vigentes": contexto_vigentes(vigentes)}
    temas = temas_da(c, checklist(dominio))
    return _conduzir(llm, "entrevistar", c, projeto, dominio, temas, contexto, pesquisa)


def entrevistar_fundacao(
    llm: LLM,
    c: Conversa,
    projeto: Projeto,
    *,
    dominio: str | SelecaoSkills,
    conhecimento: Conhecimento = Conhecimento(),
    pesquisa: Pesquisa | None = None,
) -> SaidaEntrevistar:
    """F5b-2: a conversa da entrevista de fundação, pelos temas do roteiro de fundação."""
    temas = checklist_do_roteiro(ROTEIROS[TipoEntrevista.FUNDACAO])
    return _conduzir(
        llm, "entrevistar_fundacao", c, projeto, dominio, temas, conhecimento.contexto(), pesquisa
    )


def entrevistar_skill(
    llm: LLM,
    c: Conversa,
    projeto: Projeto,
    *,
    dominio: str | SelecaoSkills,
    alvo: IdentidadeSkill,
    vigente: SkillProjeto | None = None,
    conhecimento: Conhecimento = Conhecimento(),
    pesquisa: Pesquisa | None = None,
) -> SaidaEntrevistar:
    """F7: a conversa que ensina um assunto, pelos temas do roteiro de skill do projeto."""
    temas = checklist_do_roteiro(ROTEIROS[TipoEntrevista.SKILL])
    contexto = {
        **conhecimento.contexto(),
        "skill": {"nome": alvo.nome},
        "itens_vigentes": contexto_vigente(vigente),
    }
    return _conduzir(llm, "entrevistar_skill", c, projeto, dominio, temas, contexto, pesquisa)


def _conduzir(
    llm: LLM,
    tarefa: str,
    c: Conversa,
    projeto: Projeto,
    dominio: str | SelecaoSkills,
    temas: Sequence[ItemChecklist],
    contexto: dict,
    pesquisa: Pesquisa | None,
) -> SaidaEntrevistar:
    """Um turno do entrevistador. Quando ele pede uma busca nas fontes, recebe o resultado e responde de novo."""
    pesquisa = pesquisa or Pesquisa(())
    if c.ultima_pergunta is None and c.enquadramento is not None:
        pesquisa.consultar([f"{c.enquadramento.titulo} {c.enquadramento.produto}"])
    prompt = carregar(tarefa, dominio)
    itens = [{"id": t.id, "tema": t.texto, "situacao": s} for t, s in situacao_dos_temas(c, temas)]
    fixo = {**_contexto_da_conversa(c, projeto), **contexto, "checklist": itens}

    def responder() -> SaidaEntrevistar:
        usuario = montar_usuario({**fixo, **pesquisa.contexto()})
        return gerar_validado(
            llm, tarefa, prompt.texto, usuario, SaidaEntrevistar, verificar=_verificar_cobertura(c, temas)
        )

    saida = responder()
    for _ in range(MAX_BUSCAS):
        if not pesquisa.consultar(saida.consultas):
            break
        saida = responder()
    conhecidas = {f.evidencia for f in pesquisa.fatos} | {
        i["id"] for i in (*contexto.get("verdades_vigentes", ()), *contexto.get("requisitos_vigentes", ()))
    }
    return saida.model_copy(
        update={
            "rodada": [
                i.model_copy(update={"evidencias": [e for e in i.evidencias if e in conhecidas]})
                for i in saida.rodada
            ]
        }
    )


def ilustrar(
    llm: LLM, c: Conversa, projeto: Projeto, renderizar: Renderizador, *, dominio: str
) -> SaidaIlustrar:
    prompt = carregar("ilustrar", dominio)
    usuario = montar_usuario(_contexto_da_conversa(c, projeto))
    return gerar_validado(
        llm,
        "ilustrar",
        prompt.texto,
        usuario,
        SaidaIlustrar,
        verificar=lambda s: list(renderizar(s.diagrama).erros),
    )


def transcricao_da_conversa(
    c: Conversa, transcricao_id: str, entrevista_id: str, carregada_por: str, carregada_em: datetime
) -> Transcricao:
    """As falas da pessoa e, como contexto, as perguntas do entrevistador, na ordem da conversa (F2)."""
    falas = c.falas_da_pessoa
    turnos = [t for t in c.turnos if isinstance(t, TurnoPergunta) or t in falas]
    textos: list[str] = []
    rodada: list[ItemRodada] = []
    for t in turnos:
        texto = " ".join(t.texto.split())
        if isinstance(t, TurnoPergunta):
            rodada = t.rodada
        elif rodada:  # a resposta à rodada: "sim" só faz sentido junto da recomendação que ela aceita
            texto, rodada = f"{texto} {anotacao_da_rodada(rodada)}", []
        textos.append(texto)
    return Transcricao(
        id=transcricao_id,
        entrevista_id=entrevista_id,
        nome_arquivo="conversa por chat",
        formato="chat",
        segmentos=[
            SegmentoTranscricao(
                n=n,
                falante=FALANTE_ENTREVISTADOR if isinstance(t, TurnoPergunta) else t.nome,
                inicio=None,
                texto=texto,
                contexto=isinstance(t, TurnoPergunta),
            )
            for n, (t, texto) in enumerate(zip(turnos, textos, strict=True), start=1)
        ],
        pii_removidas=sum(t.pii_removidas for t in falas),
        carregada_por=carregada_por,
        carregada_em=carregada_em,
    )
