"""Toda ação que o Estúdio grava no log de auditoria tem rótulo e família na tela da auditoria."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estudio.domain.models import EventoAuditoria
from estudio.servicos import ACAO_DA_TRANSICAO
from estudio.store import conversas
from estudio.web.auditoria_visao import ACOES, OUTROS, familia_de, resumo

SERVICOS = Path(__file__).parents[2] / "src" / "estudio" / "servicos.py"
_REGISTRAR = re.compile(r'_registrar\(\s*\w+,\s*\w+,\s*"([a-z_]+\.[a-z_]+)"')


def _gravadas() -> set[str]:
    return {
        *_REGISTRAR.findall(SERVICOS.read_text(encoding="utf-8")),
        *ACAO_DA_TRANSICAO.values(),
        conversas.ACAO_TURNO,
        conversas.ACAO_APAGADA,
        conversas.ACAO_DESCARTADO,
    }


def test_a_varredura_acha_as_acoes_gravadas_pelo_servico():
    assert {"entrevista.criar", "entrevista.aceitar", "verdade.vigente"} <= _gravadas()


@pytest.mark.parametrize("acao", sorted(_gravadas()))
def test_a_acao_gravada_tem_rotulo_e_familia(acao):
    assert acao in ACOES
    assert familia_de(acao) is not OUTROS


def _evento(acao: str, **detalhes) -> EventoAuditoria:
    return EventoAuditoria(
        ts=datetime(2026, 12, 1, tzinfo=UTC),
        usuario="carla",
        acao=acao,
        projeto="credito-pj",
        entrevista_id="ENT-0001",
        alvo="ENT-0001",
        detalhes=detalhes,
        hash_anterior="0" * 64,
        hash="1" * 64,
    )


def test_os_eventos_da_fundacao_se_resumem_pelas_verdades():
    proposta = _evento(
        "entrevista.propor_verdades", verdades=3, substitui=["VRD-0001"], revogadas=["VRD-0002"], descartes=1
    )
    assert resumo(proposta) == "3 verdades propostas · 1 a revogar · 1 descartada"

    aceite = _evento(
        "entrevista.aceitar",
        verdades=["VRD-0003", "VRD-0004"],
        encerradas=["VRD-0001"],
        revisados=["RF-0001"],
        tag="aceite/ENT-0001/1",
    )
    assert resumo(aceite) == (
        "2 verdades vigentes · 1 verdade encerrada · 1 requisito de volta a rascunho · tag aceite/ENT-0001/1"
    )

    vigente = _evento(
        "verdade.vigente", texto="O contrato é assinado no canal digital.", substitui="VRD-0001"
    )
    assert resumo(vigente) == "“O contrato é assinado no canal digital.” · substitui VRD-0001"
    encerrada = _evento("verdade.encerrada", substituida_por=["VRD-0003"])
    assert resumo(encerrada) == "Substituída por VRD-0003"


def test_os_eventos_da_skill_se_resumem_pela_versao():
    proposta = _evento(
        "entrevista.propor_skill", skill="cobranca", versao="1.1.0", itens=4, retirados=1, descartes=2
    )
    assert resumo(proposta) == "cobranca 1.1.0 · 4 itens · 1 retirado · 2 descartados"
    vigente = _evento("skill.vigente", nome="Cobrança", versao="1.1.0", itens=1)
    assert resumo(vigente) == "Cobrança 1.1.0 · 1 item"
    aceite = _evento("entrevista.aceitar", skill="cobranca", versao="1.1.0", tag="aceite/ENT-0002")
    assert resumo(aceite) == "Skill cobranca 1.1.0 vigente · tag aceite/ENT-0002"
