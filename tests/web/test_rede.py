from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime

import pytest

from estudio.domain.models import (
    Decisao,
    Fonte,
    NaturezaPergunta,
    Pergunta,
    Prioridade,
    Requisito,
    Segmento,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
    Verdade,
    Workflow,
)
from estudio.pipeline.questionamento import PENDENTES
from estudio.web.rede import TipoLigacao, TipoNo, montar_rede

from .telas import U, montar_cenario


def _requisito(id_: str, **campos) -> Requisito:
    return Requisito(
        **{
            "id": id_,
            "tipo": TipoRequisito.FUNCIONAL,
            "titulo": f"Requisito {id_}",
            "descricao": "O app renova o limite.",
            "segmento": Segmento.PJ,
            "produto": "capital de giro",
            "ator": "gerente",
            "criterios_aceite": ["Dado um limite Quando renovar Então o app confirma"],
            "prioridade": Prioridade.MUST,
            "fontes": [Fonte(transcricao_id="TRN-0001", segmento=1, trecho="renovar o limite")],
            **campos,
        }
    )


def _decisao(id_: str, **campos) -> Decisao:
    return Decisao(
        **{
            "id": id_,
            "titulo": f"Decisão {id_}",
            "contexto": "",
            "decisao": "sim",
            "pergunta_id": "PRG-0001",
            "decidido_por": "ana",
            "decidido_em": datetime(2026, 12, 19, tzinfo=UTC),
            **campos,
        }
    )


def _pergunta(id_: str, **campos) -> Pergunta:
    return Pergunta(
        **{
            "id": id_,
            "entrevista_id": "ENT-0001",
            "titulo": f"Pergunta {id_}",
            "corpo": "",
            "recomendacao": "sim",
            "natureza": NaturezaPergunta.DECISAO,
            **campos,
        }
    )


def _diagrama(id_: str, *requisitos: str) -> Workflow:
    return Workflow(
        id=id_,
        titulo=f"Diagrama {id_}",
        entidade="proposta",
        objetivo="Mostrar os estados.",
        estados=[{"id": "a", "nome": "A", "inicial": True}, {"id": "b", "nome": "B", "final": True}],
        transicoes=[{"origem": "a", "destino": "b", "evento": "envia"}],
        requisitos=list(requisitos),
    )


def _ligacoes(rede) -> set[tuple[str, str, str]]:
    return {(x.origem, x.tipo.value, x.destino) for x in rede.ligacoes}


def test_cada_relacao_do_dominio_vira_uma_ligacao():
    rede = montar_rede(
        "credito-pj",
        [
            _requisito("RF-0001", decisoes=["DEC-0002"], verdades=["VRD-0002"]),
            _requisito("RF-0002"),
            _requisito("RF-0003", decisoes=["DEC-0002"], status=StatusRequisito.REJEITADO),
        ],
        [
            _decisao("DEC-0001", vigente=False),
            _decisao("DEC-0002", substitui="DEC-0001", afeta=["RF-0001", "RF-0002"], revoga=["RF-0003"]),
        ],
        [
            Verdade(id="VRD-0001", texto="Antes era assim.", vigente=False),
            Verdade(id="VRD-0002", texto="Agora é assim.", substitui="VRD-0001"),
        ],
    )
    assert _ligacoes(rede) == {
        ("DEC-0002", "altera", "RF-0001"),
        ("DEC-0002", "afeta", "RF-0002"),
        ("DEC-0002", "revoga", "RF-0003"),
        ("DEC-0002", "substitui", "DEC-0001"),
        ("VRD-0002", "sustenta", "RF-0001"),
        ("VRD-0002", "substitui", "VRD-0001"),
    }


def test_diagrama_liga_aos_requisitos_que_representa_e_a_decisao_que_o_afeta():
    rede = montar_rede(
        "p1",
        [_requisito("RF-0001")],
        [_decisao("DEC-0001", afeta=["WFL-0001"])],
        [],
        [_diagrama("WFL-0001", "RF-0001", "RF-0009")],
    )
    assert _ligacoes(rede) == {("WFL-0001", "representa", "RF-0001"), ("DEC-0001", "afeta", "WFL-0001")}
    assert next(n.url for n in rede.nos if n.tipo is TipoNo.DIAGRAMA) == "/projetos/p1/diagramas/WFL-0001"


def test_pergunta_em_aberto_liga_ao_que_ela_deixa_indefinido():
    rede = montar_rede(
        "p1",
        [_requisito("RF-0001")],
        [_decisao("DEC-0001")],
        [Verdade(id="VRD-0001", texto="Vale sempre.")],
        [_diagrama("WFL-0001")],
        [
            _pergunta("PRG-0001", status=StatusPergunta.RESPONDIDA, decisao_id="DEC-0001", afeta=["RF-0001"]),
            _pergunta("PRG-0002", afeta=["RF-0001", "WFL-0001"], verdade="VRD-0001", depende_de=["PRG-0001"]),
            _pergunta("PRG-0003", status=StatusPergunta.SUSPENSA, depende_de=["PRG-0002"]),
        ],
    )
    assert _ligacoes(rede) == {
        ("PRG-0002", "indefine", "RF-0001"),
        ("PRG-0002", "indefine", "WFL-0001"),
        ("PRG-0002", "questiona", "VRD-0001"),
        ("PRG-0002", "depende", "DEC-0001"),
        ("PRG-0003", "depende", "PRG-0002"),
    }


def test_so_pergunta_pendente_entra_e_a_tecnica_se_identifica():
    perguntas = [
        _pergunta(f"PRG-000{n}", status=status) for n, status in enumerate(StatusPergunta, start=1)
    ] + [_pergunta("PRG-0009", natureza=NaturezaPergunta.TECNICA)]
    rede = montar_rede("p1", [], [], [], [], perguntas)
    assert [(n.situacao, n.em_vigor) for n in rede.nos] == [
        ("Aberta", True),
        ("Suspensa", True),
        ("Aberta, lacuna técnica", True),
    ]


def test_conflito_anotado_dos_dois_lados_vira_uma_ligacao_so():
    rede = montar_rede(
        "p1",
        [_requisito("RF-0001", conflitos=["RF-0002"]), _requisito("RF-0002", conflitos=["RF-0001"])],
        [],
        [],
    )
    assert [x.tipo for x in rede.ligacoes] == [TipoLigacao.CONFLITA]


def test_referencia_a_item_que_nao_existe_mais_nao_vira_ligacao():
    rede = montar_rede(
        "p1",
        [_requisito("RF-0001", decisoes=["DEC-0009"], verdades=["VRD-0009"], conflitos=["RF-0009"])],
        [_decisao("DEC-0001", afeta=["RF-0009", "SEQ-0001"], substitui="DEC-0009")],
        [],
    )
    assert rede.ligacoes == ()
    assert [n.id for n in rede.nos] == ["RF-0001", "DEC-0001"]


def test_no_diz_tipo_situacao_vigor_e_endereco():
    rede = montar_rede(
        "credito-pj",
        [_requisito("RF-0001"), _requisito("RF-0002", status=StatusRequisito.REJEITADO)],
        [_decisao("DEC-0001", vigente=False)],
        [Verdade(id="VRD-0001", texto="Vale sempre.")],
    )
    assert [(n.id, n.tipo, n.situacao, n.em_vigor, n.url) for n in rede.nos] == [
        ("RF-0001", TipoNo.REQUISITO, "Rascunho", True, "/projetos/credito-pj/requisitos/RF-0001"),
        ("RF-0002", TipoNo.REQUISITO, "Rejeitado", False, "/projetos/credito-pj/requisitos/RF-0002"),
        ("DEC-0001", TipoNo.DECISAO, "Fora de vigor", False, "/projetos/credito-pj/decisoes/DEC-0001"),
        ("VRD-0001", TipoNo.VERDADE, "Vigente", True, "/projetos/credito-pj#verdades"),
    ]


def test_vizinhos_leem_a_ligacao_dos_dois_lados():
    rede = montar_rede(
        "p1", [_requisito("RF-0001", verdades=["VRD-0001"])], [], [Verdade(id="VRD-0001", texto="Vale.")]
    )
    assert [(v.relacao, v.no.id) for v in rede.vizinhos("VRD-0001")] == [("sustenta", "RF-0001")]
    assert [(v.relacao, v.no.id) for v in rede.vizinhos("RF-0001")] == [("apoia-se em", "VRD-0001")]


def _dados(pagina: str) -> dict:
    return json.loads(html.unescape(re.search(r'data-rede="([^"]*)"', pagina).group(1)))


@pytest.fixture
def cenario(app):
    return montar_cenario(app.state.estudio)


def test_tela_mostra_todos_os_itens_do_projeto_e_nao_grava_nada(app, nav, cenario):
    ws = app.state.estudio.workspace(cenario["projeto_b"])
    antes = (ws.head(), ws._git("status", "--porcelain"))
    nav.entrar("ana")
    r = nav.get(f"/projetos/{cenario['projeto_b']}/rede")
    assert r.status_code == 200
    dados = _dados(r.text)
    ids = {n["id"] for n in dados["nos"]}
    pendentes = [p for p in ws.listar_perguntas() if p.status in PENDENTES]
    listas = (
        ws.listar_requisitos(),
        ws.listar_decisoes(),
        ws.listar_verdades(),
        ws.listar_diagramas(),
        pendentes,
    )
    assert ids == {x.id for lista in listas for x in lista}
    assert any(i.startswith("SEQ-") for i in ids)
    assert {"altera", "substitui", "representa"} <= {x["tipo"] for x in dados["ligacoes"]}
    for i in ids:
        assert f'data-item="{i}"' in r.text, "a tabela tem os mesmos itens do grafo"
    assert (ws.head(), ws._git("status", "--porcelain")) == antes


def test_projeto_vazio_explica_em_vez_de_desenhar(app, nav):
    p = app.state.estudio.criar_projeto(
        U["ana"], nome="Vazio", descricao="", segmento=Segmento.PJ, produtos=[]
    )
    nav.entrar("ana")
    r = nav.get(f"/projetos/{p.id}/rede")
    assert r.status_code == 200
    assert "data-rede" not in r.text and "cytoscape" not in r.text
    assert "Nada para ligar ainda" in r.text


def test_projeto_sem_nenhuma_ligacao_ja_abre_com_os_itens_soltos(app, nav):
    est = app.state.estudio
    p = est.criar_projeto(U["ana"], nome="Solto", descricao="", segmento=Segmento.PJ, produtos=[])
    est.cadastrar_verdade(U["ana"], p.id, "Vale sempre.")
    nav.entrar("ana")
    assert re.search(r'data-filtro="solto" checked', nav.get(f"/projetos/{p.id}/rede").text)


def test_texto_do_usuario_sai_escapado(app, nav):
    est = app.state.estudio
    p = est.criar_projeto(U["ana"], nome="Escape", descricao="", segmento=Segmento.PJ, produtos=[])
    texto = "\"><script>alert(1)</script> & 'aspas'"
    est.cadastrar_verdade(U["ana"], p.id, texto)
    nav.entrar("ana")
    pagina = nav.get(f"/projetos/{p.id}/rede").text
    assert "<script>alert" not in pagina
    assert _dados(pagina)["nos"][0]["titulo"] == texto


def test_exige_login_e_projeto_existente(nav):
    assert nav.get("/projetos/credito-pj/rede", follow_redirects=False).status_code == 303
    nav.entrar("ana")
    assert nav.get("/projetos/nao-existe/rede").status_code == 404
