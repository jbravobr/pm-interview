import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from estudio.connectors import Conectores, ConfiguracaoConectores
from estudio.connectors.fake import RastreadorFake
from estudio.domain.models import (
    EventoAuditoria,
    Fonte,
    NaturezaPergunta,
    Papel,
    Requisito,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
    Usuario,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ConfiguracaoLLM
from estudio.llm.fake import LLMFake
from estudio.pipeline.desfecho import sha256
from estudio.pipeline.questionamento import ConflitoAberto, SemCriterio, fronteira
from estudio.pipeline.redact import RedatorRegexBR
from estudio.servicos import (
    AcessoNegado,
    Arquivo,
    ConfirmacaoBloqueada,
    DesfechoDesatualizado,
    Envio,
    EstadoEnvio,
    Estudio,
    Ligacoes,
    ParticipouDaEntrevista,
    entrevista_dona,
    entrevistas_ligadas,
    participantes,
)

from .apoio_auditoria import ajuste
from .conftest import rejeitar_conflitos, renderizar_falso

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"
CARLA = Usuario(login="carla", nome="Carla Aprovadora", papeis=frozenset({Papel.APROVADOR}))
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


def _ate_confirmar(estudio, ana, area, arquivo, nome_area, produto, segmento, pii, literal):
    projeto = estudio.criar_projeto(
        ana,
        nome=f"Estúdio {nome_area}",
        descricao="Entrevistas da área.",
        segmento=segmento,
        produtos=[produto],
    )
    ws = estudio.workspace(projeto.id)
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo=f"Entrevista {nome_area}",
        area=nome_area,
        entrevistados=["Área"],
        produto=produto,
        segmento=segmento,
        data="2026-11-20",
    )
    original = (SAMPLES / arquivo).read_bytes()
    with pytest.raises(TransicaoInvalida):
        estudio.carregar_transcricoes(CARLA, projeto.id, ent.id, [Arquivo(arquivo, original)])

    (trn,) = estudio.carregar_transcricoes(
        ana, projeto.id, ent.id, [Arquivo(f"C:\\Users\\x\\{arquivo}", original)]
    )
    assert trn.pii_removidas == pii and trn.nome_arquivo == arquivo
    gravada = ws.ler_texto(f"entrevistas/{ent.id}/{trn.id}.md")
    assert literal not in gravada and RedatorRegexBR().redigir(gravada).total == 0
    bruto = estudio.raiz / "raw" / projeto.id / ent.id / f"{trn.id}.{trn.formato}"
    assert bruto.read_bytes() == original and not bruto.is_relative_to(ws.dir)

    analise = estudio.analisar_entrevista(ana, projeto.id, ent.id)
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

    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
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
    assert rodadas == 3, "a última rodada traz só os RNF sugeridos"
    for d in ws.listar_decisoes():
        assert d.decisao == ws.ler_pergunta(d.pergunta_id).recomendacao and d.decidido_por == "bruno"
        for afetado in d.afeta:
            assert d.id in ws.ler_requisito(afetado).decisoes
    assert ws.ler_glossario()

    rejeitar_conflitos(estudio, area, projeto.id, ent.id)
    ent = estudio.confirmar_entendimento(area, projeto.id, ent.id)
    assert ent.status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    return projeto, ent, ws


@pytest.mark.parametrize(("arquivo", "nome_area", "produto", "segmento", "pii", "literal"), CASOS)
def test_ponta_a_ponta_com_llm_fake(estudio, ana, area, arquivo, nome_area, produto, segmento, pii, literal):
    *_, ws = _ate_confirmar(estudio, ana, area, arquivo, nome_area, produto, segmento, pii, literal)
    historico = [(c.autor, c.mensagem.split(":")[0]) for c in reversed(ws.historico())]
    assert historico == [
        ("Ana Souza", "projeto"),
        ("Ana Souza", "entrevista(ENT-0001)"),
        ("Ana Souza", "transcricoes(ENT-0001)"),
        ("Ana Souza", "analisar(ENT-0001)"),
        ("Ana Souza", "questionar(ENT-0001)"),
        ("Bruno Lima", "responder(ENT-0001)"),
        ("Bruno Lima", "responder(ENT-0001)"),
        ("Bruno Lima", "responder(ENT-0001)"),
        *(
            ("Bruno Lima", f"requisito({r.id})")
            for r in ws.listar_requisitos()
            if r.status.value == "rejeitado"
        ),
        ("Bruno Lima", "confirmar(ENT-0001)"),
    ]
    agents = ws.ler_texto("AGENTS.md")
    assert "| entendimento_confirmado |" in agents and "### Perguntas abertas\n\n_Nenhum._" in agents
    tecnicas = [p for p in ws.listar_perguntas() if p.natureza is NaturezaPergunta.TECNICA]
    assert [p.status for p in tecnicas] == [StatusPergunta.ABERTA], (
        "a técnica não vai à área e não trava o aceite"
    )
    lacunas = agents.split("### Lacunas técnicas\n", 1)[1].split("\n### ", 1)[0]
    assert f"[{tecnicas[0].id}](perguntas/{tecnicas[0].id}.yaml)" in lacunas
    (analise,) = estudio.auditoria(ws.slug).consultar(acao="entrevista.analisar")
    total = len(ws.listar_perguntas())
    assert (analise.detalhes["perguntas"], analise.detalhes["lacunas_tecnicas"]) == (total - 1, 1), (
        "o indicador Perguntas para a área não conta a lacuna técnica"
    )
    assert tecnicas[0].recomendacao in lacunas
    assert ws.ler_texto("CLAUDE.md") == "@AGENTS.md\n"


def test_aceite_aprova_em_lote_os_rascunhos_da_entrevista(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    reaberta = estudio.reabrir_questionamento(area, projeto.id, ent.id)
    assert reaberta.status is StatusEntrevista.EM_QUESTIONAMENTO
    primeiro, segundo, *_ = estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent.id))
    rejeitado = estudio.transicionar_requisito(area, projeto.id, primeiro.id, "rejeitar")
    estudio.confirmar_entendimento(area, projeto.id, ent.id)
    with pytest.raises(TransicaoInvalida, match="aceite da entrevista"):
        estudio.transicionar_requisito(aprovador, projeto.id, segundo.id, "aprovar")
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.aceitar(area, projeto.id, ent.id)
    rascunhos = [
        r.id
        for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent.id))
        if r.status is StatusRequisito.RASCUNHO
    ]

    aprovados = estudio.aceitar(aprovador, projeto.id, ent.id).aprovados

    assert aprovados == rascunhos
    assert ws.ler_requisito(rejeitado.id) == rejeitado, "o aceite não toca no rejeitado"
    assert {ws.ler_requisito(i).status for i in aprovados} == {StatusRequisito.APROVADO}
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    commit = ws.historico()[0]
    assert commit.mensagem.startswith(f"aceitar(ENT-0001): {len(aprovados)} requisitos aprovados")
    assert commit.autor == "Carla Aprovadora"
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")
    assert (evento.usuario, evento.alvo) == ("carla", ent.id)
    assert (evento.detalhes["aprovados"], evento.detalhes["sem_dona"]) == (aprovados, [])
    with pytest.raises(TransicaoInvalida, match="inválido no estado 'aceita'"):
        estudio.aceitar(aprovador, projeto.id, ent.id)
    with pytest.raises(TransicaoInvalida, match="o muda ou revoga a decisão que o sustenta"):
        estudio.transicionar_requisito(area, projeto.id, aprovados[0], "revisar")


def test_publicar_exige_entrevista_aceita_nao_muda_estado_e_pode_repetir(estudio, wiki, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    with pytest.raises(TransicaoInvalida, match="inválido no estado 'entendimento_confirmado'"):
        estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")
    aprovados = estudio.aceitar(aprovador, projeto.id, ent.id).aprovados
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.publicar(area, projeto.id, ent.id, chave_rastreador="CRED")

    pub = estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")

    rid = aprovados[0]
    assert pub.requisitos == aprovados and pub.envio == Envio(EstadoEnvio.SEM_REMOTE)
    assert pub.itens[0] == f"https://jira/CRED/{rid}"
    titulo, markdown = wiki.paginas[f"{projeto.id}/requisitos/{rid}"]
    assert titulo.startswith(rid) and markdown.startswith(f"# {rid} — ") and "front" not in markdown[:5]
    publicado = ws.ler_requisito(rid)
    assert publicado.status is StatusRequisito.APROVADO, "publicar não muda a situação do requisito"
    assert publicado.publicacoes == {
        "rastreador": f"https://jira/CRED/{rid}",
        "wiki": f"https://wiki/{projeto.id}/requisitos/{rid}",
    }
    corpo = ws.ler_texto(f"requisitos/{rid}.md")
    assert f"## Publicações\n\n- rastreador: <https://jira/CRED/{rid}>" in corpo
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert ws.historico()[0].mensagem.startswith(f"publicar(ENT-0001): {len(aprovados)} requisitos ({rid}")
    assert ws.historico()[0].autor == "Carla Aprovadora"

    de_novo = estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")

    assert (de_novo.requisitos, de_novo.itens, de_novo.paginas) == (pub.requisitos, pub.itens, pub.paginas)
    assert ws.ler_requisito(rid) == publicado and ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert len(estudio.auditoria(projeto.id).consultar(acao="entrevista.publicar")) == 2


def test_quem_participou_nao_aceita_nem_com_papel_de_admin(estudio, ana, area):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    aprovador_que_respondeu = Usuario(login="bruno", nome="Bruno", papeis=frozenset({Papel.APROVADOR}))
    admin_que_criou = Usuario(login="ana", nome="Ana", papeis=frozenset({Papel.ADMIN}))
    for quem in (aprovador_que_respondeu, admin_que_criou):
        with pytest.raises(ParticipouDaEntrevista, match="quem participou da entrevista não pode aceitá-la"):
            estudio.aceitar(quem, projeto.id, ent.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")

    admin = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
    assert estudio.aceitar(admin, projeto.id, ent.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA


ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def test_rejeitar_travado_so_com_o_desfecho_confirmado_esperando_o_aceite(estudio, ana, area):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    rid = next(
        r.id for r in estudio.requisitos_da_entrevista(ws, ent) if r.status is StatusRequisito.RASCUNHO
    )
    antes = len(estudio.auditoria(projeto.id).consultar(acao="requisito.transicionar"))

    with pytest.raises(
        TransicaoInvalida, match="entendimento confirmado: o desfecho confirmado não muda até o aceite"
    ):
        estudio.transicionar_requisito(area, projeto.id, rid, "rejeitar")

    assert ws.ler_requisito(rid).status is StatusRequisito.RASCUNHO
    assert ws.historico()[0].mensagem.startswith("confirmar("), "nada gravado"
    assert len(estudio.auditoria(projeto.id).consultar(acao="requisito.transicionar")) == antes
    estudio.reabrir_questionamento(area, projeto.id, ent.id)
    assert (
        estudio.transicionar_requisito(area, projeto.id, rid, "rejeitar").status is StatusRequisito.REJEITADO
    )


def test_rejeitar_livre_com_a_dona_de_novo_em_transcricoes_carregadas(estudio, ana, area):
    projeto = estudio.criar_projeto(ana, nome="Recarga", descricao="x", segmento="PJ", produtos=["giro"])
    ws = estudio.workspace(projeto.id)
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Recarga",
        area="Crédito PJ",
        entrevistados=["Área"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    )
    conteudo = (SAMPLES / CASOS[0][0]).read_bytes()
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("b.txt", conteudo)])
    ent = ws.ler_entrevista(ent.id)
    assert ent.status is StatusEntrevista.TRANSCRICOES_CARREGADAS
    rid = estudio.requisitos_da_entrevista(ws, ent)[0].id

    assert estudio.rejeicao_travada(ws, ws.ler_requisito(rid)) is None
    assert (
        estudio.transicionar_requisito(area, projeto.id, rid, "rejeitar").status is StatusRequisito.REJEITADO
    )


def test_rejeitar_livre_com_a_dona_aceita(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    estudio.aceitar(aprovador, projeto.id, ent.id)
    aprovado = next(
        r for r in estudio.requisitos_da_entrevista(ws, ent) if r.status is StatusRequisito.APROVADO
    )
    novo = aprovado.model_copy(update={"id": ws.proximo_id("RF"), "status": StatusRequisito.RASCUNHO})
    with ajuste(ws, ana, "teste: rascunho novo da entrevista aceita") as w:
        w.salvar_requisito(novo)

    assert estudio.rejeicao_travada(ws, novo) is None
    assert (
        estudio.transicionar_requisito(area, projeto.id, novo.id, "rejeitar").status
        is StatusRequisito.REJEITADO
    )


def test_quem_confirmou_continua_participante_depois_de_outra_confirmacao(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    estudio.reabrir_questionamento(area, projeto.id, ent.id)
    estudio.confirmar_entendimento(ADMIN, projeto.id, ent.id)
    estudio.reabrir_questionamento(area, projeto.id, ent.id)
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    with pytest.raises(ParticipouDaEntrevista, match="admin participou de ENT-0001"):
        estudio.aceitar(ADMIN, projeto.id, ent.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO

    assert estudio.aceitar(aprovador, projeto.id, ent.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA


def test_admin_que_rejeitou_requisito_da_entrevista_nao_aceita(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    rid = estudio.requisitos_da_entrevista(ws, ent)[0].id
    estudio.reabrir_questionamento(area, projeto.id, ent.id)

    estudio.transicionar_requisito(ADMIN, projeto.id, rid, "rejeitar")
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    evento = estudio.auditoria(projeto.id).consultar(acao="requisito.transicionar")[-1]
    assert (evento.usuario, evento.entrevista_id, evento.alvo) == ("admin", ent.id, rid)
    with pytest.raises(ParticipouDaEntrevista, match="admin participou de ENT-0001"):
        estudio.aceitar(ADMIN, projeto.id, ent.id)
    assert rid not in estudio.aceitar(aprovador, projeto.id, ent.id).aprovados


MOTIVO = "Faltou o limite por rating do sócio 836.159.274-19.\nSem isso a engenharia não estima o motor de crédito."


def test_devolver_abre_pergunta_para_a_area_e_volta_ao_questionamento(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    rodada_antes = max(p.rodada or 0 for p in ws.listar_perguntas(ent.id))
    afeta = [r.id for r in estudio.requisitos_da_entrevista(ws, ent) if r.status is StatusRequisito.RASCUNHO][
        :2
    ]
    esperado = ws.proximo_id("PRG")
    chamadas = len(estudio.llm.chamadas)

    p = estudio.devolver(aprovador, projeto.id, ent.id, MOTIVO, afeta)

    assert ws.ler_pergunta(p.id) == p and p.id == esperado
    assert (p.status, p.natureza, p.rodada, p.depende_de, p.afeta) == (
        StatusPergunta.ABERTA,
        NaturezaPergunta.DECISAO,
        rodada_antes + 1,
        [],
        afeta,
    )
    assert p.titulo == "Devolução da engenharia: Faltou o limite por rating do sócio [CPF]?"
    assert "836.159.274-19" not in p.corpo and "Carla Aprovadora (`carla`)" in p.corpo
    assert "> Sem isso a engenharia não estima o motor de crédito." in p.corpo
    assert p.recomendacao == "Ajustar os itens conforme o motivo da devolução."
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_QUESTIONAMENTO
    assert fronteira(ws.listar_perguntas(ent.id)) == [p]
    assert len(estudio.llm.chamadas) == chamadas, "devolver não chama o LLM"
    commit = ws.historico()[0]
    assert commit.mensagem == f"devolver({ent.id}): {p.id} para a área na rodada {p.rodada}"
    assert commit.autor == "Carla Aprovadora"
    for caminho in (
        f"perguntas/{p.id}.yaml",
        f"entrevistas/{ent.id}/entrevista.yaml",
        f"questionarios/{ent.id}-rodada-{p.rodada:02d}.md",
        "auditoria/eventos.jsonl",
    ):
        assert ws.historico(caminho)[0] == commit, caminho
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.devolver")
    assert (evento.usuario, evento.entrevista_id) == ("carla", ent.id)
    assert evento.detalhes == {
        "de": "entendimento_confirmado",
        "para": "em_questionamento",
        "motivo": MOTIVO.replace("836.159.274-19", "[CPF]"),
        "pergunta": p.id,
        "afeta": afeta,
        "rodada": p.rodada,
    }
    assert ent.id not in estudio.onde_participou(ws, ws.ler_entrevista(ent.id), "carla")


def test_aprovador_que_devolveu_aceita_depois_que_a_area_responde_e_confirma(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    p = estudio.devolver(aprovador, projeto.id, ent.id, "Detalhar o critério de renovação.")
    with pytest.raises(ConfirmacaoBloqueada, match=f"{p.id} aberta"):
        estudio.confirmar_entendimento(area, projeto.id, ent.id)

    assert estudio.responder_perguntas(area, projeto.id, ent.id, {p.id: "sim"}) is None
    decisao = ws.ler_decisao(ws.ler_pergunta(p.id).decisao_id)
    assert decisao.decisao == "Ajustar os itens conforme o motivo da devolução."
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    assert f"| {decisao.id} | {p.id}: {p.titulo} |" in ws.ler_desfecho(ent.id)
    assert estudio.aceitar(aprovador, projeto.id, ent.id)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA


def test_resposta_a_devolucao_sem_item_afetado_nao_chama_o_llm(estudio, ana, area, aprovador):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    p = estudio.devolver(aprovador, projeto.id, ent.id, "Detalhar o critério de renovação.")
    chamadas = len(estudio.llm.chamadas)

    estudio.responder_perguntas(area, projeto.id, ent.id, {p.id: "sim"})

    assert estudio.llm.chamadas[chamadas:] == []
    assert ws.ler_pergunta(p.id).status is StatusPergunta.RESPONDIDA


def test_resposta_livre_a_devolucao_sem_item_afetado_grava_o_termo_no_glossario(
    estudio, ana, area, aprovador
):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    p = estudio.devolver(aprovador, projeto.id, ent.id, "Detalhar o critério de renovação.")

    estudio.responder_perguntas(area, projeto.id, ent.id, {p.id: "A alçada do gerente é de até R$ 50 mil."})

    decisao = ws.ler_pergunta(p.id).decisao_id
    assert ("alçada", decisao) in [(t.termo, t.fonte) for t in ws.ler_glossario()]


def test_area_nao_devolve(estudio, ana, area):
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    head = ws.head()

    with pytest.raises(TransicaoInvalida, match="não podem disparar 'devolver'"):
        estudio.devolver(area, projeto.id, ent.id, "Quero rever.")

    assert ws.head() == head and ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO


def test_devolver_recusa_requisito_de_outra_entrevista_e_motivo_vazio(estudio, ana, area, aprovador):
    projeto = estudio.criar_projeto(
        ana, nome="Duas", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)
    e1 = _confirmada(estudio, ana, area, projeto.id, CASOS[0][0])
    e2 = _confirmada(estudio, ana, area, projeto.id, CASOS[1][0])
    da_1 = estudio.requisitos_da_entrevista(ws, e1)[0].id
    da_2 = estudio.requisitos_da_entrevista(ws, e2)[0].id
    head = ws.head()

    with pytest.raises(ValueError, match=f"requisitos fora da entrevista {e1.id}: {da_2}"):
        estudio.devolver(aprovador, projeto.id, e1.id, "Motivo.", [da_1, da_2])
    with pytest.raises(ValueError, match="informe o motivo da devolução"):
        estudio.devolver(aprovador, projeto.id, e1.id, "  \n ", [da_1])

    assert ws.head() == head and ws.ler_entrevista(e1.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO


def _respondida(estudio, ana, area, projeto_id, arquivo):
    """Entrevista em questionamento com todas as perguntas respondidas: só os requisitos podem bloquear."""
    ent = estudio.criar_entrevista(
        ana,
        projeto_id,
        titulo=arquivo,
        area="Área",
        entrevistados=["A"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-20",
    )
    estudio.carregar_transcricoes(
        ana, projeto_id, ent.id, [Arquivo(arquivo, (SAMPLES / arquivo).read_bytes())]
    )
    estudio.analisar_entrevista(ana, projeto_id, ent.id)
    rodada = estudio.iniciar_questionamento(ana, projeto_id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(
            area, projeto_id, ent.id, {p.id: "sim" for p in rodada.perguntas}
        )
    return ent


def _confirmada(estudio, ana, area, projeto_id, arquivo):
    ent = _respondida(estudio, ana, area, projeto_id, arquivo)
    rejeitar_conflitos(estudio, area, projeto_id, ent.id)
    return estudio.confirmar_entendimento(area, projeto_id, ent.id)


def test_confirmar_grava_o_desfecho_no_commit_e_o_sha_no_evento(estudio, ana, area):
    projeto = estudio.criar_projeto(
        ana, nome="Desfecho", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)
    ent = _respondida(estudio, ana, area, projeto.id, CASOS[0][0])
    (conflitante,) = rejeitar_conflitos(estudio, area, projeto.id, ent.id)
    previa = estudio.desfecho(ws, ws.ler_entrevista(ent.id))

    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    caminho = f"entrevistas/{ent.id}/desfecho.md"
    assert ws.ler_desfecho(ent.id) == previa, "a confirmação grava o que a tela mostrou"
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.confirmar")
    assert evento.detalhes["desfecho_sha256"] == hashlib.sha256((ws.dir / caminho).read_bytes()).hexdigest()
    commit = ws.historico()[0]
    assert commit.mensagem.startswith("confirmar(") and ws.historico(caminho)[0] == commit
    assert f"| [desfecho.md]({caminho}) |" in ws.ler_texto("AGENTS.md")
    assert f"| {conflitante} | Funcional |" in previa.split("### Rejeitados", 1)[1]
    assert "| PRG-0001: Existe política vigente" in previa and "| https://wiki/pol |" in previa
    for d in ws.listar_decisoes():
        assert f"| {d.id} | {d.pergunta_id}: {d.titulo} | {d.decisao} |" in previa

    estudio.reabrir_questionamento(area, projeto.id, ent.id)
    outro = next(
        r.id
        for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent.id))
        if r.status is StatusRequisito.RASCUNHO
    )
    estudio.transicionar_requisito(area, projeto.id, outro, "rejeitar")
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    regravado = ws.ler_desfecho(ent.id)
    assert regravado != previa and f"| {outro} |" in regravado.split("### Rejeitados", 1)[1]
    segundo = estudio.auditoria(projeto.id).consultar(acao="entrevista.confirmar")[-1]
    assert segundo.detalhes["desfecho_sha256"] == hashlib.sha256(regravado.encode()).hexdigest()


def test_confirmacao_recusa_desfecho_diferente_do_que_a_tela_mostrou(estudio, ana, area):
    projeto = estudio.criar_projeto(
        ana, nome="Tela velha", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)
    ent = _respondida(estudio, ana, area, projeto.id, CASOS[0][0])
    rejeitar_conflitos(estudio, area, projeto.id, ent.id)
    visto = sha256(estudio.desfecho(ws, ws.ler_entrevista(ent.id)))
    alvo = next(r for r in estudio.requisitos_da_entrevista(ws, ent) if r.status is StatusRequisito.RASCUNHO)
    with ajuste(ws, ana, "teste: requisito muda com a tela de confirmação aberta") as w:
        w.salvar_requisito(alvo.model_copy(update={"descricao": "Descrição que a área não leu."}))

    with pytest.raises(DesfechoDesatualizado, match="Recarregue a tela"):
        estudio.confirmar_entendimento(area, projeto.id, ent.id, visto)

    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_QUESTIONAMENTO
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.confirmar")
    atual = sha256(estudio.desfecho(ws, ws.ler_entrevista(ent.id)))
    assert estudio.confirmar_entendimento(area, projeto.id, ent.id, atual).status is (
        StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    )


def test_confirmacao_bloqueada_por_conflito_e_por_funcional_sem_criterio(estudio, ana, area):
    projeto = estudio.criar_projeto(
        ana, nome="Portão", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)
    ent = _respondida(estudio, ana, area, projeto.id, CASOS[0][0])
    sem_criterio = next(
        r
        for r in estudio.requisitos_da_entrevista(ws, ent)
        if r.tipo is TipoRequisito.FUNCIONAL and not r.conflitos
    )
    with ajuste(ws, ana, "teste: funcional sem critério") as w:
        w.salvar_requisito(sem_criterio.model_copy(update={"criterios_aceite": []}))

    with pytest.raises(ConfirmacaoBloqueada) as recusa:
        estudio.confirmar_entendimento(area, projeto.id, ent.id)

    assert recusa.value.bloqueios == [ConflitoAberto("RF-0002", "RF-0009"), SemCriterio(sem_criterio.id)]
    assert str(recusa.value) == (
        f"{ent.id}: RF-0002 em conflito com RF-0009; {sem_criterio.id} funcional sem critério de aceite"
    )
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_QUESTIONAMENTO
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.confirmar")

    for rid in ("RF-0009", sem_criterio.id):
        estudio.transicionar_requisito(area, projeto.id, rid, "rejeitar")

    assert estudio.bloqueios(ws, ent) == []
    confirmada = estudio.confirmar_entendimento(area, projeto.id, ent.id)
    assert confirmada.status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO


def _adotados(ws, entrevista) -> set[str]:
    perguntas = {p.id for p in ws.listar_perguntas(entrevista.id)}
    decisoes = {d.id for d in ws.listar_decisoes() if d.pergunta_id in perguntas}
    return {r.id for r in ws.listar_requisitos() if not r.fontes and decisoes & set(r.decisoes)}


def test_aceite_e_publicacao_valem_so_para_os_requisitos_da_entrevista_dona(estudio, ana, area, aprovador):
    projeto = estudio.criar_projeto(
        ana, nome="Duas", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)
    e1 = _confirmada(estudio, ana, area, projeto.id, CASOS[0][0])
    e2 = ws.ler_entrevista(_respondida(estudio, ana, area, projeto.id, CASOS[1][0]).id)
    da_1 = [r for r in ws.listar_requisitos() if r.fontes and r.fontes[0].transcricao_id in e1.transcricoes]
    da_2 = [r for r in ws.listar_requisitos() if r.fontes and r.fontes[0].transcricao_id in e2.transcricoes]
    dec_1 = next(d for d in ws.listar_decisoes() if ws.ler_pergunta(d.pergunta_id).entrevista_id == e1.id)
    com_decisao_da_1, dividido, dividido_rejeitado = da_2[:3]
    with ajuste(ws, ana, "teste: decisão da ENT-1 na ENT-2 e fontes nas duas") as w:
        w.salvar_requisito(
            com_decisao_da_1.model_copy(update={"decisoes": [*com_decisao_da_1.decisoes, dec_1.id]})
        )
        for r in (dividido, dividido_rejeitado):
            w.salvar_requisito(r.model_copy(update={"fontes": [*r.fontes, da_1[0].fontes[0]]}))
    rejeitar_conflitos(estudio, area, projeto.id, e2.id)
    e2 = estudio.confirmar_entendimento(area, projeto.id, e2.id)
    e1 = ws.ler_entrevista(e1.id)
    assert estudio.desfecho_do_aceite(ws, e1).divergencias == [], (
        "a análise da ENT-2 regravou a fonte de termos do glossário, que é do projeto: o aceite da ENT-1 segue livre"
    )

    donos_1 = {r.id for r in estudio.requisitos_da_entrevista(ws, e1)}
    donos_2 = {r.id for r in estudio.requisitos_da_entrevista(ws, e2)}

    assert donos_1 == {r.id for r in da_1} | _adotados(ws, e1), (
        "a decisão da ENT-1 não traz o requisito da ENT-2"
    )
    assert donos_2 == {r.id for r in da_2[3:]} | {com_decisao_da_1.id} | _adotados(ws, e2), (
        "fontes nas duas: sem dona"
    )
    estudio.transicionar_requisito(ana, projeto.id, dividido_rejeitado.id, "rejeitar")
    evento = estudio.auditoria(projeto.id).consultar(acao="requisito.transicionar")[-1]
    assert evento.entrevista_id is None

    for ent, donos in ((e1, donos_1), (e2, donos_2)):
        rascunhos = {i for i in donos if ws.ler_requisito(i).status is StatusRequisito.RASCUNHO}
        aprovados = estudio.aceitar(aprovador, projeto.id, ent.id).aprovados
        assert set(aprovados) == rascunhos
        evento = estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar", entrevista_id=ent.id)[-1]
        assert (evento.detalhes["aprovados"], evento.detalhes["sem_dona"]) == (aprovados, [dividido.id])
        assert (
            set(estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED").requisitos)
            == rascunhos
        )
    assert ws.ler_requisito(dividido.id).status is StatusRequisito.RASCUNHO, "sem dona, nenhum aceite aprova"


@pytest.mark.parametrize("so_fez", ["analisar", "iniciar"])
def test_admin_que_so_analisou_ou_iniciou_o_questionamento_nao_aceita(estudio, ana, area, so_fez):
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="x", segmento="PJ", produtos=["capital"]
    )
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Renovação",
        area="Crédito PJ",
        entrevistados=["Área"],
        produto="capital",
        segmento="PJ",
        data="2026-11-20",
    )
    conteudo = (SAMPLES / CASOS[0][0]).read_bytes()
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ADMIN if so_fez == "analisar" else ana, projeto.id, ent.id)
    rodada = estudio.iniciar_questionamento(ADMIN if so_fez == "iniciar" else ana, projeto.id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(
            area, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas}
        )
    rejeitar_conflitos(estudio, area, projeto.id, ent.id)
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    with pytest.raises(ParticipouDaEntrevista, match="admin participou de ENT-0001"):
        estudio.aceitar(ADMIN, projeto.id, ent.id)


def test_participantes_da_entrevista():
    def evento(usuario, acao, entrevista_id="ENT-0001"):
        quando = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
        return EventoAuditoria(
            ts=quando, usuario=usuario, acao=acao, entrevista_id=entrevista_id, hash_anterior="0", hash="1"
        )

    eventos = [
        evento("cria", "entrevista.criar"),
        evento("carrega", "transcricao.carregar"),
        evento("analisa", "entrevista.analisar"),
        evento("analisa", "llm.chamada"),
        evento("inicia", "questionamento.iniciar"),
        evento("rascunha", "pergunta.rascunho"),
        evento("responde", "pergunta.responder"),
        evento("altera", "pergunta.alterar"),
        evento("confirma", "entrevista.confirmar"),
        evento("reabre", "entrevista.reabrir"),
        evento("sistema", "pergunta.resolver_fonte"),
        evento("aceita", "entrevista.aceitar"),
        evento("publica", "entrevista.publicar"),
        evento("devolve", "entrevista.devolver"),
        evento("outra", "entrevista.confirmar", "ENT-0002"),
        evento("projeto", "projeto.criar", None),
        evento("transiciona", "requisito.transicionar", None),
    ]

    resultado = participantes(eventos, "ENT-0001")

    assert resultado == {
        "cria",
        "carrega",
        "analisa",
        "inicia",
        "rascunha",
        "responde",
        "altera",
        "confirma",
        "reabre",
    }


@pytest.mark.parametrize(
    ("transcricoes", "decisoes", "dona"),
    [
        (["TRN-0001", "TRN-0001"], ["DEC-0002"], "ENT-0001"),
        (["TRN-0001", "TRN-0002"], [], None),
        (["TRN-9999"], ["DEC-0001"], None),
        (["TRN-0001", "TRN-9999"], [], None),
        ([], ["DEC-0002", "DEC-0003"], "ENT-0002"),
        ([], ["DEC-0001", "DEC-0002"], None),
        ([], ["DEC-9999"], None),
        ([], ["DEC-0002", "DEC-0004"], "ENT-0001"),
        ([], ["DEC-0002", "DEC-0004", "DEC-0005"], None),
    ],
    ids=[
        "fontes de uma entrevista vencem as decisões",
        "fontes em duas entrevistas",
        "fonte de transcrição de nenhuma entrevista",
        "fontes numa entrevista e em nenhuma",
        "sem fontes, decisões de uma entrevista",
        "sem fontes, decisões de duas entrevistas",
        "sem fontes, decisão de nenhuma entrevista",
        "a decisão da pergunta sugerida vence as outras",
        "decisões de perguntas sugeridas em duas entrevistas",
    ],
)
def test_entrevista_dona(transcricoes, decisoes, dona):
    requisito = Requisito(
        id="RF-0001",
        tipo="funcional",
        titulo="Renovar o limite",
        descricao="x",
        segmento="PJ",
        produto="giro",
        ator="gerente",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[
            Fonte(transcricao_id=t, segmento=1, trecho="o gerente renova o limite") for t in transcricoes
        ],
        decisoes=decisoes,
    )
    por_transcricao = {"TRN-0001": "ENT-0001", "TRN-0002": "ENT-0002"}
    por_decisao = {
        "DEC-0001": "ENT-0001",
        "DEC-0002": "ENT-0002",
        "DEC-0003": "ENT-0002",
        "DEC-0004": "ENT-0001",
        "DEC-0005": "ENT-0002",
    }
    por_sugestao = {"DEC-0004": "ENT-0001", "DEC-0005": "ENT-0002"}

    assert entrevista_dona(requisito, por_transcricao, por_decisao, por_sugestao) == dona


def test_entrevistas_ligadas_separa_as_referencias_sem_entrevista():
    requisito = Requisito(
        id="RF-0001",
        tipo="funcional",
        titulo="Renovar o limite",
        descricao="x",
        segmento="PJ",
        produto="giro",
        ator="gerente",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[
            Fonte(transcricao_id=t, segmento=1, trecho="o gerente renova") for t in ("TRN-0001", "TRN-9999")
        ],
    )

    ligadas = entrevistas_ligadas(requisito, {"TRN-0001": "ENT-0001"}, {}, {})

    assert ligadas == Ligacoes(entrevistas=frozenset({"ENT-0001"}), orfas=frozenset({"TRN-9999"}))


def test_papeis_sem_permissao_sao_recusados(estudio, ana, area, aprovador):
    with pytest.raises(AcessoNegado):
        estudio.criar_projeto(aprovador, nome="Proibido", descricao="x", segmento="PF", produtos=[])
    projeto = estudio.criar_projeto(ana, nome="Permitido", descricao="x", segmento="PF", produtos=[])
    with pytest.raises(AcessoNegado):
        estudio.criar_entrevista(
            aprovador,
            projeto.id,
            titulo="t",
            area="a",
            entrevistados=[],
            produto="p",
            segmento="PF",
            data="2026-11-20",
        )
    ent = estudio.criar_entrevista(
        ana,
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


def test_reanalise_substitui_rascunhos_da_entrevista_e_preserva_o_resto(estudio, ana):
    projeto = estudio.criar_projeto(
        ana, nome="Reanálise", descricao="x", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)

    def analisada(arquivo):
        ent = estudio.criar_entrevista(
            ana,
            projeto.id,
            titulo=arquivo,
            area="Área",
            entrevistados=["A"],
            produto="capital de giro",
            segmento="PJ",
            data="2026-11-20",
        )
        conteudo = (SAMPLES / arquivo).read_bytes()
        estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo(arquivo, conteudo)])
        estudio.analisar_entrevista(ana, projeto.id, ent.id)
        return ent

    analisada(CASOS[1][0])
    da_outra = {r.id: r for r in ws.listar_requisitos()}
    diagramas_da_outra = {d.id: d for d in ws.listar_diagramas()}
    ent = analisada(CASOS[0][0])
    primeira = [r for r in ws.listar_requisitos() if r.id not in da_outra]
    rejeitado = estudio.transicionar_requisito(ana, projeto.id, primeira[-1].id, "rejeitar")
    rascunhos = {r.id for r in primeira[:-1]}
    so_de_rascunhos = {
        d.id
        for d in ws.listar_diagramas()
        if d.id not in diagramas_da_outra and set(d.requisitos) <= rascunhos
    }
    assert so_de_rascunhos

    complemento = "Fábio (Crédito PJ): O sistema precisa avisar o gerente cinco dias antes do vencimento."
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("complemento.txt", complemento.encode())])
    estudio.analisar_entrevista(ana, projeto.id, ent.id)

    depois = {r.id: r for r in ws.listar_requisitos()}
    assert all(depois[i] == r for i, r in da_outra.items())
    assert depois[rejeitado.id] == rejeitado
    assert not rascunhos & set(depois)
    novos = Counter(r.titulo for r in depois.values() if r.id not in da_outra and r.id != rejeitado.id)
    assert all(novos[r.titulo] == 1 for r in primeira), "rascunho regenerado aparece uma vez só"
    assert any("cinco dias antes do vencimento" in r.descricao for r in depois.values())
    diagramas = {d.id: d for d in ws.listar_diagramas()}
    assert all(diagramas[i] == d for i, d in diagramas_da_outra.items())
    assert not so_de_rascunhos & set(diagramas)
    assert not any((ws.dir / "processos" / f"{i}.bpmn").exists() for i in so_de_rascunhos)
    assert "; substitui " in ws.historico()[0].mensagem


def test_listar_projetos_le_cada_workspace(estudio, ana):
    assert estudio.listar_projetos() == []
    b = estudio.criar_projeto(ana, nome="Beta", descricao="x", segmento="PF", produtos=[])
    a = estudio.criar_projeto(ana, nome="Alfa", descricao="x", segmento="PJ", produtos=["giro"])
    (estudio.raiz / "workspaces" / "Nao_Slug").mkdir()
    assert estudio.listar_projetos() == [a, b]
