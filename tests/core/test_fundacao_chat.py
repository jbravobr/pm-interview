"""F5b-2: a entrevista de fundação também acontece por chat, conduzida pela grilling e pelo roteiro de fundação."""

from datetime import UTC, datetime

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import StatusConversa, StatusEntrevista
from estudio.domain.states import TransicaoInvalida
from estudio.llm.fake import LLMFake
from estudio.prompts import DominioInvalido, checklist_do_roteiro, ler_usuario
from estudio.servicos import Estudio

from .conftest import renderizar_falso

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


class LLMQueGuarda(LLMFake):
    def __init__(self):
        super().__init__()
        self.guardadas: list[tuple[str, str, str]] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.guardadas.append((tarefa, sistema, usuario))
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def llm():
    return LLMQueGuarda()


@pytest.fixture
def estudio(tmp_path, llm):
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: T0,
    )


@pytest.fixture
def pid(estudio, ana):
    return estudio.criar_projeto(ana, nome="Crédito PJ", descricao="d", segmento="PJ", produtos=["giro"]).id


def _fundacao_em_conversa(estudio, ana, pid):
    ent = estudio.criar_fundacao(ana, pid, entrevistados=["Ana Souza"], data="2026-11-20")
    estudio.abrir_conversa(ana, pid, ent.id, "Quero registrar as regras que valem para o projeto inteiro.")
    estudio.responder_conversa(ana, pid, ent.id)
    return ent


def test_o_roteiro_de_fundacao_traz_os_temas_do_projeto_inteiro():
    temas = checklist_do_roteiro("fundacao")
    assert len(temas) >= 6
    assert all(t.id.startswith("fundacao#") for t in temas)


def test_a_conversa_de_fundacao_comeca_nas_perguntas_sem_enquadrar(estudio, llm, ana, pid):
    ent = _fundacao_em_conversa(estudio, ana, pid)
    assert estudio.workspace(pid).ler_entrevista(ent.id).status is StatusEntrevista.EM_ENTREVISTA
    assert estudio.conversa(pid, ent.id).status is StatusConversa.ELICITANDO
    tarefas = [t for t, _, _ in llm.guardadas]
    assert tarefas == ["entrevistar_fundacao"]


def test_o_entrevistador_da_fundacao_segue_a_grilling_o_roteiro_e_ve_as_verdades(estudio, llm, ana, pid):
    _fundacao_em_conversa(estudio, ana, pid)
    _, sistema, usuario = llm.guardadas[-1]
    ctx, _ = ler_usuario(usuario)
    assert {t["id"] for t in ctx["checklist"]} == {t.id for t in checklist_do_roteiro("fundacao")}
    assert ctx["verdades_vigentes"] == []
    assert "## Método de condução: Grilling" in sistema


def test_os_temas_da_conversa_de_fundacao_sao_os_do_roteiro(estudio, ana, pid):
    ent = _fundacao_em_conversa(estudio, ana, pid)
    temas = estudio.temas_da_conversa(pid, ent.id, estudio.conversa(pid, ent.id))
    assert [t.id for t, _ in temas] == [t.id for t in checklist_do_roteiro("fundacao")]


def test_a_conversa_encerrada_vira_transcricao_e_proposta_de_verdades(estudio, ana, pid):
    ent = _fundacao_em_conversa(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match="não terminou"):
        estudio.propor_verdades(ana, pid, ent.id)
    estudio.falar(ana, pid, ent.id, "Toda proposta passa pela alçada do comitê de crédito. É só isso.")
    estudio.responder_conversa(ana, pid, ent.id)
    estudio.encerrar_conversa(ana, pid, ent.id)

    proposta = estudio.propor_verdades(ana, pid, ent.id)

    ws = estudio.workspace(pid)
    (trn,) = ws.listar_transcricoes(ent.id)
    assert trn.formato == "chat"
    assert [v.texto for v in proposta.verdades] == ["Toda proposta passa pela alçada do comitê de crédito."]
    assert proposta.verdades[0].fontes[0].transcricao_id == trn.id
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA


def test_o_roteiro_nao_e_skill_que_a_entrevista_escolhe(estudio, ana, pid):
    with pytest.raises(DominioInvalido):
        estudio.criar_entrevista(
            ana,
            pid,
            titulo="Giro",
            area="Crédito",
            entrevistados=["Rui"],
            produto="giro",
            segmento="PJ",
            data="2026-11-20",
            skills=["fundacao"],
        )
