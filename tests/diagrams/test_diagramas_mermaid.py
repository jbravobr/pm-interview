from __future__ import annotations

import json
import re

import pytest

from estudio.diagrams import exemplos, mermaid
from estudio.diagrams._texto import limpar
from estudio.domain.models import (
    Bloco,
    DiagramaSequencia,
    Estado,
    EtapaJornada,
    Jornada,
    Mensagem,
    Participante,
    PassoJornada,
    Segmento,
    Transicao,
    Workflow,
)

from .gerador import gerar_jornada

HOSTIS = [
    "end",
    "fim; alt x",
    "#1 #59; já escapado",
    "aspas \"duplas\" e 'simples'",
    "a < b > c && d | e",
    "%% comentário",
    "{chave} [colchete] `crase`",
    "chave: valor, outro: valor",
    "quebra\nde linha\r\ne\ttab",
    "seta -->> falsa ->> x",
    "barra \\ invertida",
    "\x00controle\x1b[31m\N{RIGHT-TO-LEFT OVERRIDE}invertido",
    "",
]
PERIGOSOS = set(";#:<>\"'%{}[]|`&\\,\n\r\t")
ENTIDADE = re.compile(r"#(\d+);")


def _decodificar(texto: str) -> str:
    return ENTIDADE.sub(lambda m: chr(int(m.group(1))), texto)


def _livre(texto: str) -> str:
    """Texto livre do diagrama sem as entidades: não pode sobrar nenhum caractere de sintaxe."""
    return ENTIDADE.sub("", texto)


def _m(de: str, para: str, texto: str, tipo: str = "sincrona") -> Mensagem:
    return Mensagem(de=de, para=para, texto=texto, tipo=tipo)  # type: ignore[arg-type]


# ---------------------------------------------------------------- escape


@pytest.mark.parametrize("hostil", HOSTIS)
def test_escape_neutraliza_sintaxe_e_preserva_o_texto(hostil):
    saida = mermaid.texto(hostil)
    assert not PERIGOSOS & set(_livre(saida))
    assert "\n" not in saida
    assert _decodificar(saida) == (limpar(hostil) or "—")


def test_escape_remove_controle_e_caracteres_invisiveis():
    assert mermaid.texto("a\x00b\x1bc\N{RIGHT-TO-LEFT OVERRIDE}d") == "abcd"


# ---------------------------------------------------------------- sequência


SEQUENCIA_LINHA = re.compile(
    r"^ *(?:"
    r"(?P<decl>actor|participant) p_\w+ as (?P<alias>.+)"
    r"|p_\w+(?:->>|-\)|-->>)p_\w+: wrap:(?P<msg>.+)"  # toda mensagem quebra na largura da seta
    r"|(?:alt|else|opt|loop|par) (?P<bloco>.+)"
    r"|and em paralelo|end|sequenceDiagram|autonumber(?: \d+)?|%%\{init: .*\}%%|%% Parte \d+ de \d+"
    r")$"
)


def _sequencia_hostil() -> DiagramaSequencia:
    participantes = [
        Participante(id="end", nome=HOSTIS[1], tipo="ator"),
        Participante(id="alt", nome=HOSTIS[4], tipo="sistema"),
        Participante(id="Db", nome=HOSTIS[8], tipo="banco_dados"),
    ]
    passos = [_m("end", "alt", h, "assincrona") for h in HOSTIS]
    passos.append(
        Bloco(
            tipo="alt",
            condicao=HOSTIS[5],
            passos=[Bloco(tipo="loop", condicao=HOSTIS[0], passos=[_m("alt", "Db", "end", "retorno")])],
            senao=[Bloco(tipo="par", condicao=HOSTIS[2], passos=[_m("Db", "end", h) for h in HOSTIS[:3]])],
            condicao_senao=HOSTIS[9],
        )
    )
    return DiagramaSequencia(
        id="SEQ-0100", titulo="x", objetivo="x", participantes=participantes, passos=passos
    )


def test_sequencia_com_texto_hostil_nao_injeta_sintaxe():
    d = _sequencia_hostil()
    assert mermaid.validar_sequencia(d) == []
    saida = mermaid.sequencia(d)
    linhas = saida.splitlines()
    assert linhas[0] == "%% Parte 1 de 2"  # 17 mensagens
    assert linhas[2:4] == ["sequenceDiagram", "    autonumber"]
    for linha in linhas:
        casamento = SEQUENCIA_LINHA.match(linha)
        assert casamento, f"linha fora da gramática esperada: {linha!r}"
        livre = next(
            (v for v in casamento.groupdict().values() if v and v not in ("actor", "participant")), ""
        )
        assert not PERIGOSOS & set(_livre(livre)), linha
    assert "actor p_end as " in saida and "participant p_alt as " in saida
    mensagens = len(HOSTIS) + 1 + 3
    assert sum(1 for linha in linhas if "->>" in linha or "-)" in linha) == mensagens
    assert sum(1 for linha in linhas if linha.strip() == "end") == 3  # alt, loop e par


def test_sequencia_aplica_halo_nos_rotulos_para_a_linha_de_vida_nao_riscar_o_texto():
    primeira = mermaid.sequencia(exemplos.sequencia_kyc_pj()).splitlines()[0]
    assert primeira.startswith("%%{init: ") and primeira.endswith("}%%")
    config = json.loads(primeira[len("%%{init: ") : -len("}%%")])
    seletores, regra = config["themeCSS"].split("{")
    classes = (".messageText", ".labelText", ".loopText", ".noteText")
    assert {s.strip() for s in seletores.split(",")} == {*classes, *(f"{c} tspan" for c in classes)}
    assert "paint-order: stroke" in regra and "stroke: #fff" in regra and "stroke-width: 4px" in regra
    assert config["themeCSS"].count("{") == config["themeCSS"].count("}") == 1
    assert not set("<>") & set(primeira), "o Mermaid descarta diretiva com < ou >"


def test_sequencia_ordena_participantes_pessoas_primeiro_e_por_primeira_aparicao():
    participantes = [
        Participante(id="Db", nome="Base", tipo="banco_dados"),
        Participante(id="Api", nome="API", tipo="sistema"),
        Participante(id="Mudo", nome="Sem mensagens", tipo="externo"),
        Participante(id="App", nome="App", tipo="sistema"),
        Participante(id="Gerente", nome="Gerente", tipo="ator"),
        Participante(id="Cliente", nome="Cliente", tipo="ator"),
    ]
    passos = [
        _m("App", "Api", "pede"),
        Bloco(tipo="opt", condicao="c", passos=[_m("Cliente", "App", "abre"), _m("Api", "Db", "grava")]),
        _m("Gerente", "App", "aprova"),
    ]
    d = DiagramaSequencia(id="SEQ-0102", titulo="x", objetivo="x", participantes=participantes, passos=passos)
    declarados = [linha.split()[1] for linha in mermaid.sequencia(d).splitlines() if " as " in linha]
    assert declarados == ["p_Cliente", "p_Gerente", "p_App", "p_Api", "p_Db", "p_Mudo"]
    linhas = mermaid.explicar_sequencia(d).splitlines()
    tabela = [linha.split("|")[1].strip() for linha in linhas if linha.startswith("| ")]
    assert [n for n in tabela if n in {p.nome for p in participantes}] == [
        "Cliente",
        "Gerente",
        "App",
        "API",
        "Base",
        "Sem mensagens",
    ]


def test_sequencia_blocos_aninhados_e_numeracao_igual_ao_autonumber():
    d = exemplos.sequencia_kyc_pj()
    saida = mermaid.sequencia(d)
    assert "    par Triagem e pré-cadastro\n" in saida
    assert "    and em paralelo\n" in saida
    assert "    else Alerta de PEP ou lista restritiva\n" in saida
    assert "        loop A cada 24h até a decisão do Compliance\n" in saida
    assert "p_Onb-)p_PLD: " in saida and "p_PLD-->>p_Onb: " in saida and "p_Rep->>p_App: " in saida
    # autonumber conta as mensagens na ordem do texto, inclusive dentro dos blocos
    mensagens = [linha for linha in saida.splitlines()[1:] if ": " in linha]
    no_diagrama = [_decodificar(linha.split(": wrap:", 1)[1]) for linha in mensagens]
    explicacao = mermaid.explicar_sequencia(d)
    linhas = [linha for linha in explicacao.splitlines() if re.match(r"^\| \d+ \|", linha)]
    assert [int(linha.split("|")[1]) for linha in linhas] == list(range(1, len(no_diagrama) + 1))
    assert [linha.split("|")[4].strip() for linha in linhas] == no_diagrama
    assert "| 11 | App Empresas | Onboarding PJ | Consulta status da proposta | Síncrona | " in explicacao
    assert "senão: Alerta de PEP ou lista restritiva › repete: A cada 24h" in explicacao


def _conversa(pares: list[tuple[str, str]]) -> DiagramaSequencia:
    participantes = [Participante(id=i, nome=f"Nome {i}", tipo="sistema") for i in "ABCD"]
    passos = [_m(de, para, f"m{k}") for k, (de, para) in enumerate(pares, start=1)]
    return DiagramaSequencia(
        id="SEQ-0101", titulo="x", objetivo="x", participantes=participantes, passos=passos
    )


def _partes_da_fonte(fonte: str) -> list[str]:
    return [p for p in re.split(r"^(?=%% Parte \d+ de \d+$)", fonte, flags=re.MULTILINE) if p.strip()]


def test_sequencia_grande_vem_em_partes_com_numeracao_continua():
    d = _conversa([("A", "B")] * 10 + [("C", "D")] * 10 + [("A", "D")] * 10)
    partes = _partes_da_fonte(mermaid.sequencia(d))
    assert len(partes) == 3
    for k, (parte, inicio, declarados) in enumerate(
        zip(partes, ("autonumber", "autonumber 11", "autonumber 21"), ("AB", "CD", "AD")), start=1
    ):
        linhas = parte.splitlines()
        assert linhas[:4] == [
            f"%% Parte {k} de 3",
            mermaid._SEQUENCIA_INIT,
            "sequenceDiagram",
            f"    {inicio}",
        ]
        assert [linha.split()[1] for linha in linhas if " as " in linha] == [f"p_{i}" for i in declarados]
        assert sum(": wrap:" in linha for linha in linhas) == 10
    explicacao = mermaid.explicar_sequencia(d)
    assert "O diagrama vem em 3 partes" in explicacao
    for k, faixa in enumerate(("1 a 10", "11 a 20", "21 a 30"), start=1):
        assert f"#### Parte {k} de 3: mensagens {faixa}\n" in explicacao
    numeros = [
        int(linha.split("|")[1]) for linha in explicacao.splitlines() if re.match(r"^\| \d+ \|", linha)
    ]
    assert numeros == list(range(1, 31))


def test_sequencia_ate_12_mensagens_fica_inteira():
    fonte = mermaid.sequencia(_conversa([("A", "B")] * 12))
    assert "%% Parte" not in fonte and fonte.count("sequenceDiagram") == 1
    assert "Parte" not in mermaid.explicar_sequencia(_conversa([("A", "B")] * 12))


def test_sequencia_nao_divide_bloco():
    bloco = Bloco(tipo="loop", condicao="x", passos=[_m("A", "B", f"b{k}") for k in range(15)])
    d = _conversa([("C", "D")] * 5).model_copy(update={"passos": [bloco, *[_m("C", "D", "c")] * 5]})
    partes = _partes_da_fonte(mermaid.sequencia(d))
    assert len(partes) == 2
    assert partes[0].count(": wrap:") == 15 and partes[0].count("    end") == 1
    assert "    autonumber 16\n" in partes[1]


def test_validar_sequencia():
    d = DiagramaSequencia(
        id="SEQ-0101",
        titulo="x",
        objetivo="x",
        participantes=[
            Participante(id="A", nome="A", tipo="ator"),
            Participante(id="A", nome="B", tipo="sistema"),
        ],
        passos=[
            _m("A", "Z", "oi"),
            Bloco(tipo="opt", condicao="c", passos=[], senao=[], condicao_senao="d"),
            Bloco(tipo="alt", condicao="c", passos=[], condicao_senao="d"),
        ],
    )
    erros = mermaid.validar_sequencia(d)
    assert "participante duplicado: A" in erros
    assert any("participante Z não existe" in e for e in erros)
    assert any("bloco opt" in e and "só vale para alt" in e for e in erros)
    assert any("condicao_senao sem passos de senão" in e for e in erros)


# ---------------------------------------------------------------- workflow


def test_workflow_estados_inicial_final_rotulos_e_notas():
    w = exemplos.workflow_proposta_credito()
    assert mermaid.validar_workflow(w) == []
    saida = mermaid.workflow(w)
    linhas = saida.splitlines()
    assert linhas[0] == "stateDiagram-v2"
    assert "    [*] --> s_rascunho" in linhas
    assert {"    s_formalizada --> [*]", "    s_recusada --> [*]", "    s_cancelada --> [*]"} <= set(linhas)
    assert (
        "    s_em_analise --> s_aprovada : 4. aprovar na alçada #91;valor #60;= R$ 500 mil#93; / Gerente geral"
        in linhas
    )
    assert "    s_rascunho --> s_cancelada : 2. cancelar / Gerente PJ" in linhas
    assert "    note right of s_em_comite : Aguarda a reunião semanal do comitê." in linhas
    assert not any(linha.startswith("    note right of s_aprovada") for linha in linhas)
    explicacao = mermaid.explicar_workflow(w)
    assert (
        "| 4 | Em análise | Aprovada | aprovar na alçada | valor &lt;= R$ 500 mil | Gerente geral |"
        in explicacao
    )
    assert "| Formalizada | final | CCB assinada e crédito liberado. |" in explicacao


def test_workflow_hostil_e_palavras_reservadas():
    w = Workflow(
        id="WFL-0100",
        titulo="x",
        entidade="x",
        objetivo="x",
        estados=[
            Estado(id="end", nome=HOSTIS[3], descricao=HOSTIS[4], inicial=True),
            Estado(id="state", nome="end", final=True),
        ],
        transicoes=[
            Transicao(origem="end", destino="state", evento=HOSTIS[1], guarda=HOSTIS[6], ator=HOSTIS[7])
        ],
    )
    linhas = mermaid.workflow(w).splitlines()
    assert linhas[1] == '    state "aspas #34;duplas#34; e #39;simples#39;" as s_end'
    transicao = next(linha for linha in linhas if "s_end --> s_state" in linha)
    rotulo = transicao.split(" : ", 1)[1]
    assert not PERIGOSOS & set(_livre(rotulo))
    assert _decodificar(rotulo) == "1. fim; alt x [{chave} [colchete] `crase`] / chave: valor, outro: valor"


def test_validar_workflow():
    w = Workflow(
        id="WFL-0101",
        titulo="x",
        entidade="x",
        objetivo="x",
        estados=[Estado(id="a", nome="A"), Estado(id="a", nome="B")],
        transicoes=[Transicao(origem="a", destino="z", evento="e")],
    )
    erros = mermaid.validar_workflow(w)
    assert "estado duplicado: a" in erros
    assert "workflow sem estado inicial" in erros
    assert "transição 1: estado z não existe" in erros


# ---------------------------------------------------------------- jornada


def test_jornada_secoes_tarefas_numeradas_e_caixas_dimensionadas():
    j = exemplos.jornada_contestacao()
    linhas = mermaid.jornada(j).splitlines()
    assert linhas[0] == (
        '%%{init: {"journey": {"width": 150, "height": 60}, '
        '"themeCSS": "foreignObject div.label { padding: 4px 6px 0; font-size: 12px; line-height: 1.25; overflow-wrap: anywhere; }"}}%%'
    )
    assert linhas[1:3] == ["journey", "    title Contestação de compra no cartão"]
    assert [linha.strip() for linha in linhas if "section" in linha] == [
        "section Descoberta",
        "section Registro",
        "section Acompanhamento",
        "section Conclusão",
    ]
    tarefas = [linha.strip() for linha in linhas if linha.startswith("      ")]
    assert tarefas[0] == "1. Recebe push de compra desconhecida: 1: Cliente"
    assert tarefas[-1] == "7. Recebe o resultado da disputa: 4: Cliente"
    explicacao = mermaid.explicar_jornada(j)
    assert (
        "| 6 | Acompanhamento | Liga para saber o prazo | Cliente | central | 2 | Sem previsão de prazo |"
        in explicacao
    )
    assert "- Passo 4 (Envia boletim de ocorrência): Precisa registrar BO na delegacia online" in explicacao


def test_jornada_hostil_corta_texto_longo_e_escapa_separadores():
    j = Jornada(
        id="JOR-0100",
        titulo=HOSTIS[7] * 10,
        persona="x",
        segmento=Segmento.PF,
        objetivo="x",
        etapas=[
            EtapaJornada(
                nome="section: x",
                passos=[
                    PassoJornada(acao=HOSTIS[7] * 6, ator="Cliente, PJ", canal="app", satisfacao=3),
                    PassoJornada(acao="title falso", ator="end", canal="app", satisfacao=5),
                ],
            )
        ],
    )
    linhas = mermaid.jornada(j).splitlines()
    assert linhas[0] == (
        '%%{init: {"journey": {"width": 300, "height": 60}, '
        '"themeCSS": "foreignObject div.label { padding: 4px 6px 0; font-size: 12px; line-height: 1.25; overflow-wrap: anywhere; }"}}%%'
    )
    assert linhas[2].startswith("    title ") and linhas[2].endswith("…")
    assert linhas[3] == "    section section#58; x"
    tarefa, nota, ator = linhas[4].strip().split(": ")
    assert tarefa.startswith("1. chave#58; valor#44;") and tarefa.endswith("…")
    assert (nota, ator) == ("3", "Cliente#44; PJ")
    assert linhas[5] == "      2. title falso: 5: end"
    assert "| 1 | section: x | chave: valor, outro: valorchave" in mermaid.explicar_jornada(j)  # completo


@pytest.mark.parametrize("semente", range(15))
def test_jornada_grande_mostra_o_texto_inteiro_de_cada_etapa_e_passo(semente):
    """Textos de até cerca de 130 caracteres cabem em 3 linhas de 12px; antes, 1 em 4 saía com reticências."""
    linhas = mermaid.jornada(gerar_jornada(semente)).splitlines()[3:]
    assert linhas and not [linha for linha in linhas if "…" in linha]
