import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import (
    Entrevista,
    Fonte,
    NaturezaPergunta,
    Papel,
    Pergunta,
    Requisito,
    RNFSugerido,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    TipoRequisito,
    Usuario,
)
from estudio.domain.states import TransicaoInvalida
from estudio.llm import RespostaLLM
from estudio.llm.fake import LLMFake
from estudio.pipeline.analisar import consolidar, executar_tarefas, renumerar_provisorios
from estudio.pipeline.questionamento import fronteira, pergunta_de_rnf
from estudio.pipeline.tarefas import SaidaRequisitos
from estudio.prompts import carregar, ler_usuario
from estudio.servicos import (
    AcessoNegado,
    Estudio,
    ParticipouDaEntrevista,
    recusadas_da_cadeia,
    vigentes_da_cadeia,
)

from .conftest import rejeitar_conflitos, renderizar_falso
from .test_alteracao import Relogio, _reaceitar, _responder_tudo
from .test_analisar import _entrevista_e_transcricao
from .test_conversa_servicos import ENQ, FALAS, INTENCAO
from .test_rnf_sugerido import SUGESTAO

DORA = Usuario(login="dora", nome="Dora Lima", papeis=frozenset({Papel.AREA}))
FALAS_FORA = (
    "O analista de risco precisa revisar o rating de cada cliente todo mês.",
    "Sim, é isso mesmo.",
    "O cliente com atraso não pode ter o rating revisado para cima.",
)
FALAS_CICLO = (
    "O gerente PJ precisa aprovar a renovação em até um dia útil.",
    "Sim, é isso mesmo.",
    "O cliente precisa receber o aviso da renovação no app.",
)


class LLMQueGuarda(LLMFake):
    def __init__(self):
        super().__init__()
        self.contextos: list[tuple[str, dict]] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.contextos.append((tarefa, ler_usuario(usuario)[0]))
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def llm():
    return LLMQueGuarda()


@pytest.fixture
def estudio(tmp_path, llm):
    conectores = Conectores([], RastreadorFake(), WikiFake())
    return Estudio(tmp_path, llm, renderizar_falso, conectores, dominio="bancario", relogio=Relogio())


@pytest.fixture
def projeto(estudio, ana) -> str:
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Testes.", segmento="PJ", produtos=["capital de giro"]
    ).id


def _analisada_por_chat(estudio, usuario, projeto, falas=FALAS, ciclo_de=None) -> str:
    ent = estudio.iniciar_conversa(usuario, projeto, INTENCAO, ciclo_de=ciclo_de).id
    return _conversar_e_analisar(estudio, usuario, projeto, ent, falas)


def _conversar_e_analisar(estudio, usuario, projeto, ent, falas) -> str:
    estudio.responder_conversa(usuario, projeto, ent)
    estudio.confirmar_enquadramento(usuario, projeto, ent, ENQ)
    estudio.responder_conversa(usuario, projeto, ent)
    for texto in falas:
        estudio.falar(usuario, projeto, ent, texto)
        estudio.responder_conversa(usuario, projeto, ent)
    estudio.encerrar_conversa(usuario, projeto, ent)
    estudio.analisar_conversa(usuario, projeto, ent)
    return ent


def _aceitar(estudio, area, aprovador, projeto, ent):
    ws = estudio.workspace(projeto)
    estudio.iniciar_questionamento(area, projeto, ent)
    while abertas := fronteira(ws.listar_perguntas(ent)):
        estudio.responder_perguntas(area, projeto, ent, {p.id: "sim" for p in abertas})
    rejeitar_conflitos(estudio, area, projeto, ent)
    estudio.confirmar_entendimento(area, projeto, ent)
    return estudio.aceitar(aprovador, projeto, ent)


@pytest.fixture
def aceita(estudio, ana, area, aprovador, projeto) -> str:
    ent = _analisada_por_chat(estudio, ana, projeto)
    _aceitar(estudio, area, aprovador, projeto, ent)
    return ent


def test_ciclo_pelo_chat_nasce_da_aceita_com_o_enquadramento_dela(estudio, projeto, aceita):
    ws = estudio.workspace(projeto)
    anterior = ws.ler_entrevista(aceita)

    novo = estudio.iniciar_conversa(
        DORA, projeto, "Quero ajustar a renovação que combinamos.", ciclo_de=aceita
    )

    assert novo.ciclo_de == aceita and novo.id > aceita
    assert ws.ler_entrevista(novo.id) == novo and novo.status is StatusEntrevista.EM_ENTREVISTA
    semente = ("titulo", "area", "produto", "segmento")
    assert [getattr(novo, c) for c in semente] == [getattr(anterior, c) for c in semente]
    assert ws.ler_entrevista(aceita) == anterior
    (aberta,) = estudio.auditoria(projeto).consultar(acao="entrevista.conversar", entrevista_id=novo.id)
    assert aberta.detalhes == {
        "nova": True,
        "skills": {"perfil": "bancario", "conhecimento": []},
        "ciclo_de": aceita,
    }
    assert anterior.id not in estudio.onde_participou(ws, anterior, "dora")


def test_ciclo_por_upload_nasce_da_aceita(estudio, ana, projeto, aceita):
    novo = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Ajuste",
        area="Crédito PJ",
        entrevistados=["Gil"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-12-01",
        ciclo_de=aceita,
    )

    assert estudio.workspace(projeto).ler_entrevista(novo.id).ciclo_de == aceita
    (criada,) = estudio.auditoria(projeto).consultar(acao="entrevista.criar", entrevista_id=novo.id)
    assert criada.detalhes["ciclo_de"] == aceita


def test_ciclo_so_nasce_de_entrevista_aceita_e_pela_area(estudio, ana, aprovador, projeto):
    analisada = _analisada_por_chat(estudio, ana, projeto)
    with pytest.raises(TransicaoInvalida, match="novo_ciclo"):
        estudio.iniciar_conversa(ana, projeto, "Quero ajustar o que combinamos.", ciclo_de=analisada)
    with pytest.raises(TransicaoInvalida, match="novo_ciclo"):
        estudio.criar_entrevista(
            ana,
            projeto,
            titulo="Ajuste",
            area="Crédito PJ",
            entrevistados=[],
            produto="capital de giro",
            segmento="PJ",
            data="2026-12-01",
            ciclo_de=analisada,
        )
    with pytest.raises(AcessoNegado):
        estudio.iniciar_conversa(aprovador, projeto, "Quero ajustar o que combinamos.", ciclo_de=analisada)
    assert [e.id for e in estudio.workspace(projeto).listar_entrevistas()] == [analisada]


def test_cadeia_linear_a_aceita_tem_um_ciclo_seguinte_so(estudio, ana, projeto, aceita):
    seguinte = estudio.iniciar_conversa(ana, projeto, "Quero ajustar o que combinamos.", ciclo_de=aceita).id

    with pytest.raises(TransicaoInvalida, match=f"{aceita} já tem o ciclo {seguinte}"):
        estudio.iniciar_conversa(DORA, projeto, "Quero ajustar de outro jeito.", ciclo_de=aceita)
    with pytest.raises(TransicaoInvalida, match=f"{aceita} já tem o ciclo {seguinte}"):
        estudio.criar_entrevista(
            ana,
            projeto,
            titulo="Ajuste",
            area="Crédito PJ",
            entrevistados=[],
            produto="capital de giro",
            segmento="PJ",
            data="2026-12-01",
            ciclo_de=aceita,
        )
    assert len(estudio.workspace(projeto).listar_entrevistas()) == 2


def _ent(eid, trn, ciclo_de=None) -> Entrevista:
    return Entrevista(
        id=eid,
        titulo="t",
        area="a",
        entrevistados=[],
        produto="p",
        segmento="PJ",
        data="2026-12-01",
        status="aceita",
        transcricoes=[trn],
        ciclo_de=ciclo_de,
    )


def _req(rid, *trns, status=StatusRequisito.APROVADO) -> Requisito:
    return Requisito(
        id=rid,
        tipo="funcional",
        titulo=f"Requisito {rid} da fala",
        descricao="d",
        segmento="PJ",
        produto="p",
        ator="a",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        status=status,
        fontes=[Fonte(transcricao_id=t, segmento=1, trecho="três palavras aqui") for t in trns],
    )


def test_vigentes_da_cadeia_sao_os_aprovados_das_anteriores_pelo_ciclo_de():
    e1, e2, e3 = (
        _ent("ENT-0001", "TRN-0001"),
        _ent("ENT-0002", "TRN-0002", "ENT-0001"),
        _ent("ENT-0003", "TRN-0003", "ENT-0002"),
    )
    fora = _ent("ENT-0004", "TRN-0004")
    entrevistas = [e1, e2, e3, fora]
    requisitos = [
        _req("RF-0001", "TRN-0001"),
        _req("RF-0002", "TRN-0001", status=StatusRequisito.RASCUNHO),
        _req("RF-0003", "TRN-0002"),
        _req("RF-0004", "TRN-0002", status=StatusRequisito.REJEITADO),
        _req("RF-0005", "TRN-0003"),
        _req("RF-0006", "TRN-0004"),
        _req("RF-0007", "TRN-0001", "TRN-0004"),
    ]
    origens = ({t: e.id for e in entrevistas for t in e.transcricoes}, {}, {})

    def ids(e):
        return [r.id for r in vigentes_da_cadeia(e, entrevistas, requisitos, origens)]

    assert ids(e3) == ["RF-0001", "RF-0003"]
    assert ids(e2) == ["RF-0001"]
    assert ids(e1) == [] and ids(fora) == []


def test_prompts_do_ciclo_falam_dos_requisitos_vigentes():
    for tarefa in ("enquadrar", "entrevistar", "requisitos"):
        assert "requisitos_vigentes" in carregar(tarefa, "bancario").texto, tarefa


def test_prompt_de_requisitos_numera_de_0001_como_os_demais_e_deixa_a_colisao_ao_codigo():
    texto = " ".join(carregar("requisitos", "bancario").texto.split())

    assert "cada prefixo numerado a partir de `0001`" in texto
    assert "nunca use o id de um vigente" not in texto


def _vigentes_por_tarefa(contextos) -> dict[str, list[list[str] | None]]:
    recebidos: dict[str, list[list[str] | None]] = {}
    for tarefa, ctx in contextos:
        vigentes = ctx.get("requisitos_vigentes")
        recebidos.setdefault(tarefa, []).append(
            None if vigentes is None else sorted(r["id"] for r in vigentes)
        )
    return recebidos


def test_ciclo_recebe_os_aprovados_da_cadeia_no_chat_e_na_analise(
    estudio, llm, ana, area, aprovador, projeto, aceita
):
    ws = estudio.workspace(projeto)
    llm.contextos.clear()
    fora = _analisada_por_chat(estudio, ana, projeto, FALAS_FORA)
    _aceitar(estudio, area, aprovador, projeto, fora)
    da_fora = _vigentes_por_tarefa(llm.contextos)
    aprovados = {
        e: sorted(
            r.id
            for r in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(e))
            if r.status is StatusRequisito.APROVADO
        )
        for e in (aceita, fora)
    }
    assert aprovados[aceita] and aprovados[fora]
    llm.contextos.clear()

    _analisada_por_chat(estudio, ana, projeto, FALAS_CICLO, ciclo_de=aceita)

    do_ciclo = _vigentes_por_tarefa(llm.contextos)
    for tarefa in ("enquadrar", "entrevistar", "requisitos", "perguntas"):
        assert do_ciclo[tarefa] and all(ids == aprovados[aceita] for ids in do_ciclo[tarefa]), tarefa
        assert da_fora[tarefa] and all(ids == [] for ids in da_fora[tarefa]), tarefa
    for tarefa in ("processos", "sequencias", "workflows", "jornadas", "glossario"):
        assert do_ciclo[tarefa] == [None], tarefa


class LLMQueLiga(LLMFake):
    def __init__(self, ligacoes):
        super().__init__()
        self.ligacoes = ligacoes

    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa != "perguntas":
            return resposta
        return RespostaLLM({**resposta.dados, "ligacoes": self.ligacoes}, resposta.uso)


def _bruto_com_ligacoes(ligacoes):
    entrevista, transcricao = _entrevista_e_transcricao()
    vigente = _req("RF-0001", "TRN-0001")
    return executar_tarefas(
        entrevista, [transcricao], LLMQueLiga(ligacoes), dominio="bancario", requisitos_vigentes=[vigente]
    )


def test_ligacao_ao_vigente_nao_colide_com_o_id_provisorio_da_analise():
    bruto = _bruto_com_ligacoes([{"pergunta": "PRG-0002", "vigentes": ["RF-0001"]}])
    assert [r.id for r in bruto.requisitos if r.id.startswith("RF-")] == ["RF-0002"], (
        "o provisório pula o id do vigente"
    )

    analise = consolidar(
        bruto,
        proximo_id=lambda prefixo: {"RF": "RF-0005"}.get(prefixo, f"{prefixo}-0001"),
        renderizar=renderizar_falso,
    )

    por_titulo = {p.titulo: p for p in analise.resultado.perguntas}
    sobre_o_vigente = por_titulo["Os requisitos obrigatórios citados entram na primeira entrega?"]
    assert sobre_o_vigente.afeta == ["RF-0005", "RF-0001"]
    outra = por_titulo["Quem aprova as exceções às regras de Giro?"]
    assert outra.afeta == ["RF-0005"], "só a pergunta ligada recebe o vigente"


def _colidir(resposta: RespostaLLM, conflitos: dict[str, list[str]] | None = None) -> RespostaLLM:
    contadores: dict[str, int] = {}
    requisitos = []
    for r in resposta.dados["requisitos"]:
        prefixo = r["id"].split("-")[0]
        contadores[prefixo] = contadores.get(prefixo, 0) + 1
        rid = f"{prefixo}-{contadores[prefixo]:04d}"
        requisitos.append({**r, "id": rid, "conflitos": (conflitos or {}).get(rid, r.get("conflitos", []))})
    return RespostaLLM({"requisitos": requisitos}, resposta.uso)


class LLMQueColide(LLMFake):
    def __init__(self, conflitos):
        super().__init__()
        self.conflitos = conflitos

    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        return _colidir(resposta, self.conflitos) if tarefa == "requisitos" else resposta


def test_id_provisorio_igual_ao_de_um_vigente_e_renumerado_com_as_referencias_da_resposta():
    entrevista, transcricao = _entrevista_e_transcricao()
    llm = LLMQueColide({"RNF-0001": ["RF-0001"]})
    rnf_em_rascunho = _req("RNF-0001", "TRN-0001", status=StatusRequisito.RASCUNHO).model_copy(
        update={"tipo": TipoRequisito.NAO_FUNCIONAL, "categoria_rnf": "desempenho"}
    )

    bruto = executar_tarefas(
        entrevista,
        [transcricao],
        llm,
        dominio="bancario",
        requisitos_vigentes=[_req("RF-0001", "TRN-0001")],
        rnf_vigentes=[rnf_em_rascunho],
    )

    assert llm.chamadas.count("requisitos") == 1
    assert {r.id: r.conflitos for r in bruto.requisitos} == {"RF-0002": [], "RNF-0002": ["RF-0002"]}


def test_numero_novo_do_provisorio_nao_captura_conflito_com_id_ausente_da_resposta():
    pendurado = _req("RF-0003", "TRN-0001").model_copy(update={"conflitos": ["RF-0002"]})
    saida = SaidaRequisitos(requisitos=[_req("RF-0001", "TRN-0001"), pendurado])

    renumerada = renumerar_provisorios(saida, {"RF-0001"})

    assert {r.id: r.conflitos for r in renumerada.requisitos} == {"RF-0004": [], "RF-0003": ["RF-0002"]}


def test_ciclo_cujo_modelo_repete_ids_dos_vigentes_e_analisado_sem_nova_chamada(
    estudio, llm, projeto, aceita, monkeypatch
):
    ws = estudio.workspace(projeto)
    vigentes = {r.id: r for r in ws.listar_requisitos()}
    gerar = llm.gerar_json
    provisorios: list[str] = []

    def colidir(tarefa, sistema, usuario, schema):
        resposta = gerar(tarefa, sistema, usuario, schema)
        if tarefa != "requisitos":
            return resposta
        resposta = _colidir(resposta)
        provisorios.extend(r["id"] for r in resposta.dados["requisitos"])
        return resposta

    monkeypatch.setattr(llm, "gerar_json", colidir)
    llm.contextos.clear()

    ciclo = _analisada_por_chat(estudio, DORA, projeto, FALAS_CICLO, ciclo_de=aceita)

    assert set(provisorios) & set(vigentes), "o modelo repetiu o id de um vigente"
    assert [t for t, _ in llm.contextos].count("requisitos") == 1
    assert ws.ler_entrevista(ciclo).status is StatusEntrevista.ANALISADA
    (ctx,) = [c for t, c in llm.contextos if t == "perguntas"]
    assert not {r["id"] for r in ctx["requisitos"]} & set(vigentes)
    assert all(ws.ler_requisito(rid) == r for rid, r in vigentes.items())
    novos = [r for r in ws.listar_requisitos() if r.id not in vigentes]
    assert len(novos) == len(provisorios)


@pytest.mark.parametrize(
    ("ligacao", "fica", "aviso"),
    [
        (
            {"pergunta": "PRG-0002", "vigentes": ["RF-0007"]},
            [],
            "ligação de PRG-0010 descartada: RF-0007 fora de requisitos_vigentes",
        ),
        (
            {"pergunta": "PRG-0099", "vigentes": ["RF-0001"]},
            [],
            "ligação de PRG-0099 (id provisório) descartada: a pergunta não está nesta resposta",
        ),
        (
            {"pergunta": "SUG-0001", "vigentes": ["RF-0001"]},
            [],
            "ligação de SUG-0001 (id provisório) descartada: a pergunta não está nesta resposta",
        ),
        (
            {"pergunta": "PRG-0001", "vigentes": ["RF-0001", "RF-0007"]},
            [{"pergunta": "PRG-0001", "vigentes": ["RF-0001"]}],
            "vigente RF-0007 descartado da ligação de PRG-0009: fora de requisitos_vigentes",
        ),
        (
            {"pergunta": "PRG-0001", "vigentes": ["RF-0007", "RF-0007", "RF-0001"]},
            [{"pergunta": "PRG-0001", "vigentes": ["RF-0001"]}],
            "vigente RF-0007 descartado da ligação de PRG-0009: fora de requisitos_vigentes",
        ),
        (
            {"pergunta": "PRG-0002", "vigentes": ["RF-0007", "RF-0007"]},
            [],
            "ligação de PRG-0010 descartada: RF-0007 fora de requisitos_vigentes",
        ),
    ],
)
def test_ligacao_fora_dos_vigentes_ou_das_perguntas_sai_com_aviso_e_as_perguntas_ficam(ligacao, fica, aviso):
    valida = {"pergunta": "PRG-0002", "vigentes": ["RF-0001"]}
    bruto = _bruto_com_ligacoes([valida, ligacao])

    assert bruto.perguntas and bruto.falhas == []
    assert [lig.model_dump() for lig in bruto.ligacoes] == [valida, *fica]
    analise = consolidar(bruto, proximo_id=lambda p: f"{p}-0009", renderizar=renderizar_falso)
    assert [p.id for p in analise.resultado.perguntas[:2]] == ["PRG-0009", "PRG-0010"]
    assert [a for a in analise.avisos if "ligação" in a] == [aviso]
    assert f"- {aviso}\n" in analise.relatorio_md


def test_ciclo_novo_que_muda_requisito_aceito_o_revisa_e_a_dona_passa_por_novo_aceite(
    estudio, ana, area, aprovador, projeto, aceita
):
    ws = estudio.workspace(projeto)
    (rid,) = [r.id for r in ws.listar_requisitos() if r.titulo == FALAS[0]]
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO

    ciclo = _analisada_por_chat(estudio, ana, projeto, FALAS_CICLO, ciclo_de=aceita)

    novos = estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ciclo))
    assert FALAS_CICLO[0] not in {r.titulo for r in novos}, "o vigente que muda não vira requisito novo"
    assert FALAS_CICLO[2] in {r.titulo for r in novos} and not any(r.conflitos for r in novos)
    (sobre,) = [p for p in ws.listar_perguntas(ciclo) if rid in p.afeta]
    assert sobre.natureza is NaturezaPergunta.DECISAO and FALAS_CICLO[0] in sobre.recomendacao

    _aceitar(estudio, area, aprovador, projeto, ciclo)

    revisado = ws.ler_requisito(rid)
    assert revisado.status is StatusRequisito.RASCUNHO
    assert ws.ler_pergunta(sobre.id).decisao_id in revisado.decisoes
    assert ws.ler_entrevista(aceita).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert ws.ler_entrevista(ciclo).status is StatusEntrevista.ACEITA
    evento = estudio.auditoria(projeto).consultar(acao="entrevista.requisito_revisado")[-1]
    assert (evento.entrevista_id, evento.detalhes["requisitos"], evento.detalhes["origem"]) == (
        aceita,
        [rid],
        ciclo,
    )

    assert rid in _reaceitar(estudio, aprovador, area, projeto, aceita, ws).aprovados
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO
    assert ws.ler_entrevista(aceita).status is StatusEntrevista.ACEITA


def test_quem_demanda_no_ciclo_nao_aceita_a_dona_que_recebe_a_decisao_do_ciclo(
    estudio, area, aprovador, projeto, aceita
):
    ws = estudio.workspace(projeto)
    (rid,) = [r.id for r in ws.listar_requisitos() if r.titulo == FALAS[0]]
    xavier = Usuario(login="xavier", nome="Xavier Lima", papeis=frozenset({Papel.AREA, Papel.APROVADOR}))
    ciclo = _analisada_por_chat(estudio, xavier, projeto, FALAS_CICLO, ciclo_de=aceita)
    estudio.iniciar_questionamento(area, projeto, ciclo)
    _responder_tudo(estudio, area, projeto, ciclo, ws)
    assert ws.ler_requisito(rid).status is StatusRequisito.RASCUNHO
    assert aceita not in estudio.onde_participou(ws, ws.ler_entrevista(aceita), "xavier")
    estudio.devolver(aprovador, projeto, aceita, "O desfecho mudou depois da confirmação.")
    _responder_tudo(estudio, area, projeto, aceita, ws)
    estudio.confirmar_entendimento(area, projeto, aceita)

    with pytest.raises(ParticipouDaEntrevista, match=f"xavier participou de {ciclo}"):
        estudio.verificar_aceite(xavier, projeto, aceita)
    with pytest.raises(ParticipouDaEntrevista, match=f"xavier participou de {ciclo}"):
        estudio.aceitar(xavier, projeto, aceita)
    assert rid in estudio.aceitar(aprovador, projeto, aceita).aprovados


def test_resposta_do_ciclo_nao_muda_o_vigente_que_a_dona_rejeitou_depois_da_analise(
    estudio, area, aprovador, ana, projeto, aceita
):
    ws = estudio.workspace(projeto)
    (rid,) = [r.id for r in ws.listar_requisitos() if r.titulo == FALAS[0]]
    ciclo = _analisada_por_chat(estudio, ana, projeto, FALAS_CICLO, ciclo_de=aceita)
    (sobre,) = [p.id for p in ws.listar_perguntas(ciclo) if rid in p.afeta]
    na_dona = next(p.id for p in ws.listar_perguntas(aceita) if rid in p.afeta)
    estudio.alterar_resposta(area, projeto, na_dona, "2", "A área mudou de ideia.")
    estudio.transicionar_requisito(area, projeto, rid, "rejeitar")
    _responder_tudo(estudio, area, projeto, aceita, ws)
    estudio.confirmar_entendimento(area, projeto, aceita)
    estudio.aceitar(aprovador, projeto, aceita)
    rejeitado = ws.ler_requisito(rid)
    assert rejeitado.status is StatusRequisito.REJEITADO

    estudio.iniciar_questionamento(area, projeto, ciclo)
    _responder_tudo(estudio, area, projeto, ciclo, ws)

    assert ws.ler_requisito(rid) == rejeitado
    assert ws.ler_entrevista(aceita).status is StatusEntrevista.ACEITA
    estudio.alterar_resposta(area, projeto, sobre, "2", "A área prefere a outra opção.")
    assert ws.ler_requisito(rid) == rejeitado
    decisoes = [d.id for d in ws.listar_decisoes() if d.pergunta_id == sobre]
    eventos = estudio.auditoria(projeto).consultar(acao="requisito.rejeitado_ignorado")
    assert [(e.entrevista_id, e.alvo, e.detalhes) for e in eventos] == [
        (ciclo, rid, {"pergunta_id": sobre, "decisao_id": dec}) for dec in decisoes
    ]


def _sugerida(pid, eid, categoria, status, decisao) -> Pergunta:
    return pergunta_de_rnf(
        pid, eid, RNFSugerido.model_validate({**SUGESTAO, "categoria_rnf": categoria}), []
    ).model_copy(update={"status": status, "decisao_id": decisao})


def test_recusadas_da_cadeia_sao_as_sugestoes_respondidas_sem_rnf_vivo():
    e1, e2, e3 = (
        _ent("ENT-0001", "TRN-0001"),
        _ent("ENT-0002", "TRN-0002", "ENT-0001"),
        _ent("ENT-0003", "TRN-0003", "ENT-0002"),
    )
    fora = _ent("ENT-0004", "TRN-0004")
    R = StatusPergunta.RESPONDIDA
    perguntas = [
        _sugerida("PRG-0001", "ENT-0001", "desempenho", R, "DEC-0001"),
        _sugerida("PRG-0002", "ENT-0002", "seguranca", R, "DEC-0002"),
        _sugerida("PRG-0003", "ENT-0001", "privacidade", R, "DEC-0003"),
        _sugerida("PRG-0004", "ENT-0004", "usabilidade", R, "DEC-0004"),
        _sugerida("PRG-0005", "ENT-0001", "acessibilidade", StatusPergunta.ABERTA, None),
    ]
    rnf = {"tipo": "nao_funcional", "fontes": [], "categoria_rnf": "desempenho"}
    requisitos = [
        _req("RNF-0001", "TRN-0001").model_copy(update={**rnf, "decisoes": ["DEC-0001"]}),
        _req("RNF-0002", "TRN-0001", status=StatusRequisito.REJEITADO).model_copy(
            update={**rnf, "decisoes": ["DEC-0003"]}
        ),
    ]

    recusadas = recusadas_da_cadeia(e3, [e1, e2, e3, fora], perguntas, requisitos)

    assert [s.categoria_rnf.value for s in recusadas] == ["seguranca", "privacidade"]


def test_ciclo_novo_nao_repete_rnf_vigente_nem_sugestao_recusada_na_cadeia(
    estudio, llm, ana, area, aprovador, projeto
):
    ws = estudio.workspace(projeto)
    ent = _analisada_por_chat(estudio, ana, projeto)
    estudio.iniciar_questionamento(area, projeto, ent)
    while abertas := fronteira(ws.listar_perguntas(ent)):
        sugeridas = [p.id for p in abertas if p.rnf_sugerido]
        respostas = {p.id: "sim" for p in abertas} | ({sugeridas[1]: "2"} if sugeridas else {})
        estudio.responder_perguntas(area, projeto, ent, respostas)
    adotada, recusada = (ws.ler_pergunta(s).rnf_sugerido for s in sugeridas)
    rejeitar_conflitos(estudio, area, projeto, ent)
    estudio.confirmar_entendimento(area, projeto, ent)
    estudio.aceitar(aprovador, projeto, ent)
    (rnf,) = [r for r in ws.listar_requisitos() if not r.fontes]
    assert rnf.status is StatusRequisito.APROVADO and rnf.categoria_rnf is adotada.categoria_rnf
    llm.contextos.clear()

    ciclo = _analisada_por_chat(estudio, ana, projeto, FALAS_CICLO, ciclo_de=ent)

    (ctx,) = [c for t, c in llm.contextos if t == "sugerir_rnf"]
    assert [r["id"] for r in ctx["rnf_vigentes"]] == [rnf.id]
    assert ctx["recusadas"] == [recusada.model_dump(mode="json")]
    do_ciclo = {p.rnf_sugerido.categoria_rnf for p in ws.listar_perguntas(ciclo) if p.rnf_sugerido}
    assert do_ciclo and not do_ciclo & {adotada.categoria_rnf, recusada.categoria_rnf}


def test_rnf_adotado_que_voltou_a_rascunho_nao_e_sugerido_de_novo_no_ciclo(
    estudio, llm, ana, area, projeto, aceita
):
    ws = estudio.workspace(projeto)
    rnf = next(r for r in ws.listar_requisitos() if not r.fontes and r.status is StatusRequisito.APROVADO)
    sugestao = next(p for p in ws.listar_perguntas(aceita) if p.rnf_sugerido and p.decisao_id in rnf.decisoes)
    ciclo = estudio.iniciar_conversa(ana, projeto, INTENCAO, ciclo_de=aceita).id
    estudio.alterar_resposta(area, projeto, sugestao.id, "Adotar, mas com prazo de 4 horas.", "Ajuste.")
    assert ws.ler_requisito(rnf.id).status is StatusRequisito.RASCUNHO
    llm.contextos.clear()

    _conversar_e_analisar(estudio, ana, projeto, ciclo, FALAS_CICLO)

    (ctx,) = [c for t, c in llm.contextos if t == "sugerir_rnf"]
    assert rnf.id in [r["id"] for r in ctx["rnf_vigentes"]]
    do_ciclo = {p.rnf_sugerido.categoria_rnf for p in ws.listar_perguntas(ciclo) if p.rnf_sugerido}
    assert rnf.categoria_rnf not in do_ciclo
