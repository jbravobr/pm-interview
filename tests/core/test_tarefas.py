"""Tarefas em segundo plano: reducer puro, armazém em JSON e executor sobre o LLM fake com latência."""

import logging
import queue
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estudio import progresso
from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import StatusEntrevista, StatusPergunta
from estudio.llm.fake import LLMFake
from estudio.servicos import Arquivo, Estudio
from estudio.tarefas import (
    FALHA_SEM_DESCRICAO,
    INTERROMPIDA,
    NAO_ENFILEIRADA,
    NAO_INICIADA,
    ArmazemTarefas,
    Cancelou,
    Concluiu,
    EstadoEtapa,
    EstadoTarefa,
    Etapa,
    EtapaIniciou,
    Executor,
    FalhaTarefa,
    Falhou,
    FilaTurnos,
    Iniciou,
    PedidoTurno,
    PediuCancelamento,
    Resultado,
    SituacaoTurno,
    Tarefa,
    TarefaEmAndamento,
    _Trabalhadores,
    aplicar,
)

from .conftest import renderizar_falso

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"
T0 = datetime(2026, 11, 29, 14, 2, tzinfo=UTC)
ETAPAS_ANALISE = [
    ("requisitos", "Requisitos"),
    ("processos", "Processos"),
    ("sequencias", "Sequências"),
    ("workflows", "Workflows"),
    ("jornadas", "Jornadas"),
    ("perguntas", "Perguntas"),
    ("sugerir_rnf", "Sugestões de RNF"),
    ("glossario", "Glossário"),
    ("gravar", "Gravação"),
]
ROTULOS = {"incorporar_resposta": "Incorporando respostas"}
P, R, F, X, S = (
    EstadoEtapa.PENDENTE,
    EstadoEtapa.RODANDO,
    EstadoEtapa.FEITA,
    EstadoEtapa.FALHOU,
    EstadoEtapa.PULADA,
)


# ---------- reducer ----------


def _tarefa(id_: str = "0" * 32, **extra) -> Tarefa:
    etapas = [
        Etapa(chave=c, rotulo=r)
        for c, r in [("requisitos", "Requisitos"), ("processos", "Processos"), ("gravar", "Gravação")]
    ]
    return Tarefa(
        id=id_,
        tipo="analise",
        titulo="Análise de ENT-0001",
        usuario="ana",
        projeto_id="credito-pj",
        entrevista_id="ENT-0001",
        etapas=etapas,
        criada_em=T0,
        **extra,
    )


def _seguir(t: Tarefa, *eventos) -> Tarefa:
    """Aplica os eventos um segundo depois do outro."""
    for i, evento in enumerate(eventos, 1):
        t = aplicar(t, evento, T0 + timedelta(seconds=i), ROTULOS)
    return t


def _estados(t: Tarefa) -> list[EstadoEtapa]:
    return [e.estado for e in t.etapas]


def test_reducer_sequencia_feliz():
    t = _seguir(_tarefa(), Iniciou(), EtapaIniciou("requisitos"))
    assert (t.estado, t.iniciada_em, t.etapa_atual.chave, t.fracao) == (
        EstadoTarefa.RODANDO,
        T0 + timedelta(seconds=1),
        "requisitos",
        0,
    )

    t = aplicar(t, EtapaIniciou("processos"), T0 + timedelta(seconds=5), ROTULOS)
    assert _estados(t) == [F, R, P] and t.fracao == pytest.approx(1 / 3)
    assert t.etapas[0].fim == t.etapas[1].inicio == T0 + timedelta(seconds=5)

    t = _seguir(t, EtapaIniciou("gravar"), Concluiu("ENT-0001 analisada", "/projetos/x", {"requisitos": 12}))
    assert t.estado is EstadoTarefa.CONCLUIDA and not t.ativa and t.etapa_atual is None
    assert _estados(t) == [F, F, F] and t.fracao == 1
    assert (t.mensagem, t.link, t.resultado) == ("ENT-0001 analisada", "/projetos/x", {"requisitos": 12})
    assert t.terminada_em == T0 + timedelta(seconds=2)


def test_reducer_repetir_chave_soma_chamadas_sem_etapa_nova():
    t = _seguir(_tarefa(), Iniciou(), EtapaIniciou("requisitos"), EtapaIniciou("requisitos"))
    assert len(t.etapas) == 3 and _estados(t) == [R, P, P]
    assert (t.etapas[0].chamadas, t.etapas[0].inicio) == (2, T0 + timedelta(seconds=2))

    t = _seguir(t, EtapaIniciou("processos"), EtapaIniciou("requisitos"))
    assert _estados(t) == [R, F, P] and t.etapas[0].chamadas == 3 and t.etapas[0].fim is None


def test_reducer_chave_desconhecida_vira_etapa_nova_no_fim():
    t = _seguir(
        _tarefa(), Iniciou(), EtapaIniciou("incorporar_resposta"), EtapaIniciou("incorporar_resposta")
    )
    nova = t.etapas[-1]
    assert (nova.chave, nova.rotulo, nova.estado, nova.chamadas) == (
        "incorporar_resposta",
        "Incorporando respostas",
        R,
        2,
    )
    t = _seguir(t, EtapaIniciou("avaliar_impacto"))
    assert [e.chave for e in t.etapas][-2:] == ["incorporar_resposta", "avaliar_impacto"]
    assert t.etapas[-1].rotulo == "avaliar_impacto" and _estados(t) == [P, P, P, F, R]


def test_reducer_concluir_pula_pendentes():
    t = _seguir(_tarefa(), Iniciou(), EtapaIniciou("requisitos"), Concluiu("pronto"))
    assert _estados(t) == [F, S, S] and t.fracao == 1


def test_reducer_falhar_e_cancelar_fecham_a_etapa_que_rodava():
    rodando = _seguir(_tarefa(), Iniciou(), EtapaIniciou("requisitos"), EtapaIniciou("processos"))
    falha = FalhaTarefa(status=502, titulo="LLM fora do ar", detalhe="Tente de novo em alguns minutos.")
    falhou = _seguir(rodando, Falhou(falha))
    assert falhou.estado is EstadoTarefa.FALHOU and falhou.falha == falha and _estados(falhou) == [F, X, P]

    cancelada = _seguir(rodando, PediuCancelamento(), PediuCancelamento(), Cancelou())
    assert cancelada.estado is EstadoTarefa.CANCELADA and _estados(cancelada) == [F, F, P]
    assert _seguir(_tarefa(), Cancelou()).estado is EstadoTarefa.CANCELADA


@pytest.mark.parametrize(
    ("antes", "evento", "mensagem"),
    [
        ([Iniciou()], Iniciou(), "não vale no estado rodando"),
        ([], EtapaIniciou("requisitos"), "não vale no estado na_fila"),
        ([], Concluiu("pronto"), "não vale no estado na_fila"),
        ([], PediuCancelamento(), "não vale no estado na_fila"),
        ([Iniciou()], Cancelou(), "sem pedido de cancelamento"),
        ([Iniciou(), Concluiu("pronto")], Falhou(INTERROMPIDA), "não vale no estado concluida"),
        ([Iniciou(), Concluiu("pronto")], EtapaIniciou("gravar"), "não vale no estado concluida"),
        ([Iniciou(), Concluiu("pronto")], PediuCancelamento(), "já terminou"),
        ([Cancelou()], Cancelou(), "já terminou"),
    ],
)
def test_reducer_transicao_invalida_levanta(antes, evento, mensagem):
    t = _seguir(_tarefa(), *antes)
    with pytest.raises(ValueError, match=mensagem):
        aplicar(t, evento, T0, ROTULOS)


def test_reducer_tarefa_nao_cancelavel_recusa_cancelamento():
    t = _tarefa(cancelavel=False)
    for antes, evento in [([], Cancelou()), ([Iniciou()], PediuCancelamento())]:
        with pytest.raises(ValueError, match="não pode ser cancelada"):
            aplicar(_seguir(t, *antes), evento, T0, ROTULOS)


def test_tarefa_recusa_chave_de_etapa_repetida():
    with pytest.raises(ValueError, match="chave repetida"):
        Tarefa.model_validate({**_tarefa().model_dump(), "etapas": [{"chave": "a", "rotulo": "A"}] * 2})


# ---------- progresso ----------


def test_notificar_sem_ouvinte_nao_faz_nada_e_ouvindo_restaura_o_anterior():
    progresso.notificar("requisitos")
    fora, dentro = [], []
    with progresso.ouvindo(fora.append):
        progresso.notificar("a")
        with progresso.ouvindo(dentro.append):
            progresso.notificar("b")
        progresso.notificar("c")
    progresso.notificar("d")
    assert (fora, dentro) == (["a", "c"], ["b"])


# ---------- Estúdio com LLM lento ----------


class LLMLento:
    """Repassa ao LLM depois de `atraso_s`. Na tarefa `pausar_em`, avisa `chegou` e espera `liberar`."""

    def __init__(self, llm: LLMFake, atraso_s: float, *, pausar_em: str | None = None):
        self.info = llm.info
        self.llm = llm
        self.atraso_s = atraso_s
        self.pausar_em = pausar_em
        self.chegou = threading.Event()
        self.liberar = threading.Event()

    def gerar_json(self, tarefa, sistema, usuario, schema):
        if tarefa == self.pausar_em:
            self.chegou.set()
            self.liberar.wait(5)
        time.sleep(self.atraso_s)
        return self.llm.gerar_json(tarefa, sistema, usuario, schema)


def _montar(raiz: Path, llm, ana):
    """Estúdio com a amostra A carregada: entrevista em `transcricoes_carregadas`."""
    estudio = Estudio(
        raiz,
        llm,
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: T0,
    )
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Capital de giro.", segmento="PJ", produtos=["capital de giro"]
    )
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Renovação de capital de giro",
        area="Crédito PJ",
        entrevistados=["Área"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-20",
    )
    nome = "a-capital-giro-pj.txt"
    estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo(nome, (SAMPLES / nome).read_bytes())])
    return estudio, projeto, ent


def _descrever(e: BaseException) -> FalhaTarefa:
    return FalhaTarefa(
        status=422 if isinstance(e, ValueError) else 500, titulo="Não deu certo", detalhe=str(e)
    )


@pytest.fixture
def executor(tmp_path):
    ex = Executor(
        ArmazemTarefas(tmp_path / "tarefas"), relogio=lambda: T0, rotulos=ROTULOS, descrever=_descrever
    )
    yield ex
    ex.encerrar(timeout=2)


@pytest.fixture
def lento(tmp_path, ana):
    llm = LLMLento(LLMFake(), 0.02, pausar_em="sequencias")
    yield llm, *_montar(tmp_path / "estudio", llm, ana)
    llm.liberar.set()


def _submeter_analise(executor, estudio, ana, projeto, ent) -> Tarefa:
    def trabalho() -> Resultado:
        analise = estudio.analisar_entrevista(ana, projeto.id, ent.id)
        return Resultado(
            f"{ent.id} analisada",
            link=f"/projetos/{projeto.id}/entrevistas/{ent.id}",
            dados={"requisitos": len(analise.resultado.requisitos)},
        )

    return executor.submeter(
        tipo="analise",
        titulo=f"Análise de {ent.id}",
        usuario=ana.login,
        projeto_id=projeto.id,
        entrevista_id=ent.id,
        etapas=ETAPAS_ANALISE,
        trabalho=trabalho,
    )


def test_analise_em_segundo_plano_mostra_progresso_e_persiste(executor, lento, ana, tmp_path):
    llm, estudio, projeto, ent = lento
    tarefa = _submeter_analise(executor, estudio, ana, projeto, ent)
    assert tarefa.estado is EstadoTarefa.NA_FILA and executor.ativa(projeto.id).id == tarefa.id

    assert llm.chegou.wait(2)
    meio = executor.obter(tarefa.id)
    assert meio.estado is EstadoTarefa.RODANDO and meio.etapa_atual.chave == "sequencias"
    assert 0 < meio.fracao < 1 and meio.fracao == 2 / 9
    assert _estados(meio) == [F, F, R, P, P, P, P, P, P]
    assert [t.id for t in executor.ativas_de("ana")] == [tarefa.id]
    llm.liberar.set()

    fim = executor.aguardar(tarefa.id, timeout=5)
    assert fim.estado is EstadoTarefa.CONCLUIDA, fim.falha
    assert set(_estados(fim)) <= {F, S} and fim.fracao == 1
    assert [e.chamadas for e in fim.etapas] == [1] * 9
    assert fim.resultado["requisitos"] >= 10 and fim.link == f"/projetos/{projeto.id}/entrevistas/{ent.id}"
    assert estudio.workspace(projeto.id).ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA
    assert executor.ativa(projeto.id) is None and executor.ativas_de("ana") == []
    assert executor.recentes_de("ana", 5) == [fim]

    pasta = tmp_path / "tarefas"
    assert Tarefa.model_validate_json((pasta / f"{tarefa.id}.json").read_bytes()) == fim
    assert ArmazemTarefas(pasta).ler(tarefa.id) == fim
    assert not list(pasta.glob("*.tmp"))


def _esperando(liberar: threading.Event, mensagem: str = "pronto"):
    def trabalho() -> Resultado:
        liberar.wait(5)
        return Resultado(mensagem)

    return trabalho


def _submeter(executor, *, projeto_id, usuario="ana", titulo="Análise de ENT-0001", **extra) -> Tarefa:
    return executor.submeter(
        tipo=extra.pop("tipo", "analise"),
        titulo=titulo,
        usuario=usuario,
        projeto_id=projeto_id,
        entrevista_id=None,
        etapas=extra.pop("etapas", []),
        trabalho=extra.pop("trabalho", lambda: Resultado("pronto")),
        **extra,
    )


def test_uma_tarefa_ativa_por_projeto(executor):
    liberar = threading.Event()
    try:
        primeira = _submeter(executor, projeto_id="credito-pj", trabalho=_esperando(liberar))
        with pytest.raises(TarefaEmAndamento) as erro:
            _submeter(executor, projeto_id="credito-pj", usuario="bruno", titulo="Incorporação de ENT-0001")
        assert erro.value.tarefa.id == primeira.id
        assert str(erro.value) == (
            "Já há uma tarefa em andamento neste projeto: “Análise de ENT-0001”, iniciada por ana às 14:02 UTC. "
            "Aguarde terminar; a página avisa quando acabar."
        )
        outra = _submeter(executor, projeto_id="cartoes-pf")
        conexao = _submeter(executor, projeto_id=None, tipo="teste_conexao", titulo="Teste do LLM")
        assert executor.aguardar(outra.id, 2).estado is EstadoTarefa.CONCLUIDA
        assert executor.aguardar(conexao.id, 2).estado is EstadoTarefa.CONCLUIDA
    finally:
        liberar.set()
    assert executor.aguardar(primeira.id, 2).estado is EstadoTarefa.CONCLUIDA
    assert (
        executor.aguardar(_submeter(executor, projeto_id="credito-pj").id, 2).estado is EstadoTarefa.CONCLUIDA
    )


def test_cancelar_no_meio_da_analise_nao_muda_o_workspace(executor, lento, ana):
    llm, estudio, projeto, ent = lento
    ws = estudio.workspace(projeto.id)
    head = ws.head()
    tarefa = _submeter_analise(executor, estudio, ana, projeto, ent)
    assert llm.chegou.wait(2)

    with pytest.raises(PermissionError, match="Só quem iniciou a tarefa"):
        executor.cancelar(tarefa.id, "bruno", admin=False)
    pedido = executor.cancelar(tarefa.id, "ana", admin=False)
    assert pedido.estado is EstadoTarefa.RODANDO and pedido.cancelamento_pedido
    llm.liberar.set()

    fim = executor.aguardar(tarefa.id, timeout=5)
    assert fim.estado is EstadoTarefa.CANCELADA and _estados(fim) == [F, F, F, P, P, P, P, P, P]
    assert llm.llm.chamadas == ["requisitos", "processos", "sequencias"]
    assert ws.head() == head
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.TRANSCRICOES_CARREGADAS
    assert executor.ativa(projeto.id) is None


def test_cancelar_na_fila_por_admin_e_recusar_nao_cancelavel(tmp_path):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    liberar, rodou = threading.Event(), []
    try:
        ocupada = _submeter(ex, projeto_id=None, trabalho=_esperando(liberar), cancelavel=False)
        na_fila = _submeter(
            ex,
            projeto_id="credito-pj",
            usuario="bruno",
            trabalho=lambda: rodou.append(1) or Resultado("rodou"),
        )
        assert ex.cancelar(na_fila.id, "carla", admin=True).estado is EstadoTarefa.CANCELADA
        assert ex.ativa("credito-pj") is None
        with pytest.raises(ValueError, match="não pode ser cancelada"):
            ex.cancelar(ocupada.id, "ana", admin=False)
    finally:
        liberar.set()
    assert ex.aguardar(ocupada.id, 2).estado is EstadoTarefa.CONCLUIDA
    ex.encerrar(timeout=2)
    assert rodou == []
    with pytest.raises(ValueError, match="já terminou"):
        ex.cancelar(na_fila.id, "bruno", admin=False)
    with pytest.raises(KeyError):
        ex.obter("f" * 32)


def test_desligar_nao_comeca_a_tarefa_que_esperava_na_fila(tmp_path):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    liberar, rodou = threading.Event(), []
    ocupada = _submeter(ex, projeto_id=None, trabalho=_esperando(liberar))
    na_fila = _submeter(ex, projeto_id=None, trabalho=lambda: rodou.append(1) or Resultado("rodou"))
    desligar = threading.Thread(target=ex.encerrar, kwargs={"timeout": 5})
    desligar.start()
    try:
        parada = ex.aguardar(na_fila.id, 2)
    finally:
        liberar.set()
        desligar.join(5)
    assert parada.estado is EstadoTarefa.FALHOU and parada.falha == NAO_INICIADA
    assert ex.obter(ocupada.id).estado is EstadoTarefa.CONCLUIDA
    assert rodou == [] and not desligar.is_alive()


def test_tarefa_submetida_depois_de_encerrar_falha_sem_rodar_ate_iniciar(tmp_path):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    ex.iniciar()
    ex.encerrar(timeout=2)
    rodou = []
    recusada = _submeter(ex, projeto_id="credito-pj", trabalho=lambda: rodou.append(1) or Resultado("rodou"))
    assert recusada.estado is EstadoTarefa.FALHOU and recusada.falha == NAO_INICIADA
    assert ex.obter(recusada.id) == recusada and ex.ativa("credito-pj") is None
    assert not any(t.is_alive() for t in ex._trabalhadores.threads)
    ex.iniciar()
    assert ex.aguardar(_submeter(ex, projeto_id="credito-pj").id, 2).estado is EstadoTarefa.CONCLUIDA
    assert rodou == []
    ex.encerrar(timeout=2)


def test_tarefa_submetida_enquanto_o_executor_encerra_nao_roda(tmp_path):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    ex.iniciar()
    rodou, submetida = [], {}
    parar = ex._trabalhadores.parar

    def submeter() -> None:
        submetida["t"] = _submeter(ex, projeto_id=None, trabalho=lambda: rodou.append(1) or Resultado("rodou"))

    def parar_com_submissao_no_meio(*a):
        submetida["fio"] = threading.Thread(target=submeter)
        submetida["fio"].start()
        submetida["fio"].join(0.5)
        return parar(*a)

    ex._trabalhadores.parar = parar_com_submissao_no_meio
    ex.encerrar(timeout=2)
    submetida["fio"].join(5)
    assert ex.aguardar(submetida["t"].id, 2).falha == NAO_INICIADA and rodou == []


def test_item_posto_enquanto_a_leva_para_entra_antes_do_fim(monkeypatch):
    feitos = []

    def trabalhar(fila: queue.Queue) -> None:
        while (item := fila.get()) is not None:
            feitos.append(item)

    leva = _Trabalhadores("estudio-teste", 1, trabalhar)
    leva.iniciar()
    put, parada = queue.Queue.put, {}

    def put_com_parada_no_meio(self, item, *a, **kw):
        if item == "alvo" and "fio" not in parada:
            parada["fio"] = threading.Thread(target=lambda: parada.setdefault("threads", leva.parar()))
            parada["fio"].start()
            parada["fio"].join(0.5)
        return put(self, item, *a, **kw)

    monkeypatch.setattr(queue.Queue, "put", put_com_parada_no_meio)
    assert leva.por("alvo")
    parada["fio"].join(5)
    monkeypatch.undo()
    for thread in parada["threads"]:
        thread.join(5)
    assert feitos == ["alvo"]


def test_trabalho_que_falha_termina_falhou_e_o_worker_segue(tmp_path, caplog):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)

    def quebra() -> Resultado:
        progresso.notificar("requisitos")
        raise ValueError("a transcrição está vazia")

    with caplog.at_level(logging.ERROR, logger="estudio.tarefas"):
        falhou = ex.aguardar(
            _submeter(ex, projeto_id="credito-pj", trabalho=quebra, etapas=ETAPAS_ANALISE).id, 2
        )
    assert falhou.estado is EstadoTarefa.FALHOU
    assert falhou.falha == FalhaTarefa(status=422, titulo="Não deu certo", detalhe="a transcrição está vazia")
    assert _estados(falhou) == [X, P, P, P, P, P, P, P, P]
    assert any(r.exc_info and r.exc_info[0] is ValueError for r in caplog.records)

    assert ex.aguardar(_submeter(ex, projeto_id="credito-pj").id, 2).estado is EstadoTarefa.CONCLUIDA
    ex.encerrar(timeout=2)


def test_trabalho_interrompido_fora_de_exception_falha_e_o_worker_segue(tmp_path, monkeypatch, caplog):
    mortes: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", mortes.append)
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    liberar = threading.Event()

    def sai() -> Resultado:
        liberar.wait(5)
        raise SystemExit("processo saindo")

    with caplog.at_level(logging.ERROR, logger="estudio.tarefas"):
        interrompida = _submeter(ex, projeto_id="credito-pj", trabalho=sai)
        seguinte = _submeter(ex, projeto_id="debito-pf")
        (trabalhador,) = ex._trabalhadores.threads
        liberar.set()
        falhou = ex.aguardar(interrompida.id, 2)
        assert ex.aguardar(seguinte.id, 2).estado is EstadoTarefa.CONCLUIDA
    assert falhou.estado is EstadoTarefa.FALHOU
    assert falhou.falha == FalhaTarefa(status=500, titulo="Não deu certo", detalhe="processo saindo")
    assert ex.ativa("credito-pj") is None
    assert ex._trabalhadores.threads == [trabalhador] and trabalhador.is_alive()
    assert mortes == []
    assert any(r.exc_info and r.exc_info[0] is SystemExit for r in caplog.records)
    ex.encerrar(timeout=2)


def test_reinicio_marca_tarefa_ativa_como_interrompida(tmp_path):
    pasta = tmp_path / "tarefas"
    pasta.mkdir()
    rodando = _seguir(_tarefa("a" * 32), Iniciou(), EtapaIniciou("requisitos"), EtapaIniciou("processos"))
    concluida = _seguir(_tarefa("b" * 32), Iniciou(), Concluiu("pronto"))
    for t in (rodando, concluida, _tarefa("c" * 32)):
        (pasta / f"{t.id}.json").write_text(t.model_dump_json(), encoding="utf-8")

    armazem = ArmazemTarefas(pasta)
    lida = armazem.ler(rodando.id)
    assert lida.estado is EstadoTarefa.FALHOU and _estados(lida) == [F, X, P]
    assert (lida.falha.status, lida.falha.titulo, lida.falha.detalhe) == (
        500,
        "Tarefa interrompida",
        "O servidor reiniciou durante a tarefa. Rode a operação de novo.",
    )
    assert armazem.ler("c" * 32).falha == INTERROMPIDA
    assert armazem.ler(concluida.id) == concluida
    assert Tarefa.model_validate_json((pasta / f"{rodando.id}.json").read_bytes()) == lida
    with pytest.raises(KeyError):
        armazem.ler("../" + "a" * 29)

    ex = Executor(armazem, descrever=_descrever)
    assert ex.obter(rodando.id) == lida and ex.ativas_de("ana") == [] and len(ex.recentes_de("ana", 2)) == 2
    ex.encerrar(timeout=2)


# ---------- ganchos nos casos de uso ----------


def test_casos_de_uso_avisam_as_etapas_e_cancelar_antes_de_gravar_nao_grava(tmp_path, ana):
    llm = LLMFake()
    estudio, projeto, ent = _montar(tmp_path, llm, ana)
    ws = estudio.workspace(projeto.id)

    vistas: list[str] = []
    with progresso.ouvindo(vistas.append):
        estudio.analisar_entrevista(ana, projeto.id, ent.id)
    assert vistas == [chave for chave, _ in ETAPAS_ANALISE]

    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    head = ws.head()

    def cancelar_ao_gravar(etapa: str) -> None:
        vistas.append(etapa)
        if etapa == "gravar":
            raise progresso.Cancelada(etapa)

    vistas.clear()
    with progresso.ouvindo(cancelar_ao_gravar), pytest.raises(progresso.Cancelada):
        estudio.responder_perguntas(ana, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas})
    assert "incorporar_resposta" in vistas and vistas[-1] == "gravar"
    assert ws.head() == head
    assert all(ws.ler_pergunta(p.id).status is StatusPergunta.ABERTA for p in rodada.perguntas)


def _descrever_que_quebra(e: BaseException) -> FalhaTarefa:
    raise RuntimeError("descrição quebrada")


def _descrever_que_sai(e: BaseException) -> FalhaTarefa:
    raise SystemExit("descrição saindo")


def _cancela_sem_pedido() -> Resultado:
    raise progresso.Cancelada("gravar")


@pytest.mark.parametrize(
    ("trabalho", "descrever"),
    [
        (lambda: None, _descrever),
        (lambda: Resultado("pronto", dados=None), _descrever),
        (_cancela_sem_pedido, _descrever),
        (lambda: (_ for _ in ()).throw(ValueError("x")), _descrever_que_quebra),
        (lambda: (_ for _ in ()).throw(ValueError("x")), _descrever_que_sai),
    ],
    ids=[
        "resultado_invalido",
        "dados_invalidos",
        "cancelada_sem_pedido",
        "descricao_que_quebra",
        "descricao_que_sai",
    ],
)
def test_executor_nao_perde_o_trabalhador_por_falha_fora_do_trabalho(
    tmp_path, monkeypatch, trabalho, descrever
):
    mortes: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", mortes.append)
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=descrever)
    ruim = _submeter(ex, projeto_id="credito-pj", trabalho=trabalho)
    seguinte = _submeter(ex, projeto_id="debito-pf")
    assert ex.aguardar(seguinte.id, 2).estado is EstadoTarefa.CONCLUIDA
    assert ex.aguardar(ruim.id, 2).estado is EstadoTarefa.FALHOU
    assert ex.ativa("credito-pj") is None
    assert mortes == []
    ex.encerrar(timeout=2)


@pytest.mark.parametrize("descrever", [_descrever_que_quebra, _descrever_que_sai], ids=["quebra", "sai"])
def test_fila_de_turnos_nao_perde_o_trabalhador_quando_a_descricao_da_falha_quebra(monkeypatch, descrever):
    mortes: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", mortes.append)
    fila = FilaTurnos(trabalhadores=1, descrever=descrever)

    def falha() -> None:
        raise ValueError("x")

    assert fila.submeter("p/ENT-0001", falha, pedido=PedidoTurno.RESPOSTA, versao="1")
    assert fila.aguardar("p/ENT-0001", 2).situacao is SituacaoTurno.FALHOU
    assert fila.submeter("p/ENT-0002", lambda: None, pedido=PedidoTurno.RESPOSTA, versao="1")
    assert fila.aguardar("p/ENT-0002", 2).situacao is SituacaoTurno.CONCLUIDO
    assert mortes == []
    fila.encerrar(timeout=2)


def test_leva_que_nao_sobe_inteira_nao_fica_pela_metade_e_sobe_no_proximo_pedido(monkeypatch):
    feitos: list[object] = []

    def trabalhar(fila: queue.Queue) -> None:
        while (item := fila.get()) is not None:
            feitos.append(item)

    leva = _Trabalhadores("estudio-teste", 2, trabalhar)
    comecar, chamadas = leva._comecar, []

    def comecar_que_falha_na_segunda(nome, fila):
        chamadas.append(nome)
        if len(chamadas) == 2:
            raise RuntimeError("can't start new thread")
        return comecar(nome, fila)

    monkeypatch.setattr(leva, "_comecar", comecar_que_falha_na_segunda)
    with pytest.raises(RuntimeError):
        leva.iniciar()
    primeira = [t for t in threading.enumerate() if t.name == "estudio-teste-0"]
    for thread in primeira:
        thread.join(2)
    assert not any(t.is_alive() for t in primeira)
    assert leva.por("item")
    for _ in range(200):
        if feitos:
            break
        time.sleep(0.01)
    assert feitos == ["item"]
    assert len(leva.threads) == 2 and all(t.is_alive() for t in leva.threads)
    for thread in leva.parar():
        thread.join(2)


def test_tarefa_que_nao_entra_na_fila_falha_e_libera_o_projeto(tmp_path, monkeypatch):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)

    def por_que_levanta(item):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(ex._trabalhadores, "por", por_que_levanta)
    with pytest.raises(RuntimeError):
        _submeter(ex, projeto_id="credito-pj")
    monkeypatch.undo()
    assert ex.ativa("credito-pj") is None
    (recusada,) = ex._tarefas.values()
    assert recusada.estado is EstadoTarefa.FALHOU and recusada.falha == NAO_ENFILEIRADA
    assert ex.aguardar(_submeter(ex, projeto_id="credito-pj").id, 2).estado is EstadoTarefa.CONCLUIDA
    ex.encerrar(timeout=2)


def test_cancelada_sem_pedido_falha_com_a_descricao_do_erro(tmp_path):
    ex = Executor(ArmazemTarefas(tmp_path), trabalhadores=1, relogio=lambda: T0, descrever=_descrever)
    falhou = ex.aguardar(_submeter(ex, projeto_id="credito-pj", trabalho=_cancela_sem_pedido).id, 2)
    assert falhou.estado is EstadoTarefa.FALHOU
    assert falhou.falha == FalhaTarefa(status=500, titulo="Não deu certo", detalhe="gravar")
    ex.encerrar(timeout=2)


def test_fila_de_turnos_segue_quando_gravar_o_fim_do_turno_falha(monkeypatch):
    mortes: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", mortes.append)
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)
    mudar, falhas = fila._mudar, []

    def mudar_que_falha_uma_vez(chave, estado):
        if estado.situacao is SituacaoTurno.CONCLUIDO and not falhas:
            falhas.append(chave)
            raise RuntimeError("estado não gravado")
        mudar(chave, estado)

    monkeypatch.setattr(fila, "_mudar", mudar_que_falha_uma_vez)
    assert fila.submeter("p/ENT-0001", lambda: None, pedido=PedidoTurno.RESPOSTA, versao="1")
    primeiro = fila.aguardar("p/ENT-0001", 2)
    assert primeiro.situacao is SituacaoTurno.FALHOU and primeiro.falha == FALHA_SEM_DESCRICAO
    assert fila.submeter("p/ENT-0002", lambda: None, pedido=PedidoTurno.RESPOSTA, versao="1")
    assert fila.aguardar("p/ENT-0002", 2).situacao is SituacaoTurno.CONCLUIDO
    assert mortes == []
    fila.encerrar(timeout=2)


def test_leva_cuja_thread_sobe_e_depois_falha_nao_deixa_thread_presa(monkeypatch):
    leva = _Trabalhadores("estudio-orfa", 2, lambda fila: [None for _ in iter(fila.get, None)])
    comecar, subiu = leva._comecar, []

    def segunda_sobe_e_falha(nome, fila):
        subiu.append(comecar(nome, fila))
        if len(subiu) == 2:
            raise RuntimeError("falhou depois de subir")
        return subiu[-1]

    monkeypatch.setattr(leva, "_comecar", segunda_sobe_e_falha)
    with pytest.raises(RuntimeError):
        leva.iniciar()
    for thread in subiu:
        thread.join(2)
    assert len(subiu) == 2 and not any(t.is_alive() for t in subiu)
