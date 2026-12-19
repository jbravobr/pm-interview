"""Acabamento das telas lidas pela pessoa de negócio: texto do passo, aviso do aceite, nome na conversa e plural."""

from __future__ import annotations

import re
from html import unescape

from .conftest import SAMPLES, Navegador
from .test_aceite_web import ARQUIVO, _confirmada
from .test_conversa_web import (
    BASE,
    CONVERSA,
    ENQUADRAMENTO,
    FALAS,
    INTENCAO,
    _esperar,
    _na_conversa,
    _projeto,
)
from .test_fluxo import concluir
from .test_telas_projeto import ENTREVISTA
from .test_telas_projeto import _projeto as _projeto_simples


def test_passo_de_conversa_fala_em_rodadas_curtas_e_nao_em_um_ponto_por_vez(nav: Navegador):
    pid = _projeto_simples(nav)
    r = nav.post(f"/projetos/{pid}/entrevistas", ENTREVISTA, follow_redirects=False)
    html = unescape(nav.get(r.headers["location"]).text)
    assert "rodadas curtas" in html and "até três perguntas com recomendação" in html
    assert "um ponto por vez" not in html


def test_aviso_do_aceite_perde_a_segunda_frase_depois_do_aceite(tmp_path):
    app, _, _, nav, base = _confirmada(tmp_path)
    antes = unescape(nav.get(f"{base}/aceitar").text)
    assert "Este é o desfecho com que a área concordou" in antes
    assert "Aceitar aprova de uma vez" in antes
    concluir(nav, app, nav.post(f"{base}/aceitar", follow_redirects=False))
    depois = unescape(nav.get(f"{base}/aceitar").text)
    assert "Este é o desfecho com que a área concordou" in depois
    assert "Aceitar aprova de uma vez" not in depois


def test_rodape_do_relatorio_usa_o_singular_com_uma_lacuna_tecnica(nav: Navegador, app):
    pid = _projeto_simples(nav)
    r = nav.post(f"/projetos/{pid}/entrevistas", ENTREVISTA, follow_redirects=False)
    base = r.headers["location"]
    arquivo = [("arquivos", (ARQUIVO, (SAMPLES / ARQUIVO).read_bytes(), "text/plain"))]
    assert nav.post(f"{base}/transcricoes", files=arquivo).status_code == 200
    _, html = concluir(nav, app, nav.post(f"{base}/analisar", follow_redirects=False))
    html = unescape(html)
    assert "1 lacuna técnica" in html
    assert "1 lacunas" not in html


def test_conversa_encerrada_mostra_o_nome_e_nao_o_login_nos_turnos_sem_nome(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    assert nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}, follow_redirects=False).status_code == 303
    _esperar(app)
    assert _na_conversa(nav, "enquadramento", ENQUADRAMENTO).status_code == 303
    _esperar(app)
    for fala in FALAS:
        assert _na_conversa(nav, "falas", {"texto": fala}).status_code == 303
        _esperar(app)
    concluir(nav, app, _na_conversa(nav, "encerrar"))
    html = nav.get(CONVERSA).text
    assert "Enquadramento confirmado" in html and "Concordo: a conversa basta" in html
    assert "<b>ana</b>" not in html
    assert len(re.findall(r"<b>Ana Souza</b>", html)) >= 5
