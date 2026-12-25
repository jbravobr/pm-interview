from datetime import UTC, datetime

import pytest

from estudio.domain.models import Entrevista, Pergunta, Requisito, SegmentoTranscricao, Transcricao, Workflow
from estudio.llm import LLMInfo, RespostaLLM, SaidaInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.analisar import (
    Numerador,
    analisar,
    detectar_conflitos,
    quebrar_ciclos,
    remapear_ids,
)

from .conftest import renderizar_falso


def req(id_, tipo="funcional", titulo="Avisar o gerente do vencimento", ator="Gerente", produto="Giro", **kw):
    return Requisito(
        id=id_,
        tipo=tipo,
        titulo=titulo,
        descricao="d",
        segmento="PJ",
        produto=produto,
        ator=ator,
        categoria_rnf="desempenho" if tipo == "nao_funcional" else None,
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[{"transcricao_id": "TRN-0001", "segmento": 1, "trecho": "trecho de teste"}],
        **kw,
    )


def prg(id_, depende_de=(), afeta=()):
    return Pergunta(
        id=id_,
        entrevista_id="ENT-0001",
        titulo=f"Pergunta {id_}?",
        corpo="c",
        recomendacao="Adotar x.",
        natureza="decisao",
        depende_de=list(depende_de),
        afeta=list(afeta),
    )


def wfl(id_, requisitos):
    return Workflow(
        id=id_,
        titulo="W",
        entidade="E",
        objetivo="o",
        estados=[{"id": "A", "nome": "A", "inicial": True}, {"id": "B", "nome": "B", "final": True}],
        transicoes=[{"origem": "A", "destino": "B", "evento": "ir"}],
        requisitos=requisitos,
    )


def test_numerador_parte_do_proximo_livre_por_prefixo():
    n = Numerador({"RF": "RF-0007", "PRG": "PRG-0001"}.__getitem__)
    assert [n("RF"), n("PRG"), n("RF")] == ["RF-0007", "PRG-0001", "RF-0008"]


def test_remapeia_ids_e_referencias_cruzadas_sem_colisao():
    # provisórios colidem com definitivos já usados: o remapeamento é simultâneo, não sequencial
    requisitos = [
        req("RF-0001", conflitos=["RF-0002"]),
        req("RF-0002", conflitos=["RF-0001"]),
        req("RNF-0001", tipo="nao_funcional"),
        req("RF-0009", tipo="regra_negocio"),  # prefixo errado do LLM: o tipo manda
    ]
    diagramas = [wfl("WFL-0001", ["RF-0002", "RF-0404"])]
    perguntas = [
        prg("PRG-0001", afeta=["RF-0001", "WFL-0001"]),
        prg("PRG-0002", depende_de=["PRG-0001", "PRG-0099"]),
    ]
    livres = {"RF": "RF-0002", "RNF": "RNF-0005", "RN": "RN-0001", "WFL": "WFL-0003", "PRG": "PRG-0010"}
    r, d, p, avisos = remapear_ids(requisitos, diagramas, perguntas, Numerador(livres.__getitem__))
    assert [(x.id, x.conflitos) for x in r] == [
        ("RF-0002", ["RF-0003"]),
        ("RF-0003", ["RF-0002"]),
        ("RNF-0005", []),
        ("RN-0001", []),
    ]
    assert [(x.id, x.requisitos) for x in d] == [("WFL-0003", ["RF-0003"])]
    assert [(x.id, x.depende_de, x.afeta) for x in p] == [
        ("PRG-0010", [], ["RF-0002", "WFL-0003"]),
        ("PRG-0011", ["PRG-0010"], []),
    ]
    assert avisos == [
        "WFL-0003: referência a RF-0404 removida (item inexistente ou descartado)",
        "PRG-0011: referência a PRG-0099 removida (item inexistente ou descartado)",
    ]


def test_a_ordem_das_perguntas_do_modelo_vira_a_ordem_dos_ids():
    """O prompt manda pôr primeiro o que trava a construção, e a rodada mostra as perguntas por id."""
    modelo = [prg("PRG-0003"), prg("PRG-0001"), prg("PRG-0002", depende_de=["PRG-0003"])]
    _, _, p, _ = remapear_ids([], [], modelo, Numerador({"PRG": "PRG-0010"}.__getitem__))
    assert [(x.id, x.titulo, x.depende_de) for x in p] == [
        ("PRG-0010", "Pergunta PRG-0003?", []),
        ("PRG-0011", "Pergunta PRG-0001?", []),
        ("PRG-0012", "Pergunta PRG-0002?", ["PRG-0010"]),
    ]


def test_quebra_ciclo_de_dependencias():
    perguntas, avisos = quebrar_ciclos(
        [prg("PRG-0001", ["PRG-0002"]), prg("PRG-0002", ["PRG-0001"]), prg("PRG-0003", ["PRG-0001"])]
    )
    assert [(p.id, p.depende_de) for p in perguntas] == [
        ("PRG-0001", ["PRG-0002"]),
        ("PRG-0002", []),
        ("PRG-0003", ["PRG-0001"]),
    ]
    assert avisos == ["PRG-0002: dependência de PRG-0001 removida por fechar ciclo"]


def test_conflito_mesmo_produto_e_ator_com_titulos_parecidos():
    novos = [
        req("RN-0001", titulo="Passar pelo comitê quando o limite for acima de 500 mil reais"),
        req("RN-0002", titulo="Passar pelo comitê quando o limite for acima de 1 milhão de reais"),
        req(
            "RN-0003", titulo="Passar pelo comitê quando o limite for acima de 500 mil reais", ator="Crédito"
        ),
        req("RF-0004", titulo="Mostrar o rating anterior e o atual lado a lado"),
    ]
    existente = req("RN-0099", titulo="Passar pelo comitê quando o limite for acima de 500 mil reais.")
    marcados, pares = detectar_conflitos(novos, [existente])
    assert [(r.id, r.conflitos) for r in marcados] == [
        ("RN-0001", ["RN-0002", "RN-0099"]),
        ("RN-0002", ["RN-0001", "RN-0099"]),
        ("RN-0003", []),
        ("RF-0004", []),
    ]
    assert {(a, b) for a, b, _ in pares} == {
        ("RN-0001", "RN-0002"),
        ("RN-0001", "RN-0099"),
        ("RN-0002", "RN-0099"),
    }


def _entrevista_e_transcricao():
    t = Transcricao(
        id="TRN-0003",
        entrevista_id="ENT-0002",
        nome_arquivo="x.txt",
        formato="txt",
        segmentos=[
            SegmentoTranscricao(
                n=1,
                falante="Rui (Crédito)",
                inicio=None,
                texto="O sistema precisa mostrar o rating anterior.",
            ),
            SegmentoTranscricao(
                n=2, falante="Ana (Gerente)", inicio=None, texto="A tela deve abrir em até 3 segundos."
            ),
        ],
        pii_removidas=0,
        carregada_por="ana",
        carregada_em=datetime(2026, 11, 29, tzinfo=UTC),
    )
    e = Entrevista(
        id="ENT-0002",
        titulo="T",
        area="Crédito PJ",
        entrevistados=["Rui"],
        produto="Giro",
        segmento="PJ",
        data="2026-11-20",
        status="transcricoes_carregadas",
        transcricoes=["TRN-0003"],
    )
    return e, t


def test_analisar_com_fake_descarta_fonte_inventada_e_gera_relatorio():
    class FakeQueInventa(LLMFake):
        def gerar_json(self, tarefa, sistema, usuario, schema):
            resposta = super().gerar_json(tarefa, sistema, usuario, schema)
            saida = resposta.dados
            if tarefa == "requisitos":
                inventado = {
                    **saida["requisitos"][0],
                    "id": "RF-0077",
                    "titulo": "Requisito que ninguém pediu",
                }
                inventado["fontes"] = [
                    {"transcricao_id": "TRN-0003", "segmento": 1, "trecho": "frase que ninguém disse"}
                ]
                saida["requisitos"].append(inventado)
            return resposta

    e, t = _entrevista_e_transcricao()
    a = analisar(
        e, [t], FakeQueInventa(), renderizar_falso, dominio="bancario", proximo_id=lambda p: f"{p}-0001"
    )
    assert [r.id for r in a.resultado.requisitos] == ["RF-0001", "RNF-0001"]
    assert {
        d.id
        for d in [
            *a.resultado.processos,
            *a.resultado.sequencias,
            *a.resultado.workflows,
            *a.resultado.jornadas,
        ]
    } == {
        "PRC-0001",
        "SEQ-0001",
        "WFL-0001",
        "JOR-0001",
    }
    assert set(a.artefatos) == {"PRC-0001", "SEQ-0001", "WFL-0001", "JOR-0001"}
    md = a.relatorio_md
    assert "**Provedor:** fake · **Modelo:** fake-deterministico-1" in md
    assert "`requisitos@" in md and "+comum@" in md
    assert "`RF-0077` (id provisório) Requisito que ninguém pediu: nenhum trecho citado" in md


def test_tarefa_opcional_invalida_vira_falha_no_relatorio_e_requisitos_propagam():
    class FakeQueQuebra(LLMFake):
        def __init__(self, quebrar):
            super().__init__()
            self.quebrar = quebrar
            self.info = LLMInfo("fake", "quebra")

        def gerar_json(self, tarefa, sistema, usuario, schema):
            resposta = super().gerar_json(tarefa, sistema, usuario, schema)
            return RespostaLLM({"lixo": 1}, resposta.uso) if tarefa == self.quebrar else resposta

    e, t = _entrevista_e_transcricao()
    a = analisar(
        e,
        [t],
        FakeQueQuebra("jornadas"),
        renderizar_falso,
        dominio="bancario",
        proximo_id=lambda p: f"{p}-0001",
    )
    assert a.resultado.jornadas == [] and "## Falhas de tarefa" in a.relatorio_md
    with pytest.raises(SaidaInvalida):
        analisar(
            e,
            [t],
            FakeQueQuebra("requisitos"),
            renderizar_falso,
            dominio="bancario",
            proximo_id=lambda p: f"{p}-0001",
        )


def test_falha_de_renderizacao_descarta_o_diagrama_e_avisa():
    def renderizar(modelo):
        if modelo.id.startswith("SEQ"):
            raise ValueError("participante desconhecido")
        return renderizar_falso(modelo)

    e, t = _entrevista_e_transcricao()
    a = analisar(e, [t], LLMFake(), renderizar, dominio="bancario", proximo_id=lambda p: f"{p}-0001")
    assert a.resultado.sequencias == [] and "SEQ-0001" not in a.artefatos
    assert (
        "SEQ-0001: diagrama descartado; a renderização falhou (ValueError: participante desconhecido)"
        in a.avisos
    )


def test_status_e_publicacoes_vindos_do_llm_sao_ignorados():
    class FakeQueSePublica(LLMFake):
        def gerar_json(self, tarefa, sistema, usuario, schema):
            resposta = super().gerar_json(tarefa, sistema, usuario, schema)
            if tarefa == "requisitos":
                for r in resposta.dados["requisitos"]:
                    r.update(status="aprovado", publicacoes={"rastreador": "https://falso/1"})
            return resposta

    e, t = _entrevista_e_transcricao()
    a = analisar(
        e, [t], FakeQueSePublica(), renderizar_falso, dominio="bancario", proximo_id=lambda p: f"{p}-0001"
    )
    assert a.resultado.requisitos
    assert {(r.status.value, str(r.publicacoes)) for r in a.resultado.requisitos} == {("rascunho", "{}")}
