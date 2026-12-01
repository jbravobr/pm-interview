"""Permissões salvas na tela valem no próximo login de cada pessoa; a sessão aberta segue com os papéis do login."""

from __future__ import annotations

from estudio.config.permissoes import Concessao
from estudio.domain.models import Papel, Usuario

ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))


def _salvar(app, *concessoes: Concessao) -> None:
    app.state.estudio.configuracao.salvar_permissoes(
        ADMIN, list(concessoes), modo="dev", base=app.state.permissoes_base
    )


def test_login_dev_ganha_quem_a_tela_incluiu_e_o_papel_vale_no_proximo_login(app, nav):
    nav.entrar("ana")
    assert nav.get("/configuracoes/llm").status_code == 403

    _salvar(
        app,
        Concessao(tipo="login", valor="ana", papeis=frozenset({Papel.ADMIN})),
        Concessao(tipo="login", valor="diego-lima", papeis=frozenset({Papel.AREA})),
    )

    assert nav.get("/configuracoes/llm").status_code == 403, "a sessão aberta segue com os papéis do login"
    nav.c.cookies.clear()
    assert 'id="login-diego-lima"' in nav.get("/entrar").text
    nav.entrar("ana")
    assert nav.get("/configuracoes/llm").status_code == 200
    nav.entrar("diego-lima")
    assert nav.get("/projetos").status_code == 200 and nav.get("/configuracoes/llm").status_code == 403


def test_permissao_salva_nao_tira_o_papel_da_instalacao(app, nav):
    _salvar(app, Concessao(tipo="login", valor="ana", papeis=frozenset({Papel.APROVADOR})))

    nav.entrar("admin")

    assert nav.get("/configuracoes/llm").status_code == 200
