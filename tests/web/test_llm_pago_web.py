"""Selo do LLM em execução e aviso de custo antes da análise e da rodada, sem teto nem bloqueio."""

from __future__ import annotations

from estudio.domain.models import UsoLLM
from estudio.llm import LLMInfo
from estudio.store.auditoria import log_do_projeto

from .conftest import Navegador
from .test_arvore import _questionamento
from .test_tarefas_web import _entrevista_carregada

SELO_PAGO = "Claude Code · pago"


class LLMPago:
    def __init__(self, llm):
        self.info = LLMInfo("claude_code", "claude-opus-5-5")
        self._llm = llm

    def gerar_json(self, tarefa, sistema, usuario, schema):
        return self._llm.gerar_json(tarefa, sistema, usuario, schema)


def _pagar(app) -> None:
    app.state.estudio.llm = LLMPago(app.state.estudio.llm)


def test_selo_do_llm_gratuito_sem_aviso_de_custo(nav: Navegador):
    nav.entrar("ana")
    base = _entrevista_carregada(nav)
    pagina = nav.get(base).text
    assert "Demonstração offline" in pagina and "· pago" not in pagina
    assert "gera custo real" not in pagina


def test_llm_pago_mostra_selo_e_media_por_analise(nav: Navegador, app):
    nav.entrar("ana")
    base = _entrevista_carregada(nav)
    _pagar(app)
    pagina = nav.get(base).text
    assert SELO_PAGO in pagina and 'href="/configuracoes/llm"' not in pagina
    assert "Claude Code (claude-opus-5-5) gera custo real." in pagina
    assert "Ainda não há análise com este provedor" in pagina

    projeto = base.split("/")[2]
    log = log_do_projeto(app.state.estudio.workspace(projeto), app.state.estudio.relogio)
    log.registrar("ana", "entrevista.analisar", detalhes={"provedor": "claude_code"})
    uso = UsoLLM(provedor="claude_code", modelo="claude-opus-5-5", tarefa="requisitos", prompt_versao="1",
                 custo_usd=0.42, custo_origem="provedor")  # fmt: skip
    log.registrar("ana", "llm.chamada", uso_llm=uso)
    pagina = nav.get(base).text
    assert "Uma análise custa em média US$ 0,42 (1 análise(s) no histórico)." in pagina
    assert 'type="submit"' in pagina and "Analisar" in pagina, "o aviso não bloqueia o botão"

    nav.entrar("admin")
    assert (
        'href="/configuracoes/llm" title="Modelo claude-opus-5-5. Cada chamada gera custo real.'
        in nav.get("/projetos").text
    )


def test_llm_pago_avisa_o_custo_da_entrevista_antes_da_rodada(nav: Navegador, app):
    _, base, _ = _questionamento(nav, app)
    nav.entrar("bruno")
    assert "gera custo real" not in nav.get(f"{base}/questionamento").text
    _pagar(app)
    pagina = nav.get(f"{base}/questionamento").text
    assert (
        "Claude Code (claude-opus-5-5) gera custo real. Esta entrevista custou US$ 0,00 até agora." in pagina
    )
    assert f'href="{base}/custo"' in pagina
