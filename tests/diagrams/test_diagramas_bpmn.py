from __future__ import annotations

import pytest

from estudio.diagrams import bpmn, exemplos
from estudio.diagrams._texto import quebrar
from estudio.diagrams.geometria import (
    ArestaPosicionada,
    Caixa,
    LanePosicionada,
    Layout,
    NoPosicionado,
    verificar_layout,
)
from estudio.domain.models import FluxoBPMN, Lane, NoBPMN, ProcessoBPMN, Segmento, TipoNoBPMN

from .conferencia import conferir_xml

T = TipoNoBPMN


def _processo(nos: list[tuple[str, TipoNoBPMN, str]], fluxos: list[tuple[str, str]], **extra) -> ProcessoBPMN:
    return ProcessoBPMN(
        id="PRC-0100",
        titulo="Mínimo",
        objetivo="Teste",
        segmento=Segmento.PF,
        produto="Conta",
        lanes=extra.pop("lanes", [Lane(id="a", nome="Agência")]),
        nos=[NoBPMN(id=i, tipo=t, nome=i, lane=lane) for i, t, lane in nos],
        fluxos=[FluxoBPMN(id=f"f{k}", origem=o, destino=d) for k, (o, d) in enumerate(fluxos)],
        **extra,
    )


def _linear() -> ProcessoBPMN:
    return _processo(
        [("s", T.INICIO, "a"), ("t", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")], [("s", "t"), ("t", "e")]
    )


# ---------------------------------------------------------------- exemplos bancários


@pytest.mark.parametrize("fabrica", exemplos.PROCESSOS, ids=lambda f: f.__name__)
def test_exemplo_valido_sem_sobreposicao_e_xml_completo(fabrica):
    p = fabrica()
    assert bpmn.validar(p) == []
    assert verificar_layout(bpmn.layout(p)) == []
    conferir_xml(p, bpmn.para_xml(p))


def test_abertura_pj_numera_na_ordem_de_leitura():
    assert bpmn.numerar(exemplos.abertura_conta_pj()) == {
        "docs": 1,
        "receita": 2,
        "listas": 3,
        "alerta": 4,
        "edd": 5,
        "aceito": 6,
        "pacote": 7,
        "assinatura": 8,
        "abrir": 9,
    }


def test_capital_de_giro_junta_recebe_numero_depois_de_todos_os_ramos_paralelos():
    n = bpmn.numerar(exemplos.capital_de_giro())
    assert n["divide"] < min(n["scr"], n["rating"], n["garantias"])
    assert n["junta"] > max(n["scr"], n["rating"], n["garantias"])


def test_capital_de_giro_explica_divisao_e_juncao_paralela():
    md = bpmn.explicar(exemplos.capital_de_giro())
    assert "Gateway paralelo (divisão)" in md
    assert "Gateway paralelo (junção)" in md
    assert "se Até R$ 500 mil → 8. Aprovar na alçada do gerente geral; se " in md
    assert "<" not in md  # a tela escapa HTML: uma tag apareceria como texto


def test_contestacao_laco_de_retorno_sai_por_baixo_e_volta_pelo_corredor_do_fundo():
    p = exemplos.contestacao_cartao_pf()
    lay = bpmn.layout(p)
    retorno = lay.aresta("f7")  # envia -> analisa: "documentação incompleta"
    assert retorno.retorno
    origem = lay.no("envia").caixa
    (x0, y0), (x1, y1) = retorno.pontos[:2]
    assert x0 == x1 and y0 == origem.y2 and y1 > y0  # primeiro segmento desce a partir da base
    fundo = max(n.caixa.y2 for n in lay.nos)
    assert any(y > fundo for _, y in retorno.pontos)
    rotulo = retorno.rotulo
    assert rotulo is not None and rotulo.x2 < x0 and rotulo.y > origem.y2  # ao lado do primeiro segmento
    assert all(not a.retorno for a in lay.arestas if a.id != "f7")


def test_contestacao_explicacao_tem_tabela_numerada_com_condicoes_e_retorno():
    p = exemplos.contestacao_cartao_pf()
    md = bpmn.explicar(p)
    linhas = [linha for linha in md.splitlines() if linha.startswith("| ") and linha[2].isdigit()]
    assert [int(linha.split("|")[1]) for linha in linhas] == list(range(1, len(bpmn.numerar(p)) + 1))
    assert "| 4 | Documentação completa? | Backoffice de chargeback | Gateway exclusivo (divisão) |" in md
    assert "se Documentação incompleta → 5. Solicitar documentos complementares" in md
    assert "3. Analisar documentação da contestação (retorno)" in md
    assert "**Objetivo:**" in md and "### Responsáveis" in md
    assert "- **Central de atendimento**: etapas 5" in md
    assert "- RF-0020" in md


def test_xml_tem_prefixo_documentacao_e_condicao():
    xml = bpmn.para_xml(exemplos.contestacao_cartao_pf())
    assert 'name="4. Documentação completa?"' in xml
    assert 'name="3.&#10;Analisar documentação da contestação"' in xml  # número em linha própria na tarefa
    assert (
        "<bpmn:documentation>Prazo de 10 dias corridos para o cliente responder.</bpmn:documentation>" in xml
    )
    assert (
        '<bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">Completa</bpmn:conditionExpression>'
        in xml
    )
    assert "<bpmn:messageEventDefinition" in xml


def test_layout_deterministico():
    p = exemplos.capital_de_giro()
    assert bpmn.layout(p) == bpmn.layout(p)
    assert bpmn.para_xml(p) == bpmn.para_xml(p)


# ---------------------------------------------------------------- validação


def test_processo_minimo_valido():
    assert bpmn.validar(_linear()) == []


@pytest.mark.parametrize(
    ("nos", "fluxos", "esperado"),
    [
        ([("t", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")], [("t", "e")], "sem evento de início"),
        ([("s", T.INICIO, "a"), ("t", T.TAREFA_USUARIO, "a")], [("s", "t")], "sem evento de fim"),
        (
            [("s", T.INICIO, "a"), ("s", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")],
            [("s", "e")],
            "duplicado: s",
        ),
        (
            [("s", T.INICIO, "a"), ("t", T.TAREFA_USUARIO, "x"), ("e", T.FIM, "a")],
            [("s", "t"), ("t", "e")],
            "lane inexistente x",
        ),
        (
            [("s", T.INICIO, "a"), ("e", T.FIM, "a")],
            [("s", "e"), ("s", "fantasma")],
            "destino fantasma não existe",
        ),
        (
            [
                ("s", T.INICIO, "a"),
                ("t", T.TAREFA_USUARIO, "a"),
                ("u", T.TAREFA_USUARIO, "a"),
                ("e", T.FIM, "a"),
            ],
            [("s", "t"), ("t", "e"), ("u", "e")],
            "nó u não é alcançável",
        ),
        (
            [
                ("s", T.INICIO, "a"),
                ("t", T.TAREFA_USUARIO, "a"),
                ("u", T.TAREFA_USUARIO, "a"),
                ("e", T.FIM, "a"),
            ],
            [("s", "t"), ("t", "e"), ("t", "u")],
            "nó u não alcança nenhum fim",
        ),
        (
            [("s", T.INICIO, "a"), ("t", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")],
            [("s", "t"), ("t", "e"), ("t", "s")],
            "início s tem fluxo de entrada",
        ),
        (
            [("s", T.INICIO, "a"), ("t", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")],
            [("s", "t"), ("t", "e"), ("e", "t")],
            "fim e tem fluxo de saída",
        ),
        (
            [("s", T.INICIO, "a"), ("g", T.GATEWAY_EXCLUSIVO, "a"), ("e", T.FIM, "a")],
            [("s", "g"), ("g", "e")],
            "gateway g precisa de ≥2 saídas",
        ),
    ],
)
def test_validar_aponta_cada_regra(nos, fluxos, esperado):
    erros = bpmn.validar(_processo(nos, fluxos))
    assert any(esperado in e for e in erros), erros


def test_layout_recusa_processo_invalido():
    p = _processo([("t", T.TAREFA_USUARIO, "a"), ("e", T.FIM, "a")], [("t", "e")])
    with pytest.raises(ValueError, match="sem evento de início"):
        bpmn.layout(p)


def test_numerar_ignora_inicio_e_fim_e_desempata_pela_ordem_em_nos():
    p = _processo(
        [
            ("s", T.INICIO, "a"),
            ("g", T.GATEWAY_PARALELO, "a"),
            ("y", T.TAREFA_USUARIO, "a"),
            ("x", T.TAREFA_USUARIO, "a"),
            ("j", T.GATEWAY_PARALELO, "a"),
            ("e", T.FIM, "a"),
        ],
        [("s", "g"), ("g", "x"), ("g", "y"), ("x", "j"), ("y", "j"), ("j", "e")],
    )
    assert bpmn.numerar(p) == {"g": 1, "y": 2, "x": 3, "j": 4}


def test_ids_e_textos_hostis_viram_xml_valido():
    hostil = 'A & B <tag> "aspas" \x00\x1b fim\n'
    p = ProcessoBPMN(
        id="PRC-0101",
        titulo=hostil,
        objetivo=hostil,
        segmento=Segmento.PJ,
        produto=hostil,
        lanes=[Lane(id="lane 1", nome=hostil)],
        nos=[
            NoBPMN(id="1 início", tipo=T.INICIO, nome=hostil, lane="lane 1"),
            NoBPMN(id="tarefa:1", tipo=T.TAREFA_SERVICO, nome=hostil * 5, lane="lane 1", descricao=hostil),
            NoBPMN(id="fim/1", tipo=T.FIM, nome=hostil, lane="lane 1"),
        ],
        fluxos=[
            FluxoBPMN(id="f 1", origem="1 início", destino="tarefa:1"),
            FluxoBPMN(id="f 2", origem="tarefa:1", destino="fim/1", condicao=hostil),
        ],
    )
    xml = bpmn.para_xml(p)
    raiz = conferir_xml(p, xml)
    assert "\x00" not in xml and "\x1b" not in xml
    tarefa = next(e for e in raiz.iter() if e.tag.endswith("serviceTask"))
    assert tarefa.get("id") == "No_tarefa_1"
    assert tarefa.get("name", "").endswith("…")  # nome longo cortado para caber na caixa
    assert verificar_layout(bpmn.layout(p)) == []


# ---------------------------------------------------------------- verificador


def _lane() -> LanePosicionada:
    return LanePosicionada("a", Caixa(30, 0, 600, 300), 30)


def _no(nid: str, x: int, y: int, rotulo: Caixa | None = None) -> NoPosicionado:
    return NoPosicionado(nid, "a", Caixa(x, y, 100, 60), rotulo)


def _aresta(aid: str, *pontos: tuple[int, int], origem: str = "n1", destino: str = "n2", rotulo=None):
    return ArestaPosicionada(aid, origem, destino, tuple(pontos), rotulo)


def _layout(nos, arestas=()) -> Layout:
    return Layout(Caixa(0, 0, 630, 300), (_lane(),), tuple(nos), tuple(arestas))


BASE = [_no("n1", 100, 100), _no("n2", 400, 100)]
LIGACAO = _aresta("f1", (200, 130), (400, 130))


def test_verificador_aceita_layout_limpo():
    assert verificar_layout(_layout(BASE, [LIGACAO])) == []


@pytest.mark.parametrize(
    ("nos", "arestas", "esperado"),
    [
        ([*BASE, _no("n3", 150, 120)], [], "se sobrepõem"),
        ([*BASE, _no("n3", 250, 100)], [LIGACAO], "atravessa o nó n3"),
        (BASE, [LIGACAO, _aresta("f2", (250, 130), (300, 130), (300, 50))], "colineares"),
        (BASE, [LIGACAO, _aresta("f2", (250, 133), (300, 133), (300, 50))], "paralelas a 3px"),
        (BASE, [LIGACAO, _aresta("f2", (300, 130), (300, 50))], "encostam em T"),
        (BASE, [LIGACAO, _aresta("f2", (250, 50), (250, 132), (395, 132))], "pontas de seta"),
        (BASE, [_aresta("f1", (200, 130), (300, 160))], "não ortogonal"),
        ([_no("n1", 100, 100, Caixa(150, 140, 40, 14)), BASE[1]], [], "rótulo do nó n1 sobrepõe o nó n1"),
        (
            BASE,
            [_aresta("f1", (200, 130), (400, 130), rotulo=Caixa(250, 125, 40, 14))],
            "sobrepõe a aresta f1",
        ),
        (
            [_no("n1", 100, 100, Caixa(250, 20, 40, 14)), BASE[1]],
            [_aresta("f1", (200, 130), (400, 130), rotulo=Caixa(260, 25, 40, 14))],
            "sobrepõe rótulo do nó n1",
        ),
        ([BASE[0], NoPosicionado("n2", "a", Caixa(40, 100, 100, 60))], [], "fora da lane"),
        ([BASE[0], NoPosicionado("n2", "b", Caixa(400, 100, 100, 60))], [], "fora da lane b"),
    ],
)
def test_verificador_detecta_cada_sobreposicao(nos, arestas, esperado):
    erros = verificar_layout(_layout(nos, arestas))
    assert any(esperado in e for e in erros), erros


def test_quebra_de_linha_repete_o_bpmn_js_que_quebra_no_hifen():
    """Medido no Edge: o bpmn-js desenhou este nome de tarefa em 4 linhas, quebrando "pré-aprovado"."""
    assert quebrar("Calcular rating, limite pré-aprovado e prazo máximo…", 106, 12) == [
        "Calcular rating,",
        "limite pré-",
        "aprovado e prazo",
        "máximo…",
    ]
    nome = bpmn._nome_exibido(
        NoBPMN(
            id="t",
            tipo=T.TAREFA_SERVICO,
            nome="Calcular rating, limite pré-aprovado e prazo máximo da operação",
            lane="a",
        ),
        4,
    )
    assert len(quebrar(nome, bpmn.TAREFA_TEXTO_LARGURA, bpmn.FONTE_TAREFA)) == 1 + bpmn.TAREFA_TEXTO_LINHAS


def test_verificador_detecta_titulo_de_lane_em_duas_linhas():
    """O bpmn-js desenha o título numa faixa fixa de 30px: 2 linhas de 12px encostam nas bordas dela."""
    duas_linhas = Caixa(30, 50, 29, 200)
    lane = LanePosicionada("a", Caixa(30, 0, 600, 300), 30, duas_linhas)
    erros = verificar_layout(Layout(Caixa(0, 0, 630, 300), (lane,), tuple(BASE), (LIGACAO,)))
    assert any("título da lane a" in e for e in erros), erros


def test_titulo_longo_de_lane_cabe_em_uma_linha():
    nome = "Prevenção à lavagem de dinheiro e financiamento do terrorismo (PLD/FT)"
    lay = bpmn.layout(_linear().model_copy(update={"lanes": [Lane(id="a", nome=nome)], "titulo": nome}))
    assert verificar_layout(lay) == []
    (lane,) = lay.lanes
    for faixa, rotulo in ((lane.caixa, lane.rotulo), (lay.participante, lay.rotulo)):
        assert rotulo is not None and rotulo.w <= 15  # uma linha de 12px
        assert faixa.h >= rotulo.h + 2


def test_capacidade_de_portas_excedida_vira_aviso_e_nao_silencio():
    """Um losango de 50px comporta 5 setas por lateral a 10px; a 6ª obriga a aproximar as portas."""
    ramos = [f"r{k}" for k in range(6)]
    p = _processo(
        [
            ("s", T.INICIO, "a"),
            ("g", T.GATEWAY_PARALELO, "a"),
            *((r, T.TAREFA_SERVICO, "a") for r in ramos),
            ("j", T.GATEWAY_PARALELO, "a"),
            ("e", T.FIM, "a"),
        ],
        [("s", "g"), *(("g", r) for r in ramos), *((r, "j") for r in ramos), ("j", "e")],
    )
    assert bpmn.validar(p) == []
    erros = verificar_layout(bpmn.layout(p))
    assert any("paralelas" in e or "pontas de seta" in e for e in erros)
