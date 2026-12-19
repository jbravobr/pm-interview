"""Cadastro de verdades e termos na página do projeto, e o que o chat mostra do conhecimento que usou."""

from core.test_cadastro_conhecimento import LLMQueCita

from .conftest import Navegador
from .test_conversa_web import BASE, CONVERSA, ENQUADRAMENTO, INTENCAO, _esperar, _na_conversa, _projeto


def test_verdades_e_glossario_pela_pagina_do_projeto(nav: Navegador):
    nav.entrar("ana")
    _projeto(nav)
    pagina = nav.get(BASE).text
    assert (
        "Cadastrar uma verdade" in pagina and "Cadastrar um termo" in pagina and "Fontes conectadas" in pagina
    )

    r = nav.post(f"{BASE}/verdades", data={"texto": "Só pelo app <b>novo</b>."})
    assert "Verdade VRD-0001 cadastrada" in r.text and "&lt;b&gt;novo" in r.text
    r = nav.post(f"{BASE}/verdades", data={"texto": "Só pelo app antigo.", "substitui": "VRD-0001"})
    assert "VRD-0002" in r.text and "Só pelo app antigo." in r.text
    r = nav.post(f"{BASE}/verdades/VRD-0002/encerrar")
    assert "VRD-0002 deixou de valer" in r.text
    assert nav.post(f"{BASE}/verdades/VRD-0002/encerrar").status_code == 404
    assert nav.post(f"{BASE}/verdades", data={"texto": "oi"}).status_code == 400

    r = nav.post(
        f"{BASE}/glossario", data={"termo": "Alçada", "definicao": "Limite por cargo", "evitar": "teto"}
    )
    assert "Limite por cargo" in r.text
    r = nav.post(f"{BASE}/glossario/remover", data={"termo": "Alçada"})
    assert "saiu do glossário" in r.text and "Limite por cargo" not in r.text
    auditoria = nav.get(f"{BASE}/auditoria").text
    assert "Termo do glossário cadastrado" in auditoria


def test_o_chat_mostra_temas_fatos_e_a_base_da_recomendacao(nav: Navegador, app):
    from core.test_cadastro_conhecimento import Wiki

    estudio = app.state.estudio
    estudio.llm = LLMQueCita()
    estudio.conectores.fontes[:] = [Wiki()]
    nav.entrar("ana")
    _projeto(nav)
    nav.post(f"{BASE}/verdades", data={"texto": "Toda contratação exige assinatura digital."})
    nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO})
    _esperar(app)
    tema = "O que muda para quem tem restrição?"
    _na_conversa(nav, "enquadramento", {**ENQUADRAMENTO, "temas": f"{tema}\r\n\r\n"})
    _esperar(app)
    assert tema in nav.get(CONVERSA).text
    _na_conversa(nav, "falas", {"texto": "O gerente aprova até 800 mil."})
    _esperar(app)
    html = nav.get(CONVERSA).text
    assert "O que o entrevistador já sabe" in html and "1 verdade(s)" in html
    assert "Confluence</span>" in html and "confluence</span>" not in html
    assert 'href="https://wiki/alcadas"' in html and "Base da recomendação 1" in html
    assert f'href="{BASE}#verdades">VRD-0001</a>' in html and "https://inventada" not in html
