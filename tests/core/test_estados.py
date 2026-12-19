"""Máquinas de estado e a leitura dos valores gravados pelas versões anteriores."""

import pytest

from estudio.domain.models import Entrevista, Requisito, StatusEntrevista, StatusRequisito
from estudio.domain.states import ENTREVISTA, REQUISITO, TransicaoInvalida

E, R = StatusEntrevista, StatusRequisito


def test_tabela_da_entrevista():
    assert {s: sorted(ENTREVISTA.eventos(s)) for s in E} == {
        E.CRIADA: ["carregar_transcricao", "conversar"],
        E.EM_ENTREVISTA: ["analisar_conversa", "descartar_conversa", "expirar_conversa"],
        E.TRANSCRICOES_CARREGADAS: ["analisar", "carregar_transcricao"],
        E.ANALISADA: ["carregar_transcricao", "iniciar_questionamento"],
        E.EM_QUESTIONAMENTO: ["aceitar", "alterar_resposta"],
        E.ACEITA: ["alterar_resposta", "enviar", "novo_ciclo", "publicar", "requisito_revisado"],
    }


def test_concluir_nao_tem_passo_intermediario_e_mudanca_posterior_reabre():
    assert ENTREVISTA.destino(E.EM_QUESTIONAMENTO, "aceitar") is E.ACEITA
    assert ENTREVISTA.destino(E.ACEITA, "alterar_resposta") is E.EM_QUESTIONAMENTO
    assert ENTREVISTA.destino(E.ACEITA, "requisito_revisado") is E.EM_QUESTIONAMENTO
    with pytest.raises(TransicaoInvalida, match="inválido no estado"):
        ENTREVISTA.destino(E.ANALISADA, "aceitar")


@pytest.mark.parametrize(
    ("gravado", "lido"),
    [("publicada", E.ACEITA), ("entendimento_confirmado", E.EM_QUESTIONAMENTO), *((s.value, s) for s in E)],
)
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


def test_tabela_do_requisito():
    assert {s: sorted(REQUISITO.eventos(s)) for s in R} == {
        R.RASCUNHO: ["aprovar", "rejeitar"],
        R.APROVADO: ["revisar"],
        R.REJEITADO: ["restaurar"],
    }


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
