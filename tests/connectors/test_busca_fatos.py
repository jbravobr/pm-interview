from __future__ import annotations

import pytest
from pydantic import SecretStr

from estudio.connectors._http import Basica
from estudio.connectors.base import CausaErro, ErroConector, ResultadoBusca
from estudio.connectors.busca_fatos import FalhaFonte, buscar_em_todas
from estudio.connectors.fake import fonte_fake
from estudio.connectors.jira import JiraConector

from .apoio import Servidor, cliente, ok


def _r(fonte: str, ref: str) -> ResultadoBusca:
    return ResultadoBusca(fonte, ref, "trecho", f"memoria://{ref}", ref)


class FonteFixa:
    def __init__(
        self, nome: str, resultados: list[ResultadoBusca] | None = None, erro: Exception | None = None
    ):
        self.nome = nome
        self._resultados = resultados or []
        self._erro = erro

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        if self._erro is not None:
            raise self._erro
        return self._resultados[:limite]


def test_falha_de_uma_fonte_nao_derruba_as_outras_e_e_reportada() -> None:
    confluence = FonteFixa("confluence", [_r("confluence", "a1"), _r("confluence", "a2")])
    jira = FonteFixa("jira", erro=ErroConector("jira", CausaErro.AUTENTICACAO, "HTTP 401", 401))
    databricks = FonteFixa("databricks", [_r("databricks", "c1")])

    saida = buscar_em_todas([confluence, jira, databricks], "alçada", 10)

    assert [r.ref for r in saida.resultados] == ["a1", "c1", "a2"]
    assert saida.falhas == [FalhaFonte("jira", CausaErro.AUTENTICACAO, "HTTP 401")]


def test_limite_vale_para_o_total_intercalado() -> None:
    a = FonteFixa("a", [_r("a", "a1"), _r("a", "a2")])
    b = FonteFixa("b", [_r("b", "b1"), _r("b", "b2")])

    assert [r.ref for r in buscar_em_todas([a, b], "x", 3).resultados] == ["a1", "b1", "a2"]


def test_defeito_que_nao_e_erro_de_conector_sobe() -> None:
    with pytest.raises(KeyError):
        buscar_em_todas([FonteFixa("quebrada", erro=KeyError("bug"))], "x", 3)


def test_sem_fontes() -> None:
    saida = buscar_em_todas([], "x", 3)

    assert (saida.resultados, saida.falhas) == ([], [])


def test_jira_real_fora_do_ar_e_fake_respondendo() -> None:
    s = Servidor(ok({"message": "manutenção"}, 503), ok({"message": "manutenção"}, 503))
    jira = JiraConector(
        cliente(s, Basica("a@b.c", SecretStr("t")), tentativas=2), "https://banco.atlassian.net"
    )

    saida = buscar_em_todas([jira, fonte_fake()], "alçada de crédito PJ", 3)

    assert saida.resultados[0].titulo == "Alçadas de aprovação de crédito PJ"
    assert [(f.fonte, f.causa) for f in saida.falhas] == [("jira", CausaErro.INDISPONIVEL)]
    assert "manutenção" in saida.falhas[0].mensagem
