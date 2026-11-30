from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from estudio.connectors import Conectores, ConfiguracaoConectores
from estudio.connectors.fake import RastreadorFake
from estudio.domain.models import StatusEntrevista, StatusPergunta, StatusRequisito
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ConfiguracaoLLM
from estudio.llm.fake import LLMFake
from estudio.pipeline.redact import RedatorRegexBR
from estudio.servicos import AcessoNegado, Arquivo, ConfirmacaoBloqueada, Estudio

from .conftest import renderizar_falso

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"
CASOS = [
    ("a-capital-giro-pj.txt", "Crédito PJ", "capital de giro", "PJ", 7, "836.159.274-19"),
    ("b-contestacao-cartao-pf.vtt", "Cartões PF", "cartão de crédito", "PF", 5, "4111 1111 1111 1111"),
    (
        "c-suitability-crm-pf.txt",
        "Investimentos PF",
        "investimentos",
        "PF",
        3,
        "investidor.teste@exemplo.com.br",
    ),
]


@dataclass
class Resultado:
    fonte: str
    titulo: str
    trecho: str
    url: str
    ref: str


class FonteDocs:
    """Fonte de conhecimento falsa: só conhece a política vigente."""

    nome = "docs"

    def buscar(self, consulta, limite):
        if "política" not in consulta.lower():
            return []
        return [
            Resultado(
                "confluence", "Política", "A política vigente está no manual.", "https://wiki/pol", "CONF-1"
            )
        ]


class Rastreador:
    def publicar_requisito(self, req, projeto):
        return SimpleNamespace(ref_externa=f"{projeto}-1", url=f"https://jira/{projeto}/{req.id}")


class WikiFalsa:
    def __init__(self):
        self.paginas = {}

    def publicar_pagina(self, caminho, titulo, markdown):
        self.paginas[caminho] = (titulo, markdown)
        return SimpleNamespace(ref=caminho, url=f"https://wiki/{caminho}")


@pytest.fixture
def wiki():
    return WikiFalsa()


@pytest.fixture
def estudio(tmp_path, wiki):
    return Estudio(
        tmp_path,
        LLMFake(),
        renderizar_falso,
        Conectores([FonteDocs()], Rastreador(), wiki),
        dominio="bancario",
        relogio=lambda: datetime(2026, 11, 29, 16, 0, tzinfo=UTC),
    )


def _ate_confirmar(estudio, analista, area, arquivo, area_negocio, produto, segmento, pii, literal):
    projeto = estudio.criar_projeto(
        analista,
        nome=f"Estúdio {area_negocio}",
        descricao="Entrevistas da área.",
        segmento=segmento,
        produtos=[produto],
    )
    ws = estudio.workspace(projeto.id)
    ent = estudio.criar_entrevista(
        analista,
        projeto.id,
        titulo=f"Entrevista {area_negocio}",
        area=area_negocio,
        entrevistados=["Área"],
        produto=produto,
        segmento=segmento,
        data="2026-11-20",
    )
    original = (SAMPLES / arquivo).read_bytes()
    with pytest.raises(TransicaoInvalida):
        estudio.carregar_transcricoes(area, projeto.id, ent.id, [Arquivo(arquivo, original)])

    (trn,) = estudio.carregar_transcricoes(
        analista, projeto.id, ent.id, [Arquivo(f"C:\\Users\\x\\{arquivo}", original)]
    )
    assert trn.pii_removidas == pii and trn.nome_arquivo == arquivo
    gravada = ws.ler_texto(f"entrevistas/{ent.id}/{trn.id}.md")
    assert literal not in gravada and RedatorRegexBR().redigir(gravada).total == 0
    bruto = estudio.raiz / "raw" / projeto.id / ent.id / f"{trn.id}.{trn.formato}"
    assert bruto.read_bytes() == original and not bruto.is_relative_to(ws.dir)

    analise = estudio.analisar_entrevista(analista, projeto.id, ent.id)
    r = analise.resultado
    assert len(r.requisitos) >= 10 and analise.conflitos, "os samples têm conflitos plantados"
    assert any(q.conflitos for q in r.requisitos)
    for q in r.requisitos:
        assert all(f.transcricao_id == trn.id for f in q.fontes)
        assert ws.ler_requisito(q.id) == q
    for pasta, d, ext in [("processos", r.processos[0], "bpmn"), ("workflows", r.workflows[0], "mmd")]:
        for sufixo in ("json", ext, "md"):
            assert (ws.dir / pasta / f"{d.id}.{sufixo}").is_file()
    relatorio = ws.ler_texto(f"entrevistas/{ent.id}/analise.md")
    assert "**Provedor:** fake" in relatorio and "## Candidatos a conflito" in relatorio

    rodada = estudio.iniciar_questionamento(analista, projeto.id, ent.id)
    perguntas = {p.id: p for p in ws.listar_perguntas(ent.id)}
    fato = next(p for p in perguntas.values() if "política" in p.titulo)
    assert (fato.status, fato.evidencia) == (StatusPergunta.RESOLVIDA_POR_FONTE, "https://wiki/pol")
    assert rodada.numero == 1 and fato.id not in {p.id for p in rodada.perguntas}
    questionario = ws.ler_texto(f"questionarios/{ent.id}-rodada-01.md")
    assert "## Como responder" in questionario and "## Algo mais?" in questionario

    with pytest.raises(ConfirmacaoBloqueada):
        estudio.confirmar_entendimento(area, projeto.id, ent.id)
    with pytest.raises(ValueError, match="fora da fronteira"):
        estudio.responder_perguntas(area, projeto.id, ent.id, {"PRG-9999": "sim"})

    rodadas = 0
    while rodada:
        rodadas += 1
        rodada = estudio.responder_perguntas(
            area, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas}
        )
    assert rodadas == 2
    for d in ws.listar_decisoes():
        assert d.decisao == ws.ler_pergunta(d.pergunta_id).recomendacao and d.decidido_por == "bruno"
        for afetado in d.afeta:
            assert d.id in ws.ler_requisito(afetado).decisoes
    assert ws.ler_glossario()

    ent = estudio.confirmar_entendimento(area, projeto.id, ent.id)
    assert ent.status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    return projeto, ent, ws


@pytest.mark.parametrize(("arquivo", "area_negocio", "produto", "segmento", "pii", "literal"), CASOS)
def test_ponta_a_ponta_com_llm_fake(
    estudio, analista, area, arquivo, area_negocio, produto, segmento, pii, literal
):
    *_, ws = _ate_confirmar(estudio, analista, area, arquivo, area_negocio, produto, segmento, pii, literal)
    historico = [(c.autor, c.mensagem.split(":")[0]) for c in reversed(ws.historico())]
    assert historico == [
        ("Ana Analista", "projeto"),
        ("Ana Analista", "entrevista(ENT-0001)"),
        ("Ana Analista", "transcricoes(ENT-0001)"),
        ("Ana Analista", "analisar(ENT-0001)"),
        ("Ana Analista", "questionar(ENT-0001)"),
        ("Bruno Negócio", "responder(ENT-0001)"),
        ("Bruno Negócio", "responder(ENT-0001)"),
        ("Bruno Negócio", "confirmar(ENT-0001)"),
    ]
    agents = ws.ler_texto("AGENTS.md")
    assert "| entendimento_confirmado |" in agents and "### Perguntas abertas\n\n_Nenhum._" in agents
    assert ws.ler_texto("CLAUDE.md") == "@AGENTS.md\n"


def test_aprovacao_e_publicacao(estudio, wiki, analista, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, analista, area, *CASOS[0])
    reaberta = estudio.reabrir_questionamento(area, projeto.id, ent.id)
    assert reaberta.status is StatusEntrevista.EM_QUESTIONAMENTO
    estudio.confirmar_entendimento(area, projeto.id, ent.id)
    rid = ws.listar_requisitos()[0].id
    estudio.transicionar_requisito(analista, projeto.id, rid, "enviar_revisao")
    with pytest.raises(TransicaoInvalida):
        estudio.transicionar_requisito(area, projeto.id, rid, "aprovar")
    estudio.transicionar_requisito(area, projeto.id, rid, "validar")
    with pytest.raises(TransicaoInvalida):
        estudio.publicar(area, projeto.id, ent.id, chave_rastreador="CRED")
    estudio.transicionar_requisito(aprovador, projeto.id, rid, "aprovar")
    with pytest.raises(TransicaoInvalida, match="publicação da entrevista"):
        estudio.transicionar_requisito(aprovador, projeto.id, rid, "publicar")

    pub = estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")
    assert (pub.requisitos, pub.itens, pub.push) == ([rid], [f"https://jira/CRED/{rid}"], False)
    titulo, markdown = wiki.paginas[f"{projeto.id}/requisitos/{rid}"]
    assert titulo.startswith(rid) and markdown.startswith(f"# {rid} — ") and "front" not in markdown[:5]
    publicado = ws.ler_requisito(rid)
    assert publicado.status is StatusRequisito.PUBLICADO
    assert publicado.publicacoes == {
        "rastreador": f"https://jira/CRED/{rid}",
        "wiki": f"https://wiki/{projeto.id}/requisitos/{rid}",
    }
    corpo = ws.ler_texto(f"requisitos/{rid}.md")
    assert f"## Publicações\n\n- rastreador: <https://jira/CRED/{rid}>" in corpo
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.PUBLICADA
    assert ws.historico()[0].mensagem == f"publicar(ENT-0001): 1 requisitos ({rid})"
    assert ws.historico()[0].autor == "Carla Aprovadora"


def test_papeis_sem_permissao_sao_recusados(estudio, analista, area):
    with pytest.raises(AcessoNegado):
        estudio.criar_projeto(area, nome="Proibido", descricao="x", segmento="PF", produtos=[])
    projeto = estudio.criar_projeto(analista, nome="Permitido", descricao="x", segmento="PF", produtos=[])
    with pytest.raises(AcessoNegado):
        estudio.criar_entrevista(
            area,
            projeto.id,
            titulo="t",
            area="a",
            entrevistados=[],
            produto="p",
            segmento="PF",
            data="2026-11-20",
        )
    ent = estudio.criar_entrevista(
        analista,
        projeto.id,
        titulo="t",
        area="a",
        entrevistados=[],
        produto="p",
        segmento="PF",
        data="2026-11-20",
    )
    with pytest.raises(TransicaoInvalida, match="não está em questionamento"):
        estudio.responder_perguntas(area, projeto.id, ent.id, {"PRG-0001": "sim"})


def test_configurado_monta_llm_e_conectores_pela_configuracao(tmp_path):
    estudio = Estudio.configurado(
        tmp_path,
        renderizar_falso,
        dominio="bancario",
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"]),
    )
    assert estudio.llm.info.provedor == "fake"
    assert isinstance(estudio.conectores.rastreador, RastreadorFake)
    assert [f.nome for f in estudio.conectores.fontes] == ["fake"]


def test_reanalise_substitui_rascunhos_da_entrevista_e_preserva_o_resto(estudio, analista):
    projeto = estudio.criar_projeto(
        analista, nome="Reanálise", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)

    def analisada(arquivo):
        ent = estudio.criar_entrevista(
            analista,
            projeto.id,
            titulo=arquivo,
            area="Área",
            entrevistados=["A"],
            produto="capital de giro",
            segmento="PJ",
            data="2026-11-20",
        )
        conteudo = (SAMPLES / arquivo).read_bytes()
        estudio.carregar_transcricoes(analista, projeto.id, ent.id, [Arquivo(arquivo, conteudo)])
        estudio.analisar_entrevista(analista, projeto.id, ent.id)
        return ent

    analisada(CASOS[1][0])
    da_outra = {r.id: r for r in ws.listar_requisitos()}
    diagramas_da_outra = {d.id: d for d in ws.listar_diagramas()}
    ent = analisada(CASOS[0][0])
    primeira = [r for r in ws.listar_requisitos() if r.id not in da_outra]
    revisado = estudio.transicionar_requisito(analista, projeto.id, primeira[-1].id, "enviar_revisao")
    rascunhos = {r.id for r in primeira[:-1]}
    so_de_rascunhos = {
        d.id
        for d in ws.listar_diagramas()
        if d.id not in diagramas_da_outra and set(d.requisitos) <= rascunhos
    }
    assert so_de_rascunhos

    complemento = "Fábio (Crédito PJ): O sistema precisa avisar o gerente cinco dias antes do vencimento."
    estudio.carregar_transcricoes(
        analista, projeto.id, ent.id, [Arquivo("complemento.txt", complemento.encode())]
    )
    estudio.analisar_entrevista(analista, projeto.id, ent.id)

    depois = {r.id: r for r in ws.listar_requisitos()}
    assert all(depois[i] == r for i, r in da_outra.items())
    assert depois[revisado.id] == revisado
    assert not rascunhos & set(depois)
    novos = Counter(r.titulo for r in depois.values() if r.id not in da_outra and r.id != revisado.id)
    assert all(novos[r.titulo] == 1 for r in primeira), "rascunho regenerado aparece uma vez só"
    assert any("cinco dias antes do vencimento" in r.descricao for r in depois.values())
    diagramas = {d.id: d for d in ws.listar_diagramas()}
    assert all(diagramas[i] == d for i, d in diagramas_da_outra.items())
    assert not so_de_rascunhos & set(diagramas)
    assert not any((ws.dir / "processos" / f"{i}.bpmn").exists() for i in so_de_rascunhos)
    assert "; substitui " in ws.historico()[0].mensagem


def test_listar_projetos_le_cada_workspace(estudio, analista):
    assert estudio.listar_projetos() == []
    b = estudio.criar_projeto(analista, nome="Beta", descricao="x", segmento="PF", produtos=[])
    a = estudio.criar_projeto(analista, nome="Alfa", descricao="x", segmento="PJ", produtos=["giro"])
    (estudio.raiz / "workspaces" / "Nao_Slug").mkdir()
    assert estudio.listar_projetos() == [a, b]
