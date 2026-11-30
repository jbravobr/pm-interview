"""Papéis, máquinas de estado e a leitura dos valores gravados pelas versões anteriores."""

import pytest

from estudio.domain.models import Papel, Requisito, StatusRequisito, Usuario
from estudio.domain.states import REQUISITO, TransicaoInvalida

AREA, APROVADOR, ADMIN = (frozenset({p}) for p in (Papel.AREA, Papel.APROVADOR, Papel.ADMIN))
R = StatusRequisito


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
        (AREA, {R.RASCUNHO: ["rejeitar"], R.APROVADO: ["revisar"], R.REJEITADO: []}),
        (APROVADOR, {R.RASCUNHO: ["aprovar"], R.APROVADO: [], R.REJEITADO: []}),
        (ADMIN, {R.RASCUNHO: ["aprovar", "rejeitar"], R.APROVADO: ["revisar"], R.REJEITADO: []}),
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
