"""Permissões salvas na tela valem na hora, também para a sessão aberta: os papéis saem das regras atuais a cada
requisição."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from estudio.config.permissoes import Concessao
from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import Papel, Usuario
from estudio.llm import ConfiguracaoLLM
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

from .conftest import Navegador

ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def _salvar(app, *concessoes: Concessao) -> None:
    app.state.estudio.configuracao.salvar_permissoes(
        ADMIN, list(concessoes), modo="dev", base=app.state.permissoes_base
    )


def test_login_dev_ganha_quem_a_tela_incluiu_e_o_papel_vale_na_sessao_aberta(app, nav):
    nav.entrar("ana")
    assert nav.get("/configuracoes/llm").status_code == 403

    _salvar(
        app,
        Concessao(tipo="login", valor="ana", papeis=frozenset({Papel.ADMIN})),
        Concessao(tipo="login", valor="diego-lima", papeis=frozenset({Papel.AREA})),
    )

    assert nav.get("/configuracoes/llm").status_code == 200, "a sessão aberta já tem o papel novo"
    nav.c.cookies.clear()
    assert 'id="login-diego-lima"' in nav.get("/entrar").text
    nav.entrar("diego-lima")
    assert nav.get("/projetos").status_code == 200 and nav.get("/configuracoes/llm").status_code == 403


def test_permissao_salva_nao_tira_o_papel_da_instalacao(app, nav):
    _salvar(app, Concessao(tipo="login", valor="ana", papeis=frozenset({Papel.APROVADOR})))

    nav.entrar("admin")

    assert nav.get("/configuracoes/llm").status_code == 200


# ---------- tela de permissões ----------


_VERSAO = re.compile(r'name="versao" value="([^"]*)"')


def _linhas(nav: Navegador, *linhas: dict[str, str]) -> dict[str, str]:
    """O formulário como a tela o monta: abre a página, lê a versão das permissões e preenche as linhas."""
    versao = _VERSAO.search(nav.get("/configuracoes/permissoes").text)
    form = {"linhas": str(len(linhas)), "versao": versao.group(1) if versao else ""}
    for n, linha in enumerate(linhas, start=1):
        form |= {f"linha-{n}-{k}": v for k, v in linha.items()}
    return form


def test_tela_mostra_a_instalacao_explica_os_papeis_e_quando_valem(nav):
    nav.entrar("admin")

    tela = nav.get("/configuracoes/permissoes").text

    assert "Definidas na instalação" in tela and "ESTUDIO_USUARIOS_DEV" in tela
    for login in ("ana", "bruno", "carla", "admin"):
        assert f"<code>{login}</code>" in tela
    assert "As mudanças valem na hora" in tela and "horas" not in tela
    assert (
        "Quem participou de uma entrevista não pode aceitá-la, nem quem participou de entrevista de onde vem"
        " decisão do desfecho dela." in tela
    )
    assert "aceita se não participou" in tela and "nem quem tem o papel de administração" not in tela


def test_so_admin_abre_e_salva_permissoes(nav):
    nav.entrar("carla")
    assert nav.get("/configuracoes/permissoes").status_code == 403
    assert (
        nav.post("/configuracoes/permissoes", _linhas(nav, {"valor": "x1", "area": "sim"})).status_code == 403
    )


def test_salvar_inclui_e_remove_linhas_e_audita(app, nav):
    nav.entrar("admin")

    r = nav.post(
        "/configuracoes/permissoes",
        _linhas(nav, {"valor": "diego", "area": "sim", "aprovador": "sim"}, {"valor": ""}),
        follow_redirects=False,
    )

    assert r.status_code == 303
    store = app.state.estudio.configuracao
    assert [(c.valor, sorted(c.papeis)) for c in store.permissoes()] == [("diego", ["aprovador", "area"])]
    nav.post("/configuracoes/permissoes", _linhas(nav, {"valor": "diego", "area": "sim", "remover": "sim"}))
    assert store.permissoes() == []
    eventos = [e for e in store.auditoria.consultar(acao="config.alterar") if e.alvo == "permissoes"]
    assert len(eventos) == 2 and eventos[-1].detalhes["depois"] == []


def test_configuracao_sem_aprovador_e_recusada_na_tela(tmp_path):
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="admin=admin,ana=area")
    app = criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    nav = Navegador(TestClient(app))
    nav.entrar("admin")

    r = nav.post("/configuracoes/permissoes", _linhas(nav, {"valor": "diego", "area": "sim"}))

    assert r.status_code == 400 and "Nada foi salvo" in r.text
    assert "Ninguém ficaria com o papel Aprovador" in r.text
    assert app.state.estudio.configuracao.permissoes() == []
    assert (
        nav.post(
            "/configuracoes/permissoes", _linhas(nav, {"valor": "diego", "aprovador": "sim"})
        ).status_code
        == 200
    )


def test_linha_invalida_volta_destacada_com_o_que_foi_digitado(nav):
    nav.entrar("admin")

    r = nav.post(
        "/configuracoes/permissoes",
        _linhas(
            nav, {"valor": "ok-1", "area": "sim", "remover": "sim"}, {"valor": "Maria Silva", "area": "sim"}
        ),
    )

    assert r.status_code == 400 and "Linha 2: o login usa letras minúsculas" in r.text
    assert 'value="Maria Silva"' in r.text and 'aria-invalid="true"' in r.text


def test_admin_revogado_perde_o_papel_na_sessao_aberta_e_nao_o_devolve_a_si(app):
    chefe, bob = Navegador(TestClient(app)), Navegador(TestClient(app))
    chefe.entrar("admin")
    chefe.post("/configuracoes/permissoes", _linhas(chefe, {"valor": "bob", "admin": "sim"}))
    bob.entrar("bob")
    assert bob.get("/configuracoes/permissoes").status_code == 200

    chefe.post(
        "/configuracoes/permissoes", _linhas(chefe, {"valor": "bob", "admin": "sim", "remover": "sim"})
    )

    store = app.state.estudio.configuracao
    assert store.permissoes() == []
    r = bob.post(
        "/configuracoes/permissoes",
        _linhas(chefe, {"valor": "bob", "admin": "sim", "aprovador": "sim", "area": "sim"}),
        follow_redirects=False,
    )
    assert (r.status_code, r.headers["location"]) == (303, "/entrar")
    assert store.permissoes() == []
    assert bob.get("/configuracoes/permissoes", follow_redirects=False).headers["location"] == "/entrar"


def test_muitas_linhas_salvam_e_a_tela_explica_o_limite(app, nav):
    nav.entrar("admin")
    store = app.state.estudio.configuracao
    cem = [{"tipo": "login", "valor": f"pessoa-{i:03d}", "area": "sim"} for i in range(100)]

    r = nav.post("/configuracoes/permissoes", _linhas(nav, *cem, *[{"tipo": "login", "valor": ""}] * 3))

    assert r.status_code == 200 and len(store.permissoes()) == 100
    assert "até 500 linhas" in r.text

    demais = [{"valor": f"p-{i:04d}", "area": "sim"} for i in range(501)]
    r = nav.post("/configuracoes/permissoes", _linhas(nav, *demais))

    assert r.status_code == 400 and "Nada foi salvo" in r.text and "A tela aceita até 500 linhas" in r.text
    assert len(store.permissoes()) == 100


def test_salvar_sem_a_contagem_de_linhas_nao_apaga_nada(app, nav):
    nav.entrar("admin")
    nav.post("/configuracoes/permissoes", _linhas(nav, {"valor": "diego", "area": "sim", "aprovador": "sim"}))
    store = app.state.estudio.configuracao

    r = nav.post("/configuracoes/permissoes", {})

    assert r.status_code == 400 and "Nada foi salvo" in r.text and "chegou incompleto" in r.text
    assert [c.valor for c in store.permissoes()] == ["diego"]


def test_salvar_por_cima_de_quem_salvou_depois_de_a_tela_abrir_da_conflito(app):
    ana_admin, outro_admin = Navegador(TestClient(app)), Navegador(TestClient(app))
    ana_admin.entrar("admin")
    outro_admin.entrar("admin")
    store = app.state.estudio.configuracao
    aberta = _linhas(ana_admin, {"valor": "diego", "area": "sim"})
    outro_admin.post(
        "/configuracoes/permissoes", _linhas(outro_admin, {"valor": "erica", "aprovador": "sim"})
    )

    r = ana_admin.post("/configuracoes/permissoes", aberta)

    assert (
        r.status_code == 409 and "Nada foi salvo" in r.text and "Outra pessoa salvou as permissões" in r.text
    )
    assert [c.valor for c in store.permissoes()] == ["erica"] and 'value="erica"' in r.text
    assert (
        ana_admin.post(
            "/configuracoes/permissoes", _linhas(ana_admin, {"valor": "diego", "area": "sim"})
        ).status_code
        == 200
    )
    assert [c.valor for c in store.permissoes()] == ["diego"]
