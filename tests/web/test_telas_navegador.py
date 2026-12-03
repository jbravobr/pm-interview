"""Telas principais no Edge: sem violação grave ou crítica do axe, sem rolagem horizontal e sem erro de console.

Marcado como `visual` (precisa do Edge). O fluxo completo pela interface, com screenshots em quatro larguras,
fica em `scripts/verificar_telas.py`.
"""

from __future__ import annotations

import pytest

from .telas import EdgeAusente, axe, edge, entrar, graves, rolagem_horizontal, servidor

pytestmark = pytest.mark.visual

TELAS = [
    ("painel", "bruno", "/projetos"),
    ("projeto", "ana", "/projetos/{projeto}"),
    ("entrevista", "ana", "/projetos/{projeto}/entrevistas/{entrevista}"),
    ("questionamento", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/questionamento"),
    ("confirmacao", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/confirmar"),
    (
        "rodadas-anteriores",
        "bruno",
        "/projetos/{projeto}/entrevistas/{entrevista}/questionamento?aba=anteriores",
    ),
    ("arvore", "bruno", "/projetos/{projeto}/entrevistas/{entrevista}/arvore?no={rascunho}"),
    ("respostas", "ana", "/projetos/{projeto}/entrevistas/{entrevista}/respostas"),
    ("custo-entrevista", "ana", "/projetos/{projeto}/entrevistas/{entrevista}/custo"),
    ("requisitos", "bruno", "/projetos/{projeto}/requisitos"),
    ("nao-funcionais", "bruno", "/projetos/{projeto}/requisitos/nao-funcionais"),
    ("requisito", "ana", "/projetos/{projeto}/requisitos/{requisito}"),
    ("diagramas", "ana", "/projetos/{projeto}/diagramas"),
    ("diagrama", "ana", "/projetos/{projeto}/diagramas/{diagrama}"),
    ("entrevista-aceita", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}"),
    ("aceite", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_c}/aceitar"),
    ("aceite-aceita", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}/aceitar"),
    ("aceite-divergente", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_d}/aceitar"),
    ("requisito-travado", "bruno", "/projetos/{projeto_b}/requisitos/{requisito_c}"),
    ("publicacao", "carla", "/projetos/{projeto_b}/entrevistas/{entrevista_b}/publicar"),
    ("auditoria", "ana", "/projetos/{projeto}/auditoria"),
    ("custo-projeto", "ana", "/projetos/{projeto}/custo"),
    ("historico", "ana", "/projetos/{projeto}/historico"),
    ("config-llm", "admin", "/configuracoes/llm"),
    ("config-conexoes", "admin", "/configuracoes/conexoes"),
    ("config-repositorio", "admin", "/configuracoes/repositorio"),
    ("config-permissoes", "admin", "/configuracoes/permissoes"),
    ("config-precos", "admin", "/configuracoes/custos"),
    ("auditoria-global", "admin", "/configuracoes/auditoria"),
]


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor() as s, edge() as navegador:
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


@pytest.mark.parametrize("largura", [1440, 390])
def test_telas_principais_acessiveis_e_sem_rolagem(bancada, largura):
    s, navegador = bancada
    problemas = []
    paginas = {}
    for nome, login, url in TELAS:
        if login not in paginas:
            paginas[login] = entrar(navegador, s.base, login, largura=largura)
        pagina = paginas[login]
        pagina.erros.clear()
        pagina.goto(s.base + url.format(**s.ids))
        pagina.wait_for_load_state("networkidle")
        if "/diagramas/" in url:
            pagina.wait_for_selector("#visor svg", timeout=30_000)
        if (rolagem := rolagem_horizontal(pagina)) > 0:
            problemas.append(f"{nome}: rolagem horizontal de {rolagem} px")
        problemas += [f"{nome}: {erro}" for erro in pagina.erros]
        problemas += [f"{nome}: axe {v['impacto']} {v['id']} em {v['alvos']}" for v in graves(axe(pagina))]
    assert not problemas, "\n".join(problemas)


def test_login_acessivel(bancada):
    s, navegador = bancada
    pagina = navegador.new_page(viewport={"width": 390, "height": 900}, locale="pt-BR")
    pagina.goto(f"{s.base}/entrar")
    assert rolagem_horizontal(pagina) == 0
    assert not graves(axe(pagina))
