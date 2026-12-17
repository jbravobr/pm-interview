"""F5a: as verdades do projeto ficam no workspace, os requisitos citam as que os sustentam e a análise as recebe."""

from datetime import UTC, datetime
from pathlib import Path

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Fonte, Requisito, Verdade
from estudio.llm.fake import LLMFake
from estudio.pipeline.analisar import executar_tarefas
from estudio.pipeline.fontes import verificar_requisitos
from estudio.servicos import Arquivo, Estudio

from .apoio_auditoria import ajuste
from .conftest import renderizar_falso
from .test_analisar import _entrevista_e_transcricao

AGORA = datetime(2026, 12, 1, tzinfo=UTC)
AMOSTRA = Path(__file__).parents[2] / "samples" / "transcricoes" / "a-capital-giro-pj.txt"


def vrd(id_="VRD-0001", texto="Toda proposta de crédito PJ passa pela alçada do comitê.", **kw) -> Verdade:
    return Verdade(id=id_, texto=texto, entrevista_id="ENT-0001", **kw)


def req_com(verdades: list[str], id_="RF-0001") -> Requisito:
    return Requisito(
        id=id_,
        tipo="funcional",
        titulo="Mostrar o rating anterior",
        descricao="d",
        segmento="PJ",
        produto="Giro",
        ator="Analista",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[Fonte(transcricao_id="TRN-0003", segmento=1, trecho="mostrar o rating anterior")],
        verdades=verdades,
    )


def test_a_verdade_vai_para_o_workspace_em_markdown_que_o_agente_le(ws, ana):
    velha = vrd(vigente=False)
    nova = vrd(
        "VRD-0002", "Toda proposta de crédito PJ passa pela alçada da diretoria.", substitui="VRD-0001"
    )
    with ajuste(ws, ana, "verdades") as w:
        w.salvar_verdade(velha)
        w.salvar_verdade(nova)

    assert ws.ler_verdade("VRD-0002") == nova
    assert ws.listar_verdades() == [velha, nova]
    assert ws.verdades_vigentes() == [nova]
    texto = ws.ler_texto("verdades/VRD-0002.md")
    assert "passa pela alçada da diretoria" in texto
    assert "[VRD-0001](VRD-0001.md)" in texto
    assert "não vale mais" in ws.ler_texto("verdades/VRD-0001.md")


def test_o_requisito_que_cita_uma_verdade_aponta_para_ela(ws):
    corpo = ws.corpo_requisito(req_com(["VRD-0001"]))
    assert "## Verdades do projeto" in corpo
    assert "- [VRD-0001](../verdades/VRD-0001.md)" in corpo
    assert "## Verdades do projeto" not in ws.corpo_requisito(req_com([]))


def test_a_verificacao_guarda_so_as_verdades_vigentes_citadas():
    _, t = _entrevista_e_transcricao()
    r = req_com(["VRD-0001", "VRD-0009"])
    v = verificar_requisitos([r], [t], verdades_validas=frozenset({"VRD-0001"}))
    assert [a.verdades for a in v.aceitos] == [["VRD-0001"]]


def test_a_verdade_citada_nao_sustenta_requisito_sem_fonte():
    _, t = _entrevista_e_transcricao()
    r = req_com(["VRD-0001"]).model_copy(update={"fontes": []})
    v = verificar_requisitos([r], [t], verdades_validas=frozenset({"VRD-0001"}))
    assert v.aceitos == [] and [d.item_id for d in v.descartes] == ["RF-0001"]


class Espiao(LLMFake):
    def __init__(self, ajustar=None):
        super().__init__()
        self.contextos: dict[str, str] = {}
        self.ajustar = ajustar or (lambda tarefa, dados: None)

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.contextos[tarefa] = usuario
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        self.ajustar(tarefa, resposta.dados)
        return resposta


def test_a_analise_mostra_as_verdades_vigentes_ao_extrair_requisitos_e_perguntas():
    e, t = _entrevista_e_transcricao()
    llm = Espiao()
    executar_tarefas(e, [t], llm, dominio="bancario", verdades=[vrd()])
    for tarefa in ("requisitos", "perguntas"):
        assert "VRD-0001" in llm.contextos[tarefa]
        assert "passa pela alçada do comitê" in llm.contextos[tarefa]
    assert "VRD-0001" not in llm.contextos["glossario"]


def test_requisito_e_pergunta_so_guardam_verdade_vigente():
    def citar(tarefa, dados):
        if tarefa == "requisitos":
            dados["requisitos"][0]["verdades"] = ["VRD-0001", "VRD-0042"]
        if tarefa == "perguntas":
            dados["perguntas"][0]["verdade"] = "VRD-0001"
            dados["perguntas"][1]["verdade"] = "VRD-0042"

    e, t = _entrevista_e_transcricao()
    bruto = executar_tarefas(e, [t], Espiao(citar), dominio="bancario", verdades=[vrd()])
    assert bruto.requisitos[0].verdades == ["VRD-0001"]
    assert [p.verdade for p in bruto.perguntas[:2]] == ["VRD-0001", None]


def test_sem_verdades_a_analise_nao_cita_nenhuma():
    e, t = _entrevista_e_transcricao()
    bruto = executar_tarefas(e, [t], Espiao(), dominio="bancario")
    assert all(r.verdades == [] for r in bruto.requisitos)
    assert all(p.verdade is None for p in bruto.perguntas)


def test_o_servico_passa_so_as_verdades_vigentes_a_analise(tmp_path, ana):
    """O serviço lê as verdades do workspace na análise: a substituída não chega ao LLM."""
    llm = Espiao()
    conectores = Conectores([], RastreadorFake(), WikiFake())
    estudio = Estudio(tmp_path, llm, renderizar_falso, conectores, dominio="bancario", relogio=lambda: AGORA)
    projeto = estudio.criar_projeto(ana, nome="Crédito PJ", descricao="d", segmento="PJ", produtos=["giro"])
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
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("a.txt", AMOSTRA.read_bytes())])
    ws = estudio.workspace(projeto.id)
    with ajuste(ws, ana, "verdades de teste") as w:
        w.salvar_verdade(vrd(vigente=False))
        w.salvar_verdade(
            vrd("VRD-0002", "O cliente PJ assina a proposta só no canal digital.", substitui="VRD-0001")
        )
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    assert "VRD-0002" in llm.contextos["requisitos"]
    assert "VRD-0001" not in llm.contextos["requisitos"]
