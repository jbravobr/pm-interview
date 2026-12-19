"""F5c: as telas da fundação. O projeto mostra as verdades vigentes e abre a entrevista de fundação; a tela da
fundação propõe as verdades e o aprovador as aceita; a conversa de fundação termina propondo as verdades."""

from html import unescape

from core.apoio_auditoria import ajuste
from core.test_aceite import _git
from core.test_verdades import req_com

from estudio.domain.models import StatusEntrevista, TipoEntrevista
from estudio.web.config import usuarios_dev

from .conftest import Navegador
from .test_conversa_web import BASE, _esperar, _projeto, _versao
from .test_fluxo import concluir

FUNDACAO = f"{BASE}/entrevistas/ENT-0001"
TRANSCRICAO = (
    "[00:00:01] Rui Prates (Diretor PJ): Toda proposta de capital de giro passa pela alçada do comitê de crédito.\n"
    "[00:00:09] Rui Prates (Diretor PJ): O contrato é assinado sempre no canal digital, nunca em papel.\n"
)


def _criar_fundacao(nav: Navegador):
    return nav.post(f"{BASE}/fundacao", data={"entrevistados-1-nome": "Rui Prates"}, follow_redirects=False)


def _com_transcricao(nav: Navegador) -> None:
    _projeto(nav)
    assert _criar_fundacao(nav).status_code == 303
    r = nav.post(
        f"{FUNDACAO}/transcricoes",
        files={"arquivos": ("fundacao.txt", TRANSCRICAO.encode(), "text/plain")},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text


def _proposta(nav: Navegador, app) -> str:
    _com_transcricao(nav)
    _, tela = concluir(nav, app, nav.post(f"{FUNDACAO}/verdades/propor", follow_redirects=False))
    return unescape(tela)


def test_o_projeto_sem_fundacao_avisa_e_so_quem_cria_abre_a_fundacao(nav: Navegador):
    nav.entrar("ana")
    _projeto(nav)
    tela = unescape(nav.get(BASE).text)
    assert "Verdades do projeto" in tela
    assert "ainda não tem verdades aceitas" in tela
    assert f'action="{BASE}/fundacao"' in tela

    nav.entrar("carla")
    tela = unescape(nav.get(BASE).text)
    assert "Verdades do projeto" in tela and f'action="{BASE}/fundacao"' not in tela


def test_a_area_cria_a_fundacao_uma_vez_so(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)

    r = _criar_fundacao(nav)

    assert r.status_code == 303 and r.headers["location"] == FUNDACAO
    ent = app.state.estudio.workspace("credito-pj").ler_entrevista("ENT-0001")
    assert ent.tipo is TipoEntrevista.FUNDACAO
    assert [p.nome for p in ent.entrevistados] == ["Rui Prates"]
    assert _criar_fundacao(nav).status_code == 409
    tela = unescape(nav.get(BASE).text)
    assert f'action="{BASE}/fundacao"' not in tela and f'href="{FUNDACAO}"' in tela


def test_a_tela_da_fundacao_propoe_as_verdades_em_vez_de_analisar(nav: Navegador, app):
    nav.entrar("ana")
    _com_transcricao(nav)
    tela = unescape(nav.get(FUNDACAO).text)
    assert f'action="{FUNDACAO}/verdades/propor"' in tela
    assert f'action="{FUNDACAO}/analisar"' not in tela
    assert f'action="{FUNDACAO}/skills"' not in tela

    _, tela = concluir(nav, app, nav.post(f"{FUNDACAO}/verdades/propor", follow_redirects=False))
    tela = unescape(tela)

    assert (
        app.state.estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status
        is StatusEntrevista.ANALISADA
    )
    assert "Verdades propostas" in tela
    assert "Toda proposta de capital de giro passa pela alçada do comitê de crédito." in tela
    assert f'action="{FUNDACAO}/verdades/aceitar"' not in tela


def test_o_aprovador_aceita_as_verdades_e_o_projeto_mostra_as_vigentes(nav: Navegador, app):
    nav.entrar("ana")
    _proposta(nav, app)
    nav.entrar("carla")
    tela = unescape(nav.get(FUNDACAO).text)
    assert f'action="{FUNDACAO}/verdades/aceitar"' in tela

    r = nav.post(f"{FUNDACAO}/verdades/aceitar", follow_redirects=False)

    assert r.status_code == 303 and r.headers["location"] == FUNDACAO
    ws = app.state.estudio.workspace("credito-pj")
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.ACEITA
    vigentes = ws.verdades_vigentes()
    assert vigentes
    projeto = unescape(nav.get(BASE).text)
    assert "ainda não tem verdades aceitas" not in projeto
    for v in vigentes:
        assert v.id in projeto and v.texto in projeto


def test_quem_participou_da_fundacao_nao_ve_o_aceite(nav: Navegador, app):
    nav.entrar("admin")
    _proposta(nav, app)
    tela = unescape(nav.get(FUNDACAO).text)
    assert f'action="{FUNDACAO}/verdades/aceitar"' not in tela
    assert "quem participou não pode aceitá-la" in tela


def test_a_conversa_de_fundacao_encerrada_propoe_as_verdades(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    assert _criar_fundacao(nav).status_code == 303
    r = nav.post(
        f"{FUNDACAO}/conversa/iniciar",
        data={"intencao": "Quero registrar as regras que valem para o projeto inteiro."},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    _esperar(app)
    estudio = app.state.estudio
    u = usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"]
    estudio.falar(
        u,
        "credito-pj",
        "ENT-0001",
        "Toda proposta de capital de giro passa pelo comitê de crédito. É só isso.",
    )
    estudio.responder_conversa(u, "credito-pj", "ENT-0001")
    estudio.encerrar_conversa(u, "credito-pj", "ENT-0001")
    tela = unescape(nav.get(f"{FUNDACAO}/conversa").text)
    assert "Propor as verdades" in tela and "Analisar a conversa" not in tela

    concluir(nav, app, nav.post(f"{FUNDACAO}/conversa/analisar", follow_redirects=False))

    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.ANALISADA


def test_o_novo_ciclo_da_fundacao_continua_fundacao(nav: Navegador, app):
    nav.entrar("ana")
    _proposta(nav, app)
    nav.entrar("carla")
    nav.post(f"{FUNDACAO}/verdades/aceitar", follow_redirects=False)
    nav.entrar("ana")
    assert f'action="{FUNDACAO}/ciclos"' in unescape(nav.get(FUNDACAO).text)

    r = nav.post(
        f"{FUNDACAO}/ciclos",
        data={"intencao": "A assinatura em papel passou a valer para quem não tem certificado."},
        follow_redirects=False,
    )

    assert r.status_code == 303, r.text
    _esperar(app, "credito-pj/ENT-0002")
    ciclo = app.state.estudio.workspace("credito-pj").ler_entrevista("ENT-0002")
    assert ciclo.tipo is TipoEntrevista.FUNDACAO and ciclo.ciclo_de == "ENT-0001"


def test_o_requisito_mostra_as_verdades_que_o_sustentam(nav: Navegador, app):
    nav.entrar("ana")
    _proposta(nav, app)
    nav.entrar("carla")
    nav.post(f"{FUNDACAO}/verdades/aceitar", follow_redirects=False)
    ws = app.state.estudio.workspace("credito-pj")
    verdade = ws.verdades_vigentes()[0]
    ana = usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"]
    with ajuste(ws, ana, "requisito que cita a verdade") as w:
        w.salvar_requisito(req_com([verdade.id]))

    tela = unescape(nav.get(f"{BASE}/requisitos/RF-0001").text)

    assert "Verdades do projeto que o sustentam" in tela
    assert f'href="{FUNDACAO}#verdades"' in tela and verdade.texto in tela


def test_concordar_em_encerrar_a_conversa_de_fundacao_propoe_as_verdades(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    assert _criar_fundacao(nav).status_code == 303
    nav.post(
        f"{FUNDACAO}/conversa/iniciar",
        data={"intencao": "Quero registrar as regras que valem para o projeto inteiro."},
        follow_redirects=False,
    )
    _esperar(app)
    estudio = app.state.estudio
    u = usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"]
    estudio.falar(
        u,
        "credito-pj",
        "ENT-0001",
        "Toda proposta de capital de giro passa pelo comitê de crédito. É só isso.",
    )
    estudio.responder_conversa(u, "credito-pj", "ENT-0001")
    tela = unescape(nav.get(f"{FUNDACAO}/conversa").text)
    assert "Concordo: encerrar e propor as verdades" in tela
    assert "só com as suas falas" not in tela

    concluir(
        nav,
        app,
        nav.post(f"{FUNDACAO}/conversa/encerrar", data={"versao": _versao(tela)}, follow_redirects=False),
    )

    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.ANALISADA


def test_a_tela_da_fundacao_aceita_mostra_o_envio_e_reenvia(nav: Navegador, app, tmp_path):
    nav.entrar("ana")
    _proposta(nav, app)
    ws = app.state.estudio.workspace("credito-pj")
    remoto = tmp_path / "ainda-nao-existe.git"
    _git(ws.dir, "remote", "add", "origin", str(remoto))
    nav.entrar("carla")
    nav.post(f"{FUNDACAO}/verdades/aceitar", follow_redirects=False)

    tela = unescape(nav.get(FUNDACAO).text)

    assert "envio ao repositório remoto falhou" in tela
    assert f'action="{FUNDACAO}/enviar"' in tela and "Reenviar ao repositório remoto" in tela

    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    t, tela = concluir(nav, app, nav.post(f"{FUNDACAO}/enviar", follow_redirects=False))

    assert t.link.startswith(FUNDACAO) and "/aceitar" not in t.link
    assert "Repositório e tag enviados ao repositório remoto." in unescape(tela)
