"""Alterar resposta, cascata de impacto, rascunho e retomada, com o LLM fake determinístico.

Árvore dos testes (`depende_de`):

    P1 ─┬─ P2 ─┬─ P3
        │      └─ P5 (também depende de P4)
        └─ P4 ─┘
    P6 (raiz e folha)
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from estudio.connectors import Conectores
from estudio.domain.models import (
    NaturezaPergunta,
    Papel,
    Pergunta,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    UsoLLM,
    Usuario,
    VeredictoImpacto,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import RespostaLLM
from estudio.llm.fake import LLMFake
from estudio.pipeline.impacto import (
    JUSTIFICATIVA_SEM_VEREDICTO,
    Alteracao,
    aplicar_impacto,
    avaliar_impacto,
    descendentes,
)
from estudio.pipeline.questionamento import PerguntaFechada, bloqueios, fronteira, progresso
from estudio.servicos import (
    AcessoNegado,
    Arquivo,
    AvaliacaoInvalida,
    DesfechoDivergente,
    Estudio,
    ParticipouDaEntrevista,
)

from .apoio_auditoria import ajuste
from .conftest import rejeitar_conflitos, renderizar_falso
from .test_servicos import SAMPLES, FonteDocs, Rastreador, WikiFalsa

T0 = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
P1, P2, P3, P4, P5, P6 = (f"PRG-000{i}" for i in range(1, 7))
ARVORE = {P1: [], P2: [P1], P3: [P2], P4: [P1], P5: [P2, P4], P6: []}


class Relogio:
    def __init__(self):
        self.agora = T0

    def __call__(self):
        self.agora += timedelta(seconds=1)
        return self.agora

    def avancar(self, **kw):
        self.agora += timedelta(**kw)


class LLMRoteiro(LLMFake):
    """O fake, com veredictos fixos quando o teste pede: {pergunta: "manter" | "reabrir"} ou saída crua.
    `trocar` reescreve a saída do fake de uma tarefa: {tarefa: função(dados) -> dados}."""

    def __init__(self):
        super().__init__()
        self.veredictos: dict[str, str] | None = None
        self.saida_impacto: dict | None = None
        self.trocar: dict[str, Callable[[dict], dict]] = {}

    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa in self.trocar:
            return RespostaLLM(self.trocar[tarefa](resposta.dados), resposta.uso)
        if tarefa != "avaliar_impacto":
            return resposta
        if self.saida_impacto is not None:
            return RespostaLLM(self.saida_impacto, resposta.uso)
        if self.veredictos is not None:
            dados = {
                "veredictos": [
                    {**v, "acao": self.veredictos[v["pergunta_id"]]}
                    for v in resposta.dados["veredictos"]
                    if v["pergunta_id"] in self.veredictos
                ],
                "novas_perguntas": [],
            }
            return RespostaLLM(dados, resposta.uso)
        return resposta


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def llm():
    return LLMRoteiro()


@pytest.fixture
def estudio(tmp_path, llm, relogio):
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteDocs()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=relogio,
    )


def _arvore(estudio, ana):
    """Entrevista analisada com as perguntas trocadas pela árvore dos testes, já em questionamento."""
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Testes.", segmento="PJ", produtos=["capital de giro"]
    )
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Renovação",
        area="Crédito PJ",
        entrevistados=["Fábio"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-20",
    )
    conteudo = (SAMPLES / "a-capital-giro-pj.txt").read_bytes()
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    ws = estudio.workspace(projeto.id)
    requisitos = [r.id for r in ws.listar_requisitos()]
    with ajuste(ws, ana, "teste: árvore de perguntas") as w:
        for p in w.listar_perguntas(ent.id):
            w.salvar_pergunta(p.model_copy(update={"status": StatusPergunta.DESCARTADA}))
        for n, (pid, deps) in enumerate(ARVORE.items()):
            w.salvar_pergunta(
                Pergunta(
                    id=pid,
                    entrevista_id=ent.id,
                    titulo=f"Qual a regra {pid}?",
                    corpo=f"Contexto de {pid}.",
                    opcoes=["Opção A", "Opção B"],
                    recomendacao=f"Adotar a regra recomendada para {pid}.",
                    natureza="decisao",
                    depende_de=deps,
                    afeta=[requisitos[n]],
                )
            )
    estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    rejeitar_conflitos(estudio, ana, projeto.id, ent.id)
    return projeto.id, ent.id, ws


def _responder_tudo(estudio, usuario, projeto, ent, ws):
    while abertas := fronteira(ws.listar_perguntas(ent)):
        estudio.responder_perguntas(usuario, projeto, ent, {p.id: "sim" for p in abertas})


def _reaceitar(estudio, aprovador, area, projeto, ent, ws):
    """Outra entrevista mudou um requisito desta, já confirmada. O aceite fica bloqueado até a devolução e uma
    nova confirmação da área."""
    with pytest.raises(DesfechoDivergente, match="devolva à área"):
        estudio.aceitar(aprovador, projeto, ent)
    estudio.devolver(aprovador, projeto, ent, "O desfecho mudou depois da confirmação.")
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    return estudio.aceitar(aprovador, projeto, ent)


def _status(ws, ent):
    return {p.id: p.status for p in ws.listar_perguntas(ent) if p.status is not StatusPergunta.DESCARTADA}


def test_rodadas_da_arvore(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    assert {p.id: p.rodada for p in fronteira(ws.listar_perguntas(ent))} == {P1: 1, P6: 1}
    _responder_tudo(estudio, area, projeto, ent, ws)
    rodadas = {p.id: p.rodada for p in ws.listar_perguntas(ent) if p.id in ARVORE}
    assert rodadas == {P1: 1, P6: 1, P2: 2, P4: 2, P3: 3, P5: 3}
    assert all(p.decisao_id for p in ws.listar_perguntas(ent) if p.id in ARVORE)


def test_alterar_folha_nao_reabre_nada_e_substitui_a_decisao(estudio, llm, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    antes = ws.ler_pergunta(P6)

    r = estudio.alterar_resposta(area, projeto, P6, "2", "A área revisou a política.")

    assert r.cascata.reabertas == {} and r.cascata.suspensas == [] and r.rodada is None and not r.novas
    p = ws.ler_pergunta(P6)
    assert (p.status, p.resposta, p.respondida_por) == (StatusPergunta.RESPONDIDA, "Opção B", "bruno")
    (h,) = p.historico
    assert (h.resposta, h.respondida_por, h.decisao_id) == (antes.resposta, "bruno", antes.decisao_id)
    assert h.motivo == "alterada pelo usuário: A área revisou a política." and h.substituida_por == "bruno"
    velha, nova = ws.ler_decisao(antes.decisao_id), ws.ler_decisao(p.decisao_id)
    assert (velha.vigente, nova.vigente, nova.substitui) == (False, True, velha.id)
    assert "substituída" in ws.ler_texto(f"decisoes/{velha.id}.md")
    assert ws.ler_entrevista(ent).status is StatusEntrevista.EM_QUESTIONAMENTO
    assert estudio.bloqueios(ws, ws.ler_entrevista(ent)) == [], "nada a responder: só confirmar de novo"
    assert llm.chamadas.count("avaliar_impacto") == 1


def test_alterar_raiz_reabre_filhos_e_suspende_netos(estudio, llm, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)

    av = estudio.avaliar_alteracao(area, projeto, P1, "Opção B, com exceção para rating A", "Mudou a alçada.")
    assert sorted(av.previsao.reabertas) == [P2, P4]
    assert sorted(av.previsao.suspensas) == [P3, P5] and av.previsao.mantidas == []
    assert _status(ws, ent)[P2] is StatusPergunta.RESPONDIDA, "a avaliação não grava nada"
    chamadas = len(llm.chamadas)

    r = estudio.confirmar_alteracao(area, projeto, av.token)

    assert llm.chamadas[chamadas:].count("avaliar_impacto") == 0, "a confirmação não reavalia"
    status = _status(ws, ent)
    (nova,) = r.novas
    assert status == {
        P1: StatusPergunta.RESPONDIDA,
        P2: StatusPergunta.ABERTA,
        P4: StatusPergunta.ABERTA,
        P3: StatusPergunta.SUSPENSA,
        P5: StatusPergunta.SUSPENSA,
        P6: StatusPergunta.RESPONDIDA,
        nova.id: StatusPergunta.ABERTA,
    }
    p2 = ws.ler_pergunta(P2)
    assert p2.reaberta_por == P1 and p2.resposta is None and p2.decisao_id is None
    assert p2.historico[-1].motivo == f"reaberta por {P1}: depende direto de {P1}, que mudou"
    assert not ws.ler_decisao(p2.historico[-1].decisao_id).vigente, "a decisão da reaberta é revogada"
    p3 = ws.ler_pergunta(P3)
    assert p3.resposta and p3.reaberta_por == P1 and not p3.historico, "suspensa guarda a resposta"
    assert ws.ler_pergunta(nova.id).depende_de == [P1]
    assert r.rodada is not None and {p.id for p in r.rodada.perguntas} == {P2, P4, nova.id}
    assert ws.ler_texto(f"questionarios/{ent}-rodada-{r.rodada.numero:02d}.md")
    perguntas = ws.listar_perguntas(ent)
    assert {p.id for p in fronteira(perguntas)} == {P2, P4, nova.id} and bloqueios(perguntas, [])


@pytest.mark.parametrize(("acao", "esperado"), [("manter", "respondida"), ("reabrir", "aberta")])
def test_responder_o_filho_reavalia_o_neto(estudio, llm, ana, area, acao, esperado):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.alterar_resposta(area, projeto, P1, "2", "Mudou a alçada.")
    resposta_p3 = ws.ler_pergunta(P3).resposta
    llm.veredictos = {P3: acao, P5: "manter"}

    estudio.responder_perguntas(area, projeto, ent, {P2: "1"})

    p2, p3, p5 = (ws.ler_pergunta(p) for p in (P2, P3, P5))
    assert p2.status is StatusPergunta.RESPONDIDA and p2.reaberta_por is None
    nova_dec = ws.ler_decisao(p2.decisao_id)
    assert nova_dec.substitui == p2.historico[-1].decisao_id, "a resposta nova substitui a revogada"
    assert p3.status.value == esperado
    if esperado == "respondida":
        assert p3.resposta == resposta_p3 and p3.reaberta_por is None
    else:
        assert p3.historico[-1].motivo.startswith(f"reaberta por {P2}:")
    assert p5.status is StatusPergunta.SUSPENSA, "P5 ainda espera P4, também reaberta"

    llm.veredictos = {P5: "manter"}
    estudio.responder_perguntas(area, projeto, ent, {P4: "sim"})
    assert ws.ler_pergunta(P5).status is StatusPergunta.RESPONDIDA


def test_alterar_depois_de_aceita_e_publicada_volta_requisito_a_rascunho(estudio, ana, area, aprovador):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    rid = ws.ler_pergunta(P6).afeta[0]
    estudio.aceitar(aprovador, projeto, ent)
    estudio.publicar(aprovador, projeto, ent, chave_rastreador="CRED")
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO

    with pytest.raises(TransicaoInvalida):
        estudio.alterar_resposta(aprovador, projeto, P6, "2", "Aprovador não altera resposta.")
    r = estudio.alterar_resposta(area, projeto, P6, "2", "A área mudou de ideia.")

    req = ws.ler_requisito(rid)
    assert r.revisados == [rid] and req.status is StatusRequisito.RASCUNHO
    assert req.publicacoes, "a revisão mantém os links da publicação anterior"
    assert r.decisao.id in req.decisoes and r.decisao.substitui in req.decisoes
    assert ws.ler_entrevista(ent).status is StatusEntrevista.EM_QUESTIONAMENTO
    (evento,) = estudio.auditoria(projeto).consultar(acao="requisito.revisado")
    assert evento.alvo == rid and evento.detalhes["de"] == "aprovado"


def test_aprovador_que_aceitou_e_publicou_aceita_de_novo_depois_da_alteracao(estudio, ana, area, aprovador):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    estudio.aceitar(aprovador, projeto, ent)
    estudio.publicar(aprovador, projeto, ent, chave_rastreador="CRED")
    estudio.alterar_resposta(area, projeto, P6, "2", "A área mudou de ideia.")
    _responder_tudo(estudio, area, projeto, ent, ws)
    dora = Usuario(login="dora", nome="Dora", papeis=frozenset({Papel.AREA}))
    estudio.confirmar_entendimento(dora, projeto, ent)

    revisado = ws.ler_pergunta(P6).afeta[0]
    assert revisado in estudio.aceitar(aprovador, projeto, ent).aprovados
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ACEITA


def test_alterar_resposta_na_entrevista_aceita_volta_requisito_e_entrevista(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    admin = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
    _responder_tudo(estudio, admin, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    with pytest.raises(ParticipouDaEntrevista):
        estudio.aceitar(admin, projeto, ent)
    carla = Usuario(login="carla", nome="Carla", papeis=frozenset({Papel.APROVADOR}))
    aprovados = estudio.aceitar(carla, projeto, ent).aprovados
    rid = ws.ler_pergunta(P1).afeta[0]
    assert rid in aprovados and ws.ler_entrevista(ent).status is StatusEntrevista.ACEITA

    av = estudio.avaliar_alteracao(ana, projeto, P1, "2", "Alçada nova.")
    assert av.revisar_na_confirmacao == [rid], "a pré-visualização mostra o requisito que perde a aprovação"
    assert av.revisar_na_confirmacao_se_mudar == []
    estudio.confirmar_alteracao(ana, projeto, av.token)

    assert ws.ler_requisito(rid).status is StatusRequisito.RASCUNHO
    assert ws.ler_entrevista(ent).status is StatusEntrevista.EM_QUESTIONAMENTO
    outros = [i for i in aprovados if i != rid]
    assert {ws.ler_requisito(i).status for i in outros} == {StatusRequisito.APROVADO}


def test_aprovado_da_pergunta_reaberta_volta_a_rascunho_quando_ela_e_respondida_de_novo(
    estudio, llm, ana, area, aprovador
):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    estudio.aceitar(aprovador, projeto, ent)
    r1, r2, r4 = (ws.ler_pergunta(p).afeta[0] for p in (P1, P2, P4))
    dec2 = ws.ler_pergunta(P2).decisao_id
    assert dec2 in ws.ler_requisito(r2).decisoes

    av = estudio.avaliar_alteracao(area, projeto, P1, "2", "Mudou a alçada.")
    assert sorted(av.previsao.reabertas) == [P2, P4]
    assert av.revisar_na_confirmacao == [r1] and av.revisar_na_confirmacao_se_mudar == []
    assert av.revisar_quando_reaberta_respondida == [r2, r4]
    estudio.confirmar_alteracao(area, projeto, av.token)

    assert not ws.ler_decisao(dec2).vigente
    assert ws.ler_requisito(r2).status is StatusRequisito.APROVADO, "a confirmação não mexe nele"
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}
    estudio.responder_perguntas(area, projeto, ent, {P2: "1"})

    assert ws.ler_decisao(ws.ler_pergunta(P2).decisao_id).substitui == dec2
    assert ws.ler_requisito(r2).status is StatusRequisito.RASCUNHO, "mesmo sem o LLM mudar o texto"
    assert ws.ler_requisito(r4).status is StatusRequisito.APROVADO, "P4 ainda não foi respondida"


def test_possivel_que_cita_a_decisao_de_uma_reaberta_tambem_volta_quando_ela_e_respondida(
    estudio, llm, ana, area, aprovador
):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    estudio.aceitar(aprovador, projeto, ent)
    r2, r4 = (ws.ler_pergunta(p).afeta[0] for p in (P2, P4))
    with ajuste(ws, ana, "teste: P1 também afeta o requisito de P2") as w:
        p1 = w.ler_pergunta(P1)
        w.salvar_pergunta(p1.model_copy(update={"afeta": [*p1.afeta, r2]}))
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}

    av = estudio.avaliar_alteracao(area, projeto, P1, "2", "Mudou a alçada.")
    assert av.revisar_na_confirmacao_se_mudar == [r2]
    assert av.revisar_quando_reaberta_respondida == [r2, r4]
    estudio.confirmar_alteracao(area, projeto, av.token)
    assert ws.ler_requisito(r2).status is StatusRequisito.APROVADO, "a incorporação não o mudou"
    estudio.responder_perguntas(area, projeto, ent, {P2: "1"})

    assert ws.ler_requisito(r2).status is StatusRequisito.RASCUNHO


def test_aprovado_da_pergunta_suspensa_volta_a_rascunho_se_ela_for_reaberta_e_respondida(
    estudio, llm, ana, area, aprovador
):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    estudio.aceitar(aprovador, projeto, ent)
    r3 = ws.ler_pergunta(P3).afeta[0]
    llm.veredictos = {P2: "reabrir", P3: "manter", P4: "manter", P5: "manter"}

    av = estudio.avaliar_alteracao(area, projeto, P1, "2", "Mudou a alçada.")
    assert P3 in av.previsao.suspensas
    assert r3 not in [
        *av.revisar_na_confirmacao,
        *av.revisar_na_confirmacao_se_mudar,
        *av.revisar_quando_reaberta_respondida,
    ], "a prévia não tem como saber se a suspensa será reaberta"
    estudio.confirmar_alteracao(area, projeto, av.token)
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}
    llm.veredictos = {P3: "reabrir", P5: "manter"}
    estudio.responder_perguntas(area, projeto, ent, {P2: "1"})
    assert ws.ler_pergunta(P3).status is StatusPergunta.ABERTA
    assert ws.ler_requisito(r3).status is StatusRequisito.APROVADO
    estudio.responder_perguntas(area, projeto, ent, {P3: "1"})

    assert ws.ler_requisito(r3).status is StatusRequisito.RASCUNHO


def _afeta_tambem_um_diagrama(ws, ana, pid):
    with ajuste(ws, ana, "teste: a pergunta afeta também um diagrama") as w:
        p = w.ler_pergunta(pid)
        w.salvar_pergunta(p.model_copy(update={"afeta": [*p.afeta, ws.listar_diagramas()[0].id]}))


def test_alterar_resposta_de_pergunta_que_afeta_diagrama(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _afeta_tambem_um_diagrama(ws, ana, P6)
    _responder_tudo(estudio, area, projeto, ent, ws)

    estudio.alterar_resposta(area, projeto, P6, "2", "A área mudou de ideia.")

    assert ws.ler_pergunta(P6).resposta == "Opção B"


def test_reaberta_que_afeta_diagrama_e_respondida_de_novo(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _afeta_tambem_um_diagrama(ws, ana, P2)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.alterar_resposta(area, projeto, P1, "2", "A área mudou de ideia.")
    assert ws.ler_pergunta(P2).status is StatusPergunta.ABERTA

    estudio.responder_perguntas(area, projeto, ent, {P2: "1"})

    assert ws.ler_pergunta(P2).status is StatusPergunta.RESPONDIDA


def _ent2(estudio, ana, projeto):
    """Segunda entrevista do projeto, com transcrição carregada e ainda não analisada."""
    ent2 = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Complemento",
        area="Crédito PJ",
        entrevistados=["Gil"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-21",
    ).id
    conteudo = (SAMPLES / "a-capital-giro-pj.txt").read_bytes()
    estudio.carregar_transcricoes(ana, projeto, ent2, [Arquivo("complemento.txt", conteudo)])
    return ent2


def _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador):
    """ENT-1 aceita e ENT-2 em questionamento com uma só pergunta, nunca respondida, que afeta um requisito
    aprovado da ENT-1."""
    projeto, ent1, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent1, ws)
    estudio.confirmar_entendimento(area, projeto, ent1)
    estudio.aceitar(aprovador, projeto, ent1)
    rid = ws.ler_pergunta(P6).afeta[0]
    ent2 = _ent2(estudio, ana, projeto)
    estudio.analisar_entrevista(ana, projeto, ent2)
    sobre_rid, *resto = ws.listar_perguntas(ent2)
    with ajuste(ws, ana, "teste: pergunta da ENT-2 sobre requisito da ENT-1") as w:
        for p in resto:
            w.salvar_pergunta(p.model_copy(update={"status": StatusPergunta.DESCARTADA}))
        w.salvar_pergunta(
            sobre_rid.model_copy(
                update={
                    "natureza": NaturezaPergunta.DECISAO,
                    "opcoes": ["Opção A", "Opção B"],
                    "depende_de": [],
                    "afeta": [rid],
                }
            )
        )
    estudio.iniciar_questionamento(ana, projeto, ent2)
    return projeto, ent1, ent2, sobre_rid.id, rid, ws


def test_primeira_resposta_que_muda_requisito_aprovado_devolve_a_dona_aceita(estudio, ana, area, aprovador):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    assert not ws.ler_pergunta(sobre_rid).historico

    _responder_tudo(estudio, area, projeto, ent2, ws)

    decisao = ws.ler_pergunta(sobre_rid).decisao_id
    req = ws.ler_requisito(rid)
    assert decisao in req.decisoes and req.status is StatusRequisito.RASCUNHO
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    (revisado,) = estudio.auditoria(projeto).consultar(acao="requisito.revisado")
    assert (revisado.alvo, revisado.detalhes["decisao_id"]) == (rid, decisao)
    (evento,) = estudio.auditoria(projeto).consultar(acao="entrevista.requisito_revisado")
    assert evento.detalhes == {
        "de": "aceita",
        "para": "entendimento_confirmado",
        "requisitos": [rid],
        "origem": ent2,
    }


def _omite(dados):
    return {**dados, "requisitos": []}


def _devolve_sem_mudar(dados):
    return {
        **dados,
        "requisitos": [
            {**r, "descricao": r["descricao"].rsplit("\n\nDecisão ", 1)[0]} for r in dados["requisitos"]
        ],
    }


@pytest.mark.parametrize("incorporacao", [_omite, _devolve_sem_mudar])
def test_resposta_que_nao_muda_requisito_aprovado_o_mantem_aprovado(
    estudio, llm, ana, area, aprovador, incorporacao
):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    aprovado = ws.ler_requisito(rid)
    llm.trocar["incorporar_resposta"] = incorporacao

    _responder_tudo(estudio, area, projeto, ent2, ws)
    assert ws.ler_requisito(rid) == aprovado
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA
    resposta = estudio.auditoria(projeto).consultar(acao="pergunta.responder")[-1]
    assert resposta.detalhes["itens_alterados"] == []
    av = estudio.avaliar_alteracao(area, projeto, sobre_rid, "2", "A área mudou de ideia.")
    assert av.revisar_na_confirmacao == [], "só volta se a incorporação o mudar"
    assert av.revisar_na_confirmacao_se_mudar == [rid]
    estudio.confirmar_alteracao(area, projeto, av.token)

    assert ws.ler_requisito(rid) == aprovado
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA
    assert not estudio.auditoria(projeto).consultar(acao="requisito.revisado")


def test_alteracao_revisa_aprovado_que_cita_a_decisao_substituida_mesmo_sem_o_llm_devolver(
    estudio, llm, ana, area, aprovador
):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    _responder_tudo(estudio, area, projeto, ent2, ws)
    assert _reaceitar(estudio, aprovador, area, projeto, ent1, ws).aprovados == [rid]
    aprovado = ws.ler_requisito(rid)
    assert ws.ler_pergunta(sobre_rid).decisao_id in aprovado.decisoes
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}

    av = estudio.avaliar_alteracao(area, projeto, sobre_rid, "2", "A área mudou de ideia.")
    assert av.revisar_na_confirmacao == [rid], "a prévia mostra o requisito que cita a decisão substituída"
    assert av.revisar_na_confirmacao_se_mudar == [] and av.revisar_quando_reaberta_respondida == []
    estudio.confirmar_alteracao(area, projeto, av.token)

    assert ws.ler_requisito(rid).status is StatusRequisito.RASCUNHO
    assert ws.ler_requisito(rid) == aprovado.model_copy(update={"status": StatusRequisito.RASCUNHO})
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    revisado = estudio.auditoria(projeto).consultar(acao="requisito.revisado")[-1]
    assert (revisado.alvo, revisado.detalhes["decisao_id"]) == (rid, ws.ler_pergunta(sobre_rid).decisao_id)


def test_analise_descarta_requisito_sustentado_so_por_decisao_de_outra_entrevista(estudio, llm, ana, area):
    projeto, ent1, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent1, ws)
    decisao_da_ent1 = ws.ler_pergunta(P6).decisao_id
    antes = {r.id for r in ws.listar_requisitos()}
    ent2 = _ent2(estudio, ana, projeto)
    titulo = "Exigência sustentada só pela decisão da ENT-1"

    def com_requisito_da_ent1(dados):
        base = next(r for r in dados["requisitos"] if r["tipo"] == "funcional")
        extra = {
            **base,
            "id": "RF-0999",
            "titulo": titulo,
            "descricao": "Nada na transcrição da ENT-2 sustenta esta exigência.",
            "fontes": [],
            "decisoes": [decisao_da_ent1],
        }
        return {**dados, "requisitos": [*dados["requisitos"], extra]}

    llm.trocar["requisitos"] = com_requisito_da_ent1

    analise = estudio.analisar_entrevista(ana, projeto, ent2)

    novos = {r.id for r in ws.listar_requisitos()} - antes
    assert novos == {r.id for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent2))}
    assert titulo not in {r.titulo for r in ws.listar_requisitos()}
    assert f"{titulo}: nenhum trecho citado" in analise.relatorio_md


def test_decisao_de_outra_entrevista_devolve_a_dona_aceita_ao_entendimento_confirmado(
    estudio, ana, area, aprovador
):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    _responder_tudo(estudio, area, projeto, ent2, ws)
    assert _reaceitar(estudio, aprovador, area, projeto, ent1, ws).aprovados == [rid], (
        "a primeira resposta já pediu um novo aceite"
    )
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO
    dora = Usuario(login="dora", nome="Dora", papeis=frozenset({Papel.AREA}))

    estudio.alterar_resposta(dora, projeto, sobre_rid, "2", "A área mudou de ideia.")

    assert ws.ler_requisito(rid).status is StatusRequisito.RASCUNHO
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert ws.ler_entrevista(ent2).status is StatusEntrevista.EM_QUESTIONAMENTO
    ultimo = ws.historico()[0]
    assert ultimo.mensagem.startswith(f"alterar({sobre_rid})")
    assert ws.historico(f"entrevistas/{ent1}/entrevista.yaml")[0] == ultimo, "no mesmo commit da alteração"
    evento = estudio.auditoria(projeto).consultar(acao="entrevista.requisito_revisado")[-1]
    assert (evento.usuario, evento.entrevista_id, evento.alvo) == ("dora", ent1, ent1)
    assert evento.detalhes == {
        "de": "aceita",
        "para": "entendimento_confirmado",
        "requisitos": [rid],
        "origem": ent2,
    }
    assert ent1 in estudio.onde_participou(ws, ws.ler_entrevista(ent1), "dora")

    assert _reaceitar(estudio, aprovador, area, projeto, ent1, ws).aprovados == [rid], (
        "a área da ENT-1 não viu o requisito que a decisão da ENT-2 mudou"
    )
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA


def test_descendente_sem_veredicto_reabre_e_veredicto_estranho_e_ignorado(estudio, llm, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    llm.saida_impacto = {
        "veredictos": [
            {"pergunta_id": P2, "acao": "manter", "justificativa": "vale com a nova"},
            {"pergunta_id": P3, "acao": "manter", "justificativa": "vale com a nova"},
            {"pergunta_id": P5, "acao": "manter", "justificativa": "vale com a nova"},
            {"pergunta_id": P6, "acao": "reabrir", "justificativa": "fora do conjunto"},
            {"pergunta_id": "PRG-0099", "acao": "reabrir", "justificativa": "não existe"},
        ],
        "novas_perguntas": [],
    }

    av = estudio.avaliar_alteracao(area, projeto, P1, "2", "Alçada nova.")

    assert av.impacto.sem_veredicto == [P4] and av.impacto.ignorados == [P6, "PRG-0099"]
    assert av.previsao.reabertas == {P4: JUSTIFICATIVA_SEM_VEREDICTO}
    assert av.previsao.mantidas == [P2, P3] and av.previsao.suspensas == [P5]
    estudio.confirmar_alteracao(area, projeto, av.token)
    assert _status(ws, ent)[P6] is StatusPergunta.RESPONDIDA


def test_confirmacao_recusa_token_vencido_de_outro_ou_de_arvore_que_mudou(estudio, relogio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)

    av = estudio.avaliar_alteracao(area, projeto, P6, "2", "Motivo.")
    with pytest.raises(AcessoNegado):
        estudio.confirmar_alteracao(ana, projeto, av.token)
    with pytest.raises(AvaliacaoInvalida):
        estudio.confirmar_alteracao(area, projeto, "token-inventado")
    relogio.avancar(minutes=31)
    with pytest.raises(AvaliacaoInvalida, match="vencida"):
        estudio.confirmar_alteracao(area, projeto, av.token)

    av = estudio.avaliar_alteracao(area, projeto, P6, "2", "Motivo.")
    estudio.alterar_resposta(ana, projeto, P1, "2", "Outra pessoa alterou antes.")
    with pytest.raises(AvaliacaoInvalida, match="mudaram"):
        estudio.confirmar_alteracao(area, projeto, av.token)
    assert len(ws.ler_pergunta(P6).historico) == 0

    av = estudio.avaliar_alteracao(area, projeto, P6, "2", "Motivo.")
    estudio.confirmar_alteracao(area, projeto, av.token)
    with pytest.raises(AvaliacaoInvalida):
        estudio.confirmar_alteracao(area, projeto, av.token)


def test_confirmacao_recusa_previa_feita_antes_do_aceite(estudio, ana, area, aprovador):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    r6 = ws.ler_pergunta(P6).afeta[0]
    av = estudio.avaliar_alteracao(area, projeto, P6, "2", "Mudou.")
    assert av.revisar_na_confirmacao == av.revisar_na_confirmacao_se_mudar == []
    estudio.aceitar(aprovador, projeto, ent)

    with pytest.raises(AvaliacaoInvalida, match="mudaram depois da avaliação"):
        estudio.confirmar_alteracao(area, projeto, av.token)
    assert ws.ler_requisito(r6).status is StatusRequisito.APROVADO
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ACEITA
    assert len(ws.ler_pergunta(P6).historico) == 0


@pytest.mark.parametrize("muda", ["requisito", "entrevista"])
def test_confirmacao_recusa_previa_se_muda_o_status_de_requisito_ou_da_entrevista(estudio, ana, area, muda):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    av = estudio.avaliar_alteracao(area, projeto, P6, "2", "Mudou.")
    with ajuste(ws, ana, f"teste: muda o status do {muda}") as w:
        if muda == "requisito":
            r = w.ler_requisito(w.ler_pergunta(P1).afeta[0])
            w.salvar_requisito(r.model_copy(update={"status": StatusRequisito.REJEITADO}))
        else:
            e = w.ler_entrevista(ent)
            w.salvar_entrevista(e.model_copy(update={"status": StatusEntrevista.ENTENDIMENTO_CONFIRMADO}))

    with pytest.raises(AvaliacaoInvalida, match="mudaram depois da avaliação"):
        estudio.confirmar_alteracao(area, projeto, av.token)
    assert len(ws.ler_pergunta(P6).historico) == 0


def test_alteracao_recusa_pergunta_sem_resposta_resposta_igual_e_motivo_vazio(estudio, ana, area):
    projeto, ent, _ws = _arvore(estudio, ana)
    with pytest.raises(ValueError, match="não tem resposta vigente"):
        estudio.alterar_resposta(area, projeto, P1, "2", "Motivo.")
    estudio.responder_perguntas(area, projeto, ent, {P1: "1"})
    with pytest.raises(ValueError, match="igual à vigente"):
        estudio.alterar_resposta(area, projeto, P1, "1", "Motivo.")
    with pytest.raises(ValueError, match="motivo"):
        estudio.alterar_resposta(area, projeto, P1, "2", "   ")


def test_pergunta_resolvida_por_fonte_alterada_vira_decisao_humana(estudio, ana, area):
    projeto, _ent, ws = _arvore(estudio, ana)
    with ajuste(ws, ana, "teste: fato resolvido") as w:
        p = w.ler_pergunta(P6)
        w.salvar_pergunta(
            p.model_copy(
                update={
                    "natureza": NaturezaPergunta.FATO,
                    "status": StatusPergunta.RESOLVIDA_POR_FONTE,
                    "resposta": "A política vigente está no manual.",
                    "respondida_por": "sistema",
                    "respondida_em": T0,
                    "evidencia": "https://wiki/pol",
                }
            )
        )
    r = estudio.alterar_resposta(area, projeto, P6, "A política mudou em novembro.", "Manual desatualizado.")
    p = ws.ler_pergunta(P6)
    assert (p.natureza.value, p.status, p.evidencia) == ("decisao", StatusPergunta.RESPONDIDA, None)
    assert p.historico[0].respondida_por == "sistema" and r.decisao.substitui is None


def test_motivo_e_resposta_passam_pelo_redator(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.alterar_resposta(area, projeto, P6, "Ligar para 836.159.274-19", "Pedido do CPF 836.159.274-19")
    texto = ws.arquivo_auditoria.read_text(encoding="utf-8") + ws.ler_texto(f"perguntas/{P6}.yaml")
    assert "836.159.274-19" not in texto and "[CPF]" in texto


def test_auditoria_da_alteracao_e_qa_reconstruido_com_historico(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    av = estudio.avaliar_alteracao(area, projeto, P1, "2", "Alçada nova.")
    estudio.confirmar_alteracao(area, projeto, av.token)
    estudio.responder_perguntas(area, projeto, ent, {P2: "2", P4: "sim"})
    log = estudio.auditoria(projeto)

    (alterar,) = log.consultar(acao="pergunta.alterar")
    assert alterar.alvo == P1 and alterar.detalhes["motivo"] == "Alçada nova."
    assert (alterar.detalhes["antes"], alterar.detalhes["depois"]) == (
        ws.ler_pergunta(P1).historico[0].resposta,
        "Opção B",
    )
    impactos = log.consultar(acao="pergunta.impacto_avaliado")
    assert impactos[0].detalhes["avaliacao"] == alterar.detalhes["avaliacao"] == av.ref
    assert {v["pergunta_id"] for v in impactos[0].detalhes["veredictos"]} == {P2, P3, P4, P5}
    assert {e.alvo for e in log.consultar(acao="pergunta.reaberta")} >= {P2, P4}
    assert {e.alvo for e in log.consultar(acao="pergunta.suspensa")} == {P3, P5}
    substituidas = log.consultar(acao="decisao.substituida")
    assert [e.detalhes["pergunta_id"] for e in substituidas] == [P1, P2, P4]
    assert log.verificar_integridade().ok

    qa = estudio.perguntas_e_respostas(projeto, ent)
    for pid in (P1, P2, P3, P4, P5):
        p = ws.ler_pergunta(pid)
        dadas = [r.resposta for r in qa if r.pergunta_id == pid and r.origem != "reabertura"]
        assert dadas == [h.resposta for h in p.historico] + ([p.resposta] if p.resposta else []), pid
    assert sorted(r.pergunta_id for r in qa if r.origem == "reabertura") == [P2, P3, P4, P5]
    (alteracao,) = [r for r in qa if r.origem == "alteracao"]
    assert (alteracao.anterior, alteracao.motivo) == (alterar.detalhes["antes"], "Alçada nova.")


def test_rascunho_agrupado_retomado_por_outro_login_e_progresso(estudio, relogio, ana, area, aprovador):
    projeto, ent, ws = _arvore(estudio, ana)
    commits = len(ws.historico())

    assert estudio.salvar_rascunho(ana, projeto, P1, "Opção B, pens").gravado
    adiado = estudio.salvar_rascunho(ana, projeto, P1, "Opção B, pensando melhor")
    assert not adiado.gravado and 0 < adiado.espera_s <= 30
    assert ws.ler_pergunta(P1).rascunho == "Opção B, pens" and len(ws.historico()) == commits + 1
    assert estudio.salvar_rascunho(ana, projeto, P1, "Opção B, pensando melhor", forcar=True).gravado
    relogio.avancar(seconds=31)
    assert estudio.salvar_rascunho(ana, projeto, P1, "Opção B, decidido").gravado
    assert len(ws.historico()) == commits + 3

    p = ws.ler_pergunta(P1)
    assert (p.rascunho, p.rascunho_por, p.status) == ("Opção B, decidido", "ana", StatusPergunta.ABERTA)
    (retomada,) = estudio.retomadas(area)
    assert retomada.rascunho is None and retomada.progresso.rascunhos == 1, "o rascunho é de outra pessoa"
    (minha,) = estudio.retomadas(ana, projeto)
    assert minha.rascunho.id == P1 and minha.progresso == progresso(ws.listar_perguntas(ent))
    assert (minha.progresso.total, minha.progresso.respondidas, minha.progresso.abertas) == (6, 0, 6)

    estudio.responder_perguntas(area, projeto, ent, {P1: ws.ler_pergunta(P1).rascunho})
    p = ws.ler_pergunta(P1)
    assert p.resposta == "Opção B, decidido" and p.rascunho is None
    fases = [e.detalhes["fase"] for e in estudio.auditoria(projeto).consultar(acao="pergunta.rascunho")]
    assert fases == ["primeiro", "enviado"]
    gravados = estudio.auditoria(projeto).consultar(acao="pergunta.rascunho_gravado")
    assert [e.detalhes for e in gravados] == [
        {"acao": "salvo", "caracteres": len("Opção B, pensando melhor")},
        {"acao": "salvo", "caracteres": len("Opção B, decidido")},
    ], "R0: o commit do rascunho do mesmo autor também deixa trilha, sem o texto"
    with pytest.raises(PerguntaFechada):
        estudio.salvar_rascunho(ana, projeto, P1, "tarde demais")
    with pytest.raises(AcessoNegado):
        estudio.salvar_rascunho(aprovador, projeto, P6, "aprovador não rascunha")


def test_quem_so_editou_o_rascunho_de_outra_pessoa_participou_e_nao_aceita(
    estudio, relogio, ana, area, aprovador
):
    projeto, ent, ws = _arvore(estudio, ana)
    edu = Usuario(login="edu", nome="Edu", papeis=frozenset({Papel.AREA, Papel.APROVADOR}))
    assert estudio.salvar_rascunho(area, projeto, P1, "Opção A, acho").gravado
    relogio.avancar(seconds=31)

    assert estudio.salvar_rascunho(edu, projeto, P1, "Opção B, com certeza").gravado

    assert ws.ler_pergunta(P1).rascunho_por == "edu"
    edicao = estudio.auditoria(projeto).consultar(acao="pergunta.rascunho")[-1]
    assert (edicao.usuario, edicao.entrevista_id, edicao.alvo) == ("edu", ent, P1)
    assert edicao.detalhes == {"fase": "editado", "caracteres": len("Opção B, com certeza")}
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.confirmar_entendimento(area, projeto, ent)
    with pytest.raises(ParticipouDaEntrevista, match="edu participou"):
        estudio.aceitar(edu, projeto, ent)
    assert estudio.aceitar(aprovador, projeto, ent)


def _visto(estudio, projeto, ws, pid):
    return estudio.com_rascunhos(projeto, [ws.ler_pergunta(pid)])[0]


def test_rascunho_forcado_faz_no_maximo_um_commit_a_cada_5_s_por_usuario_e_pergunta(
    estudio, relogio, ana, area
):
    projeto, _, ws = _arvore(estudio, ana)
    commits = len(ws.historico())

    assert estudio.salvar_rascunho(ana, projeto, P1, "beacon 1", forcar=True).gravado
    assert estudio.salvar_rascunho(ana, projeto, P1, "beacon 2", forcar=True).gravado
    assert len(ws.historico()) == commits + 1, "o excesso não faz commit"
    assert ws.ler_pergunta(P1).rascunho == "beacon 1", "o excesso não toca a cópia de trabalho"
    assert _visto(estudio, projeto, ws, P1).rascunho == "beacon 2"

    assert estudio.salvar_rascunho(area, projeto, P1, "outra pessoa", forcar=True).gravado
    assert estudio.salvar_rascunho(ana, projeto, P2, "outra pergunta", forcar=True).gravado
    assert len(ws.historico()) == commits + 3

    relogio.avancar(seconds=5)
    assert estudio.salvar_rascunho(ana, projeto, P1, "beacon 3", forcar=True).gravado
    assert len(ws.historico()) == commits + 4
    assert ws.ler_em(f"perguntas/{P1}.yaml", "HEAD").count("beacon 3") == 1
    assert estudio.pendentes.ler(projeto, P1) is None, "o commit apaga o pendente"


def _pendente_de_ana(estudio, ana, projeto):
    assert estudio.salvar_rascunho(ana, projeto, P1, "primeiro", forcar=True).gravado
    assert estudio.salvar_rascunho(ana, projeto, P1, "pendente de ana", forcar=True).gravado
    assert estudio.pendentes.ler(projeto, P1).texto == "pendente de ana"


def test_rascunho_pendente_de_a_nao_entra_no_commit_de_b(estudio, ana, area):
    projeto, _, ws = _arvore(estudio, ana)
    _pendente_de_ana(estudio, ana, projeto)
    assert estudio.salvar_rascunho(area, projeto, P2, "texto do bruno", forcar=True).gravado

    (ultimo, *_) = ws.historico()
    mudados = [caminho for _, caminho in ws.alteracoes(ultimo.sha)]
    assert ultimo.autor == "Bruno Lima" and f"perguntas/{P2}.yaml" in mudados
    assert f"perguntas/{P1}.yaml" not in mudados
    assert "pendente de ana" not in ws.ler_em(f"perguntas/{P1}.yaml", "HEAD")
    assert not ws._git("status", "--porcelain").strip(), "nada pendente na cópia de trabalho"


def test_falha_na_transacao_de_b_nao_apaga_o_rascunho_pendente_de_a(estudio, ana, area):
    projeto, _, ws = _arvore(estudio, ana)
    _pendente_de_ana(estudio, ana, projeto)
    with pytest.raises(RuntimeError), ajuste(ws, area, "operação que falha"):
        ws.salvar_pergunta(ws.ler_pergunta(P2).model_copy(update={"titulo": "vai ser desfeito"}))
        raise RuntimeError("falha de B")
    assert estudio.pendentes.ler(projeto, P1).texto == "pendente de ana"
    assert _visto(estudio, projeto, ws, P1).rascunho == "pendente de ana"


def test_retomada_le_o_rascunho_pendente_e_o_envio_o_apaga(estudio, ana, area):
    projeto, ent, _ = _arvore(estudio, ana)
    _pendente_de_ana(estudio, ana, projeto)
    (minha,) = estudio.retomadas(ana, projeto)
    assert (minha.rascunho.id, minha.rascunho.rascunho, minha.rascunho.rascunho_por) == (
        P1, "pendente de ana", "ana"
    )  # fmt: skip

    estudio.responder_perguntas(area, projeto, ent, {P1: "pendente de ana"})
    assert estudio.pendentes.ler(projeto, P1) is None
    fases = [e.detalhes["fase"] for e in estudio.auditoria(projeto).consultar(acao="pergunta.rascunho")]
    assert fases == ["primeiro", "enviado"]


def test_progresso_conta_suspensas(estudio, ana, area):
    projeto, ent, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent, ws)
    estudio.alterar_resposta(area, projeto, P1, "2", "Alçada nova.")
    prog = progresso(ws.listar_perguntas(ent))
    assert (prog.total, prog.respondidas, prog.suspensas, prog.abertas) == (6, 2, 2, 2)


# ---------- funções puras ----------


def _prg(pid, deps=(), status="respondida"):
    return Pergunta(
        id=pid,
        entrevista_id="ENT-0001",
        titulo=f"{pid}?",
        corpo=".",
        recomendacao="Sim.",
        natureza="decisao",
        depende_de=list(deps),
        status=status,
        resposta="r" if status != "aberta" else None,
        respondida_por="bruno" if status != "aberta" else None,
        respondida_em=T0 if status != "aberta" else None,
    )


def test_descendentes_em_dag_sem_repetir():
    perguntas = [_prg(pid, deps) for pid, deps in ARVORE.items()]
    assert [p.id for p in descendentes(perguntas, P1)] == [P2, P4, P3, P5]
    assert [p.id for p in descendentes(perguntas, P4)] == [P5]


def test_fronteira_e_portao_tratam_suspensa_como_pendente():
    perguntas = [_prg(P1, status="suspensa"), _prg(P2, [P1], status="aberta")]
    assert fronteira(perguntas) == [] and bloqueios(perguntas, [])


def test_reabrir_vence_manter_entre_duas_origens():
    perguntas = [_prg(P1), _prg(P4), _prg(P5, [P1, P4])]
    v = [
        (P1, VeredictoImpacto(pergunta_id=P5, acao="manter", justificativa="ok")),
        (P4, VeredictoImpacto(pergunta_id=P5, acao="reabrir", justificativa="mudou")),
    ]
    c = aplicar_impacto(perguntas, v, por="bruno", agora=T0)
    assert c.reabertas == {P5: "mudou"} and c.perguntas[2].reaberta_por == P4


def test_avaliar_impacto_limita_novas_e_fixa_dependencia():
    class Muitas:
        info = LLMFake().info

        def gerar_json(self, tarefa, sistema, usuario, schema):
            nova = {
                "id": "PRG-0001",
                "entrevista_id": "ENT-0009",
                "titulo": "Nova?",
                "corpo": ".",
                "recomendacao": "Sim.",
                "natureza": "decisao",
                "depende_de": ["PRG-0042"],
                "afeta": ["RF-0001", "RF-0999"],
                "status": "respondida",
                "resposta": "inventada",
            }
            uso = UsoLLM(provedor="teste", modelo="teste", tarefa=tarefa, prompt_versao="")
            return RespostaLLM({"veredictos": [], "novas_perguntas": [nova] * 5}, uso)

    alterada = _prg(P1).model_copy(update={"afeta": ["RF-0001"]})
    imp = avaliar_impacto(Alteracao(alterada, "a", "b", "m"), [], [], [], Muitas(), dominio="bancario")
    assert len(imp.novas) == 3 and len(imp.ignorados) == 2
    n = imp.novas[0]
    assert (n.id, n.entrevista_id, n.depende_de, n.afeta) == ("NOVA-0001", "ENT-0001", [P1], ["RF-0001"])
    assert (n.status, n.resposta) == (StatusPergunta.ABERTA, None)


def test_decisao_que_revoga_requisito_aprovado_o_rejeita_e_devolve_a_dona_aceita(
    estudio, llm, ana, area, aprovador
):
    """Achado do PoC da régua: DEC-0016 revogou RN-0004, e RN-0004 seguiu aprovado nas tags de aceite."""
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": [], "revogados": [rid]}

    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Opção A"})

    revogado = ws.ler_requisito(rid)
    assert revogado.status is StatusRequisito.REJEITADO
    assert ws.ler_pergunta(sobre_rid).decisao_id in revogado.decisoes
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO


def test_decisao_que_confirma_a_recomendacao_guarda_o_texto_dela(estudio, ana, area, aprovador):
    """Achado do PoC da régua: DEC-0003 disse só "Confirmo a recomendação", e o valor recomendado se perdeu."""
    projeto, _, ent2, sobre_rid, _, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    with ajuste(ws, ana, "teste: recomendação da pergunta") as w:
        w.salvar_pergunta(ws.ler_pergunta(sobre_rid).model_copy(update={"recomendacao": "Adotar a Opção B."}))

    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Confirmo a recomendação."})

    decisao = ws.ler_decisao(ws.ler_pergunta(sobre_rid).decisao_id)
    assert decisao.recomendacao == "Adotar a Opção B."
    assert "Adotar a Opção B." in (ws.dir / "decisoes" / f"{decisao.id}.md").read_text(encoding="utf-8")


def _revoga(dados):
    return {**dados, "requisitos": [], "revogados": [r["id"] for r in dados["requisitos"]]}


def test_alteracao_que_nao_revoga_mais_restaura_o_requisito_e_devolve_a_dona_aceita(
    estudio, llm, ana, area, aprovador
):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = _revoga
    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Opção A"})
    revogou = ws.ler_decisao(ws.ler_pergunta(sobre_rid).decisao_id)
    assert revogou.revoga == [rid]
    assert f"## Requisitos revogados\n\n- {rid}" in (ws.dir / "decisoes" / f"{revogou.id}.md").read_text(
        encoding="utf-8"
    )
    llm.trocar.pop("incorporar_resposta")
    _reaceitar(estudio, aprovador, area, projeto, ent1, ws)
    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}

    r = estudio.alterar_resposta(area, projeto, sobre_rid, "Opção B", "A regra continua valendo.")

    restaurado = ws.ler_requisito(rid)
    assert restaurado.status is StatusRequisito.RASCUNHO
    assert restaurado.decisoes[-1] == r.decisao.id
    assert (r.revisados, r.rejeitados, r.decisao.revoga) == ([rid], [], [])
    (evento,) = estudio.auditoria(projeto).consultar(acao="requisito.restaurado")
    assert (evento.alvo, evento.detalhes["de"]) == (rid, "rejeitado")
    assert evento.detalhes["decisao_id"] == r.decisao.id
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO


def test_alteracao_que_ainda_revoga_mantem_o_requisito_rejeitado(estudio, llm, ana, area, aprovador):
    projeto, _, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = _revoga
    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Opção A"})

    r = estudio.alterar_resposta(area, projeto, sobre_rid, "Opção B", "Revoga também pela outra opção.")

    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
    assert r.decisao.revoga == [rid] and ws.ler_decisao(r.decisao.id).revoga == [rid]
    assert r.decisao.id in ws.ler_requisito(rid).decisoes
    assert not estudio.auditoria(projeto).consultar(acao="requisito.restaurado")


def test_revogado_que_o_llm_inventa_fica_fora_e_nao_muda_nada(estudio, llm, ana, area, aprovador):
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": [], "revogados": ["RN-9999"]}

    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Opção A"})

    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO
    assert ws.ler_decisao(ws.ler_pergunta(sobre_rid).decisao_id).revoga == []
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA


def test_quem_revogou_requisito_de_outra_entrevista_nao_aceita_a_dona(estudio, llm, ana, area, aprovador):
    """Com a dona já à espera de novo aceite, a revogação não gera evento nela: a participação vem da decisão."""
    projeto, ent1, ent2, sobre_rid, rid, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    with ajuste(ws, ana, "teste: a dona já espera um novo aceite") as w:
        w.salvar_entrevista(
            w.ler_entrevista(ent1).model_copy(update={"status": StatusEntrevista.ENTENDIMENTO_CONFIRMADO})
        )
    llm.trocar["incorporar_resposta"] = _revoga
    dora = Usuario(login="dora", nome="Dora", papeis=frozenset({Papel.AREA}))
    estudio.responder_perguntas(dora, projeto, ent2, {sobre_rid: "Opção A"})
    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
    assert not estudio.auditoria(projeto).consultar(acao="entrevista.requisito_revisado")
    dora_admin = Usuario(login="dora", nome="Dora", papeis=frozenset({Papel.ADMIN}))

    with pytest.raises(ParticipouDaEntrevista, match=f"dora participou de {ent2}"):
        estudio.aceitar(dora_admin, projeto, ent1)


def test_revogar_requisito_ja_rejeitado_nao_o_registra_nem_o_restaura_depois(
    estudio, llm, ana, area, aprovador
):
    """Revisão de segurança: `restaurar` só desfaz a rejeição que a decisão substituída causou. Um requisito que a
    área já tinha rejeitado à mão não entra em `revoga` e não volta quando a decisão é trocada."""
    projeto, _, ent2, sobre_rid, _, ws = _ent2_sobre_requisito_aceito(estudio, ana, area, aprovador)
    rejeitado = next(r for r in ws.listar_requisitos() if r.status is StatusRequisito.RASCUNHO).id
    estudio.transicionar_requisito(area, projeto, rejeitado, "rejeitar")
    with ajuste(ws, ana, "teste: a pergunta afeta o requisito rejeitado à mão") as w:
        w.salvar_pergunta(ws.ler_pergunta(sobre_rid).model_copy(update={"afeta": [rejeitado]}))
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": [], "revogados": [rejeitado]}

    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid: "Opção A"})

    assert ws.ler_decisao(ws.ler_pergunta(sobre_rid).decisao_id).revoga == []
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}
    estudio.alterar_resposta(area, projeto, sobre_rid, "Opção B", "Mudou de ideia.")
    assert ws.ler_requisito(rejeitado).status is StatusRequisito.REJEITADO
    assert not estudio.auditoria(projeto).consultar(acao="requisito.restaurado")


def test_revogar_requisito_de_dona_confirmada_barra_o_aceite_da_dona(estudio, llm, ana, area, aprovador):
    """Revisão de segurança: a revogação não passa pela `rejeicao_travada`, como a revisão por decisão. O desfecho
    confirmado da dona muda, e o aceite dela fica barrado até devolver e confirmar de novo."""
    projeto, ent1, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent1, ws)
    estudio.confirmar_entendimento(area, projeto, ent1)
    rid = ws.ler_pergunta(P6).afeta[0]
    ent2 = _ent2(estudio, ana, projeto)
    estudio.analisar_entrevista(ana, projeto, ent2)
    sobre_rid, *resto = ws.listar_perguntas(ent2)
    with ajuste(ws, ana, "teste: pergunta da ENT-2 sobre requisito da ENT-1 confirmada") as w:
        for p in resto:
            w.salvar_pergunta(p.model_copy(update={"status": StatusPergunta.DESCARTADA}))
        w.salvar_pergunta(
            sobre_rid.model_copy(
                update={
                    "natureza": NaturezaPergunta.DECISAO,
                    "opcoes": ["Opção A", "Opção B"],
                    "depende_de": [],
                    "afeta": [rid],
                }
            )
        )
    estudio.iniciar_questionamento(ana, projeto, ent2)
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": [], "revogados": [rid]}

    estudio.responder_perguntas(area, projeto, ent2, {sobre_rid.id: "Opção A"})

    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
    with pytest.raises(DesfechoDivergente):
        estudio.aceitar(aprovador, projeto, ent1)


def _duas_perguntas_sobre_requisito_aceito(estudio, ana, area, aprovador):
    """Como `_ent2_sobre_requisito_aceito`, com duas perguntas da ENT-2 que afetam o mesmo requisito aprovado."""
    projeto, ent1, ws = _arvore(estudio, ana)
    _responder_tudo(estudio, area, projeto, ent1, ws)
    estudio.confirmar_entendimento(area, projeto, ent1)
    estudio.aceitar(aprovador, projeto, ent1)
    rid = ws.ler_pergunta(P6).afeta[0]
    ent2 = _ent2(estudio, ana, projeto)
    estudio.analisar_entrevista(ana, projeto, ent2)
    p1, p2, *resto = ws.listar_perguntas(ent2)
    with ajuste(ws, ana, "teste: duas perguntas da ENT-2 sobre o mesmo requisito da ENT-1") as w:
        for p in resto:
            w.salvar_pergunta(p.model_copy(update={"status": StatusPergunta.DESCARTADA}))
        for p in (p1, p2):
            w.salvar_pergunta(
                p.model_copy(
                    update={
                        "natureza": NaturezaPergunta.DECISAO,
                        "opcoes": ["Opção A", "Opção B"],
                        "depende_de": [],
                        "afeta": [rid],
                    }
                )
            )
    estudio.iniciar_questionamento(ana, projeto, ent2)
    return projeto, ent1, ent2, p1.id, p2.id, rid, ws


@pytest.mark.parametrize("no_mesmo_envio", [False, True])
def test_requisito_que_duas_decisoes_revogam_segue_rejeitado_quando_uma_muda(
    estudio, llm, ana, area, aprovador, no_mesmo_envio
):
    """Revisão de segurança: a segunda decisão que revoga um requisito já revogado também o registra em `revoga`.
    Senão, trocar a primeira restaura o requisito que a segunda ainda tira do escopo."""
    projeto, _, ent2, p1, p2, rid, ws = _duas_perguntas_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = _revoga
    if no_mesmo_envio:
        estudio.responder_perguntas(area, projeto, ent2, {p1: "Opção A", p2: "Opção A"})
    else:
        estudio.responder_perguntas(area, projeto, ent2, {p1: "Opção A"})
        estudio.responder_perguntas(area, projeto, ent2, {p2: "Opção A"})
    assert ws.ler_decisao(ws.ler_pergunta(p2).decisao_id).revoga == [rid]
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}

    estudio.alterar_resposta(area, projeto, p1, "Opção B", "A primeira regra continua valendo.")

    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
    assert not estudio.auditoria(projeto).consultar(acao="requisito.restaurado")


def test_segunda_revogacao_nao_reescreve_o_requisito_da_dona_reaceita(estudio, llm, ana, area, aprovador):
    """Revisão de segurança: o requisito rejeitado de outra entrevista vai à incorporação só para a decisão nova
    registrar que também o revoga. O texto e as decisões dele não mudam, e a dona reaceita continua aceita."""
    projeto, ent1, ent2, p1, p2, rid, ws = _duas_perguntas_sobre_requisito_aceito(
        estudio, ana, area, aprovador
    )
    llm.trocar["incorporar_resposta"] = _revoga
    estudio.responder_perguntas(area, projeto, ent2, {p1: "Opção A"})
    llm.trocar.pop("incorporar_resposta")
    _reaceitar(estudio, aprovador, area, projeto, ent1, ws)
    antes = ws.ler_requisito(rid)
    llm.trocar["incorporar_resposta"] = lambda dados: {
        **dados,
        "requisitos": [{**r, "titulo": "Reescrito pela outra entrevista"} for r in dados["requisitos"]],
        "revogados": [r["id"] for r in dados["requisitos"]],
    }

    estudio.responder_perguntas(area, projeto, ent2, {p2: "Opção A"})

    assert ws.ler_decisao(ws.ler_pergunta(p2).decisao_id).revoga == [rid]
    assert ws.ler_requisito(rid) == antes
    assert ws.ler_entrevista(ent1).status is StatusEntrevista.ACEITA


def test_decisao_que_substitui_a_co_revogacao_ainda_ve_o_requisito(estudio, llm, ana, area, aprovador):
    """Revisão de segurança: a co-revogação não grava o id da decisão no requisito. A decisão que a substitui acha o
    requisito pelo `revoga` dela, e não só pelo `afeta` da pergunta."""
    projeto, _, ent2, p1, p2, rid, ws = _duas_perguntas_sobre_requisito_aceito(estudio, ana, area, aprovador)
    llm.trocar["incorporar_resposta"] = _revoga
    estudio.responder_perguntas(area, projeto, ent2, {p1: "Opção A"})
    estudio.responder_perguntas(area, projeto, ent2, {p2: "Opção A"})
    with ajuste(ws, ana, "teste: a pergunta deixa de listar o requisito") as w:
        w.salvar_pergunta(ws.ler_pergunta(p2).model_copy(update={"afeta": []}))

    r = estudio.alterar_resposta(area, projeto, p2, "Opção B", "Continua fora do escopo.")

    assert r.decisao.revoga == [rid]
    llm.trocar["incorporar_resposta"] = lambda dados: {**dados, "requisitos": []}
    estudio.alterar_resposta(area, projeto, p1, "Opção B", "A primeira regra continua valendo.")
    assert ws.ler_requisito(rid).status is StatusRequisito.REJEITADO
