import json

import pytest

from estudio.connectors import Conectores
from estudio.domain.models import Entrevista, StatusEntrevista, StatusPergunta, StatusRequisito, Verdade
from estudio.llm import RespostaLLM
from estudio.llm.fake import LLMFake
from estudio.pipeline.confronto import Regras, confrontar, liberar_passada
from estudio.pipeline.questionamento import (
    MARCA_FONTE_CONTRADIZ,
    NAO_SEI,
    PerguntaPendente,
    interpretar,
    resolver_fatos,
)
from estudio.prompts import ler_usuario
from estudio.servicos import Arquivo, ConfirmacaoBloqueada, Estudio

from .conftest import rejeitar_conflitos, renderizar_falso
from .test_analisar import req as _req
from .test_questionamento import AGORA, FonteFalsa, Resultado, prg
from .test_servicos import SAMPLES, FonteDocs, Rastreador, WikiFalsa


def req(id_, descricao, **kw):
    return _req(id_, **kw).model_copy(update={"descricao": descricao})


LIMITE = req("RN-0001", "O aplicativo decide até R$ 500 mil de exposição do grupo.")
PAPEL = req("RF-0002", "O gerente PJ aprova a exceção de garantia.")
OUTRO_PAPEL = req("RF-0003", "A superintendência de risco aprova a exceção de garantia.")
ALCADAS = "Alçada por exposição: de R$ 500 mil a R$ 5 milhões, comitê regional de crédito."


class LLMQueResponde(LLMFake):
    def __init__(self, **saidas):
        super().__init__()
        self.saidas = saidas
        self.contextos = {}

    def gerar_json(self, tarefa, sistema, usuario, schema):
        contexto, _ = ler_usuario(usuario)
        self.contextos.setdefault(tarefa, []).append(contexto)
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        saida = self.saidas.get(tarefa)
        if saida is None:
            return resposta
        dados = saida(contexto) if callable(saida) else saida
        return RespostaLLM(json.loads(json.dumps(dados)), resposta.uso)


def entrevista(**kw):
    return Entrevista.model_validate(
        {
            "id": "ENT-0001",
            "titulo": "Renovação",
            "area": "Crédito PJ",
            "entrevistados": ["Ana"],
            "produto": "capital de giro",
            "segmento": "PJ",
            "data": "2026-12-01",
            "status": "em_questionamento",
            "transcricoes": [],
            **kw,
        }
    )


def regras(*requisitos, **kw):
    vazias = {
        k: [] for k in ("requisitos_vigentes", "decisoes", "verdades", "fatos", "glossario", "diagramas")
    }
    return Regras(requisitos=list(requisitos), **{**vazias, **kw})


def achado(*citacoes, tipo="contradicao", titulo="Quem aprova a exceção de garantia?"):
    return {
        "tipo": tipo,
        "titulo": titulo,
        "caso": "Cliente pede a exceção: uma regra manda ao gerente, a outra à superintendência.",
        "citacoes": [{"item": i, "trecho": t} for i, t in citacoes],
        "opcoes": ["O gerente PJ aprova.", "A superintendência de risco aprova."],
        "recomendacao": "A superintendência de risco aprova.",
    }


DOIS_PAPEIS = achado(
    ("RF-0002", "O gerente PJ aprova a exceção"),
    ("RF-0003", "A superintendência de risco aprova a exceção"),
)


def passar(llm, r, ent=None, perguntas=()):
    return confrontar(
        ent or entrevista(), r, list(perguntas), llm, dominio="bancario", novo_id=lambda: "PRG-0090"
    )


def _resolver(contradicoes, requisito=LIMITE, trecho=ALCADAS):
    llm = LLMQueResponde(
        resolver_fato={
            "resolvida": True,
            "resposta": ALCADAS,
            "evidencia": "https://wiki/alcadas",
            "contradicoes": contradicoes,
        }
    )
    fonte = FonteFalsa([Resultado("confluence", "Alçadas", trecho, "https://wiki/alcadas", "CONF-1")])
    (p,) = resolver_fatos(
        [prg("PRG-0001", natureza="fato", afeta=[requisito.id])],
        [fonte],
        llm,
        dominio="bancario",
        agora=AGORA,
        requisitos={requisito.id: requisito},
    )
    return p, llm


def _contradicao(**kw):
    return {
        "requisito": "RN-0001",
        "trecho_requisito": "decide até R$ 500 mil",
        "trecho_fonte": "de R$ 500 mil a R$ 5 milhões",
        "caso": "Grupo com R$ 500 mil exatos: a fonte manda ao comitê, o requisito ao aplicativo.",
        **kw,
    }


def test_fonte_que_contradiz_o_requisito_no_valor_exato_do_limite_vai_para_a_area():
    p, llm = _resolver([_contradicao()])

    assert [r["id"] for r in llm.contextos["resolver_fato"][0]["requisitos"]] == ["RN-0001"]
    assert (p.status, p.natureza.value, p.resposta) == (StatusPergunta.ABERTA, "decisao", None)
    assert MARCA_FONTE_CONTRADIZ in p.corpo and "R$ 500 mil exatos" in p.corpo
    assert "de R$ 500 mil a R$ 5 milhões" in p.corpo and "decide até R$ 500 mil" in p.corpo
    assert "https://wiki/alcadas" in p.corpo
    assert p.opcoes[-1] == NAO_SEI and p.recomendacao == p.opcoes[0]


@pytest.mark.parametrize(
    "contradicoes",
    [
        [],
        [_contradicao(trecho_fonte="acima de R$ 900 mil vai ao comitê")],
        [_contradicao(trecho_requisito="decide até R$ 900 mil")],
        [_contradicao(requisito="RN-0009")],
    ],
    ids=["sem contradição", "fonte não diz", "requisito não diz", "requisito fora"],
)
def test_fato_sem_contradicao_confirmada_continua_resolvido_pela_fonte(contradicoes):
    p, _ = _resolver(contradicoes)
    assert (p.status, p.evidencia) == (StatusPergunta.RESOLVIDA_POR_FONTE, "https://wiki/alcadas")


def test_requisito_rejeitado_nao_contradiz_a_fonte():
    rejeitado = LIMITE.model_copy(update={"status": StatusRequisito.REJEITADO})
    p, llm = _resolver([_contradicao()], requisito=rejeitado)
    assert llm.contextos["resolver_fato"][0]["requisitos"] == []
    assert p.status is StatusPergunta.RESOLVIDA_POR_FONTE


def test_papeis_trocados_viram_pergunta_com_os_dois_lados():
    r = passar(LLMQueResponde(confrontar={"achados": [DOIS_PAPEIS]}), regras(PAPEL, OUTRO_PAPEL))

    (p,) = r.perguntas
    assert (p.id, p.natureza.value, p.status) == ("PRG-0090", "decisao", StatusPergunta.ABERTA)
    assert p.afeta == ["RF-0002", "RF-0003"] and p.opcoes[-1] == NAO_SEI
    assert "O gerente PJ aprova a exceção" in p.corpo and "superintendência de risco aprova" in p.corpo
    assert r.registro.passadas == 1 and r.descartes == []


def test_caso_sem_resposta_vira_pergunta():
    lacuna = achado(
        ("RF-0002", "aprova a exceção de garantia"),
        tipo="lacuna",
        titulo="Quem aprova a exceção nas férias do gerente?",
    )
    (p,) = passar(LLMQueResponde(confrontar={"achados": [lacuna]}), regras(PAPEL)).perguntas
    assert p.afeta == ["RF-0002"] and "caso sem resposta" in p.corpo


@pytest.mark.parametrize(
    "ruim",
    [
        achado(("RF-0002", "O diretor aprova a exceção"), ("RF-0003", "A superintendência de risco aprova")),
        achado(("RF-0002", "O gerente PJ aprova"), ("RF-0099", "A superintendência de risco aprova")),
        achado(("RF-0002", "gerente PJ"), ("RF-0003", "A superintendência de risco aprova")),
    ],
    ids=["trecho inventado", "item inventado", "trecho curto"],
)
def test_achado_com_citacao_que_nao_confere_e_descartado(ruim):
    r = passar(LLMQueResponde(confrontar={"achados": [ruim]}), regras(PAPEL, OUTRO_PAPEL))
    assert r.perguntas == [] and len(r.descartes) == 1


def test_contradicao_com_uma_citacao_so_e_recusada_na_fronteira():
    from estudio.llm import SaidaInvalida

    um_lado = achado(("RF-0002", "O gerente PJ aprova a exceção"))
    with pytest.raises(SaidaInvalida):
        passar(LLMQueResponde(confrontar={"achados": [um_lado]}), regras(PAPEL, OUTRO_PAPEL))


def test_pergunta_que_a_area_ja_recebeu_nao_volta():
    feita = prg("PRG-0001", status="respondida").model_copy(update={"titulo": DOIS_PAPEIS["titulo"].upper()})
    r = passar(
        LLMQueResponde(confrontar={"achados": [DOIS_PAPEIS, DOIS_PAPEIS]}),
        regras(PAPEL, OUTRO_PAPEL),
        perguntas=[feita],
    )
    assert r.perguntas == [] and len(r.descartes) == 2


def _cenario(requisito="RN-0001", criterio=None, trecho="decide até R$ 500 mil"):
    return {
        "requisito": requisito,
        "criterio": criterio
        or "Dado um grupo com R$ 500 mil exatos Quando pede a renovação Então o aplicativo decide",
        "citacoes": [{"item": "RN-0001", "trecho": trecho}],
    }


def test_caso_que_a_regra_ja_responde_vira_criterio_do_rascunho():
    r = passar(LLMQueResponde(confrontar={"cenarios": [_cenario(), _cenario()]}), regras(LIMITE))
    (mudado,) = r.requisitos
    assert mudado.criterios_aceite == [*LIMITE.criterios_aceite, _cenario()["criterio"]]
    assert r.perguntas == []


@pytest.mark.parametrize(
    "cenario",
    [
        _cenario(criterio="O aplicativo decide em R$ 500 mil exatos."),
        _cenario(trecho="o comitê decide em R$ 500 mil"),
        _cenario(requisito="RN-0009"),
        _cenario(requisito="RF-0002"),
    ],
    ids=["sem Gherkin", "citação inventada", "requisito inventado", "requisito aprovado"],
)
def test_cenario_que_nao_confere_nao_entra_no_requisito(cenario):
    aprovado = PAPEL.model_copy(update={"status": StatusRequisito.APROVADO})
    r = passar(LLMQueResponde(confrontar={"cenarios": [cenario]}), regras(LIMITE, aprovado))
    assert r.requisitos == [] and len(r.descartes) == 1


def test_requisito_vigente_e_verdade_servem_de_contraste_mas_nao_mudam():
    verdade = Verdade(id="VRD-0001", texto="Só a superintendência de risco aprova exceção.")
    contra = achado(
        ("RF-0002", "O gerente PJ aprova a exceção"), ("VRD-0001", "Só a superintendência de risco aprova")
    )
    r = passar(LLMQueResponde(confrontar={"achados": [contra]}), regras(PAPEL, verdades=[verdade]))
    assert r.perguntas[0].afeta == ["RF-0002"]


def test_a_segunda_passada_so_olha_o_que_mudou_e_e_a_ultima():
    llm = LLMQueResponde(confrontar={"achados": [DOIS_PAPEIS]})
    antes = regras(PAPEL, OUTRO_PAPEL, LIMITE)
    primeira = passar(llm, antes)
    ent = entrevista(confronto=primeira.registro.model_dump())

    assert passar(llm, antes, ent) is None, "nada mudou"

    mudou = LIMITE.model_copy(
        update={"descricao": "O aplicativo decide até R$ 300 mil de exposição do grupo."}
    )
    segunda = passar(llm, regras(PAPEL, OUTRO_PAPEL, mudou), ent)
    assert "mudaram" not in llm.contextos["confrontar"][0]
    assert llm.contextos["confrontar"][1]["mudaram"] == ["RN-0001"]
    assert segunda.perguntas == [] and len(segunda.descartes) == 1, "o achado não cita o que mudou"

    ent = entrevista(confronto=segunda.registro.model_dump())
    de_novo = regras(PAPEL, OUTRO_PAPEL, LIMITE)
    assert passar(llm, de_novo, ent) is None, "duas passadas e acabou"

    liberada = entrevista(confronto=liberar_passada(ent.confronto).model_dump())
    assert passar(llm, de_novo, liberada).registro.passadas == 2


def test_nao_sei_escrito_a_mao_vale_como_a_opcao():
    com_opcao = prg("PRG-0001", opcoes=["Sim, sempre.", NAO_SEI])
    assert interpretar(com_opcao, "Não sei.") == (NAO_SEI, False)
    assert interpretar(prg("PRG-0001"), "Não sei.") == ("Não sei.", False)


def _estudio(tmp_path, llm):
    return Estudio(
        tmp_path,
        llm,
        renderizar_falso,
        Conectores([FonteDocs()], Rastreador(), WikiFalsa()),
        dominio="bancario",
        relogio=lambda: AGORA,
    )


def _em_questionamento(estudio, ana):
    projeto = estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Renovação.", segmento="PJ", produtos=["capital de giro"]
    ).id
    ent = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Renovação",
        area="Crédito PJ",
        entrevistados=["Área"],
        produto="capital de giro",
        segmento="PJ",
        data="2026-11-20",
    ).id
    conteudo = (SAMPLES / "a-capital-giro-pj.txt").read_bytes()
    estudio.carregar_transcricoes(ana, projeto, ent, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto, ent)
    return projeto, ent, estudio.iniciar_questionamento(ana, projeto, ent)


def _responder(estudio, quem, projeto, ent, rodada, ate=lambda p: False, resposta="sim"):
    while rodada and not any(map(ate, rodada.perguntas)):
        rodada = estudio.responder_perguntas(quem, projeto, ent, {p.id: resposta for p in rodada.perguntas})
    return rodada


def _achado_no_primeiro_requisito(contexto):
    alvo = next(
        r
        for r in contexto["requisitos"]
        if r["id"] in contexto.get("mudaram", [contexto["requisitos"][0]["id"]])
    )
    citacao = {"item": alvo["id"], "trecho": alvo["titulo"]}
    n = 2 if "mudaram" in contexto else 1
    lacuna = {**achado(tipo="lacuna", titulo=f"O que falta no caso {n}?"), "citacoes": [citacao]}
    criterio = f"Dado o caso {n} Quando a regra se aplica Então o resultado é o citado"
    cenario = {"requisito": alvo["id"], "criterio": criterio, "citacoes": [citacao]}
    return {"achados": [lacuna], "cenarios": [cenario]}


def _do_confronto(p):
    return NAO_SEI in p.opcoes


def test_o_confronto_abre_rodada_trava_a_conclusao_e_para_em_duas_passadas(tmp_path, ana, area):
    llm = LLMQueResponde(confrontar=_achado_no_primeiro_requisito)
    estudio = _estudio(tmp_path, llm)
    projeto, ent, rodada = _em_questionamento(estudio, ana)
    ws = estudio.workspace(projeto)
    assert "confrontar" not in llm.contextos, "ainda há pergunta aberta"

    rodada = _responder(estudio, area, projeto, ent, rodada, _do_confronto)
    (primeira,) = rodada.perguntas
    assert PerguntaPendente(primeira.id, StatusPergunta.ABERTA) in estudio.bloqueios(
        ws, ws.ler_entrevista(ent)
    )
    with pytest.raises(ConfirmacaoBloqueada):
        estudio.aceitar(ana, projeto, ent)
    (evento,) = estudio.auditoria(projeto).consultar(acao="questionamento.confrontar")
    (mudado,) = evento.detalhes["criterios_em"]
    assert evento.detalhes["perguntas"] == [primeira.id] and evento.detalhes["passada"] == 1
    assert any("caso 1" in c for c in ws.ler_requisito(mudado).criterios_aceite)

    segunda = estudio.responder_perguntas(area, projeto, ent, {primeira.id: "sim"})
    (p2,) = segunda.perguntas
    assert estudio.responder_perguntas(area, projeto, ent, {p2.id: "sim"}) is None
    assert len(llm.contextos["confrontar"]) == 2

    rejeitar_conflitos(estudio, area, projeto, ent)
    estudio.aceitar(ana, projeto, ent)
    concluida = ws.ler_entrevista(ent)
    assert concluida.status is StatusEntrevista.ACEITA and concluida.confronto.passadas == 1


def test_nao_sei_fica_como_decisao_em_aberto_sem_mudar_requisito_nem_travar(tmp_path, ana, area):
    def so_na_primeira(contexto):
        if "mudaram" in contexto:
            return {"achados": [], "cenarios": []}
        return {**_achado_no_primeiro_requisito(contexto), "cenarios": []}

    llm = LLMQueResponde(confrontar=so_na_primeira)
    estudio = _estudio(tmp_path, llm)
    projeto, ent, rodada = _em_questionamento(estudio, ana)
    ws = estudio.workspace(projeto)
    (p,) = _responder(estudio, area, projeto, ent, rodada, _do_confronto).perguntas
    antes = ws.listar_requisitos()
    incorporacoes = len(llm.contextos["incorporar_resposta"])

    assert estudio.responder_perguntas(area, projeto, ent, {p.id: "não sei"}) is None

    assert ws.listar_requisitos() == antes and len(llm.contextos["incorporar_resposta"]) == incorporacoes
    assert ws.ler_decisao(ws.ler_pergunta(p.id).decisao_id).decisao == NAO_SEI
    assert NAO_SEI in estudio.desfecho(ws, ws.ler_entrevista(ent))
    rejeitar_conflitos(estudio, area, projeto, ent)
    assert estudio.bloqueios(ws, ws.ler_entrevista(ent)) == []


def test_alterar_uma_resposta_depois_das_duas_passadas_confronta_o_que_mudou(tmp_path, ana, area):
    llm = LLMQueResponde()
    estudio = _estudio(tmp_path, llm)
    projeto, ent, rodada = _em_questionamento(estudio, ana)
    ws = estudio.workspace(projeto)
    assert _responder(estudio, area, projeto, ent, rodada) is None
    chamadas = len(llm.contextos["confrontar"])
    folha = next(
        p
        for p in ws.listar_perguntas(ent)
        if p.status is StatusPergunta.RESPONDIDA
        and not any(p.id in q.depende_de for q in ws.listar_perguntas(ent))
    )

    estudio.alterar_resposta(
        area, projeto, folha.id, "Outra regra, com prazo de 30 dias.", "a política mudou"
    )

    assert len(llm.contextos["confrontar"]) == chamadas + 1
    novo = ws.ler_pergunta(folha.id).decisao_id
    assert novo in llm.contextos["confrontar"][-1]["mudaram"]


def test_entrevista_gravada_antes_do_confronto_continua_valida():
    dados = entrevista().model_dump(mode="json")
    del dados["confronto"]
    assert Entrevista.model_validate(dados).confronto is None
