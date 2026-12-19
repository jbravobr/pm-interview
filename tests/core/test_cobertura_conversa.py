"""F4: o entrevistador cobre o checklist das skills e só propõe encerrar sem tema pendente."""

from datetime import UTC, datetime

import pytest

from estudio.domain.models import (
    Projeto,
    Segmento,
    TurnoAbertura,
    TurnoEnquadramento,
    TurnoFala,
    TurnoPergunta,
    TurnoProposta,
)
from estudio.llm import RespostaLLM, SaidaInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.conversa import cobertura_somada, conversa_de, entrevistar
from estudio.prompts import checklist, ler_usuario

from .test_conversa_servicos import ENQ

T = datetime(2026, 12, 17, tzinfo=UTC)
ITENS = checklist("bancario")
PROJETO = Projeto(
    id="capital-de-giro",
    nome="Capital de giro",
    descricao="",
    segmento=Segmento.PJ,
    produtos=[],
    criado_por="ana",
    criado_em=T,
)


class LLMRoteirizado:
    """Devolve as saídas na ordem e guarda o que recebeu."""

    def __init__(self, *saidas: dict) -> None:
        self.saidas = list(saidas)
        self.usuarios: list[str] = []
        self.info = LLMFake().info

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.usuarios.append(usuario)
        return RespostaLLM(dados=self.saidas.pop(0), uso=None)


def _conversa(*cobertura_anterior: tuple[str, str]):
    turnos = [
        TurnoAbertura(ts=T, por="ana", nome="Ana", texto="Renovar capital de giro pelo app."),
        TurnoProposta(ts=T, enquadramento=ENQ),
        TurnoEnquadramento(ts=T, por="ana", enquadramento=ENQ),
        TurnoPergunta(ts=T, texto="Quem participa?", cobertura=dict(cobertura_anterior)),
        TurnoFala(ts=T, por="ana", nome="Ana", texto="O gerente monta a proposta."),
    ]
    return conversa_de(turnos)


def _saida(basta=False, **cobertura):
    return {
        "pergunta": "Qual é o prazo?",
        "levantado": ["O gerente monta a proposta."],
        "basta": basta,
        "ilustrar": False,
        "cobertura": [{"item": i, "situacao": s} for i, s in cobertura.items()],
    }


def test_o_contexto_leva_cada_tema_do_checklist_com_a_situacao():
    llm = LLMRoteirizado(_saida())
    entrevistar(llm, _conversa((ITENS[0].id, "coberto")), PROJETO, dominio="bancario")
    contexto, _ = ler_usuario(llm.usuarios[0])
    assert contexto["checklist"][0] == {"id": ITENS[0].id, "tema": ITENS[0].texto, "situacao": "coberto"}
    assert {i["situacao"] for i in contexto["checklist"][1:]} == {"pendente"}
    assert len(contexto["checklist"]) == len(ITENS)


def test_a_cobertura_soma_a_anterior_com_a_nova():
    llm = LLMRoteirizado(_saida(**{ITENS[1].id: "nao_sabe"}))
    c = _conversa((ITENS[0].id, "coberto"))
    s = entrevistar(llm, c, PROJETO, dominio="bancario")
    assert cobertura_somada(c, s) == {ITENS[0].id: "coberto", ITENS[1].id: "nao_sabe"}


def test_basta_com_tema_pendente_volta_ao_llm_com_os_temas_que_faltam():
    tudo = {i.id: "coberto" for i in ITENS}
    llm = LLMRoteirizado(_saida(basta=True), _saida(basta=True, **tudo))
    s = entrevistar(llm, _conversa(), PROJETO, dominio="bancario")
    assert s.basta and len(llm.usuarios) == 2
    assert ITENS[0].texto in llm.usuarios[1] and "pendente" in llm.usuarios[1]


def test_basta_que_insiste_com_tema_pendente_falha():
    llm = LLMRoteirizado(_saida(basta=True), _saida(basta=True))
    with pytest.raises(SaidaInvalida):
        entrevistar(llm, _conversa(), PROJETO, dominio="bancario")


def test_tema_que_nao_esta_no_checklist_volta_ao_llm():
    llm = LLMRoteirizado(_saida(**{"inventado#1": "coberto"}), _saida())
    entrevistar(llm, _conversa(), PROJETO, dominio="bancario")
    assert "inventado#1" in llm.usuarios[1]


def test_o_fake_cobre_o_checklist_ate_propor_encerrar():
    turnos = list(_conversa().turnos)
    for _ in range(10):
        c = conversa_de(turnos)
        s = entrevistar(LLMFake(), c, PROJETO, dominio="bancario")
        turnos += [
            TurnoPergunta(ts=T, texto=s.pergunta, cobertura=cobertura_somada(c, s), propoe_encerrar=s.basta),
            TurnoFala(ts=T, por="ana", nome="Ana", texto="Mais um detalhe."),
        ]
        if s.basta:
            break
    assert s.basta and set(cobertura_somada(c, s)) == {i.id for i in ITENS}


class LLMDasPerguntas(LLMFake):
    """O fake, com as perguntas apontando um tema do checklist e um tema inventado."""

    def __init__(self) -> None:
        super().__init__()
        self.contextos: dict[str, dict] = {}

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.contextos[tarefa] = ler_usuario(usuario)[0]
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "perguntas":
            perguntas = resposta.dados["perguntas"]
            perguntas[0]["tema"] = ITENS[5].id
            perguntas[1]["tema"] = "inventado#9"
        return resposta


def test_a_analise_pergunta_pelos_temas_do_checklist_e_guarda_o_tema_de_cada_pergunta():
    from estudio.pipeline.analisar import executar_tarefas

    from .test_analisar import _entrevista_e_transcricao

    e, t = _entrevista_e_transcricao()
    llm = LLMDasPerguntas()
    bruto = executar_tarefas(e, [t], llm, dominio="bancario")
    assert llm.contextos["perguntas"]["checklist"] == [{"id": i.id, "tema": i.texto} for i in ITENS]
    assert "checklist" not in llm.contextos["requisitos"]
    assert [p.tema for p in bruto.perguntas[:2]] == [ITENS[5].id, None]
