"""Aceite da entrevista: diagramas definitivos do desfecho, tag no mesmo commit e falha fechada."""

import base64
import copy
import dataclasses
import hashlib
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from estudio.config import ConfiguracaoStore
from estudio.config.repositorio import TrocarCredencial
from estudio.connectors import Conectores
from estudio.diagrams import renderizar
from estudio.domain.models import (
    CategoriaRNF,
    Papel,
    Prioridade,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    Usuario,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ErroProvedor, SaidaInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.desfecho import Mudanca, impressao, sha256
from estudio.pipeline.questionamento import fronteira
from estudio.prompts import ler_usuario
from estudio.servicos import (
    DesfechoConfirmado,
    DesfechoDesatualizado,
    DesfechoDivergente,
    DesfechoMontado,
    DesfechoSemImpressao,
    Envio,
    EstadoEnvio,
    Estudio,
    ParticipouDaEntrevista,
    ProjetoMudou,
)
from estudio.store import workspace
from estudio.store.workspace import Origin, Workspace

from .apoio_auditoria import ajuste
from .conftest import renderizar_falso
from .servidor_git import servidor_git
from .test_servicos import CASOS, FonteDocs, Rastreador, WikiFalsa, _ate_confirmar

T0 = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
PREFIXO = {
    "aceite_processos": "PRC",
    "aceite_sequencias": "SEQ",
    "aceite_workflows": "WFL",
    "aceite_jornadas": "JOR",
}
ACEITE = list(PREFIXO)
DORA = Usuario(login="dora", nome="Dora Arquiteta", papeis=frozenset({Papel.APROVADOR}))


class LLMQueGuarda(LLMFake):
    """Guarda o que cada chamada recebeu. Falha na tarefa `falhar`; `durante` roda uma vez, na primeira chamada do
    aceite, como outra pessoa mexendo no projeto enquanto o modelo gera os diagramas."""

    def __init__(self) -> None:
        super().__init__()
        self.recebido: list[tuple[str, str, str]] = []
        self.falhar = ""
        self.durante: Callable[[], object] | None = None

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.recebido.append((tarefa, sistema, usuario))
        if tarefa == self.falhar:
            raise ErroProvedor("anthropic: HTTP 529: sobrecarregado", status=529)
        if self.durante is not None and tarefa.startswith("aceite_"):
            acao, self.durante = self.durante, None
            acao()
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def llm():
    return LLMQueGuarda()


@pytest.fixture
def estudio(tmp_path, llm):
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteDocs()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=lambda: T0,
    )


@pytest.fixture
def confirmada(estudio, ana, area):
    return _ate_confirmar(estudio, ana, area, *CASOS[0])


def _git(diretorio, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(diretorio), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _vivos(estudio, ws, ent_id):
    return [
        r
        for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent_id))
        if r.status is not StatusRequisito.REJEITADO
    ]


def test_aceite_gera_os_diagramas_do_desfecho_e_marca_a_tag_no_mesmo_commit(
    estudio, llm, confirmada, aprovador
):
    projeto, ent, ws = confirmada
    vivos = _vivos(estudio, ws, ent.id)
    rascunhos = [r.id for r in vivos if r.status is StatusRequisito.RASCUNHO]
    perguntas = {p.id for p in ws.listar_perguntas(ent.id)}
    vigentes = {d.id for d in ws.listar_decisoes() if d.vigente and d.pergunta_id in perguntas}
    da_analise = {d.id for d in ws.listar_diagramas()}
    desfecho = ws.ler_desfecho(ent.id)
    antes = len(llm.recebido)

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    chamadas = llm.recebido[antes:]
    assert [tarefa for tarefa, _, _ in chamadas] == ACEITE
    for tarefa, sistema, usuario in chamadas:
        assert "# Transcrição" not in usuario, f"{tarefa}: a base é o desfecho, não a transcrição"
        assert "Variante do aceite" in sistema
        ctx, _ = ler_usuario(usuario)
        assert [q["id"] for q in ctx["requisitos"]] == [q.id for q in vivos]
        assert all("fontes" not in q for q in ctx["requisitos"])
        assert {d["id"] for d in ctx["decisoes"]} == vigentes and vigentes
        ilustracoes = {i["id"] for i in ctx["ilustracoes"]}
        assert ilustracoes and ilustracoes <= da_analise, "os diagramas da análise entram como contexto"
        assert {i[:3] for i in ilustracoes} == {PREFIXO[tarefa]}, "cada tarefa vê só os do seu tipo"

    aceite = r.aceite
    assert r.aprovados == rascunhos
    assert aceite.tag == "aceite/ENT-0001" and aceite.aceito_por == "carla" and aceite.aceito_em == T0
    assert aceite.requisitos == [q.id for q in vivos]
    assert [d[:3] for d in aceite.diagramas] == ["PRC", "SEQ", "WFL", "JOR"]
    assert not set(aceite.diagramas) & da_analise, "ids novos, ao lado dos diagramas da análise"
    for did in aceite.diagramas:
        assert set(ws.ler_diagrama(did).requisitos) <= set(aceite.requisitos)
    assert aceite.desfecho_sha256 == hashlib.sha256(desfecho.encode()).hexdigest()
    assert ws.ler_aceite(ent.id) == aceite
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")
    assert aceite.auditoria_hash == evento.hash, "o aceite ancora a trilha: o evento dele está na cadeia"

    head = ws.head()
    assert _git(ws.dir, "rev-parse", f"{aceite.tag}^{{commit}}") == head
    commit = ws.historico()[0]
    assert commit.autor == "Carla Aprovadora"
    assert commit.mensagem.startswith(f"aceitar(ENT-0001): {len(rascunhos)} requisitos aprovados")
    mudou = {caminho for _, caminho in ws.alteracoes(head)}
    pastas = {"PRC": "processos", "SEQ": "sequencias", "WFL": "workflows", "JOR": "jornadas"}
    assert {
        f"entrevistas/{ent.id}/aceite.yaml",
        f"entrevistas/{ent.id}/entrevista.yaml",
        "auditoria/eventos.jsonl",
        *(f"requisitos/{i}.md" for i in rascunhos),
        *(f"{pastas[d[:3]]}/{d}.json" for d in aceite.diagramas),
    } <= mudou
    assert {f"{pastas[d[:3]]}/{d}.md" for d in aceite.diagramas} <= set(ws.arquivos(aceite.tag))
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")
    assert evento.detalhes == {
        "aprovados": rascunhos,
        "sem_dona": [],
        "diagramas": aceite.diagramas,
        "desfecho_sha256": aceite.desfecho_sha256,
        "tag": aceite.tag,
    }
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert {ws.ler_requisito(i).status for i in aceite.requisitos} == {StatusRequisito.APROVADO}


@pytest.mark.parametrize("onde", ["modelo", "renderizacao"])
def test_falha_na_geracao_nao_aceita_nada(estudio, llm, confirmada, aprovador, monkeypatch, onde):
    projeto, ent, ws = confirmada
    head, diagramas = ws.head(), ws.listar_diagramas()
    if onde == "modelo":
        llm.falhar = "aceite_workflows"
        erro = ErroProvedor
    else:
        existentes = {d.id for d in diagramas}

        def renderizar(modelo):
            if modelo.id not in existentes and modelo.id.startswith("SEQ"):
                raise RuntimeError("layout impossível")
            return renderizar_falso(modelo)

        monkeypatch.setattr(estudio, "renderizar", renderizar)
        erro = RuntimeError

    with pytest.raises(erro):
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert ws.head() == head and ws.listar_diagramas() == diagramas
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert StatusRequisito.APROVADO not in {r.status for r in ws.listar_requisitos()}
    assert _git(ws.dir, "tag", "--list") == ""
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")
    assert estudio.auditoria(projeto.id).verificar_integridade().ok


def test_papel_e_separacao_de_funcoes_recusam_antes_do_modelo(estudio, llm, confirmada, area):
    projeto, ent, _ = confirmada
    aprovador_que_respondeu = Usuario(login="bruno", nome="Bruno", papeis=frozenset({Papel.APROVADOR}))
    antes = len(llm.chamadas)

    with pytest.raises(TransicaoInvalida, match="não podem disparar 'aceitar'"):
        estudio.aceitar(area, projeto.id, ent.id)
    with pytest.raises(ParticipouDaEntrevista):
        estudio.aceitar(aprovador_que_respondeu, projeto.id, ent.id)

    assert llm.chamadas[antes:] == [], "nada chega ao modelo"


def test_admin_que_descartou_a_conversa_da_entrevista_participou_e_nao_aceita(
    estudio, ana, area, monkeypatch
):
    eva = Usuario(login="eva", nome="Eva Admin", papeis=frozenset({Papel.ADMIN, Papel.APROVADOR}))

    def com_conversa_descartada(usuario, projeto_id, **_):
        ent = estudio.iniciar_conversa(
            usuario, projeto_id, "Quero que o cliente PJ renove o capital de giro pelo app."
        )
        estudio.descartar_conversa(eva, projeto_id, ent.id, "Conversa presa; a área segue pela transcrição.")
        return estudio.workspace(projeto_id).ler_entrevista(ent.id)

    monkeypatch.setattr(estudio, "criar_entrevista", com_conversa_descartada)
    projeto, ent, ws = _ate_confirmar(estudio, ana, area, *CASOS[0])
    assert ent.id in estudio.onde_participou(ws, ent, "eva")
    with pytest.raises(ParticipouDaEntrevista, match="eva participou"):
        estudio.aceitar(eva, projeto.id, ent.id)


def test_devolvida_durante_a_geracao_nada_e_aceito(estudio, llm, confirmada, aprovador):
    projeto, ent, ws = confirmada
    llm.durante = lambda: estudio.devolver(DORA, projeto.id, ent.id, "Falta o prazo de renovação.")

    with pytest.raises(TransicaoInvalida, match="'aceitar' inválido no estado 'em_questionamento'"):
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert ws.historico()[0].mensagem.startswith(f"devolver({ent.id})")
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_QUESTIONAMENTO
    assert _git(ws.dir, "tag", "--list") == ""
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")


@pytest.mark.parametrize(
    ("mudanca", "erro"),
    [
        ({"descricao": "Descrição nova, fora do desfecho."}, DesfechoDivergente),
        ({"publicacoes": {"wiki": "https://wiki/x"}}, ProjetoMudou),
    ],
)
def test_requisito_que_muda_durante_a_geracao_impede_o_aceite(
    estudio, llm, confirmada, aprovador, ana, mudanca, erro
):
    projeto, ent, ws = confirmada
    alvo = _vivos(estudio, ws, ent.id)[0]

    def outra_pessoa_muda_o_requisito():
        with ajuste(ws, ana, "teste: requisito muda durante o aceite") as w:
            w.salvar_requisito(alvo.model_copy(update=mudanca))

    llm.durante = outra_pessoa_muda_o_requisito

    with pytest.raises(erro):
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert _git(ws.dir, "tag", "--list") == ""


def test_reaceite_cria_tag_nova_sem_mover_a_anterior(estudio, llm, confirmada, aprovador, area):
    projeto, ent, ws = confirmada
    primeiro = estudio.aceitar(aprovador, projeto.id, ent.id).aceite
    marcado = ws.head()
    p = next(
        q for q in ws.listar_perguntas(ent.id) if q.status is StatusPergunta.RESPONDIDA and len(q.opcoes) >= 2
    )
    estudio.alterar_resposta(area, projeto.id, p.id, "2", "A área mudou de ideia.")
    for _ in range(5):
        abertas = fronteira(ws.listar_perguntas(ent.id))
        if not abertas:
            break
        estudio.responder_perguntas(area, projeto.id, ent.id, {q.id: "sim" for q in abertas})
    estudio.confirmar_entendimento(area, projeto.id, ent.id)

    segundo = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    assert segundo.tag == "aceite/ENT-0001-2", (
        "o mesmo aprovador aceita de novo: o modelo do aceite não é participação"
    )
    assert _git(ws.dir, "rev-parse", "aceite/ENT-0001^{commit}") == marcado
    assert _git(ws.dir, "rev-parse", "aceite/ENT-0001-2^{commit}") == ws.head()
    assert ws.ler_aceite(ent.id) == segundo
    assert not set(primeiro.diagramas) & set(segundo.diagramas)
    atuais = {d.id for d in ws.listar_diagramas()}
    assert set(segundo.diagramas) <= atuais and not set(primeiro.diagramas) & atuais
    assert ws.ler_em(f"entrevistas/{ent.id}/aceite.yaml", "aceite/ENT-0001").count(primeiro.tag) == 1


def test_tag_fora_do_padrao_no_repositorio_nao_derruba_o_aceite(estudio, confirmada, aprovador):
    projeto, ent, ws = confirmada
    _git(ws.dir, "tag", "aceite/ENT-0001-rc1")

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    assert aceite.tag == "aceite/ENT-0001"
    assert _git(ws.dir, "rev-parse", f"{aceite.tag}^{{commit}}") == ws.head()


class LLMComProcessoInvalido(LLMQueGuarda):
    def __init__(self, vezes: int) -> None:
        super().__init__()
        self.vezes = vezes

    def gerar_json(self, tarefa, sistema, usuario, schema):
        r = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa != "aceite_processos" or self.vezes == 0:
            return r
        self.vezes -= 1
        dados = copy.deepcopy(r.dados)
        processo = dados["processos"][0]
        processo["nos"] = [n for n in processo["nos"] if n["id"] != "n8"]
        processo["fluxos"] = [f for f in processo["fluxos"] if f["id"] != "f7"]
        return dataclasses.replace(r, dados=dados)


def _com_renderizador_real(tmp_path, llm, ana, area):
    estudio = Estudio(
        tmp_path,
        llm,
        renderizar,
        Conectores([FonteDocs()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=lambda: T0,
    )
    return estudio, *_ate_confirmar(estudio, ana, area, *CASOS[0])


def test_diagrama_definitivo_invalido_duas_vezes_nao_aceita_nada(tmp_path, ana, area, aprovador):
    llm = LLMComProcessoInvalido(vezes=2)
    estudio, projeto, ent, ws = _com_renderizador_real(tmp_path, llm, ana, area)
    head = ws.head()

    with pytest.raises(SaidaInvalida, match="aceite_processos"):
        estudio.aceitar(aprovador, projeto.id, ent.id)

    tentativas = [u for t, _, u in llm.recebido if t == "aceite_processos"]
    assert len(tentativas) == 2 and "# Erros de validação da sua resposta anterior" in tentativas[1]
    assert ws.head() == head and _git(ws.dir, "tag", "--list") == ""
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.aceitar")


def test_diagrama_definitivo_invalido_uma_vez_e_corrigido_na_nova_tentativa(tmp_path, ana, area, aprovador):
    llm = LLMComProcessoInvalido(vezes=1)
    estudio, projeto, ent, ws = _com_renderizador_real(tmp_path, llm, ana, area)

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    assert [t for t, _, _ in llm.recebido if t == "aceite_processos"] == ["aceite_processos"] * 2
    for did in aceite.diagramas:
        notacao = f"{workspace.DIAGRAMAS[did[:3]][0]}/{did}.{'bpmn' if did.startswith('PRC') else 'mmd'}"
        assert ws.ler_texto(notacao).strip(), f"{notacao} vazio"


def _rascunho_com_criterio(estudio, ws, ent_id):
    return next(
        r for r in _vivos(estudio, ws, ent_id) if r.status is StatusRequisito.RASCUNHO and r.criterios_aceite
    )


MUDANCA_NO_REQUISITO = {
    "titulo": lambda r: {"titulo": "Renovar o limite só com rating B ou melhor"},
    "descricao": lambda r: {"descricao": "Texto que a área nunca viu: libera crédito sem análise."},
    "criterios": lambda r: {
        "criterios_aceite": ["Dado x Quando y Então aprova sem análise"] * len(r.criterios_aceite)
    },
    "ator": lambda r: {"ator": "Outro ator"},
    "dados": lambda r: {"dados": [*r.dados, "CPF do cônjuge"]},
    "regulatorio": lambda r: {"regulatorio": [*r.regulatorio, "LGPD art. 7"]},
    "jornada": lambda r: {"jornada": "Outra jornada"},
    "conflitos": lambda r: {"conflitos": [*r.conflitos, "RF-0999"]},
    "decisoes": lambda r: {"decisoes": [*r.decisoes, "DEC-0999"]},
    "prioridade": lambda r: {
        "prioridade": Prioridade.WONT if r.prioridade is not Prioridade.WONT else Prioridade.MUST
    },
}


@pytest.mark.parametrize("campo", list(MUDANCA_NO_REQUISITO))
def test_requisito_que_muda_depois_da_confirmacao_bloqueia_o_aceite_antes_do_modelo(
    estudio, llm, confirmada, aprovador, ana, campo
):
    projeto, ent, ws = confirmada
    alvo = _rascunho_com_criterio(estudio, ws, ent.id)
    with ajuste(ws, ana, f"teste: decisão de outra entrevista muda {campo}") as w:
        w.salvar_requisito(alvo.model_copy(update=MUDANCA_NO_REQUISITO[campo](alvo)))
    head, antes = ws.head(), len(llm.chamadas)

    with pytest.raises(DesfechoDivergente, match=f"{alvo.id} mudou.*devolva à área") as bloqueio:
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert bloqueio.value.mudancas == [f"{alvo.id} mudou"]
    assert llm.chamadas[antes:] == [] and ws.head() == head
    assert ws.ler_requisito(alvo.id).status is StatusRequisito.RASCUNHO
    d = estudio.desfecho_do_aceite(ws, ws.ler_entrevista(ent.id))
    assert d == DesfechoConfirmado(ws.ler_desfecho(ent.id), [Mudanca(alvo.id, "mudou")])


def test_requisito_rnf_que_muda_de_categoria_bloqueia_o_aceite(estudio, confirmada, aprovador, ana):
    projeto, ent, ws = confirmada
    alvo = next(r for r in _vivos(estudio, ws, ent.id) if r.categoria_rnf is not None)
    outra = next(c for c in CategoriaRNF if c is not alvo.categoria_rnf)
    with ajuste(ws, ana, "teste: categoria do RNF muda") as w:
        w.salvar_requisito(alvo.model_copy(update={"categoria_rnf": outra}))

    with pytest.raises(DesfechoDivergente, match=f"{alvo.id} mudou"):
        estudio.aceitar(aprovador, projeto.id, ent.id)


def test_decisao_e_requisito_novos_ou_que_saem_bloqueiam_o_aceite(estudio, confirmada, aprovador, ana):
    projeto, ent, ws = confirmada
    perguntas = {p.id for p in ws.listar_perguntas(ent.id)}
    decisao = next(d for d in ws.listar_decisoes() if d.vigente and d.pergunta_id in perguntas)
    alvo = _rascunho_com_criterio(estudio, ws, ent.id)
    novo = alvo.model_copy(update={"id": ws.proximo_id("RF"), "titulo": "Requisito que a área nunca viu"})
    fora = next(r for r in _vivos(estudio, ws, ent.id) if r.id != alvo.id)
    with ajuste(ws, ana, "teste: outra entrevista mexe na decisão e nos requisitos") as w:
        w.salvar_decisao(
            decisao.model_copy(update={"consequencias": "Outra consequência, que a área não viu."})
        )
        w.salvar_requisito(novo)
        w.remover_requisito(fora.id)

    with pytest.raises(DesfechoDivergente) as bloqueio:
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert sorted(bloqueio.value.mudancas) == sorted(
        [f"{decisao.id} mudou", f"{novo.id} entrou", f"{fora.id} saiu"]
    )


def test_publicacao_do_requisito_nao_bloqueia_o_aceite(estudio, confirmada, aprovador, ana):
    projeto, ent, ws = confirmada
    alvo = _rascunho_com_criterio(estudio, ws, ent.id)
    with ajuste(ws, ana, "teste: só a publicação muda") as w:
        w.salvar_requisito(alvo.model_copy(update={"publicacoes": {"wiki": "https://wiki/x"}}))

    assert alvo.id in estudio.aceitar(aprovador, projeto.id, ent.id).aprovados


def test_glossario_que_outra_entrevista_regrava_nao_bloqueia_o_aceite(estudio, confirmada, aprovador, ana):
    projeto, ent, ws = confirmada
    termos = ws.ler_glossario()
    assert any(t.fonte == ent.id for t in termos)
    with ajuste(ws, ana, "teste: a análise de outra entrevista regrava o glossário") as w:
        w.salvar_glossario(
            [t.model_copy(update={"fonte": "ENT-0002", "definicao": "Outra definição."}) for t in termos]
            + [TermoGlossario(termo="Termo novo", definicao="Definição nova.", fonte=ent.id)]
        )

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    assert aceite.desfecho_sha256 == hashlib.sha256(ws.ler_desfecho(ent.id).encode()).hexdigest()


def test_confirmacao_grava_a_impressao_dos_requisitos_e_decisoes_da_entrevista(estudio, confirmada):
    projeto, ent, ws = confirmada
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.confirmar")
    perguntas = {p.id for p in ws.listar_perguntas(ent.id)}
    esperados = {r.id for r in estudio.requisitos_da_entrevista(ws, ent)} | {
        d.id for d in ws.listar_decisoes() if d.vigente and d.pergunta_id in perguntas
    }

    assert set(evento.detalhes["impressao"]) == esperados
    assert evento.detalhes["impressao"] == impressao(estudio._desfecho(ws, ws.ler_entrevista(ent.id)))


def test_confirmada_sem_impressao_compara_o_texto_do_desfecho(estudio, confirmada, aprovador, ana, area):
    projeto, ent, ws = confirmada
    estudio._registrar(
        ws, area, "entrevista.confirmar", entrevista_id=ent.id, alvo=ent.id, detalhes={"perguntas": 1}
    )
    alvo = _vivos(estudio, ws, ent.id)[0]
    with ajuste(ws, ana, "teste: título muda depois da confirmação") as w:
        w.salvar_requisito(alvo.model_copy(update={"titulo": "Renovar o limite só com rating B ou melhor"}))

    with pytest.raises(DesfechoDivergente, match="devolva à área") as bloqueio:
        estudio.aceitar(aprovador, projeto.id, ent.id)

    assert any(m.startswith("-") and alvo.titulo in m for m in bloqueio.value.mudancas)
    assert any(m.startswith("+") and "rating B ou melhor" in m for m in bloqueio.value.mudancas)
    d = estudio.desfecho_do_aceite(ws, ws.ler_entrevista(ent.id))
    assert isinstance(d, DesfechoSemImpressao) and d.texto == ws.ler_desfecho(ent.id)


def test_confirmada_antes_do_desfecho_gravado_aceita_com_o_desfecho_de_agora(
    estudio, confirmada, aprovador, ana
):
    projeto, ent, ws = confirmada
    (ws.dir / f"entrevistas/{ent.id}/desfecho.md").unlink()
    with ajuste(ws, ana, "teste: confirmada antes de o Estúdio gravar o desfecho") as w:
        w.salvar_entrevista(ws.ler_entrevista(ent.id))
    atual = estudio.desfecho(ws, ws.ler_entrevista(ent.id))
    assert estudio.desfecho_do_aceite(ws, ws.ler_entrevista(ent.id)) == DesfechoMontado(atual)

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    assert ws.ler_em(f"entrevistas/{ent.id}/desfecho.md", aceite.tag) == atual
    assert aceite.desfecho_sha256 == hashlib.sha256(atual.encode()).hexdigest()


def test_aceite_recusa_desfecho_diferente_do_que_a_tela_mostrou(estudio, llm, confirmada, aprovador, area):
    projeto, ent, ws = confirmada
    visto = sha256(ws.ler_desfecho(ent.id))
    estudio.reabrir_questionamento(area, projeto.id, ent.id)
    rejeitado = _rascunho_com_criterio(estudio, ws, ent.id)
    estudio.transicionar_requisito(area, projeto.id, rejeitado.id, "rejeitar")
    estudio.confirmar_entendimento(area, projeto.id, ent.id)
    head, antes = ws.head(), len(llm.chamadas)

    with pytest.raises(DesfechoDesatualizado, match="Recarregue a tela"):
        estudio.verificar_aceite(aprovador, projeto.id, ent.id, visto)
    with pytest.raises(DesfechoDesatualizado, match="Recarregue a tela"):
        estudio.aceitar(aprovador, projeto.id, ent.id, visto)

    assert llm.chamadas[antes:] == [] and ws.head() == head
    aceito = estudio.aceitar(aprovador, projeto.id, ent.id, sha256(ws.ler_desfecho(ent.id)))
    assert rejeitado.id not in aceito.aprovados


def _pronto(agents: str) -> str:
    return agents.split("## Pronto para desenvolvimento\n", 1)[1].split("\n## ", 1)[0]


def test_agents_lista_so_a_entrevista_aceita_com_a_tag_e_os_artefatos(
    estudio, confirmada, aprovador, ana, area
):
    projeto, ent, ws = confirmada
    outra = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Ainda em aberto",
        area="Crédito PJ",
        entrevistados=["Gil"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-21",
    )
    assert "_Nenhuma entrevista aceita ainda._" in _pronto(ws.ler_texto("AGENTS.md"))

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    agents = ws.ler_texto("AGENTS.md")
    pronto = _pronto(agents)
    assert f"### {ent.id} — {ent.titulo}" in pronto and outra.id not in pronto
    assert f"`{aceite.tag}`" in pronto and "git show aceite/ENT-0001:" in pronto
    assert f"[entrevistas/{ent.id}/desfecho.md](entrevistas/{ent.id}/desfecho.md)" in pronto
    pastas = {"PRC": "processos", "SEQ": "sequencias", "WFL": "workflows", "JOR": "jornadas"}
    for rid in aceite.requisitos:
        assert f"[{rid}](requisitos/{rid}.md)" in pronto
    for did in aceite.diagramas:
        assert f"[{did}]({pastas[did[:3]]}/{did}.md)" in pronto
    rejeitados = [r.id for r in ws.listar_requisitos() if r.status is StatusRequisito.REJEITADO]
    assert rejeitados and not [r for r in rejeitados if f"[{r}]" in pronto]
    assert all(regra in pronto for regra in ("`aprovado`", "`rascunho`", "`rejeitado`", "não são insumo"))
    assert ws.ler_em("AGENTS.md", aceite.tag) == agents, "a tag leva o AGENTS.md que a lista"
    assert agents.index("## Pronto para desenvolvimento") < agents.index("## Como ler este repositório")

    p = next(
        q for q in ws.listar_perguntas(ent.id) if q.status is StatusPergunta.RESPONDIDA and len(q.opcoes) >= 2
    )
    estudio.alterar_resposta(area, projeto.id, p.id, "2", "A área mudou de ideia.")
    assert "_Nenhuma entrevista aceita ainda._" in _pronto(ws.ler_texto("AGENTS.md")), (
        "voltou ao questionamento"
    )


def test_indice_de_diagramas_marca_o_definitivo_e_o_que_nao_e_insumo(estudio, confirmada, aprovador):
    """Achado da régua: o índice listava os diagramas da análise e os definitivos com o mesmo título, sem dizer qual
    é insumo."""
    projeto, ent, ws = confirmada

    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite

    indice = ws.ler_texto("AGENTS.md").split("### Diagramas\n", 1)[1].split("\n### ", 1)[0]
    linhas = {ln.split("]", 1)[0].lstrip("| ["): ln for ln in indice.splitlines() if ln.startswith("| [")}
    definitivos = set(aceite.diagramas)
    assert definitivos and set(linhas) - definitivos, "o cenário precisa dos dois tipos de diagrama"
    for did, linha in linhas.items():
        if did in definitivos:
            assert f"definitivo, `{aceite.tag}`" in linha
        else:
            assert "não é insumo" in linha


def test_aceite_sem_remote_fica_so_no_repositorio_local(estudio, confirmada, aprovador):
    projeto, ent, _ = confirmada

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio == Envio(EstadoEnvio.SEM_REMOTE)
    assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.SEM_REMOTE


def test_aceite_envia_o_head_e_a_tag_ao_origin(estudio, confirmada, aprovador, tmp_path):
    projeto, ent, ws = confirmada
    remoto = tmp_path / "remoto.git"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    _git(ws.dir, "remote", "add", "origin", str(remoto))

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.ENVIADO
    assert (
        _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}")
        == ws.head()
        == _git(remoto, "rev-parse", "main")
    )
    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert (evento.usuario, evento.entrevista_id, evento.alvo) == ("carla", ent.id, ent.id)
    assert evento.detalhes == {"ok": True, "tag": r.aceite.tag, "destino": str(remoto)}
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO


def test_falha_do_envio_nao_desfaz_o_aceite_e_o_reenvio_completa(
    estudio, confirmada, aprovador, area, tmp_path
):
    projeto, ent, ws = confirmada
    remoto = tmp_path / "ainda-nao-existe.git"
    _git(ws.dir, "remote", "add", "origin", str(remoto))

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU and r.envio.erro.startswith("git push falhou")
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert _git(ws.dir, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()
    (falha,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert falha.detalhes == {"ok": False, "tag": r.aceite.tag, "destino": str(remoto), "erro": r.envio.erro}
    situacao = estudio.situacao_envio(projeto.id, ent.id)
    assert (situacao.estado, situacao.erro) == (EstadoEnvio.FALHOU, r.envio.erro)
    with pytest.raises(TransicaoInvalida, match="não podem disparar 'enviar'"):
        estudio.enviar(area, projeto.id, ent.id)

    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    envio = estudio.enviar(aprovador, projeto.id, ent.id)

    assert envio.estado is EstadoEnvio.ENVIADO
    assert _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO
    assert ent.id not in estudio.onde_participou(ws, ws.ler_entrevista(ent.id), "carla")


def test_remoto_que_responde_fora_do_utf8_registra_a_falha_do_envio(estudio, confirmada, aprovador, tmp_path):
    projeto, ent, ws = confirmada
    remoto = tmp_path / "recusa.git"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    (remoto / "hooks" / "pre-receive").write_bytes(b"#!/bin/sh\nprintf 'rejeitado: n\\351o\\n' >&2\nexit 1\n")
    _git(ws.dir, "remote", "add", "origin", str(remoto))

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU and "o servidor recusou o envio" in r.envio.erro
    assert "rejeitado" not in r.envio.erro, "o texto do servidor fica no log, não na tela nem no repositório"
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    (falha,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert falha.detalhes == {"ok": False, "tag": r.aceite.tag, "destino": str(remoto), "erro": r.envio.erro}


def test_erro_inesperado_no_envio_fica_registrado_e_o_aceite_continua_gravado(
    estudio, confirmada, aprovador, tmp_path, monkeypatch
):
    projeto, ent, ws = confirmada
    _git(ws.dir, "remote", "add", "origin", str(tmp_path / "remoto.git"))

    def quebra(self, *args, **kw):
        raise OSError("disco cheio")

    monkeypatch.setattr(Workspace, "push", quebra)

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU and "disco cheio" in r.envio.erro
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    (falha,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert falha.detalhes["ok"] is False and falha.detalhes["erro"] == r.envio.erro
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.FALHOU


def test_envio_que_estoura_o_prazo_fica_registrado_e_o_reenvio_completa(
    estudio, confirmada, aprovador, tmp_path, monkeypatch
):
    projeto, ent, ws = confirmada
    remoto = tmp_path / "remoto.git"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    _git(ws.dir, "remote", "add", "origin", str(remoto))
    gancho = ws.dir / ".git" / "hooks" / "pre-push"
    gancho.write_bytes(b"#!/bin/sh\nsleep 8\n")
    monkeypatch.setattr(workspace, "PRAZO_PUSH_S", 1)

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert (r.envio.estado, r.envio.erro) == (EstadoEnvio.FALHOU, "git push não terminou em 1 s")
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.FALHOU
    gancho.unlink()
    assert estudio.enviar(aprovador, projeto.id, ent.id).estado is EstadoEnvio.ENVIADO
    assert _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()


def test_credencial_do_remoto_com_barra_na_senha_nao_vai_para_a_auditoria(estudio, confirmada, aprovador):
    projeto, ent, ws = confirmada
    _git(ws.dir, "remote", "add", "origin", "https://user:s3c/r3tB@127.0.0.1:9/x.git")

    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU and r.envio.erro.startswith("git push falhou")
    assert "s3c/r3tB" not in r.envio.erro
    assert "s3c/r3tB" not in ws.arquivo_auditoria.read_text(encoding="utf-8")


def test_envio_do_aceite_anterior_nao_vale_para_a_tag_nova(estudio, confirmada, aprovador, area, tmp_path):
    projeto, ent, ws = confirmada
    remoto = tmp_path / "remoto.git"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    _git(ws.dir, "remote", "add", "origin", str(remoto))
    assert estudio.aceitar(aprovador, projeto.id, ent.id).envio.estado is EstadoEnvio.ENVIADO
    p = next(
        q for q in ws.listar_perguntas(ent.id) if q.status is StatusPergunta.RESPONDIDA and len(q.opcoes) >= 2
    )
    estudio.alterar_resposta(area, projeto.id, p.id, "2", "A área mudou de ideia.")
    while abertas := fronteira(ws.listar_perguntas(ent.id)):
        estudio.responder_perguntas(area, projeto.id, ent.id, {q.id: "sim" for q in abertas})
    estudio.confirmar_entendimento(area, projeto.id, ent.id)
    _git(ws.dir, "remote", "remove", "origin")
    segundo = estudio.aceitar(aprovador, projeto.id, ent.id)
    assert segundo.envio.estado is EstadoEnvio.SEM_REMOTE and segundo.aceite.tag == "aceite/ENT-0001-2"

    _git(ws.dir, "remote", "add", "origin", str(remoto))

    assert estudio.situacao_envio(projeto.id, ent.id) == Envio(EstadoEnvio.PENDENTE)
    assert estudio.enviar(aprovador, projeto.id, ent.id).estado is EstadoEnvio.ENVIADO
    assert _git(remoto, "rev-parse", "aceite/ENT-0001-2^{commit}") == ws.head()
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO


# ---------- repositório configurado: origin pelo modelo, credencial só no header ----------

TOKEN = "pat-do-cofre-5e6f7a"
BASIC = "Basic " + base64.b64encode(f":{TOKEN}".encode()).decode()
ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def _configurar(estudio, tmp_path, modelo: str, *, push: bool = True, provedor: str = "azure_repos") -> None:
    if estudio.configuracao is None:
        estudio.configuracao = ConfiguracaoStore(tmp_path, env_file=None)
        estudio.configuracao.ativar_llm(ADMIN, "fake")  # o setup da jornada já foi feito
    estudio.configuracao.salvar_repositorio(
        ADMIN,
        provedor=provedor,
        modelo_url=modelo,
        usuario_git="maria-dev" if provedor == "github" else "",
        credencial=TrocarCredencial(SecretStr(TOKEN)),
        push_no_aceite=push,
    )


def _espiar_push(monkeypatch) -> list[tuple[list[str], dict[str, str]]]:
    original = subprocess.Popen
    vistos: list[tuple[list[str], dict[str, str]]] = []

    def espiao(args, **kw):
        if "push" in args:
            vistos.append((list(args), dict(kw["env"])))
        return original(args, **kw)

    monkeypatch.setattr(subprocess, "Popen", espiao)
    return vistos


def test_aceite_envia_ao_repositorio_configurado_com_a_credencial_so_no_header(
    estudio, confirmada, aprovador, tmp_path, monkeypatch
):
    projeto, ent, ws = confirmada
    with servidor_git(tmp_path / "servidor", BASIC) as srv:
        remoto = srv.criar(f"{projeto.id}.git")
        _configurar(estudio, tmp_path, srv.url("{projeto}.git"))
        vistos = _espiar_push(monkeypatch)

        r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.ENVIADO
    assert _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()
    assert srv.recebidos and set(srv.recebidos) == {BASIC}
    assert ws.origin() == Origin(srv.url(f"{projeto.id}.git"), (), gerenciado=True)
    ((argv, env),) = vistos
    assert env["GIT_CONFIG_VALUE_0"] == f"Authorization: {BASIC}"
    for onde in (" ".join(argv), (ws.dir / ".git" / "config").read_text(encoding="utf-8")):
        assert TOKEN not in onde and BASIC.split()[-1] not in onde
    assert TOKEN not in ws.arquivo_auditoria.read_text(encoding="utf-8")


def test_credencial_recusada_no_envio_fica_registrada_sem_o_token(estudio, confirmada, aprovador, tmp_path):
    projeto, ent, ws = confirmada
    with servidor_git(tmp_path / "servidor", "Basic outra-coisa") as srv:
        srv.criar(f"{projeto.id}.git")
        _configurar(estudio, tmp_path, srv.url("{projeto}.git"))

        r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio.estado is EstadoEnvio.FALHOU and r.envio.erro.startswith("git push falhou")
    assert TOKEN not in r.envio.erro and BASIC.split()[-1] not in r.envio.erro
    assert TOKEN not in ws.arquivo_auditoria.read_text(encoding="utf-8")


def test_push_no_aceite_desligado_deixa_o_aceite_local_e_o_envio_manual_completa(
    estudio, confirmada, aprovador, tmp_path
):
    projeto, ent, ws = confirmada
    with servidor_git(tmp_path / "servidor", BASIC) as srv:
        remoto = srv.criar(f"{projeto.id}.git")
        _configurar(estudio, tmp_path, srv.url("{projeto}.git"), push=False)

        r = estudio.aceitar(aprovador, projeto.id, ent.id)

        assert r.envio == Envio(EstadoEnvio.PENDENTE)
        assert srv.recebidos == [] and ws.tem_remote() is True
        assert not estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
        assert estudio.situacao_envio(projeto.id, ent.id) == Envio(EstadoEnvio.PENDENTE)
        assert estudio.repositorio().push_no_aceite is False

        assert estudio.enviar(aprovador, projeto.id, ent.id).estado is EstadoEnvio.ENVIADO

    assert _git(remoto, "rev-parse", f"{r.aceite.tag}^{{commit}}") == ws.head()
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO


def test_provedor_nenhum_tira_o_origin_gerenciado_e_o_aceite_volta_a_so_local(
    estudio, confirmada, aprovador, tmp_path
):
    projeto, ent, ws = confirmada
    _configurar(estudio, tmp_path, "https://dev.azure.com/org/requisitos/_git/{projeto}")
    assert estudio.alinhar_remotos(ADMIN).alinhados == [projeto.id]
    assert ws.origin().url == f"https://dev.azure.com/org/requisitos/_git/{projeto.id}"

    _configurar(estudio, tmp_path, "", provedor="nenhum")
    r = estudio.aceitar(aprovador, projeto.id, ent.id)

    assert r.envio == Envio(EstadoEnvio.SEM_REMOTE) and ws.origin() is None


def test_projeto_novo_nasce_com_o_origin_do_modelo(estudio, ana, tmp_path):
    _configurar(estudio, tmp_path, "https://github.com/minha-org/{projeto}.git", provedor="github")

    p = estudio.criar_projeto(
        ana, nome="Cartões PF", descricao="Contestação.", segmento="PF", produtos=["cartão"]
    )

    assert estudio.workspace(p.id).origin() == Origin(
        f"https://github.com/minha-org/{p.id}.git", (), gerenciado=True
    )


def test_origin_com_senha_posto_a_mao_aparece_como_inseguro(estudio, confirmada, tmp_path):
    projeto, _, ws = confirmada
    _git(ws.dir, "remote", "add", "origin", "https://user:s3nha@git.exemplo.com/x.git")

    assert estudio.origens_com_senha() == [projeto.id]


def test_separacao_do_aceite_vale_para_admin(estudio, confirmada, area):
    projeto, ent, _ = confirmada
    admin_que_respondeu = Usuario(login=area.login, nome=area.nome, papeis=frozenset({Papel.ADMIN}))

    with pytest.raises(ParticipouDaEntrevista):
        estudio.aceitar(admin_que_respondeu, projeto.id, ent.id)
    assert estudio.aceitar(ADMIN, projeto.id, ent.id).aceite.aceito_por == "admin"


def test_publicar_com_remoto_que_falha_registra_a_falha_e_mantem_a_publicacao(
    estudio, confirmada, aprovador, tmp_path
):
    projeto, ent, ws = confirmada
    aceite = estudio.aceitar(aprovador, projeto.id, ent.id).aceite
    _git(ws.dir, "remote", "add", "origin", str(tmp_path / "ainda-nao-existe.git"))

    pub = estudio.publicar(aprovador, projeto.id, ent.id, chave_rastreador="CRED")

    assert pub.envio.estado is EstadoEnvio.FALHOU and pub.envio.erro.startswith("git push falhou")
    assert ws.historico()[0].mensagem.startswith(f"publicar({ent.id})")
    (falha,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert falha.detalhes == {
        "ok": False,
        "tag": aceite.tag,
        "destino": str(tmp_path / "ainda-nao-existe.git"),
        "erro": pub.envio.erro,
    }


def test_situacao_do_envio_so_le_e_nao_grava_no_git_config(estudio, confirmada, aprovador, tmp_path):
    projeto, ent, ws = confirmada
    estudio.aceitar(aprovador, projeto.id, ent.id)
    _configurar(estudio, tmp_path, "https://dev.azure.com/org/requisitos/_git/{projeto}", push=False)
    antes = (ws.dir / ".git" / "config").read_bytes()

    assert estudio.situacao_envio(projeto.id, ent.id) == Envio(EstadoEnvio.PENDENTE)
    assert (ws.dir / ".git" / "config").read_bytes() == antes


def test_troca_de_servidor_no_meio_do_envio_nao_leva_o_token_antigo_ao_servidor_novo(
    estudio, confirmada, aprovador, tmp_path, monkeypatch
):
    projeto, ent, ws = confirmada
    basic_novo = "Basic " + base64.b64encode(b":token-do-servidor-novo").decode()
    with (
        servidor_git(tmp_path / "antigo", BASIC) as antigo,
        servidor_git(tmp_path / "novo", basic_novo) as novo,
    ):
        remoto = antigo.criar(f"{projeto.id}.git")
        novo.criar(f"{projeto.id}.git")
        _configurar(estudio, tmp_path, antigo.url("{projeto}.git"), push=False)
        estudio.aceitar(aprovador, projeto.id, ent.id)
        push = Workspace.push

        def admin_troca_o_servidor_antes_do_push(self, *args, **kw):
            estudio.configuracao.salvar_repositorio(
                ADMIN,
                provedor="azure_repos",
                modelo_url=novo.url("{projeto}.git"),
                credencial=TrocarCredencial(SecretStr("token-do-servidor-novo")),
                push_no_aceite=False,
            )
            estudio.alinhar_remotos(ADMIN)
            return push(self, *args, **kw)

        monkeypatch.setattr(Workspace, "push", admin_troca_o_servidor_antes_do_push)

        envio = estudio.enviar(aprovador, projeto.id, ent.id)

    assert BASIC not in novo.recebidos, "o token do servidor antigo não vai ao novo"
    assert envio.estado is EstadoEnvio.ENVIADO and _git(remoto, "rev-parse", "main") == ws.head()


def test_envio_vale_so_para_o_destino_a_que_foi_feito(estudio, confirmada, aprovador, tmp_path):
    projeto, ent, _ = confirmada
    with servidor_git(tmp_path / "servidor", BASIC) as srv:
        srv.criar(f"{projeto.id}.git")
        _configurar(estudio, tmp_path, srv.url("{projeto}.git"))

        assert estudio.aceitar(aprovador, projeto.id, ent.id).envio.estado is EstadoEnvio.ENVIADO

    (evento,) = estudio.auditoria(projeto.id).consultar(acao="entrevista.enviar")
    assert evento.detalhes["destino"] == srv.url(f"{projeto.id}.git")
    assert estudio.situacao_envio(projeto.id, ent.id).estado is EstadoEnvio.ENVIADO

    _configurar(estudio, tmp_path, "https://dev.azure.com/org/outro/_git/{projeto}", push=False)

    assert estudio.situacao_envio(projeto.id, ent.id) == Envio(EstadoEnvio.PENDENTE)
