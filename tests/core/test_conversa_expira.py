from datetime import timedelta

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Segmento, StatusConversa, StatusEntrevista
from estudio.llm.fake import LLMFake
from estudio.servicos import PRAZO_CONVERSA, ConversaSemLeitura, Estudio
from estudio.store.conversas import ACAO_APAGADA

from .conftest import AGORA, renderizar_falso
from .test_conversa_servicos import ENQ, INTENCAO


class Relogio:
    def __init__(self) -> None:
        self.agora = AGORA

    def __call__(self):
        return self.agora


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def estudio(tmp_path, relogio):
    return Estudio(
        tmp_path,
        LLMFake(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=relogio,
    )


@pytest.fixture
def pid(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="x", segmento=Segmento.PJ, produtos=["capital de giro"]
    ).id


def _em_entrevista(estudio, ana, pid) -> str:
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO).id
    estudio.responder_conversa(ana, pid, ent)
    estudio.confirmar_enquadramento(ana, pid, ent, ENQ)
    estudio.responder_conversa(ana, pid, ent)
    return ent


def test_prazo_padrao_e_de_sete_dias():
    assert PRAZO_CONVERSA == timedelta(days=7)


def test_conversas_em_andamento_listam_situacao_e_quando_expiram(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    relogio.agora = AGORA + timedelta(hours=5)
    estudio.falar(ana, pid, ent, "O gerente PJ pede a renovação.")
    (andamento,) = estudio.conversas_em_andamento(pid)
    assert (andamento.entrevista.id, andamento.status, andamento.turnos) == (
        ent,
        StatusConversa.ELICITANDO,
        5,
    )
    assert andamento.ultima_atividade == AGORA + timedelta(hours=5)
    assert andamento.expira_em == AGORA + timedelta(hours=5) + PRAZO_CONVERSA


def test_conversa_parada_alem_do_prazo_expira_e_a_entrevista_volta_a_criada(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    ativa = _em_entrevista(estudio, ana, pid)
    relogio.agora = AGORA + PRAZO_CONVERSA - timedelta(minutes=1)
    estudio.falar(ana, pid, ativa, "Esta conversa segue viva.")
    relogio.agora = AGORA + PRAZO_CONVERSA + timedelta(minutes=1)

    assert estudio.expirar_conversas() == [(pid, ent)]
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent).status is StatusEntrevista.CRIADA
    assert ws.ler_entrevista(ativa).status is StatusEntrevista.EM_ENTREVISTA
    assert not estudio.conversas.arquivo(pid, ent).exists()
    (apagada,) = estudio.auditoria(pid).consultar(acao=ACAO_APAGADA, entrevista_id=ent)
    assert apagada.usuario == "sistema" and apagada.detalhes["motivo"] == "expirou"
    commit = ws.historico()[0]
    assert commit.mensagem.startswith(f"entrevista({ent}): a conversa expirou") and commit.autor == "Estúdio"
    assert [a.entrevista.id for a in estudio.conversas_em_andamento(pid)] == [ativa]

    estudio.iniciar_conversa(ana, pid, "Recomeço a conversa com a intenção de novo.", ent)
    estudio.responder_conversa(ana, pid, ent)
    estudio.conversas.ler(ws, ent)
    assert estudio.conversa(pid, ent).status is StatusConversa.ENQUADRANDO


def test_conversa_suficiente_espera_a_analise_e_nao_expira(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    for texto in ("Primeira fala da área.", "Segunda fala da área.", "Terceira fala da área."):
        estudio.falar(ana, pid, ent, texto)
        estudio.responder_conversa(ana, pid, ent)
    estudio.encerrar_conversa(ana, pid, ent)
    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == []
    assert estudio.workspace(pid).ler_entrevista(ent).status is StatusEntrevista.EM_ENTREVISTA


def _adulterar(estudio, pid, ent) -> None:
    arquivo = estudio.conversas.arquivo(pid, ent)
    arquivo.write_bytes(arquivo.read_bytes().replace(b"capital de giro", b"capital de risco"))


def test_conversa_ilegivel_aparece_na_lista_e_nao_para_a_expiracao_das_outras(estudio, ana, pid, relogio):
    outro = estudio.criar_projeto(
        ana, nome="Zeta Cartões", descricao="x", segmento=Segmento.PF, produtos=["cartão"]
    ).id
    ruim = _em_entrevista(estudio, ana, pid)
    vizinha = _em_entrevista(estudio, ana, pid)
    de_outro = _em_entrevista(estudio, ana, outro)
    _adulterar(estudio, pid, ruim)

    lista = estudio.conversas_em_andamento(pid)
    ilegivel = next(a for a in lista if a.entrevista.id == ruim)
    assert isinstance(ilegivel, ConversaSemLeitura) and "não casa com a auditoria" in ilegivel.motivo
    assert {a.entrevista.id for a in lista} == {ruim, vizinha}

    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert sorted(estudio.expirar_conversas()) == sorted([(pid, vizinha), (outro, de_outro)])
    assert estudio.workspace(pid).ler_entrevista(ruim).status is StatusEntrevista.EM_ENTREVISTA


def test_projeto_que_nao_abre_nao_para_a_expiracao_dos_outros(estudio, ana, pid, relogio):
    outro = estudio.criar_projeto(
        ana, nome="Zeta Cartões", descricao="x", segmento=Segmento.PF, produtos=["cartão"]
    ).id
    _em_entrevista(estudio, ana, pid)
    de_outro = _em_entrevista(estudio, ana, outro)
    ws = estudio.workspace(pid)
    (ws.dir / "entrevistas" / "ENT-0001" / "entrevista.yaml").write_text("titulo: [", encoding="utf-8")

    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == [(outro, de_outro)]
