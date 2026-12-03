import threading
from datetime import timedelta
from pathlib import Path

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Segmento, StatusConversa, StatusEntrevista, TurnoAbertura, TurnoFala
from estudio.domain.states import TransicaoInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.conversa import TurnoForaDeOrdem
from estudio.servicos import PRAZO_CONVERSA, ConversaSemLeitura, Estudio
from estudio.store.auditoria import LogAuditoria
from estudio.store.conversas import ACAO_APAGADA, ConversaIlegivel, Conversas

from .conftest import AGORA, renderizar_falso
from .test_conversa_servicos import ENQ, INTENCAO


class Relogio:
    def __init__(self) -> None:
        self.agora = AGORA

    def __call__(self):
        return self.agora


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def estudio(tmp_path, relogio):
    return Estudio(
        tmp_path,
        LLMFake(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=relogio,
    )


@pytest.fixture
def pid(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="x", segmento=Segmento.PJ, produtos=["capital de giro"]
    ).id


def _em_entrevista(estudio, ana, pid) -> str:
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO).id
    estudio.responder_conversa(ana, pid, ent)
    estudio.confirmar_enquadramento(ana, pid, ent, ENQ)
    estudio.responder_conversa(ana, pid, ent)
    return ent


def test_prazo_padrao_e_de_sete_dias():
    assert PRAZO_CONVERSA == timedelta(days=7)


def test_conversas_em_andamento_listam_situacao_e_quando_expiram(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    relogio.agora = AGORA + timedelta(hours=5)
    estudio.falar(ana, pid, ent, "O gerente PJ pede a renovação.")
    (andamento,) = estudio.conversas_em_andamento(pid)
    assert (andamento.entrevista.id, andamento.status, andamento.turnos) == (
        ent,
        StatusConversa.ELICITANDO,
        5,
    )
    assert andamento.ultima_atividade == AGORA + timedelta(hours=5)
    assert andamento.expira_em == AGORA + timedelta(hours=5) + PRAZO_CONVERSA


def test_conversa_parada_alem_do_prazo_expira_e_a_entrevista_volta_a_criada(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    ativa = _em_entrevista(estudio, ana, pid)
    relogio.agora = AGORA + PRAZO_CONVERSA - timedelta(minutes=1)
    estudio.falar(ana, pid, ativa, "Esta conversa segue viva.")
    relogio.agora = AGORA + PRAZO_CONVERSA + timedelta(minutes=1)

    assert estudio.expirar_conversas() == [(pid, ent)]
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent).status is StatusEntrevista.CRIADA
    assert ws.ler_entrevista(ativa).status is StatusEntrevista.EM_ENTREVISTA
    assert not estudio.conversas.arquivo(pid, ent).exists()
    (apagada,) = estudio.auditoria(pid).consultar(acao=ACAO_APAGADA, entrevista_id=ent)
    assert apagada.usuario == "sistema" and apagada.detalhes["motivo"] == "expirou"
    commit = ws.historico()[0]
    assert commit.mensagem.startswith(f"entrevista({ent}): a conversa expirou") and commit.autor == "Estúdio"
    assert [a.entrevista.id for a in estudio.conversas_em_andamento(pid)] == [ativa]

    estudio.abrir_conversa(ana, pid, ent, "Recomeço a conversa com a intenção de novo.")
    estudio.responder_conversa(ana, pid, ent)
    estudio.conversas.ler(ws, ent)
    assert estudio.conversa(pid, ent).status is StatusConversa.ENQUADRANDO


def test_conversa_suficiente_espera_a_analise_e_nao_expira(estudio, ana, pid, relogio):
    ent = _em_entrevista(estudio, ana, pid)
    for texto in ("Primeira fala da área.", "Segunda fala da área.", "Terceira fala da área."):
        estudio.falar(ana, pid, ent, texto)
        estudio.responder_conversa(ana, pid, ent)
    estudio.encerrar_conversa(ana, pid, ent)
    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == []
    assert estudio.workspace(pid).ler_entrevista(ent).status is StatusEntrevista.EM_ENTREVISTA


def _adulterar(estudio, pid, ent) -> None:
    arquivo = estudio.conversas.arquivo(pid, ent)
    arquivo.write_bytes(arquivo.read_bytes().replace(b"capital de giro", b"capital de risco"))


def test_conversa_ilegivel_aparece_na_lista_e_nao_para_a_expiracao_das_outras(estudio, ana, pid, relogio):
    outro = estudio.criar_projeto(
        ana, nome="Zeta Cartões", descricao="x", segmento=Segmento.PF, produtos=["cartão"]
    ).id
    ruim = _em_entrevista(estudio, ana, pid)
    vizinha = _em_entrevista(estudio, ana, pid)
    de_outro = _em_entrevista(estudio, ana, outro)
    _adulterar(estudio, pid, ruim)

    lista = estudio.conversas_em_andamento(pid)
    ilegivel = next(a for a in lista if a.entrevista.id == ruim)
    assert isinstance(ilegivel, ConversaSemLeitura) and "não casa com a auditoria" in ilegivel.motivo
    assert {a.entrevista.id for a in lista} == {ruim, vizinha}

    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert sorted(estudio.expirar_conversas()) == sorted([(pid, vizinha), (outro, de_outro)])
    assert estudio.workspace(pid).ler_entrevista(ruim).status is StatusEntrevista.EM_ENTREVISTA


def test_turnos_gravados_fora_do_fluxo_deixam_a_conversa_ilegivel_e_a_expiracao_segue(
    estudio, ana, pid, relogio
):
    ruim = estudio.iniciar_conversa(ana, pid, INTENCAO).id
    vizinha = _em_entrevista(estudio, ana, pid)
    fora = TurnoFala(ts=AGORA, por="ana", nome="Ana Souza", texto="Fala gravada antes do enquadramento.")
    estudio.conversas.acrescentar(estudio.workspace(pid), "ana", ruim, fora)

    with pytest.raises(ConversaIlegivel, match="fora de ordem"):
        estudio.conversa(pid, ruim)
    ilegivel = next(a for a in estudio.conversas_em_andamento(pid) if a.entrevista.id == ruim)
    assert isinstance(ilegivel, ConversaSemLeitura) and "falar" in ilegivel.motivo
    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == [(pid, vizinha)]


def test_projeto_que_nao_abre_nao_para_a_expiracao_dos_outros(estudio, ana, pid, relogio):
    outro = estudio.criar_projeto(
        ana, nome="Zeta Cartões", descricao="x", segmento=Segmento.PF, produtos=["cartão"]
    ).id
    _em_entrevista(estudio, ana, pid)
    de_outro = _em_entrevista(estudio, ana, outro)
    ws = estudio.workspace(pid)
    (ws.dir / "entrevistas" / "ENT-0001" / "entrevista.yaml").write_text("titulo: [", encoding="utf-8")

    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == [(outro, de_outro)]


def _cair_uma_vez(monkeypatch, onde: str, arquivo: Path) -> None:
    armado = [True]

    def disparar() -> None:
        armado[0] = False
        raise PermissionError(32, f"queda ao {onde}")

    if onde == "registrar":
        original = LogAuditoria.registrar

        def registrar(self, usuario, acao, **kw):
            if armado[0] and acao == ACAO_APAGADA:
                disparar()
            return original(self, usuario, acao, **kw)

        monkeypatch.setattr(LogAuditoria, "registrar", registrar)
        return
    metodo = "replace" if onde == "renomear" else "unlink"
    original = getattr(Path, metodo)
    alvo = arquivo if onde == "renomear" else arquivo.with_suffix(".apagando")

    def preso(self, *a, **kw):
        if armado[0] and self == alvo:
            disparar()
        return original(self, *a, **kw)

    monkeypatch.setattr(Path, metodo, preso)


@pytest.mark.parametrize("onde", ["renomear", "registrar", "apagar"])
def test_apagar_interrompido_fica_pendente_e_a_expiracao_conclui_na_volta_seguinte(
    estudio, ana, pid, relogio, monkeypatch, onde
):
    ent = _em_entrevista(estudio, ana, pid)
    arquivo = estudio.conversas.arquivo(pid, ent)
    _cair_uma_vez(monkeypatch, onde, arquivo)
    relogio.agora = AGORA + 2 * PRAZO_CONVERSA
    assert estudio.expirar_conversas() == []
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent).status is StatusEntrevista.EM_ENTREVISTA

    no_disco = {p.name: p.read_bytes() for p in arquivo.parent.iterdir()}
    estudio.conversa(pid, ent)
    assert not isinstance(
        next(a for a in estudio.conversas_em_andamento(pid) if a.entrevista.id == ent), ConversaSemLeitura
    )
    assert {p.name: p.read_bytes() for p in arquivo.parent.iterdir()} == no_disco

    assert estudio.expirar_conversas() == [(pid, ent)]
    assert ws.ler_entrevista(ent).status is StatusEntrevista.CRIADA
    assert list(arquivo.parent.iterdir()) == []
    (apagada,) = estudio.auditoria(pid).consultar(acao=ACAO_APAGADA)
    assert apagada.detalhes == {"turnos": 4, "motivo": "expirou"}


def test_abrir_conversa_numa_entrevista_criada_com_conversa_orfa_limpa_e_registra(estudio, ana, pid):
    ent = estudio.criar_entrevista(
        ana, pid, titulo="Renovação", area="Crédito PJ", entrevistados=["Ana"], produto="capital de giro",
        segmento="PJ", data="2026-11-30",
    ).id  # fmt: skip
    ws = estudio.workspace(pid)
    orfa = TurnoAbertura(ts=AGORA, por="ana", nome="Ana Souza", texto="Conversa de antes da expiração.")
    estudio.conversas.acrescentar(ws, "ana", ent, orfa)

    estudio.abrir_conversa(ana, pid, ent, INTENCAO)
    (apagada,) = estudio.auditoria(pid).consultar(acao=ACAO_APAGADA, entrevista_id=ent)
    assert apagada.usuario == "sistema" and apagada.detalhes["turnos"] == 1
    c = estudio.conversa(pid, ent)
    assert len(c.turnos) == 1 and c.intencao.startswith("Quero que o cliente PJ")


def test_conversa_que_nao_chegou_a_abrir_aparece_e_expira_contando_da_criacao(
    estudio, ana, pid, relogio, monkeypatch
):
    def cair(self, *a, **kw):
        raise OSError("disco cheio antes da abertura")

    monkeypatch.setattr(Conversas, "acrescentar", cair)
    with pytest.raises(OSError):
        estudio.iniciar_conversa(ana, pid, INTENCAO)
    monkeypatch.undo()
    ws = estudio.workspace(pid)
    (e,) = ws.listar_entrevistas()
    assert e.status is StatusEntrevista.EM_ENTREVISTA

    (a,) = estudio.conversas_em_andamento(pid)
    assert (a.entrevista.id, a.turnos, a.ultima_atividade) == (e.id, 0, None)
    assert a.expira_em == e.criada_em + PRAZO_CONVERSA
    relogio.agora = AGORA + PRAZO_CONVERSA - timedelta(minutes=1)
    assert estudio.expirar_conversas() == []
    relogio.agora = AGORA + PRAZO_CONVERSA + timedelta(minutes=1)
    assert estudio.expirar_conversas() == [(pid, e.id)]
    assert ws.ler_entrevista(e.id).status is StatusEntrevista.CRIADA
    estudio.abrir_conversa(ana, pid, e.id, INTENCAO)
    assert estudio.conversa(pid, e.id).aguardando


def test_resposta_da_conversa_que_expirou_nao_cai_na_conversa_nova(estudio, ana, pid, relogio):
    llm, porta, entrou = estudio.llm, threading.Event(), threading.Event()

    class Lento:
        info = llm.info

        def gerar_json(self, *a):
            entrou.set()
            porta.wait(10)
            return llm.gerar_json(*a)

    estudio.llm = Lento()
    ent = estudio.iniciar_conversa(
        ana, pid, "Quero que o cliente PF conteste a compra do cartão pelo app."
    ).id
    erros: list[TransicaoInvalida] = []

    def responder() -> None:
        try:
            estudio.responder_conversa(ana, pid, ent)
        except TransicaoInvalida as e:
            erros.append(e)

    velho = threading.Thread(target=responder)
    velho.start()
    try:
        assert entrou.wait(5)
        relogio.agora = AGORA + 2 * PRAZO_CONVERSA
        assert estudio.expirar_conversas() == [(pid, ent)]
        estudio.abrir_conversa(ana, pid, ent, INTENCAO)
    finally:
        porta.set()
        velho.join(10)
    assert [type(e) for e in erros] == [TurnoForaDeOrdem]
    c = estudio.conversa(pid, ent)
    assert [t.tipo for t in c.turnos] == ["abertura"] and "renove o capital de giro" in c.intencao
