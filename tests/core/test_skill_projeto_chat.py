"""F7: a entrevista de skill do projeto por chat, conduzida pela grilling e pelo roteiro dela."""

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import StatusConversa, StatusEntrevista
from estudio.domain.states import TransicaoInvalida
from estudio.prompts import DominioInvalido, checklist_do_roteiro, ler_usuario
from estudio.servicos import Estudio

from .conftest import renderizar_falso
from .test_fundacao_chat import T0, LLMQueGuarda

ABERTURA = "Quero ensinar como a cobrança funciona."
FALA = "A cobrança sempre começa no quinto dia de atraso. É só isso."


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


def _conversar(estudio, ana, pid, ent):
    estudio.abrir_conversa(ana, pid, ent.id, ABERTURA)
    estudio.responder_conversa(ana, pid, ent.id)
    return ent


def _em_conversa(estudio, ana, pid):
    ent = estudio.criar_skill(ana, pid, nome="Cobrança", entrevistados=["Ana Souza"], data="2026-11-20")
    return _conversar(estudio, ana, pid, ent)


def _encerrar(estudio, ana, pid, ent):
    estudio.falar(ana, pid, ent.id, FALA)
    estudio.responder_conversa(ana, pid, ent.id)
    estudio.encerrar_conversa(ana, pid, ent.id)


def test_o_roteiro_cobre_o_que_uma_skill_precisa_ensinar():
    temas = checklist_do_roteiro("skill-projeto")
    texto = " ".join(t.texto.lower() for t in temas)
    assert all(t.id.startswith("skill-projeto#") and t.texto.endswith("?") for t in temas)
    for tema in ("assunto", "sigla", "sempre vale", "exceç", "decide", "erro", "perguntar"):
        assert tema in texto, tema
    for jargao in ("skill", "prompt", "arquivo", "checklist", "markdown"):
        assert jargao not in texto, jargao


def test_a_conversa_comeca_nas_perguntas_sem_enquadrar(estudio, llm, ana, pid):
    ent = _em_conversa(estudio, ana, pid)
    assert estudio.workspace(pid).ler_entrevista(ent.id).status is StatusEntrevista.EM_ENTREVISTA
    assert estudio.conversa(pid, ent.id).status is StatusConversa.ELICITANDO
    assert [t for t, _, _ in llm.guardadas] == ["entrevistar_skill"]


def test_o_entrevistador_segue_a_grilling_e_o_roteiro_e_sabe_o_nome_da_skill(estudio, llm, ana, pid):
    ent = _em_conversa(estudio, ana, pid)
    _, sistema, usuario = llm.guardadas[-1]
    ctx, _ = ler_usuario(usuario)
    temas = [t.id for t in checklist_do_roteiro("skill-projeto")]
    assert [t["id"] for t in ctx["checklist"]] == temas
    assert ctx["skill"] == {"nome": "Cobrança"} and ctx["itens_vigentes"] == []
    assert "## Método de condução: Grilling" in sistema
    tela = estudio.temas_da_conversa(pid, ent.id, estudio.conversa(pid, ent.id))
    assert [t.id for t, _ in tela] == temas


def test_a_conversa_encerrada_vira_transcricao_e_proposta_de_skill(estudio, ana, pid):
    ent = _em_conversa(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match="não terminou"):
        estudio.propor_skill(ana, pid, ent.id)
    _encerrar(estudio, ana, pid, ent)

    proposta = estudio.propor_skill(ana, pid, ent.id)

    ws = estudio.workspace(pid)
    (trn,) = ws.listar_transcricoes(ent.id)
    assert trn.formato == "chat"
    (item,) = proposta.skill.itens
    assert item.texto == "A cobrança sempre começa no quinto dia de atraso."
    assert item.fontes[0].transcricao_id == trn.id
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA


def test_o_ciclo_por_chat_parte_dos_itens_vigentes(estudio, llm, ana, aprovador, pid):
    ent = _em_conversa(estudio, ana, pid)
    _encerrar(estudio, ana, pid, ent)
    estudio.propor_skill(ana, pid, ent.id)
    estudio.aceitar_skill(aprovador, pid, ent.id)

    ciclo = estudio.mudar_skill(
        ana, pid, entrevistados=["Ana Souza"], data="2026-12-01", ciclo_de=ent.id
    )
    _conversar(estudio, ana, pid, ciclo)

    ctx, _ = ler_usuario(llm.guardadas[-1][2])
    assert ctx["itens_vigentes"] == [
        {"id": "I1", "secao": "regra", "texto": "A cobrança sempre começa no quinto dia de atraso."}
    ]


def test_o_roteiro_nao_e_skill_que_a_entrevista_escolhe(estudio, ana, pid):
    with pytest.raises(DominioInvalido, match="roteiro"):
        estudio.iniciar_conversa(ana, pid, "Quero renegociar a parcela.", skills=["skill-projeto"])


@pytest.mark.parametrize("criar", ["fundacao", "skill"])
def test_projeto_com_muitos_produtos_tambem_abre_a_conversa(estudio, ana, criar):
    """O produto da entrevista é a lista de produtos do projeto, e o enquadramento aceita 140 caracteres."""
    produtos = [f"capital de giro modalidade {n}" for n in range(12)]
    pid = estudio.criar_projeto(ana, nome="Amplo", descricao="d", segmento="PJ", produtos=produtos).id
    dados = {"entrevistados": ["Ana Souza"], "data": "2026-11-20"}
    ent = (
        estudio.criar_fundacao(ana, pid, **dados)
        if criar == "fundacao"
        else estudio.criar_skill(ana, pid, nome="Cobrança", **dados)
    )
    _conversar(estudio, ana, pid, ent)
    assert estudio.conversa(pid, ent.id).status is StatusConversa.ELICITANDO
