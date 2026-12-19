"""F5b: a entrevista de fundação propõe as verdades do projeto; o aceite as torna vigentes e a troca de uma verdade
devolve as entrevistas aceitas cujos requisitos se apoiavam nela."""

from datetime import UTC, datetime

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import StatusEntrevista, StatusRequisito, TipoEntrevista
from estudio.domain.states import TransicaoInvalida
from estudio.llm.fake import LLMFake
from estudio.servicos import Arquivo, EstadoEnvio, Estudio, ParticipouDaEntrevista

from .apoio_auditoria import ajuste
from .conftest import renderizar_falso
from .test_aceite import _git
from .test_servicos import CASOS, FonteDocs, _ate_confirmar

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)

FUNDACAO = (
    "[00:00:01] Rui Prates (Diretor PJ): Toda proposta de capital de giro passa pela alçada do comitê de crédito.\n"
    "[00:00:09] Rui Prates (Diretor PJ): O contrato é assinado sempre no canal digital, nunca em papel.\n"
    "[00:00:15] Rui Prates (Diretor PJ): Bom, acho que é isso por hoje.\n"
)


class LLMDaFundacao(LLMFake):
    """O fake, com a saída da tarefa `verdades` trocada quando o teste pede."""

    def __init__(self):
        super().__init__()
        self.verdades: dict | None = None

    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "verdades" and self.verdades is not None:
            resposta.dados.clear()
            resposta.dados.update(self.verdades)
        return resposta


@pytest.fixture
def llm():
    return LLMDaFundacao()


@pytest.fixture
def estudio(tmp_path, llm):
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteDocs()], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: T0,
    )


def _projeto(estudio, ana):
    return estudio.criar_projeto(ana, nome="Crédito PJ", descricao="d", segmento="PJ", produtos=["giro"])


def _fundacao_analisada(estudio, ana, projeto_id, ciclo_de=None, texto=FUNDACAO):
    ent = estudio.criar_fundacao(
        ana, projeto_id, entrevistados=["Rui Prates"], data="2026-11-20", ciclo_de=ciclo_de
    )
    estudio.carregar_transcricoes(ana, projeto_id, ent.id, [Arquivo("fundacao.txt", texto.encode())])
    return ent, estudio.propor_verdades(ana, projeto_id, ent.id)


def test_a_fundacao_e_uma_entrevista_de_tipo_proprio_e_uma_so_por_projeto(estudio, ana):
    projeto = _projeto(estudio, ana)
    ent = estudio.criar_fundacao(ana, projeto.id, entrevistados=["Rui Prates"], data="2026-11-20")
    assert ent.tipo is TipoEntrevista.FUNDACAO
    assert estudio.workspace(projeto.id).ler_entrevista(ent.id) == ent
    with pytest.raises(TransicaoInvalida, match="fundação"):
        estudio.criar_fundacao(ana, projeto.id, entrevistados=["Outra"], data="2026-11-21")


def test_a_fundacao_nao_passa_pela_analise_de_requisitos_nem_pelo_questionamento(estudio, ana):
    projeto = _projeto(estudio, ana)
    ent, _ = _fundacao_analisada(estudio, ana, projeto.id)
    with pytest.raises(TransicaoInvalida):
        estudio.analisar_entrevista(ana, projeto.id, ent.id)
    with pytest.raises(TransicaoInvalida):
        estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    assert estudio.workspace(projeto.id).listar_requisitos() == []


def test_a_entrevista_de_negocio_nao_propoe_verdades(estudio, ana):
    projeto = _projeto(estudio, ana)
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Giro",
        area="Crédito",
        entrevistados=["Rui"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    )
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("f.txt", FUNDACAO.encode())])
    with pytest.raises(TransicaoInvalida):
        estudio.propor_verdades(ana, projeto.id, ent.id)


def test_a_proposta_guarda_so_verdade_com_trecho_que_existe_na_transcricao(estudio, llm, ana):
    projeto = _projeto(estudio, ana)
    llm.verdades = {
        "verdades": [
            {
                "texto": "Toda proposta de capital de giro passa pela alçada do comitê de crédito.",
                "fontes": [
                    {"transcricao_id": "TRN-0001", "segmento": 1, "trecho": "passa pela alçada do comitê"}
                ],
            },
            {
                "texto": "O banco opera só com clientes de faturamento acima de 10 milhões.",
                "fontes": [
                    {"transcricao_id": "TRN-0001", "segmento": 2, "trecho": "faturamento acima de 10 milhões"}
                ],
            },
        ],
        "revogadas": [],
    }
    ent, proposta = _fundacao_analisada(estudio, ana, projeto.id)
    assert [v.texto for v in proposta.verdades] == [
        "Toda proposta de capital de giro passa pela alçada do comitê de crédito."
    ]
    assert len(proposta.descartes) == 1 and "10 milhões" in proposta.descartes[0]
    ws = estudio.workspace(projeto.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA
    assert ws.ler_proposta_verdades(ent.id) == proposta
    assert ws.verdades_vigentes() == [], "a proposta só vale depois do aceite"


def test_o_fake_propoe_verdades_das_falas_de_regra(estudio, ana):
    projeto = _projeto(estudio, ana)
    _, proposta = _fundacao_analisada(estudio, ana, projeto.id)
    assert len(proposta.verdades) == 2
    assert all(v.fontes for v in proposta.verdades)


def test_o_aceite_torna_as_verdades_vigentes_com_tag_e_auditoria(estudio, ana, aprovador):
    projeto = _projeto(estudio, ana)
    ent, proposta = _fundacao_analisada(estudio, ana, projeto.id)
    with pytest.raises(ParticipouDaEntrevista):
        estudio.aceitar_verdades(ana.model_copy(update={"papeis": aprovador.papeis}), projeto.id, ent.id)

    aceite = estudio.aceitar_verdades(aprovador, projeto.id, ent.id).aceite

    ws = estudio.workspace(projeto.id)
    vigentes = ws.verdades_vigentes()
    assert [v.id for v in vigentes] == ["VRD-0001", "VRD-0002"]
    assert [v.texto for v in vigentes] == [v.texto for v in proposta.verdades]
    assert all(v.entrevista_id == ent.id for v in vigentes)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert aceite.tag == f"aceite/{ent.id}" and aceite.requisitos == [] and aceite.auditoria_hash
    evento = next(e for e in estudio.auditoria(projeto.id).eventos() if e.acao == "entrevista.aceitar")
    assert evento.detalhes["verdades"] == ["VRD-0001", "VRD-0002"]
    assert evento.hash == aceite.auditoria_hash
    with pytest.raises(TransicaoInvalida):
        estudio.aceitar(aprovador, projeto.id, ent.id)


def test_a_area_nao_aceita_as_verdades(estudio, ana, area):
    projeto = _projeto(estudio, ana)
    ent, _ = _fundacao_analisada(estudio, ana, projeto.id)
    with pytest.raises(TransicaoInvalida):
        estudio.aceitar_verdades(area, projeto.id, ent.id)


def _negocio_aceita_com_verdades(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    fundacao, _ = _fundacao_analisada(estudio, ana, projeto.id)
    estudio.aceitar_verdades(aprovador, projeto.id, fundacao.id)
    estudio.aceitar(aprovador, projeto.id, ent.id)
    aprovados = [
        r
        for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent.id))
        if r.status is StatusRequisito.APROVADO
    ]
    cita_1, cita_2 = aprovados[0], aprovados[1]
    with ajuste(ws, ana, "requisitos citam as verdades, como a análise faria") as w:
        w.salvar_requisito(cita_1.model_copy(update={"verdades": ["VRD-0001"]}))
        w.salvar_requisito(cita_2.model_copy(update={"verdades": ["VRD-0002"]}))
    return projeto, ent, ws, fundacao, cita_1.id, cita_2.id


@pytest.mark.parametrize("troca", ["substitui", "revoga"])
def test_trocar_uma_verdade_devolve_so_os_requisitos_e_as_entrevistas_que_dependiam_dela(
    estudio, llm, ana, area, aprovador, troca
):
    projeto, negocio, ws, fundacao, cita_1, cita_2 = _negocio_aceita_com_verdades(
        estudio, ana, area, aprovador
    )
    nova = {
        "texto": "Toda proposta de capital de giro passa pela alçada da diretoria.",
        "fontes": [{"transcricao_id": "TRN-0003", "segmento": 1, "trecho": "passa pela alçada da diretoria"}],
    }
    llm.verdades = (
        {"verdades": [{**nova, "substitui": "VRD-0001"}], "revogadas": []}
        if troca == "substitui"
        else {"verdades": [], "revogadas": ["VRD-0001"]}
    )
    texto = FUNDACAO.replace("do comitê de crédito", "da diretoria")
    ciclo, _ = _fundacao_analisada(estudio, ana, projeto.id, ciclo_de=fundacao.id, texto=texto)

    estudio.aceitar_verdades(aprovador, projeto.id, ciclo.id)

    assert ws.ler_verdade("VRD-0001").vigente is False
    assert ws.ler_verdade("VRD-0002").vigente is True
    if troca == "substitui":
        assert ws.ler_verdade("VRD-0003").substitui == "VRD-0001"
    assert ws.ler_requisito(cita_1).status is StatusRequisito.RASCUNHO
    assert ws.ler_requisito(cita_2).status is StatusRequisito.APROVADO
    assert ws.ler_entrevista(negocio.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    eventos = estudio.auditoria(projeto.id).eventos()
    revisado = next(e for e in eventos if e.acao == "requisito.revisado" and e.alvo == cita_1)
    assert revisado.detalhes["verdade_id"] == "VRD-0001"
    devolvida = next(e for e in eventos if e.acao == "entrevista.requisito_revisado")
    assert devolvida.alvo == negocio.id and devolvida.detalhes["origem"] == ciclo.id
    assert devolvida.detalhes["requisitos"] == [cita_1]


def test_a_proposta_nao_troca_verdade_que_nao_esta_vigente(estudio, llm, ana, aprovador):
    projeto = _projeto(estudio, ana)
    llm.verdades = {"verdades": [], "revogadas": ["VRD-0042"]}
    ent = estudio.criar_fundacao(ana, projeto.id, entrevistados=["Rui Prates"], data="2026-11-20")
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("fundacao.txt", FUNDACAO.encode())])
    with pytest.raises(Exception, match="VRD-0042"):
        estudio.propor_verdades(ana, projeto.id, ent.id)
    assert (
        estudio.workspace(projeto.id).ler_entrevista(ent.id).status
        is StatusEntrevista.TRANSCRICOES_CARREGADAS
    )


def test_o_aceite_das_verdades_envia_o_head_e_a_tag_ao_origin(estudio, ana, aprovador, tmp_path):
    projeto = _projeto(estudio, ana)
    ent, _ = _fundacao_analisada(estudio, ana, projeto.id)
    ws = estudio.workspace(projeto.id)
    remoto = tmp_path / "remoto.git"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    _git(ws.dir, "remote", "add", "origin", str(remoto))

    r = estudio.aceitar_verdades(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.ENVIADO
    assert r.aprovados == [v.id for v in ws.verdades_vigentes()]
    assert (
        _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}")
        == ws.head()
        == _git(remoto, "rev-parse", "main")
    )
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO


def test_a_falha_do_envio_nao_desfaz_o_aceite_das_verdades_e_o_reenvio_completa(
    estudio, ana, area, aprovador, tmp_path
):
    projeto = _projeto(estudio, ana)
    ent, _ = _fundacao_analisada(estudio, ana, projeto.id)
    ws = estudio.workspace(projeto.id)
    remoto = tmp_path / "ainda-nao-existe.git"
    _git(ws.dir, "remote", "add", "origin", str(remoto))

    r = estudio.aceitar_verdades(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA and ws.verdades_vigentes()
    with pytest.raises(TransicaoInvalida, match="não podem disparar 'enviar'"):
        estudio.enviar(area, projeto.id, ent.id)

    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    envio = estudio.enviar(aprovador, projeto.id, ent.id)

    assert envio.estado is EstadoEnvio.ENVIADO
    assert _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()
