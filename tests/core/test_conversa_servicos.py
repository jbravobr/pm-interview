import logging
import threading

import pytest
from pydantic import ValidationError

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.diagrams import renderizar
from estudio.diagrams.exemplos import capital_de_giro, workflow_proposta_credito
from estudio.domain.models import (
    Enquadramento,
    Fonte,
    Papel,
    ProcessoBPMN,
    Requisito,
    Segmento,
    StatusConversa,
    StatusEntrevista,
    TurnoIlustracao,
    TurnoPergunta,
    TurnoProposta,
    Usuario,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import ErroProvedor, SaidaInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.conversa import TurnoForaDeOrdem, transcricao_da_conversa
from estudio.pipeline.fontes import verificar_requisitos
from estudio.pipeline.tarefas import SaidaEntrevistar, SaidaIlustrar
from estudio.prompts import ler_usuario, montar_usuario
from estudio.servicos import AcessoNegado, Arquivo, Estudio
from estudio.store.auditoria import CadeiaQuebrada, LogAuditoria
from estudio.store.conversas import (
    ACAO_APAGADA,
    ACAO_DESCARTADO,
    ACAO_TURNO,
    ConversaAdulterada,
    sha256_linha,
)
from estudio.tarefas import NAO_INICIADA, FalhaTarefa, FilaTurnos, PedidoTurno, SituacaoTurno, UltimoTurno

from .conftest import AGORA, renderizar_falso

CARLA = Usuario(login="carla", nome="Carla Aprovadora", papeis=frozenset({Papel.APROVADOR}))
INTENCAO = (
    "Quero que o cliente PJ renove o capital de giro pelo app, sem ir à agência. Meu CPF é 836.159.274-19."
)
ENQ = Enquadramento(
    titulo="Renovação de capital de giro pelo app",
    area="Crédito PJ",
    produto="capital de giro",
    segmento=Segmento.PJ,
)


class LLMQueFalha(LLMFake):
    def __init__(self) -> None:
        super().__init__()
        self.falhar: set[str] = set()

    def gerar_json(self, tarefa, sistema, usuario, schema):
        if tarefa in self.falhar:
            raise ErroProvedor("provedor fora do ar", status=503)
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def estudio(tmp_path):
    return Estudio(
        tmp_path,
        LLMQueFalha(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )


@pytest.fixture
def pid(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana,
        nome="Crédito PJ",
        descricao="Crédito para empresas.",
        segmento=Segmento.PJ,
        produtos=["capital de giro"],
    ).id


def _elicitando(estudio, usuario, pid) -> str:
    ent = estudio.iniciar_conversa(usuario, pid, INTENCAO)
    estudio.responder_conversa(usuario, pid, ent.id)
    estudio.confirmar_enquadramento(usuario, pid, ent.id, ENQ)
    estudio.responder_conversa(usuario, pid, ent.id)
    return ent.id


def test_conversa_abre_so_com_a_intencao_redigida_e_fora_do_git(estudio, ana, pid):
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO)
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_ENTREVISTA
    assert [e.nome for e in ent.entrevistados] == ["Ana Souza"]
    c = estudio.conversa(pid, ent.id)
    assert (c.status, c.aguardando) == (StatusConversa.ENQUADRANDO, True)
    assert "[CPF]" in c.intencao and "836.159.274-19" not in estudio.conversas.arquivo(pid, ent.id).read_text(
        "utf-8"
    )
    no_git = "\n".join(
        p.read_text("utf-8") for p in ws.dir.rglob("*") if p.is_file() and ".git" not in p.parts
    )
    assert "renove o capital de giro" not in no_git

    proposta = estudio.responder_conversa(ana, pid, ent.id)
    assert isinstance(proposta, TurnoProposta)
    assert (proposta.enquadramento.produto, proposta.enquadramento.segmento) == (
        "capital de giro",
        Segmento.PJ,
    )
    assert estudio.llm.chamadas == ["enquadrar"]


def test_enquadramento_confirmado_grava_a_entrevista_redigida_e_traz_a_primeira_pergunta(estudio, ana, pid):
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO)
    estudio.responder_conversa(ana, pid, ent.id)
    corrigido = ENQ.model_copy(update={"titulo": "Renovação pelo app, dúvidas com ana@banco.com.br"})
    estudio.confirmar_enquadramento(ana, pid, ent.id, corrigido)
    gravada = estudio.workspace(pid).ler_entrevista(ent.id)
    assert gravada.titulo == "Renovação pelo app, dúvidas com [EMAIL]"
    assert (gravada.area, gravada.produto, gravada.segmento) == ("Crédito PJ", "capital de giro", Segmento.PJ)

    pergunta = estudio.responder_conversa(ana, pid, ent.id)
    assert isinstance(pergunta, TurnoPergunta) and not pergunta.propoe_encerrar
    assert estudio.conversa(pid, ent.id).status is StatusConversa.ELICITANDO


def test_entrevistador_propoe_encerrar_e_leva_o_que_ja_foi_levantado(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    for texto in (
        "O gerente PJ pede e o comitê aprova acima da alçada.",
        "O limite renovado não pode passar do anterior.",
        "Na exceção, a área de crédito decide em dois dias.",
    ):
        estudio.falar(ana, pid, ent, texto)
        ultima = estudio.responder_conversa(ana, pid, ent)
    c = estudio.conversa(pid, ent)
    assert ultima.propoe_encerrar and c.propoe_encerrar
    assert len(c.levantado) == 3 and c.levantado[0].startswith("O gerente PJ pede")


def test_fala_antes_da_resposta_do_entrevistador_e_recusada(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, "Primeira fala.")
    with pytest.raises(TransicaoInvalida, match="aguarde"):
        estudio.falar(ana, pid, ent, "Segunda fala sem esperar.")


def test_aprovador_nao_abre_nem_conversa(estudio, ana, pid):
    with pytest.raises(AcessoNegado):
        estudio.iniciar_conversa(CARLA, pid, INTENCAO)
    ent = _elicitando(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.falar(CARLA, pid, ent, "O aprovador não fala na entrevista.")


def test_quem_so_falou_no_chat_e_participante(estudio, ana, area, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(area, pid, ent, "Bruno completa: o prazo é de dois dias.")
    ws = estudio.workspace(pid)
    assert ent in estudio.onde_participou(ws, ws.ler_entrevista(ent), "bruno")


def test_sem_fala_esperando_o_entrevistador_nao_e_chamado(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    chamadas = list(estudio.llm.chamadas)
    assert estudio.responder_conversa(ana, pid, ent) is None
    assert estudio.llm.chamadas == chamadas


def test_fala_gravada_sobrevive_a_falha_do_llm_e_a_pessoa_pede_de_novo(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.llm.falhar.add("entrevistar")
    estudio.falar(ana, pid, ent, "O gerente PJ pede a renovação.")
    with pytest.raises(ErroProvedor):
        estudio.responder_conversa(ana, pid, ent)
    c = estudio.conversa(pid, ent)
    assert c.aguardando and c.turnos[-1].texto == "O gerente PJ pede a renovação."
    estudio.llm.falhar.clear()
    assert isinstance(estudio.responder_conversa(ana, pid, ent), TurnoPergunta)


_PEDIDO = {"pedido": PedidoTurno.RESPOSTA, "versao": "1-abc"}


def _descrever(e: BaseException) -> FalhaTarefa:
    return FalhaTarefa(status=502, titulo="Falha", detalhe=str(e))


def test_fila_roda_um_turno_por_conversa_de_cada_vez():
    fila = FilaTurnos(trabalhadores=2, descrever=_descrever)
    solta = threading.Event()
    rodou: list[str] = []
    assert fila.submeter("p/ENT-0001", lambda: (solta.wait(5), rodou.append("a")), **_PEDIDO)
    assert not fila.submeter("p/ENT-0001", lambda: rodou.append("b"), **_PEDIDO)
    assert fila.submeter("p/ENT-0002", lambda: rodou.append("c"), **_PEDIDO)
    assert fila.aguardar("p/ENT-0002", 5).situacao is SituacaoTurno.CONCLUIDO
    assert fila.estado("p/ENT-0001").situacao in (SituacaoTurno.NA_FILA, SituacaoTurno.RODANDO)
    solta.set()
    assert fila.aguardar("p/ENT-0001", 5).situacao is SituacaoTurno.CONCLUIDO
    assert fila.estado("p/ENT-0003") is None
    assert sorted(rodou) == ["a", "c"]
    fila.encerrar()


def test_desligar_nao_comeca_o_turno_que_esperava_na_fila():
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)
    solta, rodou = threading.Event(), []
    assert fila.submeter("p/ENT-0001", lambda: solta.wait(5), **_PEDIDO)
    assert fila.submeter("p/ENT-0002", lambda: rodou.append("b"), **_PEDIDO)
    desligar = threading.Thread(target=fila.encerrar, kwargs={"timeout": 5})
    desligar.start()
    try:
        assert fila.aguardar("p/ENT-0002", 2) is None
    finally:
        solta.set()
        desligar.join(5)
    assert rodou == [] and not desligar.is_alive()
    assert fila.estado("p/ENT-0001").situacao is SituacaoTurno.CONCLUIDO


def test_turno_pedido_depois_de_encerrar_falha_sem_rodar_ate_iniciar():
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)
    fila.iniciar()
    fila.encerrar(timeout=1)
    rodou = []
    assert fila.submeter("p/ENT-0001", lambda: rodou.append("encerrada"), **_PEDIDO)
    assert fila.estado("p/ENT-0001") == UltimoTurno(SituacaoTurno.FALHOU, **_PEDIDO, falha=NAO_INICIADA)
    assert not any(t.is_alive() for t in fila._trabalhadores.threads)
    fila.iniciar()
    assert fila.submeter("p/ENT-0001", lambda: rodou.append("iniciada"), **_PEDIDO)
    assert fila.aguardar("p/ENT-0001", 5).situacao is SituacaoTurno.CONCLUIDO
    assert rodou == ["iniciada"]
    fila.encerrar(timeout=1)


def test_turno_pedido_enquanto_a_fila_encerra_nao_roda():
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)
    fila.iniciar()
    rodou, pedido = [], {}
    parar = fila._trabalhadores.parar

    def submeter() -> None:
        pedido["aceito"] = fila.submeter("p/ENT-0001", lambda: rodou.append(1), **_PEDIDO)

    def parar_com_pedido_no_meio(*a):
        pedido["fio"] = threading.Thread(target=submeter)
        pedido["fio"].start()
        pedido["fio"].join(0.5)
        return parar(*a)

    fila._trabalhadores.parar = parar_com_pedido_no_meio
    fila.encerrar(timeout=1)
    pedido["fio"].join(5)
    assert pedido["aceito"] and rodou == []
    assert fila.estado("p/ENT-0001").falha == NAO_INICIADA


def test_falha_do_turno_fica_visivel_ate_o_proximo_pedido():
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)

    def falha():
        raise ErroProvedor("fora do ar")

    fila.submeter("p/ENT-0001", falha, pedido=PedidoTurno.ILUSTRACAO, versao="4-abc")
    estado = fila.aguardar("p/ENT-0001", 5)
    assert estado == UltimoTurno(
        SituacaoTurno.FALHOU,
        PedidoTurno.ILUSTRACAO,
        "4-abc",
        FalhaTarefa(status=502, titulo="Falha", detalhe="fora do ar"),
    )
    assert fila.submeter("p/ENT-0001", lambda: None, **_PEDIDO)
    assert fila.aguardar("p/ENT-0001", 5) == UltimoTurno(SituacaoTurno.CONCLUIDO, **_PEDIDO)
    fila.encerrar()


FALAS = (
    "O gerente PJ precisa aprovar a renovação em até dois dias úteis.",
    "Sim, exato.",
    "O limite renovado não pode passar do limite anterior.",
)


def _suficiente(estudio, usuario, pid) -> str:
    ent = _elicitando(estudio, usuario, pid)
    for texto in FALAS:
        estudio.falar(usuario, pid, ent, texto)
        estudio.responder_conversa(usuario, pid, ent)
    estudio.encerrar_conversa(usuario, pid, ent)
    return ent


def test_transcricao_da_conversa_traz_as_perguntas_do_entrevistador_como_contexto(estudio, ana, pid):
    """F2: quem lê a transcrição entende a resposta pela pergunta que a provocou. A pergunta é contexto, não fonte."""
    ent = _suficiente(estudio, ana, pid)
    c = estudio.conversa(pid, ent)
    t = transcricao_da_conversa(c, "TRN-0001", ent, "ana", AGORA)
    assert t.formato == "chat" and t.pii_removidas == 1
    assert [s.n for s in t.segmentos] == list(range(1, len(t.segmentos) + 1))
    pessoa = [s for s in t.segmentos if not s.contexto]
    assert [s.texto for s in pessoa] == [c.intencao, *FALAS]
    assert {s.falante for s in pessoa} == {"Ana Souza"}
    perguntas = [" ".join(p.texto.split()) for p in c.turnos if isinstance(p, TurnoPergunta)]
    entrevistador = [s for s in t.segmentos if s.contexto]
    assert perguntas and [s.texto for s in entrevistador] == perguntas
    assert {s.falante for s in entrevistador} == {"Entrevistador"}
    falas = [t for t in c.turnos if isinstance(t, TurnoPergunta) or t in c.falas_da_pessoa]
    assert [isinstance(f, TurnoPergunta) for f in falas] == [s.contexto for s in t.segmentos], (
        "na ordem da conversa"
    )


def test_pergunta_do_entrevistador_vai_ao_llm_e_ao_repositorio_marcada_como_contexto(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    t = transcricao_da_conversa(estudio.conversa(pid, ent), "TRN-0001", ent, "ana", AGORA)

    usuario = montar_usuario({}, [t])
    _, linhas = ler_usuario(usuario)

    assert [linha.segmento for linha in linhas] == t.segmentos
    assert "| Entrevistador · contexto] " in usuario


def test_fala_curta_e_pergunta_do_entrevistador_nao_viram_fonte(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    c = estudio.conversa(pid, ent)
    t = transcricao_da_conversa(c, "TRN-0001", ent, "ana", AGORA)
    pergunta = next(s for s in t.segmentos if s.contexto)
    sim = next(s.n for s in t.segmentos if "Sim, exato." in s.texto)
    aprovar = next(s.n for s in t.segmentos if "precisa aprovar a renovação" in s.texto)

    def requisito(rid: str, trecho: str, segmento: int) -> Requisito:
        return Requisito(
            id=rid,
            tipo="funcional",
            titulo=f"Requisito {rid}",
            descricao="x",
            segmento="PJ",
            produto="capital de giro",
            ator="Gerente PJ",
            criterios_aceite=["Dado x Quando y Então z"],
            prioridade="must",
            fontes=[Fonte(transcricao_id="TRN-0001", segmento=segmento, trecho=trecho)],
        )

    v = verificar_requisitos(
        [
            requisito("RF-0001", "Sim, exato.", sim),
            requisito("RF-0002", pergunta.texto, pergunta.n),
            requisito("RF-0003", "precisa aprovar a renovação em até dois dias úteis", aprovar),
        ],
        [t],
    )
    assert [r.id for r in v.aceitos] == ["RF-0003"]
    assert sorted(d.item_id for d in v.descartes) == ["RF-0001", "RF-0002"]


def test_conversa_suficiente_vira_transcricao_e_a_entrevista_fica_analisada(estudio, ana, area, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(area, pid, ent, "Bruno: o gerente PJ precisa aprovar a renovação em até dois dias úteis.")
    estudio.responder_conversa(area, pid, ent)
    for texto in FALAS[1:]:
        estudio.falar(ana, pid, ent, texto)
        estudio.responder_conversa(ana, pid, ent)
    with pytest.raises(TransicaoInvalida, match="ainda não terminou"):
        estudio.analisar_conversa(ana, pid, ent)
    estudio.encerrar_conversa(ana, pid, ent)

    analise = estudio.analisar_conversa(ana, pid, ent)
    ws = estudio.workspace(pid)
    entrevista = ws.ler_entrevista(ent)
    assert entrevista.status is StatusEntrevista.ANALISADA
    (trn,) = ws.listar_transcricoes(ent)
    assert trn.formato == "chat" and entrevista.transcricoes == [trn.id]
    assert {e.nome for e in entrevista.entrevistados} == {"Ana Souza", "Bruno Lima"}
    assert analise.resultado.requisitos
    assert all(f.transcricao_id == trn.id for r in analise.resultado.requisitos for f in r.fontes)
    contexto = {s.n for s in trn.segmentos if s.contexto}
    assert contexto, "as perguntas do entrevistador entram na transcrição"
    assert not [f for r in analise.resultado.requisitos for f in r.fontes if f.segmento in contexto]
    gravada = ws.ler_texto(f"entrevistas/{ent}/{trn.id}.md")
    assert "**Entrevistador · contexto:** Quem participa desse processo" in gravada
    assert "precisa aprovar a renovação" in gravada
    (carga,) = estudio.auditoria(pid).consultar(acao="transcricao.carregar", entrevista_id=ent)
    assert carga.detalhes["formato"] == "chat"


def test_entrevista_por_chat_nao_recebe_transcricao_carregada(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    estudio.analisar_conversa(ana, pid, ent)
    ws = estudio.workspace(pid)
    antes = ws.head()

    with pytest.raises(TransicaoInvalida, match="por chat"):
        estudio.carregar_transcricoes(
            ana, pid, ent, [Arquivo("a.txt", "A área precisa de um relatório.".encode())]
        )

    assert ws.head() == antes and ws.ler_entrevista(ent).status is StatusEntrevista.ANALISADA


def test_conversa_que_nao_confere_com_a_auditoria_nao_e_analisada(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    arquivo = estudio.conversas.arquivo(pid, ent)
    arquivo.write_bytes(arquivo.read_bytes().replace(b"dois dias", b"dez dias"))
    head = estudio.workspace(pid).head()
    with pytest.raises(ConversaAdulterada):
        estudio.analisar_conversa(ana, pid, ent)
    ws = estudio.workspace(pid)
    assert ws.head() == head and ws.ler_entrevista(ent).status is StatusEntrevista.EM_ENTREVISTA
    assert estudio.llm.chamadas.count("requisitos") == 0


def test_ilustracao_fica_na_conversa_e_nao_vira_artefato_nem_fonte(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, FALAS[0])
    sugestao = estudio.responder_conversa(ana, pid, ent)
    assert sugestao.ilustrar
    turno = estudio.ilustrar_conversa(ana, pid, ent)
    assert isinstance(turno, TurnoIlustracao) and isinstance(turno.diagrama, ProcessoBPMN)
    ws = estudio.workspace(pid)
    assert ws.listar_diagramas() == []
    c = estudio.conversa(pid, ent)
    assert c.ilustracoes == [turno] and not c.aguardando
    for texto in FALAS[1:]:
        estudio.falar(ana, pid, ent, texto)
        estudio.responder_conversa(ana, pid, ent)
    estudio.encerrar_conversa(ana, pid, ent)
    r = estudio.analisar_conversa(ana, pid, ent).resultado
    (trn,) = ws.listar_transcricoes(ent)
    assert all(turno.legenda not in s.texto for s in trn.segmentos)
    da_analise = {d.id for d in (*r.processos, *r.sequencias, *r.workflows, *r.jornadas)}
    assert {d.id for d in ws.listar_diagramas()} == da_analise
    assert turno.diagrama.titulo not in {d.titulo for d in ws.listar_diagramas()}


def test_aprovador_nao_pede_ilustracao(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    with pytest.raises(AcessoNegado):
        estudio.ilustrar_conversa(CARLA, pid, ent)
    assert "ilustrar" not in estudio.llm.chamadas


def test_saida_da_ilustracao_tem_exatamente_um_diagrama():
    processo = _processo_valido()
    with pytest.raises(ValidationError, match="exatamente um"):
        SaidaIlustrar(legenda="Dois diagramas", processo=processo, workflow=workflow_proposta_credito())
    with pytest.raises(ValidationError, match="exatamente um"):
        SaidaIlustrar(legenda="Nenhum diagrama")
    assert SaidaIlustrar(legenda="Um só", processo=processo).diagrama == processo


def _processo_valido() -> ProcessoBPMN:
    return capital_de_giro()


class LLMComDiagramaRuim(LLMFake):
    def __init__(self, corrige: bool) -> None:
        super().__init__()
        self.corrige = corrige
        self.pedidos: list[str] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        r = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa != "ilustrar":
            return r
        self.pedidos.append(usuario)
        if len(self.pedidos) == 1 or not self.corrige:
            processo = r.dados["processo"]
            processo["fluxos"] = [*processo["fluxos"], {"id": "fx", "origem": "n1", "destino": "nao_existe"}]
        return r


@pytest.mark.parametrize("corrige", [True, False])
def test_modelo_invalido_volta_com_os_erros_do_desenho(tmp_path, ana, corrige):
    estudio = Estudio(
        tmp_path,
        LLMComDiagramaRuim(corrige),
        renderizar,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )
    pid = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="x", segmento=Segmento.PJ, produtos=["capital de giro"]
    ).id
    ent = _elicitando(estudio, ana, pid)
    if corrige:
        assert isinstance(estudio.ilustrar_conversa(ana, pid, ent), TurnoIlustracao)
        assert "nao_existe" in estudio.llm.pedidos[1] and "Erros de validação" in estudio.llm.pedidos[1]
    else:
        with pytest.raises(SaidaInvalida):
            estudio.ilustrar_conversa(ana, pid, ent)
        assert estudio.conversa(pid, ent).ilustracoes == []


def _cair_no_proximo_turno(monkeypatch) -> None:
    original = LogAuditoria.registrar
    armado = [True]

    def registrar(self, usuario, acao, **kw):
        if armado[0] and acao == ACAO_TURNO:
            armado[0] = False
            raise OSError("queda entre a linha da conversa e o evento da auditoria")
        return original(self, usuario, acao, **kw)

    monkeypatch.setattr(LogAuditoria, "registrar", registrar)


def test_queda_entre_a_fala_e_o_evento_descarta_a_fala_sem_chamar_o_entrevistador(
    estudio, ana, pid, monkeypatch
):
    ent = _elicitando(estudio, ana, pid)
    _cair_no_proximo_turno(monkeypatch)
    with pytest.raises(OSError):
        estudio.falar(ana, pid, ent, "Fala que caiu antes do evento.")
    arquivo = estudio.conversas.arquivo(pid, ent)
    caido = arquivo.read_bytes()
    chamadas = list(estudio.llm.chamadas)
    assert estudio.responder_conversa(ana, pid, ent) is None
    assert estudio.llm.chamadas == chamadas
    assert not estudio.conversa(pid, ent).aguardando
    assert arquivo.read_bytes() == caido

    estudio.falar(ana, pid, ent, FALAS[0])
    (descartado,) = estudio.auditoria(pid).consultar(acao=ACAO_DESCARTADO, entrevista_id=ent)
    assert descartado.detalhes == {"n": 5, "sha256": sha256_linha(caido.splitlines()[-1])}
    assert b"Fala que caiu antes do evento." not in arquivo.read_bytes()
    assert isinstance(estudio.responder_conversa(ana, pid, ent), TurnoPergunta)


def test_queda_no_encerramento_deixa_encerrar_de_novo_e_analisar(estudio, ana, pid, monkeypatch):
    ent = _elicitando(estudio, ana, pid)
    for texto in FALAS:
        estudio.falar(ana, pid, ent, texto)
        estudio.responder_conversa(ana, pid, ent)
    _cair_no_proximo_turno(monkeypatch)
    with pytest.raises(OSError):
        estudio.encerrar_conversa(ana, pid, ent)
    assert estudio.conversa(pid, ent).propoe_encerrar
    estudio.encerrar_conversa(ana, pid, ent)
    estudio.analisar_conversa(ana, pid, ent)
    assert estudio.workspace(pid).ler_entrevista(ent).status is StatusEntrevista.ANALISADA


def test_gravacao_interrompida_no_meio_da_linha_nao_derruba_a_conversa(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    with estudio.conversas.arquivo(pid, ent).open("ab") as f:
        f.write(b'{"tipo":"fala","ts":"2026-12-01T10:00:00Z","por":"ana"')
    c = estudio.conversa(pid, ent)
    assert (c.status, c.aguardando) == (StatusConversa.ELICITANDO, False)
    estudio.falar(ana, pid, ent, FALAS[0])
    assert isinstance(estudio.responder_conversa(ana, pid, ent), TurnoPergunta)


@pytest.mark.parametrize("estrago", ["conteudo", "linha apagada"])
def test_conversa_que_nao_confere_nao_paga_a_chamada_do_entrevistador(estudio, ana, pid, estrago):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, FALAS[0])
    estudio.responder_conversa(ana, pid, ent)
    estudio.falar(ana, pid, ent, FALAS[2])
    arquivo = estudio.conversas.arquivo(pid, ent)
    linhas = arquivo.read_bytes().splitlines(keepends=True)
    if estrago == "conteudo":
        arquivo.write_bytes(b"".join(linhas).replace(b"dois dias", b"dez dias"))
    else:
        arquivo.write_bytes(b"".join(linhas[:-3] + linhas[-1:]))
    chamadas = list(estudio.llm.chamadas)
    with pytest.raises(ConversaAdulterada):
        estudio.responder_conversa(ana, pid, ent)
    assert estudio.llm.chamadas == chamadas


def test_cada_item_levantado_tem_teto_de_tamanho():
    SaidaEntrevistar(pergunta="Quem aprova a renovação?", levantado=["x" * 500])
    with pytest.raises(ValidationError, match="levantado.0"):
        SaidaEntrevistar(pergunta="Quem aprova a renovação?", levantado=["x" * 501])
    with pytest.raises(ValidationError, match="levantado.0"):
        SaidaEntrevistar(pergunta="Quem aprova a renovação?", levantado=[""])


def test_turno_interrompido_fora_de_exception_falha_e_o_trabalhador_segue(monkeypatch, caplog):
    mortes: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", mortes.append)
    fila = FilaTurnos(trabalhadores=1, descrever=_descrever)
    solta, rodou = threading.Event(), threading.Event()

    def sai():
        solta.wait(5)
        raise SystemExit("processo saindo")

    with caplog.at_level(logging.ERROR, logger="estudio.tarefas"):
        assert fila.submeter("p/ENT-0001", sai, **_PEDIDO)
        assert fila.submeter("p/ENT-0002", rodou.set, **_PEDIDO)
        (trabalhador,) = fila._trabalhadores.threads
        solta.set()
        estado = fila.aguardar("p/ENT-0001", 5)
        assert fila.aguardar("p/ENT-0002", 5).situacao is SituacaoTurno.CONCLUIDO and rodou.is_set()
    assert estado.situacao is SituacaoTurno.FALHOU and estado.falha.detalhe == "processo saindo"
    assert fila._trabalhadores.threads == [trabalhador] and trabalhador.is_alive()
    assert mortes == []
    assert any(r.exc_info and r.exc_info[0] is SystemExit for r in caplog.records)
    fila.encerrar(timeout=1)
    assert not trabalhador.is_alive()


ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def test_admin_descarta_a_conversa_que_nao_confere_e_a_area_recomeca(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    arquivo = estudio.conversas.arquivo(pid, ent)
    arquivo.write_bytes(arquivo.read_bytes().replace(b"dois dias", b"dez dias"))
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.descartar_conversa(ana, pid, ent, "A área não descarta a própria conversa.")

    estudio.descartar_conversa(ADMIN, pid, ent, "Arquivo adulterado; a área refaz a conversa.")
    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent).status is StatusEntrevista.CRIADA and not arquivo.exists()
    (apagada,) = estudio.auditoria(pid).consultar(acao=ACAO_APAGADA, entrevista_id=ent)
    assert apagada.usuario == "admin" and apagada.detalhes == {
        "turnos": 11,
        "motivo": "Arquivo adulterado; a área refaz a conversa.",
    }
    (descarte,) = estudio.auditoria(pid).consultar(acao="entrevista.conversa_descartada")
    assert descarte.usuario == "admin" and descarte.entrevista_id == ent
    assert ws.historico()[0].mensagem.startswith(f"entrevista({ent}): descarta a conversa")
    estudio.abrir_conversa(ana, pid, ent, INTENCAO)
    assert estudio.conversa(pid, ent).aguardando


def test_analise_recusa_conversa_cuja_auditoria_teve_a_cadeia_quebrada(estudio, ana, pid):
    ent = _suficiente(estudio, ana, pid)
    ws = estudio.workspace(pid)
    arquivo = estudio.conversas.arquivo(pid, ent)
    linhas = arquivo.read_bytes().split(b"\n")
    alvo = next(i for i, linha in enumerate(linhas) if FALAS[0].encode() in linha)
    antigo = sha256_linha(linhas[alvo])
    linhas[alvo] = linhas[alvo].replace(FALAS[0].encode(), "Ninguém precisa aprovar nada.".encode())
    arquivo.write_bytes(b"\n".join(linhas))
    log = ws.arquivo_auditoria
    log.write_bytes(log.read_bytes().replace(antigo.encode(), sha256_linha(linhas[alvo]).encode()))
    estudio.conversa(pid, ent)

    head = ws.head()
    with pytest.raises(CadeiaQuebrada, match="auditoria do projeto tem a cadeia quebrada na linha"):
        estudio.analisar_conversa(ana, pid, ent)
    assert ws.head() == head and ws.ler_entrevista(ent).status is StatusEntrevista.EM_ENTREVISTA
    assert ws.listar_transcricoes(ent) == []


def test_turno_da_pessoa_com_a_versao_de_outra_conversa_e_recusado_sem_gravar(estudio, ana, area, pid):
    ent = estudio.iniciar_conversa(ana, pid, INTENCAO).id
    estudio.responder_conversa(ana, pid, ent)
    na_proposta = estudio.conversa(pid, ent).versao
    estudio.confirmar_enquadramento(ana, pid, ent, ENQ, versao=na_proposta)
    estudio.responder_conversa(ana, pid, ent)
    elicitando = estudio.conversa(pid, ent).versao
    estudio.descartar_conversa(ADMIN, pid, ent, "Conversa presa; a área recomeça.")

    estudio.abrir_conversa(area, pid, ent, INTENCAO)
    estudio.responder_conversa(area, pid, ent)
    with pytest.raises(TurnoForaDeOrdem, match="mudou desde que a página foi aberta"):
        estudio.confirmar_enquadramento(ana, pid, ent, ENQ, versao=na_proposta)
    estudio.confirmar_enquadramento(area, pid, ent, ENQ, versao=estudio.conversa(pid, ent).versao)
    estudio.responder_conversa(area, pid, ent)
    nova = estudio.conversa(pid, ent)
    assert len(nova.turnos) == 4 and nova.versao != elicitando

    ws = estudio.workspace(pid)
    head, chamadas = ws.head(), list(estudio.llm.chamadas)
    pedidos = [
        lambda: estudio.falar(ana, pid, ent, "Fala digitada na conversa descartada.", versao=elicitando),
        lambda: estudio.encerrar_conversa(ana, pid, ent, versao=elicitando),
        lambda: estudio.ilustrar_conversa(ana, pid, ent, versao=elicitando),
        lambda: estudio.responder_conversa(ana, pid, ent, versao=elicitando),
    ]
    for pedido in pedidos:
        with pytest.raises(TurnoForaDeOrdem, match="mudou desde que a página foi aberta"):
            pedido()
    assert estudio.conversa(pid, ent) == nova
    assert ws.head() == head and estudio.llm.chamadas == chamadas
    estudio.falar(area, pid, ent, FALAS[0], versao=nova.versao)


class LLMQueEcoaPII(LLMFake):
    def gerar_json(self, tarefa, sistema, usuario, schema):
        r = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "entrevistar":
            r.dados["pergunta"] = (
                "O titular do CPF 836.159.274-19 aprova sozinho, ou fala com ana@banco.com.br?"
            )
        return r


def test_pergunta_do_entrevistador_passa_pelo_redator_antes_da_transcricao(tmp_path, ana):
    """Revisão de segurança da F2: a pergunta vem do LLM e agora vai ao repositório. Ela passa pelo redator."""
    estudio = Estudio(
        tmp_path,
        LLMQueEcoaPII(),
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )
    pid = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Crédito.", segmento=Segmento.PJ, produtos=["capital de giro"]
    ).id
    ent = _elicitando(estudio, ana, pid)

    pergunta = estudio.conversa(pid, ent).ultima_pergunta.texto
    t = transcricao_da_conversa(estudio.conversa(pid, ent), "TRN-0001", ent, "ana", AGORA)

    assert "836.159.274-19" not in pergunta and "ana@banco.com.br" not in pergunta
    assert "[CPF]" in pergunta and "[EMAIL]" in pergunta
    assert not [s for s in t.segmentos if "836.159.274-19" in s.texto]


def test_o_turno_gravado_guarda_a_cobertura_somada(estudio, ana, pid):
    ent = _elicitando(estudio, ana, pid)
    estudio.falar(ana, pid, ent, "O gerente PJ monta a proposta e o comitê aprova.")
    primeira = estudio.responder_conversa(ana, pid, ent)
    estudio.falar(ana, pid, ent, "O limite renovado não pode passar do anterior.")
    segunda = estudio.responder_conversa(ana, pid, ent)
    assert primeira.cobertura and set(primeira.cobertura) < set(segunda.cobertura)
    assert estudio.conversa(pid, ent).cobertura == segunda.cobertura
