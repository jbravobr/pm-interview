"""Avisos de término de tarefa no Edge: quem volta depois de várias tarefas vê um aviso só, e não uma pilha.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .telas import EdgeAusente, edge, entrar, servidor

pytestmark = pytest.mark.visual


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor(cenario=False) as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


def test_quem_volta_depois_de_varias_tarefas_ve_um_aviso_so_com_a_contagem(bancada):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=390)
    pagina.goto(f"{s.base}/configuracoes/llm")
    # Três testes de conexão de outra aba: terminam sem que esta veja o resultado.
    pagina.evaluate(
        """async () => {
          const f = document.querySelector("article.estado-ativo form[data-testar]");
          for (let k = 0; k < 3; k++) {
            await fetch(f.action, {method: "POST", body: new URLSearchParams(new FormData(f))});
            let ativas = true;
            while (ativas) ativas = (await (await fetch("/tarefas/ativas")).json()).tarefas.some((t) => t.ativa);
          }
        }"""
    )
    pagina.goto(f"{s.base}/projetos")
    avisos = pagina.locator("#toasts .toast")
    expect(avisos).to_have_count(1)
    expect(avisos).to_contain_text("Mais 2 tarefas terminaram")

    pagina.reload()
    pagina.wait_for_load_state("networkidle")
    expect(avisos).to_have_count(0)
