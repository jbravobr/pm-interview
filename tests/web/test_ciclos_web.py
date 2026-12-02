from html import unescape

from core.test_ciclos import _aceitar, _analisada_por_chat

from estudio.web.config import usuarios_dev

from .conftest import Navegador
from .test_conversa_web import BASE, _esperar, _projeto

ANTERIOR = f"{BASE}/entrevistas/ENT-0001"
CICLO = f"{BASE}/entrevistas/ENT-0002"


def test_area_abre_o_ciclo_na_entrevista_aceita_e_as_telas_ligam_os_dois(nav: Navegador, app):
    u = usuarios_dev(app.state.cfg_web.usuarios_dev)
    estudio = app.state.estudio
    nav.entrar("ana")
    _projeto(nav)
    aceita = _analisada_por_chat(estudio, u["ana"], "credito-pj")
    _aceitar(estudio, u["bruno"], u["carla"], "credito-pj", aceita)
    nav.entrar("carla")
    assert f'action="{ANTERIOR}/ciclos"' not in nav.get(ANTERIOR).text
    nav.entrar("ana")
    tela = unescape(nav.get(ANTERIOR).text)
    assert "Abrir novo ciclo" in tela and f'action="{ANTERIOR}/ciclos"' in tela

    r = nav.post(
        f"{ANTERIOR}/ciclos",
        data={"intencao": "Quero mudar o prazo de aprovação da renovação."},
        follow_redirects=False,
    )

    assert r.status_code == 303 and r.headers["location"] == f"{CICLO}/conversa#fala"
    _esperar(app, "credito-pj/ENT-0002")
    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0002").ciclo_de == aceita
    ciclo = unescape(nav.get(CICLO).text)
    assert f'href="{ANTERIOR}">Ciclo de ENT-0001</a>' in ciclo
    anterior = unescape(nav.get(ANTERIOR).text)
    assert f'href="{CICLO}">Ciclo seguinte: ENT-0002</a>' in anterior
    assert f'action="{ANTERIOR}/ciclos"' not in anterior and "Abrir novo ciclo" not in anterior
