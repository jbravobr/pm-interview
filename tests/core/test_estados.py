"""Papéis, máquinas de estado e a leitura dos valores gravados pelas versões anteriores."""

import pytest

from estudio.domain.models import Entrevista, Papel, Requisito, StatusEntrevista, StatusRequisito, Usuario
from estudio.domain.states import ENTREVISTA, REQUISITO, TransicaoInvalida
from estudio.servicos import CRIAR, RESPONDER, permitido

AREA, APROVADOR, ADMIN = (frozenset({p}) for p in (Papel.AREA, Papel.APROVADOR, Papel.ADMIN))
E, R = StatusEntrevista, StatusRequisito
DA_AREA = {
    E.CRIADA: ["carregar_transcricao", "conversar"],
    E.EM_ENTREVISTA: ["analisar_conversa"],
    E.TRANSCRICOES_CARREGADAS: ["analisar", "carregar_transcricao"],
    E.ANALISADA: ["carregar_transcricao", "iniciar_questionamento"],
    E.EM_QUESTIONAMENTO: ["alterar_resposta", "confirmar_entendimento"],
    E.ENTENDIMENTO_CONFIRMADO: ["alterar_resposta", "reabrir"],
    E.ACEITA: ["alterar_resposta", "novo_ciclo", "requisito_revisado"],
}
DO_APROVADOR = {s: [] for s in E} | {
    E.ENTENDIMENTO_CONFIRMADO: ["aceitar", "devolver"],
    E.ACEITA: ["enviar", "publicar"],
}


@pytest.mark.parametrize("antigo", ["analista", "area_negocio"])
def test_papel_antigo_vira_area(antigo):
    assert Papel(antigo) is Papel.AREA
    sessao = {"login": "ana", "nome": "Ana", "papeis": [antigo, "aprovador"]}
    assert Usuario.model_validate(sessao).papeis == {Papel.AREA, Papel.APROVADOR}


def test_papel_desconhecido_continua_recusado():
    with pytest.raises(ValueError):
        Papel("chefe")


@pytest.mark.parametrize(
    ("papeis", "esperado"),
    [
        (AREA, DA_AREA),
        (APROVADOR, DO_APROVADOR),
        (
            ADMIN,
            {s: sorted(DA_AREA[s] + DO_APROVADOR[s]) for s in E}
            | {
                E.EM_ENTREVISTA: sorted([*DA_AREA[E.EM_ENTREVISTA], "descartar_conversa", "expirar_conversa"])
            },
        ),
    ],
    ids=["area", "aprovador", "admin"],
)
def test_tabela_da_entrevista(papeis, esperado):
    assert {s: sorted(ENTREVISTA.eventos(s, papeis)) for s in E} == esperado


def test_area_nunca_aceita_e_aprovador_nunca_cria_nem_responde():
    for s in E:
        assert "aceitar" not in ENTREVISTA.eventos(s, AREA) and "publicar" not in ENTREVISTA.eventos(s, AREA)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        ENTREVISTA.disparar(E.ENTENDIMENTO_CONFIRMADO, "aceitar", AREA)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        ENTREVISTA.disparar(E.ACEITA, "alterar_resposta", APROVADOR)
    carla = Usuario(login="carla", nome="Carla", papeis=APROVADOR)
    assert not permitido(carla, CRIAR) and not permitido(carla, RESPONDER)
    assert ENTREVISTA.disparar(E.ENTENDIMENTO_CONFIRMADO, "aceitar", APROVADOR) is E.ACEITA
    assert ENTREVISTA.disparar(E.ENTENDIMENTO_CONFIRMADO, "devolver", APROVADOR) is E.EM_QUESTIONAMENTO
    with pytest.raises(TransicaoInvalida, match="não podem disparar 'devolver'"):
        ENTREVISTA.disparar(E.ENTENDIMENTO_CONFIRMADO, "devolver", AREA)
    assert ENTREVISTA.disparar(E.ACEITA, "publicar", APROVADOR) is E.ACEITA
    assert ENTREVISTA.disparar(E.ACEITA, "alterar_resposta", AREA) is E.EM_QUESTIONAMENTO
    assert ENTREVISTA.disparar(E.ACEITA, "requisito_revisado", AREA) is E.ENTENDIMENTO_CONFIRMADO
    assert ENTREVISTA.disparar(E.ACEITA, "novo_ciclo", AREA) is E.ACEITA
    with pytest.raises(TransicaoInvalida, match="não podem disparar 'novo_ciclo'"):
        ENTREVISTA.disparar(E.ACEITA, "novo_ciclo", APROVADOR)


@pytest.mark.parametrize(("gravado", "lido"), [("publicada", E.ACEITA), *((s.value, s) for s in E)])
def test_status_antigo_da_entrevista(gravado, lido):
    e = Entrevista.model_validate(
        {
            "id": "ENT-0001",
            "titulo": "t",
            "area": "a",
            "entrevistados": ["Fábio"],
            "produto": "p",
            "segmento": "PJ",
            "data": "2026-11-20",
            "status": gravado,
            "transcricoes": [],
        }
    )
    assert e.status is lido


def _entrevista(**kw) -> Entrevista:
    base = {
        "id": "ENT-0002",
        "titulo": "t",
        "area": "a",
        "entrevistados": [],
        "produto": "p",
        "segmento": "PJ",
        "data": "2026-11-20",
        "status": "criada",
        "transcricoes": [],
    }
    return Entrevista.model_validate({**base, **kw})


def test_ciclo_de_aponta_so_para_entrevista_anterior():
    assert _entrevista().ciclo_de is None
    assert _entrevista(ciclo_de="ENT-0001").ciclo_de == "ENT-0001"
    for posterior in ("ENT-0002", "ENT-0003"):
        with pytest.raises(ValueError, match="ciclo_de"):
            _entrevista(ciclo_de=posterior)


@pytest.mark.parametrize(
    ("papeis", "esperado"),
    [
        (AREA, {R.RASCUNHO: ["rejeitar"], R.APROVADO: ["revisar"], R.REJEITADO: ["restaurar"]}),
        (APROVADOR, {R.RASCUNHO: ["aprovar"], R.APROVADO: [], R.REJEITADO: []}),
        (ADMIN, {R.RASCUNHO: ["aprovar", "rejeitar"], R.APROVADO: ["revisar"], R.REJEITADO: ["restaurar"]}),
    ],
    ids=["area", "aprovador", "admin"],
)
def test_tabela_do_requisito(papeis, esperado):
    assert {s: sorted(REQUISITO.eventos(s, papeis)) for s in R} == esperado


def test_area_nunca_aprova_requisito_e_aprovador_nunca_rejeita():
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        REQUISITO.disparar(R.RASCUNHO, "aprovar", AREA)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        REQUISITO.disparar(R.RASCUNHO, "rejeitar", APROVADOR)
    assert REQUISITO.disparar(R.RASCUNHO, "aprovar", APROVADOR) is R.APROVADO
    assert REQUISITO.disparar(R.APROVADO, "revisar", AREA) is R.RASCUNHO
    with pytest.raises(TransicaoInvalida, match="inválido no estado"):
        REQUISITO.disparar(R.REJEITADO, "revisar", ADMIN)


@pytest.mark.parametrize(
    ("gravado", "lido"),
    [
        ("em_revisao", R.RASCUNHO),
        ("validado", R.RASCUNHO),
        ("publicado", R.APROVADO),
        ("rascunho", R.RASCUNHO),
        ("aprovado", R.APROVADO),
        ("rejeitado", R.REJEITADO),
    ],
)
def test_status_antigo_do_requisito(gravado, lido):
    r = Requisito.model_validate(
        {
            "id": "RF-0001",
            "tipo": "funcional",
            "titulo": "Avisar o gerente",
            "descricao": "x",
            "segmento": "PJ",
            "produto": "capital de giro",
            "ator": "Gerente",
            "criterios_aceite": [],
            "prioridade": "must",
            "status": gravado,
            "decisoes": ["DEC-0001"],
            "publicacoes": {"rastreador": "https://jira/REQ-1"},
        }
    )
    assert r.status is lido and r.publicacoes == {"rastreador": "https://jira/REQ-1"}
