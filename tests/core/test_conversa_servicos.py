"""Entrevista por chat nos casos de uso: abertura só com a intenção, enquadramento, turnos e a fila própria."""

import threading

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import (
    Enquadramento,
    Papel,
    Segmento,
    StatusConversa,
    StatusEntrevista,
    TurnoPergunta,
    TurnoProposta,
    Usuario,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ErroProvedor
from estudio.llm.fake import LLMFake
from estudio.servicos import AcessoNegado, Estudio
from estudio.tarefas import FalhaTarefa, FilaTurnos, SituacaoTurno

from .conftest import AGORA, renderizar_falso

CARLA = Usuario(login="carla", nome="Carla Aprovadora", papeis=frozenset({Papel.APROVADOR}))
INTENCAO = (
    "Quero que o cliente PJ renove o capital de giro pelo app, sem ir à agência. Meu CPF é 836.159.274-19."
)
ENQ = Enquadramento(
    titulo="Renovação de capital de giro pelo app",
    area="Crédito PJ",
    produto="capital de giro",
    segmento=Segmento.PJ,
)


class LLMQueFalha(LLMFake):
    def __init__(self) -> None:
        super().__init__()
        self.falhar: set[str] = set()

    def gerar_json(self, tarefa, sistema, usuario, schema):
        if tarefa in self.falhar:
            raise ErroProvedor("provedor fora do ar", status=503)
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def estudio(tmp_path):
    return Estudio(
        tmp_path,
        LLMQueFalha(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )


@pytest.fixture
def pid(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana,
        nome="Crédito PJ",
        descricao="Crédito para empresas.",
        segmento=Segmento.PJ,
        produtos=["capital de giro"],
    ).id


def _elicitando(estudio, usuario, pid) -> str:
    ent = estudio.iniciar_conversa(usuario, pid, INTENCAO)
    estudio.responder_conversa(usuario, pid, ent.id)
    estudio.confirmar_enquadramento(usuario, pid, ent.id, ENQ)
    estudio.responder_conversa(usuario, pid, ent.id)
    return ent.id


def test_conversa_abre_so_com_a_intencao_redigida_e_fora_do_git(estudio, ana, pid):
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO)
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_ENTREVISTA
    assert [e.nome for e in ent.entrevistados] == ["Ana Souza"]
    c = estudio.conversa(pid, ent.id)
    assert (c.status, c.aguardando) == (StatusConversa.ENQUADRANDO, True)
    assert "[CPF]" in c.intencao and "836.159.274-19" not in estudio.conversas.arquivo(pid, ent.id).read_text(
        "utf-8"
    )
    no_git = "\n".join(
        p.read_text("utf-8") for p in ws.dir.rglob("*") if p.is_file() and ".git" not in p.parts
    )
    assert "renove o capital de giro" not in no_git

    proposta = estudio.responder_conversa(ana, pid, ent.id)
    assert isinstance(proposta, TurnoProposta)
    assert (proposta.enquadramento.produto, proposta.enquadramento.segmento) == (
        "capital de giro",
        Segmento.PJ,
    )
    assert estudio.llm.chamadas == ["enquadrar"]


def test_enquadramento_confirmado_grava_a_entrevista_redigida_e_traz_a_primeira_pergunta(estudio, ana, pid):
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO)
    estudio.responder_conversa(ana, pid, ent.id)
    corrigido = ENQ.model_copy(update={"titulo": "Renovação pelo app, dúvidas com ana@banco.com.br"})
    estudio.confirmar_enquadramento(ana, pid, ent.id, corrigido)
    gravada = estudio.workspace(pid).ler_entrevista(ent.id)
    assert gravada.titulo == "Renovação pelo app, dúvidas com [EMAIL]"
    assert (gravada.area, gravada.produto, gravada.segmento) == ("Crédito PJ", "capital de giro", Segmento.PJ)

    pergunta = estudio.responder_conversa(ana, pid, ent.id)
    assert isinstance(pergunta, TurnoPergunta) and not pergunta.basta
    assert estudio.conversa(pid, ent.id).status is StatusConversa.ELICITANDO


def test_entrevistador_propoe_encerrar_e_leva_o_que_ja_foi_levantado(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    for texto in (
        "O gerente PJ pede e o comitê aprova acima da alçada.",
        "O limite renovado não pode passar do anterior.",
        "Na exceção, a área de crédito decide em dois dias.",
    ):
        estudio.falar(ana, pid, ent, texto)
        ultima = estudio.responder_conversa(ana, pid, ent)
    c = estudio.conversa(pid, ent)
    assert ultima.basta and c.propoe_encerrar
    assert len(c.levantado) == 3 and c.levantado[0].startswith("O gerente PJ pede")


def test_fala_antes_da_resposta_do_entrevistador_e_recusada(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, "Primeira fala.")
    with pytest.raises(TransicaoInvalida, match="aguarde"):
        estudio.falar(ana, pid, ent, "Segunda fala sem esperar.")


def test_aprovador_nao_abre_nem_conversa(estudio, ana, pid):
    with pytest.raises(AcessoNegado):
        estudio.iniciar_conversa(CARLA, pid, INTENCAO)
    ent = _elicitando(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.falar(CARLA, pid, ent, "O aprovador não fala na entrevista.")


def test_quem_so_falou_no_chat_e_participante(estudio, ana, area, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(area, pid, ent, "Bruno completa: o prazo é de dois dias.")
    ws = estudio.workspace(pid)
    assert "bruno" in estudio.participantes_da_entrevista(ws, ws.ler_entrevista(ent))


def test_sem_fala_esperando_o_entrevistador_nao_e_chamado(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    chamadas = list(estudio.llm.chamadas)
    assert estudio.responder_conversa(ana, pid, ent) is None
    assert estudio.llm.chamadas == chamadas


def test_fala_gravada_sobrevive_a_falha_do_llm_e_a_pessoa_pede_de_novo(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.llm.falhar.add("entrevistar")
    estudio.falar(ana, pid, ent, "O gerente PJ pede a renovação.")
    with pytest.raises(ErroProvedor):
        estudio.responder_conversa(ana, pid, ent)
    c = estudio.conversa(pid, ent)
    assert c.aguardando and c.turnos[-1].texto == "O gerente PJ pede a renovação."
    estudio.llm.falhar.clear()
    assert isinstance(estudio.responder_conversa(ana, pid, ent), TurnoPergunta)


# ---------- fila própria dos turnos ----------


def _descrever(e: BaseException) -> FalhaTarefa:
    return FalhaTarefa(status=502, titulo="Falha", detalhe=str(e))


def test_fila_roda_um_turno_por_conversa_de_cada_vez():
    fila = FilaTurnos(trabalhadores=2, descrever=_descrever)
    solta = threading.Event()
    rodou: list[str] = []
    assert fila.submeter("p/ENT-0001", lambda: (solta.wait(5), rodou.append("a")))
    assert not fila.submeter("p/ENT-0001", lambda: rodou.append("b"))
    assert fila.submeter("p/ENT-0002", lambda: rodou.append("c"))
    assert fila.aguardar("p/ENT-0002", 5) is None
    assert fila.estado("p/ENT-0001").situacao in (SituacaoTurno.NA_FILA, SituacaoTurno.RODANDO)
    solta.set()
    assert fila.aguardar("p/ENT-0001", 5) is None
    assert sorted(rodou) == ["a", "c"]
    fila.encerrar()


def test_falha_do_turno_fica_visivel_ate_o_proximo_pedido():
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)

    def falha():
        raise ErroProvedor("fora do ar")

    fila.submeter("p/ENT-0001", falha)
    estado = fila.aguardar("p/ENT-0001", 5)
    assert estado.situacao is SituacaoTurno.FALHOU and estado.falha.detalhe == "fora do ar"
    assert fila.submeter("p/ENT-0001", lambda: None)
    assert fila.aguardar("p/ENT-0001", 5) is None
    fila.encerrar()
