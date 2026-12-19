"""Verdades e termos cadastrados direto no projeto, sem entrevista, e o efeito deles."""

import pytest

from estudio.connectors import Conectores
from estudio.connectors.base import ResultadoBusca
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import StatusRequisito, TermoGlossario, TurnoPergunta
from estudio.llm.fake import LLMFake
from estudio.prompts import ler_usuario
from estudio.servicos import Estudio
from estudio.store.workspace import NaoEncontrado

from .apoio_auditoria import ajuste
from .conftest import AGORA, renderizar_falso
from .test_conversa_servicos import ENQ, INTENCAO
from .test_verdades import req_com


class LLMQueCita(LLMFake):
    """Responde como o fake, guarda os contextos e, depois da primeira fala, recomenda citando fato e verdade."""

    def __init__(self):
        super().__init__()
        self.contextos = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        r = super().gerar_json(tarefa, sistema, usuario, schema)
        ctx, _ = ler_usuario(usuario)
        self.contextos.append((tarefa, ctx))
        if tarefa == "entrevistar" and len(ctx["historico"]) > 2:
            r.dados["rodada"] = [
                {
                    "titulo": "Mantemos a alçada do gerente?",
                    "recomendacao": "Manter até R$ 500 mil.",
                    "evidencias": ["https://wiki/alcadas", "VRD-0001", "https://inventada"],
                }
            ]
        return r


class Wiki:
    nome = "confluence"

    def buscar(self, consulta, limite):
        return [
            ResultadoBusca(
                "confluence",
                "Alçadas",
                "Dúvidas com fabio@banco.com.br: até R$ 500 mil.",
                "https://wiki/alcadas",
                "",
            )
        ]


@pytest.fixture
def estudio(tmp_path):
    return Estudio(
        tmp_path,
        LLMQueCita(),
        renderizar_falso,
        Conectores([Wiki()], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )


@pytest.fixture
def pid(estudio, ana):
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="d", segmento="PJ", produtos=["capital de giro"]
    ).id


def test_verdade_cadastrada_vale_na_hora_sem_dado_pessoal(estudio, ana, pid):
    v = estudio.cadastrar_verdade(ana, pid, "Toda renovação avisa  o CPF 836.159.274-19 por e-mail.")
    ws = estudio.workspace(pid)
    assert (v.id, v.entrevista_id) == ("VRD-0001", None)
    assert "836.159" not in v.texto and "  " not in v.texto
    assert [x.id for x in ws.verdades_vigentes()] == ["VRD-0001"]
    assert "cadastro no projeto" in ws.ler_texto("verdades/VRD-0001.md")
    assert estudio.auditoria(pid).verificar_integridade().ok


def test_trocar_e_encerrar_devolvem_a_rascunho_o_requisito_que_se_apoiava(estudio, ana, pid):
    velha = estudio.cadastrar_verdade(ana, pid, "O comitê aprova acima de R$ 500 mil.")
    ws = estudio.workspace(pid)
    with ajuste(ws, ana, "teste: requisito aprovado apoiado na verdade") as w:
        w.salvar_requisito(req_com([velha.id]).model_copy(update={"status": StatusRequisito.APROVADO}))

    nova = estudio.cadastrar_verdade(ana, pid, "O comitê aprova acima de R$ 800 mil.", velha.id)

    assert nova.substitui == velha.id and [v.id for v in ws.verdades_vigentes()] == [nova.id]
    assert ws.ler_requisito("RF-0001").status is StatusRequisito.RASCUNHO
    estudio.encerrar_verdade(ana, pid, nova.id)
    assert ws.verdades_vigentes() == []
    with pytest.raises(NaoEncontrado):
        estudio.encerrar_verdade(ana, pid, nova.id)


def test_verdade_repetida_e_recusada(estudio, ana, pid):
    estudio.cadastrar_verdade(ana, pid, "Só pelo app.")
    with pytest.raises(ValueError, match="já está cadastrada"):
        estudio.cadastrar_verdade(ana, pid, "só pelo APP.")


def test_termo_da_pessoa_vence_o_da_analise(estudio, ana, pid):
    estudio.cadastrar_termo(ana, pid, "Alçada", "Limite de aprovação", ["teto"])
    ws = estudio.workspace(pid)
    with ajuste(ws, ana, "teste: análise grava o glossário") as w:
        w.atualizar_glossario([TermoGlossario(termo="alçada", definicao="outra", evitar=[])])
    (termo,) = ws.ler_glossario()
    assert (termo.definicao, termo.evitar, termo.cadastrado) == ("Limite de aprovação", ["teto"], True)
    estudio.cadastrar_termo(ana, pid, "Alçada", "Valor máximo por cargo")
    assert [t.definicao for t in ws.ler_glossario()] == ["Valor máximo por cargo"]
    estudio.remover_termo(ana, pid, "alçada")
    assert ws.ler_glossario() == []
    with pytest.raises(NaoEncontrado):
        estudio.remover_termo(ana, pid, "Alçada")


def test_a_conversa_usa_o_que_foi_cadastrado_e_guarda_de_onde_veio_a_recomendacao(estudio, ana, pid):
    estudio.cadastrar_verdade(ana, pid, "Toda contratação exige assinatura digital.")
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO).id
    estudio.responder_conversa(ana, pid, ent)
    tarefa, ctx = estudio.llm.contextos[-1]
    assert tarefa == "enquadrar" and ctx["verdades_vigentes"][0]["id"] == "VRD-0001"
    enq = ENQ.model_copy(update={"temas": ["O que muda para quem tem restrição?"]})
    estudio.confirmar_enquadramento(ana, pid, ent, enq)
    estudio.responder_conversa(ana, pid, ent)
    # cadastrado no meio da conversa: vale já no turno seguinte
    estudio.cadastrar_termo(ana, pid, "Alçada", "Limite de aprovação")
    estudio.falar(ana, pid, ent, "O gerente aprova até 800 mil.")
    estudio.responder_conversa(ana, pid, ent)

    _, ctx = estudio.llm.contextos[-1]
    assert ctx["glossario"][0]["termo"] == "Alçada" and ctx["fatos"][0]["evidencia"] == "https://wiki/alcadas"
    assert "fabio@" not in str(ctx["fatos"])
    c = estudio.conversa(pid, ent)
    assert estudio.temas_da_conversa(pid, ent, c)[0][0].id == "necessidade#1"
    assert isinstance(c.turnos[-1], TurnoPergunta)
    assert c.ultima_pergunta.rodada[0].evidencias == ["https://wiki/alcadas", "VRD-0001"]
    assert [f.titulo for f in c.fatos] == ["Alçadas"]
