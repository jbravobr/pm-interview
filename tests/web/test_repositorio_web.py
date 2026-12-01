"""Tela do repositório Git: modelo de URL recusado na fronteira, credencial que nunca volta, teste e aviso de senha."""

from __future__ import annotations

import base64
import subprocess
from html import unescape

from core.servidor_git import servidor_git

from estudio.domain.models import Papel, Usuario

TOKEN = "pat-da-tela-77aa88bb"
BASIC = "Basic " + base64.b64encode(f":{TOKEN}".encode()).decode()
AZURE = "https://dev.azure.com/minha-org/requisitos/_git/{projeto}"
ANA = Usuario(login="ana", nome="Ana", papeis=frozenset({Papel.AREA}))


def _form(**kw: str) -> dict[str, str]:
    return {"provedor": "azure_repos", "modelo_url": AZURE, "push_no_aceite": "sim", **kw}


def _projeto(app, nome: str = "Crédito PJ") -> str:
    return app.state.estudio.criar_projeto(ANA, nome=nome, descricao="x", segmento="PJ", produtos=["giro"]).id


def test_so_admin_abre_e_salva_o_repositorio(nav):
    nav.entrar("carla")
    assert nav.get("/configuracoes/repositorio").status_code == 403
    assert nav.post("/configuracoes/repositorio", _form()).status_code == 403


def test_salvar_guarda_a_credencial_sem_mostrar_e_alinha_os_projetos(app, nav):
    projeto = _projeto(app)
    nav.entrar("admin")

    r = nav.post("/configuracoes/repositorio", _form(credencial=TOKEN), follow_redirects=False)

    assert r.status_code == 303
    tela = nav.get("/configuracoes/repositorio").text
    assert TOKEN not in tela and "Credencial configurada" in tela and "Trocar a credencial" in tela
    origin = app.state.estudio.workspace(projeto).origin()
    assert origin is not None and origin.url == AZURE.replace("{projeto}", projeto) and origin.gerenciado


def test_modelo_com_senha_na_url_e_recusado_na_tela(app, nav):
    nav.entrar("admin")

    r = nav.post(
        "/configuracoes/repositorio", _form(modelo_url="https://eu:senha@dev.azure.com/o/p/_git/{projeto}")
    )

    assert r.status_code == 400 and "Nada foi salvo" in r.text and "usuario:senha@" in r.text
    assert 'aria-invalid="true"' in r.text
    assert app.state.estudio.configuracao.visao_repositorio().provedor == "nenhum"


def test_testar_mostra_o_resultado_do_ls_remote_na_tela(app, nav, tmp_path):
    projeto = _projeto(app)
    nav.entrar("admin")
    with servidor_git(tmp_path / "servidor", BASIC) as srv:
        srv.criar(f"{projeto}.git")
        nav.post("/configuracoes/repositorio", _form(modelo_url=srv.url("{projeto}.git"), credencial=TOKEN))

        tela = unescape(nav.post("/configuracoes/repositorio/testar", {"projeto": projeto}).text)

    assert "Conexão funcionando" in tela and "o repositório está vazio" in tela
    assert TOKEN not in tela


def test_origin_com_senha_posto_a_mao_aparece_como_inseguro(app, nav):
    projeto = _projeto(app)
    ws = app.state.estudio.workspace(projeto)
    subprocess.run(
        ["git", "-C", str(ws.dir), "remote", "add", "origin", "https://u:s3nha@git.x.com/r.git"], check=True
    )
    nav.entrar("admin")

    tela = nav.get("/configuracoes/repositorio").text

    assert "Senha gravada no endereço" in tela and projeto in tela and "s3nha" not in tela


def test_trocar_o_servidor_descarta_a_credencial_e_a_tela_avisa(app, nav):
    nav.entrar("admin")
    nav.post("/configuracoes/repositorio", _form(credencial=TOKEN))
    assert "a credencial salva é descartada" in unescape(nav.get("/configuracoes/repositorio").text)

    r = nav.post(
        "/configuracoes/repositorio", _form(modelo_url="https://git.outro-servidor.example/{projeto}.git")
    )

    tela = unescape(r.text)
    assert "A credencial salva foi descartada" in tela and "Falta a credencial" in tela
    assert app.state.estudio.configuracao.visao_repositorio().credencial_definida is False
