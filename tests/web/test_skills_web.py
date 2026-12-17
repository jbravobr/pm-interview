"""F3b unidade 3: a tela escolhe as skills da entrevista. A nova entrevista, a conversa por chat e o ciclo
recebem a escolha; a página da entrevista mostra as skills e deixa trocá-las só antes da análise."""

from __future__ import annotations

import re

from core.test_ciclos import FALAS, _aceitar, _conversar_e_analisar

from estudio.domain.models import SkillsEntrevista
from estudio.web.config import usuarios_dev

from .conftest import Navegador
from .test_conversa_web import BASE, INTENCAO, _esperar, _projeto
from .test_fluxo import _criar_ate_analisada

NOVA = {
    "titulo": "Rodada de cartões",
    "area": "Cartões PF",
    "entrevistados": "Camila (Cartões)",
    "produto": "cartão de crédito",
    "segmento": "PF",
    "data": "2026-12-10",
}


def _skills_marcadas(html: str, acao: str) -> list[str]:
    """Valores de `skills` marcados no formulário que posta em `acao`."""
    m = re.search(rf'<form[^>]*action="[^"]*{re.escape(acao)}"(.*?)</form>', html, re.DOTALL)
    assert m, f"formulário {acao} ausente"
    return re.findall(r'<input[^>]*name="skills"[^>]*value="([^"]+)"[^>]*checked', m.group(1))


def _entrevista(app, ent: str = "ENT-0001", projeto: str = "credito-pj"):
    return app.state.estudio.workspace(projeto).ler_entrevista(ent)


def test_nova_entrevista_lista_as_skills_e_grava_a_escolha(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)
    pagina = nav.get(BASE).text
    for skill_id, tipo in (("bancario", "radio"), ("seguros", "radio"), ("cartoes", "checkbox")):
        assert re.search(rf'type="{tipo}" name="skills" value="{skill_id}"', pagina), skill_id
    assert "Conhecimento de cartões." in pagina, "a descrição ajuda quem não é técnico a escolher"
    assert _skills_marcadas(pagina, "/entrevistas") == ["bancario"], "o perfil da instalação vem marcado"

    r = nav.post(f"{BASE}/entrevistas", {**NOVA, "skills": ["seguros", "cartoes"]}, follow_redirects=False)

    assert r.status_code == 303, r.text
    assert _entrevista(app).skills == SkillsEntrevista(perfil="seguros", conhecimento=["cartoes"])


def test_nova_conversa_grava_a_escolha(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)
    assert _skills_marcadas(nav.get(BASE).text, "/conversas") == ["bancario"]

    r = nav.post(
        f"{BASE}/conversas", {"intencao": INTENCAO, "skills": ["bancario", "cartoes"]}, follow_redirects=False
    )

    assert r.status_code == 303, r.text
    _esperar(app)
    assert _entrevista(app).skills == SkillsEntrevista(perfil="bancario", conhecimento=["cartoes"])


def test_skill_inexistente_e_recusada_sem_criar_a_entrevista(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)

    r = nav.post(f"{BASE}/entrevistas", {**NOVA, "skills": ["fantasma"]}, follow_redirects=False)

    assert r.status_code == 400 and "fantasma" in r.text
    assert app.state.estudio.workspace("credito-pj").listar_entrevistas() == []


def test_pagina_da_entrevista_mostra_e_troca_as_skills_antes_da_analise(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)
    nav.post(f"{BASE}/entrevistas", {**NOVA, "skills": ["seguros"]}, follow_redirects=False)
    ent = f"{BASE}/entrevistas/ENT-0001"
    pagina = nav.get(ent).text
    assert _skills_marcadas(pagina, "/skills") == ["seguros"]

    r = nav.post(f"{ent}/skills", {"skills": ["bancario", "cartoes"]})

    assert r.status_code == 200, r.text
    assert _entrevista(app).skills == SkillsEntrevista(perfil="bancario", conhecimento=["cartoes"])
    assert _skills_marcadas(r.text, "/skills") == ["bancario", "cartoes"]
    eventos = app.state.estudio.auditoria("credito-pj").consultar(
        acao="entrevista.skills", entrevista_id="ENT-0001"
    )
    assert [e.detalhes["depois"] for e in eventos] == [{"perfil": "bancario", "conhecimento": ["cartoes"]}]


def test_depois_da_analise_as_skills_aparecem_sem_troca(nav: Navegador, app, skills):
    projeto, ent = _criar_ate_analisada(nav, app)
    base = f"/projetos/{projeto}/entrevistas/{ent}"

    pagina = nav.get(base).text

    assert f'action="{base}/skills"' not in pagina
    assert "Bancário" in pagina and "travadas depois da análise" in pagina
    r = nav.post(f"{base}/skills", {"skills": ["seguros"]}, follow_redirects=False)
    assert r.status_code == 409
    assert _entrevista(app, ent, projeto).skills == SkillsEntrevista(perfil="bancario")


def test_ciclo_parte_das_skills_da_entrevista_anterior(nav: Navegador, app, skills):
    u = usuarios_dev(app.state.cfg_web.usuarios_dev)
    estudio = app.state.estudio
    nav.entrar("ana")
    _projeto(nav)
    ent = estudio.iniciar_conversa(u["ana"], "credito-pj", INTENCAO, skills=["seguros", "cartoes"]).id
    _conversar_e_analisar(estudio, u["ana"], "credito-pj", ent, FALAS)
    _aceitar(estudio, u["bruno"], u["carla"], "credito-pj", ent)
    anterior = f"{BASE}/entrevistas/{ent}"

    assert _skills_marcadas(nav.get(anterior).text, "/ciclos") == ["seguros", "cartoes"]

    r = nav.post(
        f"{anterior}/ciclos",
        {"intencao": "Quero mudar o prazo.", "skills": ["seguros"]},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    _esperar(app, "credito-pj/ENT-0002")
    assert _entrevista(app, "ENT-0002").skills == SkillsEntrevista(perfil="seguros")


def test_quem_nao_cria_ve_as_skills_sem_troca_e_sem_dizer_que_travaram(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)
    nav.post(f"{BASE}/entrevistas", {**NOVA, "skills": ["seguros", "cartoes"]}, follow_redirects=False)
    nav.entrar("carla")

    pagina = nav.get(f"{BASE}/entrevistas/ENT-0001").text

    assert f'action="{BASE}/entrevistas/ENT-0001/skills"' not in pagina
    assert "Cartões 1.0.0" in pagina and "travadas" not in pagina
