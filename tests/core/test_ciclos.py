import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Papel, StatusEntrevista, Usuario
from estudio.domain.states import TransicaoInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.questionamento import fronteira
from estudio.servicos import AcessoNegado, Estudio

from .conftest import rejeitar_conflitos, renderizar_falso
from .test_alteracao import Relogio
from .test_conversa_servicos import ENQ, FALAS, INTENCAO

DORA = Usuario(login="dora", nome="Dora Lima", papeis=frozenset({Papel.AREA}))


@pytest.fixture
def estudio(tmp_path):
    conectores = Conectores([], RastreadorFake(), WikiFake())
    return Estudio(tmp_path, LLMFake(), renderizar_falso, conectores, dominio="bancario", relogio=Relogio())


@pytest.fixture
def projeto(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Testes.", segmento="PJ", produtos=["capital de giro"]
    ).id


def _analisada_por_chat(estudio, usuario, projeto, falas=FALAS, ciclo_de=None) -> str:
    ent = estudio.iniciar_conversa(usuario, projeto, INTENCAO, ciclo_de=ciclo_de).id
    estudio.responder_conversa(usuario, projeto, ent)
    estudio.confirmar_enquadramento(usuario, projeto, ent, ENQ)
    estudio.responder_conversa(usuario, projeto, ent)
    for texto in falas:
        estudio.falar(usuario, projeto, ent, texto)
        estudio.responder_conversa(usuario, projeto, ent)
    estudio.encerrar_conversa(usuario, projeto, ent)
    estudio.analisar_conversa(usuario, projeto, ent)
    return ent


def _aceitar(estudio, area, aprovador, projeto, ent):
    ws = estudio.workspace(projeto)
    estudio.iniciar_questionamento(area, projeto, ent)
    while abertas := fronteira(ws.listar_perguntas(ent)):
        estudio.responder_perguntas(area, projeto, ent, {p.id: "sim" for p in abertas})
    rejeitar_conflitos(estudio, area, projeto, ent)
    estudio.confirmar_entendimento(area, projeto, ent)
    return estudio.aceitar(aprovador, projeto, ent)


@pytest.fixture
def aceita(estudio, ana, area, aprovador, projeto) -> str:
    ent = _analisada_por_chat(estudio, ana, projeto)
    _aceitar(estudio, area, aprovador, projeto, ent)
    return ent


def test_ciclo_pelo_chat_nasce_da_aceita_com_o_enquadramento_dela(estudio, projeto, aceita):
    ws = estudio.workspace(projeto)
    anterior = ws.ler_entrevista(aceita)

    novo = estudio.iniciar_conversa(
        DORA, projeto, "Quero ajustar a renovação que combinamos.", ciclo_de=aceita
    )

    assert novo.ciclo_de == aceita and novo.id > aceita
    assert ws.ler_entrevista(novo.id) == novo and novo.status is StatusEntrevista.EM_ENTREVISTA
    semente = ("titulo", "area", "produto", "segmento")
    assert [getattr(novo, c) for c in semente] == [getattr(anterior, c) for c in semente]
    assert ws.ler_entrevista(aceita) == anterior
    (aberta,) = estudio.auditoria(projeto).consultar(acao="entrevista.conversar", entrevista_id=novo.id)
    assert aberta.detalhes == {"nova": True, "ciclo_de": aceita}
    assert "dora" not in estudio.participantes_da_entrevista(ws, anterior)


def test_ciclo_por_upload_nasce_da_aceita(estudio, ana, projeto, aceita):
    novo = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Ajuste",
        area="Crédito PJ",
        entrevistados=["Gil"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-12-01",
        ciclo_de=aceita,
    )

    assert estudio.workspace(projeto).ler_entrevista(novo.id).ciclo_de == aceita
    (criada,) = estudio.auditoria(projeto).consultar(acao="entrevista.criar", entrevista_id=novo.id)
    assert criada.detalhes["ciclo_de"] == aceita


def test_ciclo_so_nasce_de_entrevista_aceita_e_pela_area(estudio, ana, aprovador, projeto):
    analisada = _analisada_por_chat(estudio, ana, projeto)
    with pytest.raises(TransicaoInvalida, match="novo_ciclo"):
        estudio.iniciar_conversa(ana, projeto, "Quero ajustar o que combinamos.", ciclo_de=analisada)
    with pytest.raises(TransicaoInvalida, match="novo_ciclo"):
        estudio.criar_entrevista(
            ana,
            projeto,
            titulo="Ajuste",
            area="Crédito PJ",
            entrevistados=[],
            produto="capital de giro",
            segmento="PJ",
            data="2026-12-01",
            ciclo_de=analisada,
        )
    with pytest.raises(AcessoNegado):
        estudio.iniciar_conversa(aprovador, projeto, "Quero ajustar o que combinamos.", ciclo_de=analisada)
    assert [e.id for e in estudio.workspace(projeto).listar_entrevistas()] == [analisada]


def test_cadeia_linear_a_aceita_tem_um_ciclo_seguinte_so(estudio, ana, projeto, aceita):
    seguinte = estudio.iniciar_conversa(ana, projeto, "Quero ajustar o que combinamos.", ciclo_de=aceita).id

    with pytest.raises(TransicaoInvalida, match=f"{aceita} já tem o ciclo {seguinte}"):
        estudio.iniciar_conversa(DORA, projeto, "Quero ajustar de outro jeito.", ciclo_de=aceita)
    with pytest.raises(TransicaoInvalida, match=f"{aceita} já tem o ciclo {seguinte}"):
        estudio.criar_entrevista(
            ana,
            projeto,
            titulo="Ajuste",
            area="Crédito PJ",
            entrevistados=[],
            produto="capital de giro",
            segmento="PJ",
            data="2026-12-01",
            ciclo_de=aceita,
        )
    assert len(estudio.workspace(projeto).listar_entrevistas()) == 2
