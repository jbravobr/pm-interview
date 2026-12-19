"""A régua de etapas, as abas e o cartão mostram só o que o tipo da entrevista usa. A fundação e a skill não têm
questionamento nem publicação: a análise delas é uma proposta, que a pessoa adota."""

import re
from html import unescape

import pytest

from .conftest import Navegador
from .test_conversa_web import BASE, _abas, _projeto

ENT = f"{BASE}/entrevistas/ENT-0001"
_ETAPA = re.compile(r'<span class="etapa-texto">([^<]+)<')
_REGUA = re.compile(r'<ol class="etapas".*?</ol>', re.DOTALL)

NEGOCIO = {"titulo": "Renovação", "area": "Crédito PJ", "produto": "capital de giro", "segmento": "PJ",
           "data": "2026-11-30"}  # fmt: skip
CRIAR = {
    "negocio": (f"{BASE}/entrevistas", NEGOCIO),
    "fundacao": (f"{BASE}/fundacao", {}),
    "skill": (f"{BASE}/skills", {"nome": "Garantias"}),
}


def _criar(nav: Navegador, tipo: str) -> None:
    nav.entrar("ana")
    _projeto(nav)
    rota, dados = CRIAR[tipo]
    r = nav.post(rota, data=dados, follow_redirects=False)
    assert r.status_code == 303, r.text


def _reguas(html: str) -> list[list[str]]:
    return [_ETAPA.findall(regua) for regua in _REGUA.findall(unescape(html))]


@pytest.mark.parametrize("tipo", ["fundacao", "skill"])
@pytest.mark.parametrize("tela", ["", "/conversa", "/custo"])
def test_entrevista_de_proposta_mostra_quatro_etapas_e_tres_abas(nav: Navegador, tipo, tela):
    _criar(nav, tipo)
    html = nav.get(ENT + tela).text
    reguas = _reguas(html)
    assert reguas and all(
        r == ["Criada", "Transcrições carregadas", "Analisada", "Concluída"] for r in reguas
    )
    assert list(_abas(html)) == [ENT, f"{ENT}/conversa", f"{ENT}/custo"]


def test_entrevista_de_negocio_mantem_as_cinco_etapas_e_as_sete_abas(nav: Navegador):
    _criar(nav, "negocio")
    html = nav.get(ENT).text
    assert all(len(r) == 5 and "Em questionamento" in r for r in _reguas(html))
    telas = ("", "/conversa", "/questionamento", "/arvore", "/respostas", "/custo", "/publicar")
    assert list(_abas(html)) == [ENT + t for t in telas]


@pytest.mark.parametrize(("tipo", "total"), [("negocio", 5), ("fundacao", 4), ("skill", 4)])
def test_cartao_conta_as_etapas_do_tipo(nav: Navegador, tipo, total):
    _criar(nav, tipo)
    assert f"Etapa 1 de {total}" in nav.get(BASE).text


def test_conversa_em_andamento_ocupa_a_segunda_de_quatro_etapas(nav: Navegador):
    _criar(nav, "fundacao")
    r = nav.post(
        f"{ENT}/conversa/iniciar",
        data={"intencao": "Quero registrar as regras que valem para o projeto inteiro."},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    assert all(r == ["Criada", "Em conversa", "Analisada", "Concluída"] for r in _reguas(nav.get(ENT).text))
    assert "Etapa 2 de 4" in nav.get(BASE).text
