"""Entrevista por chat: o redutor que dobra os turnos da conversa no estado dela e as tarefas do entrevistador.

`aplicar` é a única forma de acrescentar um turno. Os turnos da pessoa passam pela máquina `CONVERSA` com os papéis
de quem fala. Os do entrevistador só valem na vez dele: a pessoa falou e espera a resposta.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from estudio.domain.models import (
    Enquadramento,
    Entrevista,
    Papel,
    Projeto,
    SegmentoTranscricao,
    StatusConversa,
    Transcricao,
    Turno,
    TurnoAbertura,
    TurnoEncerramento,
    TurnoEnquadramento,
    TurnoFala,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
)
from estudio.domain.states import CONVERSA, TransicaoInvalida
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.analisar import Renderizador
from estudio.pipeline.tarefas import SaidaEntrevistar, SaidaIlustrar
from estudio.prompts import carregar, montar_usuario

C = StatusConversa
# O turno lido do arquivo já passou pela máquina com os papéis de quem o enviou.
GRAVADO = frozenset(Papel)
_DA_PESSOA = (TurnoAbertura, TurnoEnquadramento, TurnoFala)


class TurnoForaDeOrdem(TransicaoInvalida):
    pass


@dataclass(frozen=True)
class Conversa:
    turnos: tuple[Turno, ...] = ()
    status: StatusConversa = C.ENQUADRANDO

    def _ultimo(self, tipo: type) -> Turno | None:
        return next((t for t in reversed(self.turnos) if isinstance(t, tipo)), None)

    @property
    def aguardando(self) -> bool:
        """A última fala da pessoa ainda espera a resposta do entrevistador."""
        ultimo = next((t for t in reversed(self.turnos) if not isinstance(t, TurnoIlustracao)), None)
        return isinstance(ultimo, _DA_PESSOA)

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
    def propoe_encerrar(self) -> bool:
        """O entrevistador propôs encerrar e a pessoa ainda não respondeu."""
        return (
            self.status is C.ELICITANDO
            and not self.aguardando
            and self.ultima_pergunta is not None
            and self.ultima_pergunta.basta
        )

    @property
    def ilustracoes(self) -> list[TurnoIlustracao]:
        return [t for t in self.turnos if isinstance(t, TurnoIlustracao)]

    @property
    def ultima_atividade(self) -> datetime | None:
        return self.turnos[-1].ts if self.turnos else None


def _exigir(condicao: bool, motivo: str) -> None:
    if not condicao:
        raise TurnoForaDeOrdem(motivo)


def aplicar(c: Conversa, turno: Turno, papeis: frozenset[Papel]) -> Conversa:
    """A conversa com o turno acrescentado. Turno fora da vez ou de quem não pode levanta `TransicaoInvalida`."""
    status = c.status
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
            _exigir(c.status is C.ELICITANDO, "a ilustração só entra durante a entrevista")
        case TurnoEnquadramento():
            _exigir(
                c.proposta is not None and not c.aguardando, "confirme o enquadramento depois da proposta"
            )
            status = CONVERSA.disparar(c.status, "confirmar_enquadramento", papeis)
        case TurnoFala():
            status = CONVERSA.disparar(c.status, "falar", papeis)
            _exigir(not c.aguardando, "aguarde a resposta do entrevistador antes de falar de novo")
        case TurnoEncerramento():
            status = CONVERSA.disparar(c.status, "encerrar", papeis)
            _exigir(c.propoe_encerrar, "a conversa só encerra quando o entrevistador propõe e você concorda")
    return Conversa((*c.turnos, turno), status)


def conversa_de(turnos: Iterable[Turno]) -> Conversa:
    c = Conversa()
    for t in turnos:
        c = aplicar(c, t, GRAVADO)
    return c


# ---------- tarefas do entrevistador ----------


def _projeto(p: Projeto) -> dict:
    return {"nome": p.nome, "descricao": p.descricao, "segmento": p.segmento.value, "produtos": p.produtos}


def historico(c: Conversa) -> list[dict]:
    """As falas, na ordem: a intenção e as falas da pessoa, as perguntas do entrevistador e as ilustrações."""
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
    llm: LLM, c: Conversa, projeto: Projeto, entrevista: Entrevista, *, dominio: str
) -> Enquadramento:
    contexto = {
        "intencao": c.intencao,
        "projeto": _projeto(projeto),
        "entrevista": {"titulo": entrevista.titulo, "area": entrevista.area, "produto": entrevista.produto},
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


def entrevistar(llm: LLM, c: Conversa, projeto: Projeto, *, dominio: str) -> SaidaEntrevistar:
    prompt = carregar("entrevistar", dominio)
    usuario = montar_usuario(_contexto_da_conversa(c, projeto))
    return gerar_validado(llm, "entrevistar", prompt.texto, usuario, SaidaEntrevistar)


def ilustrar(
    llm: LLM, c: Conversa, projeto: Projeto, renderizar: Renderizador, *, dominio: str
) -> SaidaIlustrar:
    """O modelo do diagrama passa pelo pydantic e pelo desenho, com o verificador de layout: um erro volta ao LLM
    numa nova tentativa."""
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
    """Só as falas da pessoa, uma por segmento. As do entrevistador ficam fora do índice de fontes: o LLM não cita
    a si mesmo."""
    falas = [t for t in c.turnos if isinstance(t, TurnoAbertura | TurnoFala)]
    return Transcricao(
        id=transcricao_id,
        entrevista_id=entrevista_id,
        nome_arquivo="conversa por chat",
        formato="chat",
        segmentos=[
            SegmentoTranscricao(n=n, falante=t.nome, inicio=None, texto=" ".join(t.texto.split()))
            for n, t in enumerate(falas, start=1)
        ],
        pii_removidas=sum(t.pii_removidas for t in falas),
        carregada_por=carregada_por,
        carregada_em=carregada_em,
    )
