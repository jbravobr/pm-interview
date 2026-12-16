"""Cada caso de uso grava um evento de auditoria; o Q&A e o custo saem só do log."""

import os
from datetime import UTC, datetime, timedelta
from itertools import count

import pytest

from estudio.config import ConfiguracaoStore
from estudio.connectors import Conectores
from estudio.domain.models import Papel, StatusPergunta, Usuario
from estudio.llm import ErroProvedor
from estudio.llm.fake import LLMFake
from estudio.servicos import Arquivo, Estudio
from estudio.store.auditoria import ACAO_LLM

from .conftest import rejeitar_conflitos, renderizar_falso
from .test_servicos import SAMPLES, FonteDocs, Rastreador, Resultado, WikiFalsa

T0 = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
ESPECIAL = "Sim, com alçada e comitê\r\nok\x85fim ."
ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def _relogio():
    passos = count()
    return lambda: T0 + timedelta(seconds=next(passos))


@pytest.fixture
def llm():
    return LLMFake()


@pytest.fixture
def estudio(tmp_path, llm):
    store = ConfiguracaoStore(tmp_path, env_file=None)
    store.ativar_llm(ADMIN, "fake")  # o setup da jornada: sem provedor escolhido, nada de projeto
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteDocs()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=_relogio(),
        configuracao=store,
    )


def _analisada(estudio, ana):
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Entrevistas.", segmento="PJ", produtos=["capital de giro"]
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
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo("a-capital-giro-pj.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    return projeto, ent


def _ate_publicar(estudio, ana, area, aprovador):
    projeto, ent = _analisada(estudio, ana)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    primeira = True
    while rodada:
        respostas = {p.id: "sim" for p in rodada.perguntas}
        if primeira:
            respostas[rodada.perguntas[0].id] = ESPECIAL
            primeira = False
        rodada = estudio.responder_perguntas(area, projeto.id, ent.id, respostas)
    rejeitar_conflitos(estudio, area, projeto.id, ent.id)
    estudio.confirmar_entendimento(area, projeto.id, ent.id)
    estudio.aceitar(aprovador, projeto.id, ent.id)
    estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")
    return projeto, ent


def test_um_evento_por_caso_de_uso_e_cadeia_integra_no_git(estudio, llm, ana, area, aprovador):
    projeto, _ = _ate_publicar(estudio, ana, area, aprovador)
    log = estudio.auditoria(projeto.id)
    acoes = [e.acao for e in log.eventos() if e.acao != ACAO_LLM]
    assert acoes[:6] == [
        "projeto.criar",
        "entrevista.criar",
        "transcricao.carregar",
        "entrevista.analisar",
        "questionamento.iniciar",
        "pergunta.resolver_fonte",
    ]
    assert acoes[-3:] == ["entrevista.confirmar", "entrevista.aceitar", "entrevista.publicar"]
    assert {"questionamento.rodada", "pergunta.responder"} <= set(acoes)
    assert log.verificar_integridade().ok

    ws = estudio.workspace(projeto.id)
    assert ws.ler_em("auditoria/eventos.jsonl", "HEAD").encode() == ws.arquivo_auditoria.read_bytes()

    (carga,) = log.consultar(acao="transcricao.carregar")
    assert carga.detalhes["segmentos"] > 10 and carga.detalhes["pii_removidas"] == 7
    (analise,) = log.consultar(acao="entrevista.analisar")
    assert analise.detalhes["provedor"] == "fake" and sum(analise.detalhes["requisitos"].values()) >= 10
    (aceite,) = log.consultar(acao="entrevista.aceitar")
    (pub,) = log.consultar(acao="entrevista.publicar")
    assert pub.usuario == aceite.usuario == "carla" and len(aceite.detalhes["aprovados"]) >= 10
    assert pub.detalhes["requisitos"] == aceite.detalhes["aprovados"]


def test_cada_chamada_de_llm_vira_evento_com_uso(estudio, llm, ana, area, aprovador):
    projeto, ent = _ate_publicar(estudio, ana, area, aprovador)
    chamadas = estudio.auditoria(projeto.id).consultar(acao=ACAO_LLM)
    assert [e.uso_llm.tarefa for e in chamadas] == llm.chamadas
    for e in chamadas:
        assert e.entrevista_id == ent.id and e.alvo == e.uso_llm.tarefa and e.detalhes["sucesso"]
        assert e.uso_llm.prompt_versao.startswith(f"{e.uso_llm.tarefa}@")
        assert e.uso_llm.tokens_entrada > 0 and e.uso_llm.custo_origem == "provedor"
    assert {e.usuario for e in chamadas} == {"ana", "bruno", "carla"}, "carla gera os diagramas do aceite"


def test_perguntas_e_respostas_reconstruidas_so_pelo_log(estudio, ana, area, aprovador):
    projeto, ent = _ate_publicar(estudio, ana, area, aprovador)
    qa = estudio.perguntas_e_respostas(projeto.id, ent.id)
    perguntas = {
        p.id: p
        for p in estudio.workspace(projeto.id).listar_perguntas(ent.id)
        if p.status in (StatusPergunta.RESPONDIDA, StatusPergunta.RESOLVIDA_POR_FONTE)
    }
    assert sorted(r.pergunta_id for r in qa) == sorted(perguntas)
    for r in qa:
        p = perguntas[r.pergunta_id]
        assert (r.titulo, r.corpo, r.resposta, r.respondida_por) == (
            p.titulo,
            p.corpo,
            p.resposta,
            p.respondida_por,
        )
        assert r.respondida_em == p.respondida_em and r.rodada == p.rodada
        assert r.origem == ("fonte" if p.status is StatusPergunta.RESOLVIDA_POR_FONTE else "area")
    assert ESPECIAL in [r.resposta for r in qa]
    assert [r.respondida_em for r in qa] == sorted(r.respondida_em for r in qa)


def test_detalhes_nao_levam_a_transcricao(estudio, ana):
    projeto, ent = _analisada(estudio, ana)
    ws = estudio.workspace(projeto.id)
    texto = ws.arquivo_auditoria.read_text(encoding="utf-8")
    (trn,) = ws.listar_transcricoes(ent.id)
    longos = [s.texto for s in trn.segmentos if len(s.texto) > 60]
    assert longos and not [t for t in longos if t in texto]


def test_falha_do_llm_fica_no_log_e_a_analise_nao(estudio, ana, monkeypatch):
    def quebra(tarefa, sistema, usuario, schema):
        raise ErroProvedor("anthropic: HTTP 503: indisponível", status=503)

    monkeypatch.setattr(estudio.llm, "gerar_json", quebra)
    with pytest.raises(ErroProvedor):
        _analisada(estudio, ana)
    log = estudio.auditoria("credito-pj")
    (falha,) = log.consultar(acao=ACAO_LLM)
    assert falha.detalhes == {"tarefa": "requisitos", "sucesso": False, "erro": "ErroProvedor", "status": 503}
    assert falha.uso_llm.sucesso is False and log.consultar(acao="entrevista.analisar") == []
    assert log.verificar_integridade().ok


def test_custo_da_entrevista_e_do_projeto(estudio, llm, ana):
    projeto, ent = _analisada(estudio, ana)
    estudio.configuracao.definir_taxa_usd_brl(ADMIN, 5.0)
    resumo = estudio.custo_entrevista(projeto.id, ent.id)
    assert resumo.total.chamadas == len(llm.chamadas) and resumo.total.tokens_entrada > 0
    assert (resumo.total.custo_usd, resumo.total.custo_brl, resumo.total.origem) == (0.0, 0.0, "provedor")
    assert {linha.chave for linha in resumo.por_tarefa} == set(llm.chamadas)
    assert [linha.chave for linha in estudio.custo_projeto(projeto.id).por_entrevista] == [ent.id]


def test_configurado_usa_o_store_e_recarrega(tmp_path, monkeypatch):
    for nome in [n for n in os.environ if n.upper().startswith("ESTUDIO_")]:
        monkeypatch.delenv(nome)
    store = ConfiguracaoStore(tmp_path)
    store.ativar_llm(ADMIN, "fake")
    estudio = Estudio.configurado(tmp_path, renderizar_falso, dominio="bancario")
    assert estudio.llm.info.provedor == "fake" and estudio.configuracao is not None
    assert [f.nome for f in estudio.conectores.fontes] == ["fake"]
    store.salvar_perfil_llm(
        ADMIN, "openai_compat", campos={"base_url": "http://localhost:11434/v1", "modelo": "llama3.1"}
    )
    store.ativar_llm(ADMIN, "openai_compat")
    estudio.recarregar_configuracao()
    assert (estudio.llm.info.provedor, estudio.llm.info.modelo) == ("openai_compat", "llama3.1")


CPF = "836.159.274-19"


class LLMQueGuardaPrompts(LLMFake):
    def __init__(self):
        super().__init__()
        self.prompts: list[str] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.prompts.append(usuario)
        return super().gerar_json(tarefa, sistema, usuario, schema)


class FonteComPII:
    nome = "docs"

    def buscar(self, consulta, limite):
        if "política" not in consulta.lower():
            return []
        return [
            Resultado(
                "confluence",
                f"Política do cliente {CPF}",
                f"A política vigente cita o sócio CPF {CPF} no manual.",
                f"https://wiki/pol?cpf={CPF}",
                f"CONF-{CPF}",
            )
        ]


def test_cpf_digitado_na_resposta_e_na_evidencia_nao_sai_da_fronteira(tmp_path, ana, area):
    llm = LLMQueGuardaPrompts()
    estudio = Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteComPII()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=_relogio(),
    )
    projeto, ent = _analisada(estudio, ana)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    alvo = next(p for p in rodada.perguntas if p.afeta)
    estudio.responder_perguntas(
        area, projeto.id, ent.id, {alvo.id: f"Usar o CPF {CPF} do sócio como avalista."}
    )

    ws = estudio.workspace(projeto.id)
    arquivos = [p for p in ws.dir.rglob("*") if p.is_file() and ".git" not in p.parts]
    assert ws.arquivo_auditoria in arquivos
    vazou = [p.name for p in arquivos if CPF in p.read_text(encoding="utf-8", errors="ignore")]
    assert vazou == []
    assert not [p for p in llm.prompts if CPF in p]
    respondida = ws.ler_pergunta(alvo.id)
    assert "[CPF]" in respondida.resposta
    resolvida = next(p for p in ws.listar_perguntas(ent.id) if p.status is StatusPergunta.RESOLVIDA_POR_FONTE)
    assert CPF not in resolvida.evidencia and CPF not in resolvida.resposta


def test_texto_longo_no_evento_e_truncado(estudio, ana, area):
    projeto, ent = _analisada(estudio, ana)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    longa = "detalhe " * 1000
    estudio.responder_perguntas(area, projeto.id, ent.id, {rodada.perguntas[0].id: longa})
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="pergunta.responder")
    texto = evento.detalhes["resposta_digitada"]
    assert len(texto) < 4100 and texto.startswith("detalhe detalhe") and "[truncado" in texto


def test_commit_inicial_do_projeto_traz_o_evento_de_criacao(estudio, ana):
    """R0, revisão de risco: o primeiro commit também tem a trilha. Antes, `projeto.criar` só entrava no seguinte."""
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Entrevistas.", segmento="PJ", produtos=["capital de giro"]
    )
    ws = estudio.workspace(projeto.id)

    assert len(ws.historico()) == 1
    assert '"acao":"projeto.criar"' in ws.ler_em("auditoria/eventos.jsonl", "HEAD")
