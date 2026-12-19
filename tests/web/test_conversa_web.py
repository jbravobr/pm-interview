from __future__ import annotations

import re
import threading
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient

from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import Papel, Segmento, StatusEntrevista, TurnoFala, Usuario
from estudio.llm import ConfiguracaoLLM, ErroProvedor
from estudio.servicos import Arquivo
from estudio.store.conversas import Conversas
from estudio.tarefas import NAO_INICIADA, EstadoTarefa, PedidoTurno, Resultado, SituacaoTurno
from estudio.web import app as app_web
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

from .conftest import SAMPLES, Navegador
from .test_fluxo import concluir

INTENCAO = "Quero que o cliente PJ renove o capital de giro pelo app, sem ir à agência."
FALAS = (
    "O gerente PJ precisa aprovar a renovação em até dois dias úteis.",
    "O limite renovado não pode passar do limite anterior.",
    "Na exceção, a área de crédito decide e registra o motivo.",
)
ENQUADRAMENTO = {"titulo": "Renovação de capital de giro pelo app", "area": "Crédito PJ",
                 "produto": "capital de giro", "segmento": "PJ"}  # fmt: skip
BASE = "/projetos/credito-pj"
CONVERSA = f"{BASE}/entrevistas/ENT-0001/conversa"


_PEDIDO = {"pedido": PedidoTurno.RESPOSTA, "versao": "1-abc"}
_VERSAO = re.compile(r'name="versao" value="([^"]*)"')


def _versao(html: str) -> str:
    m = _VERSAO.search(html)
    return m.group(1) if m else ""


def _na_conversa(nav: Navegador, acao: str, dados: dict | None = None, pagina: str | None = None):
    versao = _versao(pagina if pagina is not None else nav.get(CONVERSA).text)
    return nav.post(f"{CONVERSA}/{acao}", data={**(dados or {}), "versao": versao}, follow_redirects=False)


_VERSAO_DESCARTE = re.compile(
    r'action="[^"]*/descartar"(?:(?!</form>).)*?name="versao" value="([^"]*)"', re.DOTALL
)


def _descartar(nav: Navegador, motivo: str, pagina: str | None = None):
    m = _VERSAO_DESCARTE.search(pagina if pagina is not None else nav.get(CONVERSA).text)
    versao = m.group(1) if m else ""
    return nav.post(
        f"{CONVERSA}/descartar", data={"motivo": motivo, "versao": versao}, follow_redirects=False
    )


def _projeto(nav: Navegador) -> None:
    r = nav.post(
        "/projetos",
        data={"nome": "Crédito PJ", "descricao": "Crédito.", "segmento": "PJ", "produtos": "capital de giro"},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text


def _esperar(app, chave: str = "credito-pj/ENT-0001"):
    return app.state.conversas.aguardar(chave, 10)


def _ate_elicitar(nav: Navegador, app) -> None:
    _projeto(nav)
    r = nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(CONVERSA), r.text
    _esperar(app)
    r = _na_conversa(nav, "enquadramento", ENQUADRAMENTO)
    assert r.status_code == 303, r.text
    _esperar(app)


def test_area_entrevista_por_chat_ate_a_analise(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    projeto = nav.get(BASE).text
    assert 'action="/projetos/credito-pj/conversas"' in projeto and "Entrevistar por chat" in projeto

    r = nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(CONVERSA)
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert INTENCAO in html and "Proponho este enquadramento" in html
    assert 'name="produto"' in html and 'value="capital de giro"' in html

    r = _na_conversa(nav, "enquadramento", ENQUADRAMENTO)
    assert r.status_code == 303
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "Quem participa desse processo hoje" in html and 'name="texto"' in html
    assert "Renovação de capital de giro pelo app" in unescape(nav.get(f"{BASE}/entrevistas/ENT-0001").text)

    for fala in FALAS:
        assert _na_conversa(nav, "falas", {"texto": fala}).status_code == 303
        _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert all(f in html for f in FALAS)
    assert "O entrevistador propõe encerrar" in html and f'action="{CONVERSA}/encerrar"' in html
    assert "O gerente PJ precisa aprovar" in html.split("O que já foi levantado", 1)[1]

    t, _ = concluir(nav, app, _na_conversa(nav, "encerrar"))
    assert t.tipo == "analisar_conversa"
    ws = app.state.estudio.workspace("credito-pj")
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.ANALISADA
    entrevista = unescape(nav.get(f"{BASE}/entrevistas/ENT-0001").text)
    assert "CHAT" in entrevista and f'href="{CONVERSA}"' in entrevista
    assert f'action="{BASE}/entrevistas/ENT-0001/transcricoes"' not in entrevista
    assert "Carregar transcrições" not in entrevista
    final = unescape(nav.get(CONVERSA).text)
    assert 'name="texto"' not in final and "A conversa terminou" in final


def test_estado_em_json_diz_quando_o_entrevistador_esta_respondendo(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    solta = threading.Event()
    app.state.conversas.submeter("credito-pj/ENT-0001", lambda: solta.wait(5), **_PEDIDO)
    ocupada = nav.get(f"{CONVERSA}?formato=json").json()
    assert ocupada["esperando"] is True
    r = _na_conversa(nav, "falas", {"texto": "Fala com o entrevistador ocupado."})
    assert r.status_code == 409 and "Aguarde o entrevistador" in unescape(r.text)
    solta.set()
    _esperar(app)
    livre = nav.get(f"{CONVERSA}?formato=json").json()
    assert livre["esperando"] is False and livre["versao"] != ocupada["versao"]


def test_falha_do_entrevistador_aparece_e_a_pessoa_pede_de_novo(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    llm = estudio.llm

    class Fora:
        info = llm.info

        def gerar_json(self, *a):
            raise ErroProvedor("provedor fora do ar", status=503)

    estudio.llm = Fora()
    _na_conversa(nav, "falas", {"texto": FALAS[0]})
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "O entrevistador não respondeu" in html and f'action="{CONVERSA}/responder"' in html
    assert 'name="texto"' not in html
    estudio.llm = llm
    assert _na_conversa(nav, "responder").status_code == 303
    _esperar(app)
    assert "Que regras, limites ou prazos" in unescape(nav.get(CONVERSA).text)


def test_aprovador_le_a_conversa_mas_nao_fala(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    nav.entrar("carla")
    html = unescape(nav.get(CONVERSA).text)
    assert INTENCAO in html and 'name="texto"' not in html
    assert _na_conversa(nav, "falas", {"texto": "Fala do aprovador."}).status_code == 409
    assert nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}).status_code == 403


def test_entrevista_criada_pelo_formulario_tambem_abre_a_conversa(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    nav.post(
        f"{BASE}/entrevistas",
        data={"titulo": "Renovação", "area": "Crédito PJ", "produto": "capital de giro", "segmento": "PJ",
              "data": "2026-11-30"},
    )  # fmt: skip
    entrevista = unescape(nav.get(f"{BASE}/entrevistas/ENT-0001").text)
    assert "Entrevistar por chat" in entrevista and f'href="{CONVERSA}"' in entrevista
    assert f'action="{CONVERSA}/iniciar"' in nav.get(CONVERSA).text
    r = nav.post(f"{CONVERSA}/iniciar", data={"intencao": INTENCAO}, follow_redirects=False)
    assert r.status_code == 303
    _esperar(app)
    ws = app.state.estudio.workspace("credito-pj")
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.EM_ENTREVISTA
    assert "Proponho este enquadramento" in unescape(nav.get(CONVERSA).text)


def test_ilustracao_pedida_aparece_no_chat_com_o_visor_de_diagramas(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    _na_conversa(nav, "falas", {"texto": FALAS[0]})
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "O entrevistador sugere um diagrama" in html and f'action="{CONVERSA}/ilustrar"' in html

    assert _na_conversa(nav, "ilustrar").status_code == 303
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert 'id="visor"' in html and f'data-fonte="{CONVERSA}/ilustracoes/1/fonte"' in html
    assert 'data-notacao="bpmn"' in html and "/static/js/diagrama.js" in html
    assert "O entrevistador sugere um diagrama" not in html, "a sugestão já foi atendida"
    fonte = nav.get(f"{CONVERSA}/ilustracoes/1/fonte")
    assert fonte.status_code == 200 and fonte.headers["content-type"].startswith("application/xml")
    assert "<bpmn:definitions" in fonte.text or "<definitions" in fonte.text
    assert nav.get(f"{CONVERSA}/ilustracoes/2/fonte").status_code == 404
    assert app.state.estudio.workspace("credito-pj").listar_diagramas() == []


def test_projeto_lista_as_conversas_em_andamento_e_quando_expiram(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    html = unescape(nav.get(BASE).text)
    lista = html.split("Conversas em andamento", 1)[1]
    assert f'href="{CONVERSA}"' in lista and "Renovação de capital de giro pelo app" in lista
    estudio = app.state.estudio
    expira = estudio.conversa("credito-pj", "ENT-0001").ultima_atividade + estudio.prazo_conversa
    assert "Em entrevista" in lista and f"expira em {expira:%d/%m/%Y às %H:%M} UTC" in lista


def test_prazo_de_expiracao_vem_da_configuracao(tmp_path):
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True, conversa_prazo_dias=2)
    app = criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    assert app.state.estudio.prazo_conversa == timedelta(days=2)


def test_conversa_ilegivel_nao_derruba_a_pagina_do_projeto_nem_a_da_conversa(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    arquivo = app.state.estudio.conversas.arquivo("credito-pj", "ENT-0001")
    arquivo.write_bytes(arquivo.read_bytes().replace(b"capital de giro", b"capital de risco"))
    for login in ("ana", "carla"):
        nav.entrar(login)
        projeto = nav.get(BASE)
        assert projeto.status_code == 200
        lista = unescape(projeto.text).split("Conversas em andamento", 1)[1]
        assert f'href="{CONVERSA}"' in lista and "Conversa ilegível" in lista
        conversa = nav.get(CONVERSA)
        assert conversa.status_code == 200
        html = unescape(conversa.text)
        assert "Conversa ilegível" in html and "não casa com a auditoria" in html
        assert 'name="texto"' not in html and f'action="{CONVERSA}/ilustrar"' not in html


def test_turno_gravado_fora_do_fluxo_mostra_ilegivel_e_o_admin_descarta(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    assert (
        nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}, follow_redirects=False).status_code == 303
    )
    _esperar(app)
    estudio = app.state.estudio
    fora = TurnoFala(ts=datetime.now(UTC), por="ana", nome="Ana Souza", texto="Fala antes do enquadramento.")
    estudio.conversas.acrescentar(estudio.workspace("credito-pj"), "ana", "ENT-0001", fora)

    assert nav.get(BASE).status_code == 200
    conversa = nav.get(CONVERSA)
    assert conversa.status_code == 200 and "Conversa ilegível" in unescape(conversa.text)
    nav.entrar("admin")
    assert f'action="{CONVERSA}/descartar"' in nav.get(CONVERSA).text


def test_cadeia_quebrada_na_auditoria_barra_a_analise_com_mensagem_propria(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    for fala in FALAS:
        assert _na_conversa(nav, "falas", {"texto": fala}).status_code == 303
        _esperar(app)
    log = app.state.estudio.workspace("credito-pj").arquivo_auditoria
    log.write_bytes(log.read_bytes().replace(b"projeto.criar", b"projeto.criaR", 1))

    r = _na_conversa(nav, "encerrar")
    assert r.status_code == 303, r.text
    t = app.state.tarefas.aguardar(r.headers["location"].rsplit("/", 1)[1], 30)
    assert t.estado is EstadoTarefa.FALHOU
    assert t.falha.titulo == "A auditoria do projeto não confere"
    assert "a auditoria do projeto tem a cadeia quebrada na linha 1" in t.falha.detalhe
    assert "arquivo da conversa" not in t.falha.detalhe


def test_auditoria_que_nao_se_le_deixa_a_conversa_ilegivel_sem_derrubar_as_paginas(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    with app.state.estudio.workspace("credito-pj").arquivo_auditoria.open("ab") as f:
        f.write(b'{"meia linha"\n')
    projeto = nav.get(BASE)
    assert projeto.status_code == 200
    assert "Conversa ilegível" in unescape(projeto.text).split("Conversas em andamento", 1)[1]
    conversa = nav.get(CONVERSA)
    assert conversa.status_code == 200
    html = unescape(conversa.text)
    assert "Conversa ilegível" in html and "não é um evento válido" in html
    nav.entrar("admin")
    assert nav.get(CONVERSA).status_code == 200


def test_expiracao_espera_a_tarefa_longa_do_projeto_terminar(tmp_path, monkeypatch):
    monkeypatch.setattr(app_web, "INTERVALO_EXPIRACAO", timedelta(milliseconds=20))
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    ana = Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))
    porta, entrou = threading.Event(), threading.Event()
    with TestClient(app), ExitStack() as fim:
        fim.callback(porta.set)
        pid = estudio.criar_projeto(
            ana, nome="Crédito PJ", descricao="x", segmento=Segmento.PJ, produtos=["capital de giro"]
        ).id
        abandonada = estudio.iniciar_conversa(ana, pid, INTENCAO).id
        ent = estudio.criar_entrevista(
            ana, pid, titulo="Capital de giro", area="Crédito", entrevistados=["A"], produto="capital de giro",
            segmento="PJ", data="2026-11-20",
        ).id  # fmt: skip
        nome = "a-capital-giro-pj.txt"
        estudio.carregar_transcricoes(ana, pid, ent, [Arquivo(nome, (SAMPLES / nome).read_bytes())])
        estudio.analisar_entrevista(ana, pid, ent)
        rodada = estudio.iniciar_questionamento(ana, pid, ent)
        llm = estudio.llm

        class Lento:
            info = llm.info

            def gerar_json(self, tarefa, *a):
                if tarefa == "incorporar_resposta" and not porta.is_set():
                    entrou.set()
                    porta.wait(30)
                return llm.gerar_json(tarefa, *a)

        estudio.llm = Lento()

        def responder() -> Resultado:
            estudio.responder_perguntas(ana, pid, ent, {p.id: "Sim." for p in rodada.perguntas})
            return Resultado("ok")

        t = app.state.tarefas.submeter(
            tipo="responder", titulo="Respostas", usuario="ana", projeto_id=pid, entrevista_id=ent,
            etapas=[], trabalho=responder,
        )  # fmt: skip
        assert entrou.wait(10)
        voltas = threading.Semaphore(0)
        varrer = estudio.expirar_conversas

        def contar(*a, **kw):
            try:
                return varrer(*a, **kw)
            finally:
                voltas.release()

        estudio.expirar_conversas = contar
        real = estudio.relogio
        estudio.relogio = lambda: real() + 2 * estudio.prazo_conversa
        assert voltas.acquire(timeout=10) and voltas.acquire(timeout=10)
        porta.set()
        assert app.state.tarefas.aguardar(t.id, 30).estado is EstadoTarefa.CONCLUIDA
        ws = estudio.workspace(pid)
        for _ in range(500):
            if ws.ler_entrevista(abandonada).status is StatusEntrevista.CRIADA:
                break
            voltas.acquire(timeout=1)
        assert ws.ler_entrevista(abandonada).status is StatusEntrevista.CRIADA


def test_desligar_o_app_para_as_threads_de_fundo(tmp_path):
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    with TestClient(app):
        pass
    assert app.state.parar_expiracao.is_set()
    for fila in (app.state.conversas, app.state.tarefas):
        assert fila._trabalhadores.threads and not any(t.is_alive() for t in fila._trabalhadores.threads)


def test_threads_de_fundo_nascem_em_cada_ciclo_do_app_e_nao_em_criar_app(tmp_path):
    def expiracoes() -> int:
        return sum(t.name == "estudio-expira-conversas" for t in threading.enumerate())

    antes = expiracoes()
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    assert expiracoes() == antes
    with TestClient(app):
        pass
    with TestClient(app):
        assert app.state.expiracao.is_alive()
        assert app.state.conversas.submeter("p/ENT-0001", lambda: None, **_PEDIDO)
        assert app.state.conversas.aguardar("p/ENT-0001", 5).situacao is SituacaoTurno.CONCLUIDO
        t = app.state.tarefas.submeter(
            tipo="teste", titulo="Teste", usuario="ana", projeto_id=None, entrevista_id=None, etapas=[],
            trabalho=lambda: Resultado("ok"),
        )  # fmt: skip
        assert app.state.tarefas.aguardar(t.id, 5).estado is EstadoTarefa.CONCLUIDA
    assert not app.state.expiracao.is_alive()


def test_pedido_depois_do_fim_do_ciclo_do_app_falha_sem_religar_as_threads(tmp_path):
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    nav = Navegador(TestClient(app))
    with TestClient(app):
        nav.entrar("ana")
        _projeto(nav)
    assert (
        nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}, follow_redirects=False).status_code == 303
    )
    estado = app.state.conversas.estado("credito-pj/ENT-0001")
    assert estado.situacao is SituacaoTurno.FALHOU and estado.falha == NAO_INICIADA
    assert not any(t.is_alive() for t in app.state.conversas._trabalhadores.threads)
    assert "O entrevistador não respondeu: Tarefa não iniciada" in unescape(nav.get(CONVERSA).text)


def test_resposta_que_nao_entra_na_fila_avisa_em_vez_de_calar(nav: Navegador, app, monkeypatch):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    monkeypatch.setattr(app.state.conversas, "submeter", lambda *a, **kw: False)
    r = _na_conversa(nav, "falas", {"texto": FALAS[0]})
    assert r.status_code == 409 and "ficou gravad" in unescape(r.text)


def test_conversa_que_nao_chegou_a_abrir_aparece_no_projeto(nav: Navegador, app, monkeypatch):
    nav.entrar("ana")
    _projeto(nav)

    def cair(self, *a, **kw):
        raise OSError("disco cheio antes da abertura")

    monkeypatch.setattr(Conversas, "acrescentar", cair)
    assert nav.post(f"{BASE}/conversas", data={"intencao": INTENCAO}).status_code == 500
    monkeypatch.undo()
    html = unescape(nav.get(BASE).text)
    lista = html.split("Conversas em andamento", 1)[1]
    assert f'href="{CONVERSA}"' in lista and "nenhum turno gravado" in lista
    conversa = unescape(nav.get(CONVERSA).text)
    assert "A conversa não chegou a abrir" in conversa


def test_so_o_admin_ve_e_usa_o_descarte_da_conversa(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    assert f'action="{CONVERSA}/descartar"' not in nav.get(CONVERSA).text
    assert _descartar(nav, "A área tenta descartar.").status_code == 409
    nav.entrar("admin")
    assert f'action="{CONVERSA}/descartar"' in nav.get(CONVERSA).text
    r = _descartar(nav, "Conversa presa; a área recomeça.")
    assert r.status_code == 303 and r.headers["location"].startswith(CONVERSA)
    ws = app.state.estudio.workspace("credito-pj")
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.CRIADA
    nav.entrar("ana")
    assert f'action="{CONVERSA}/iniciar"' in nav.get(CONVERSA).text


def test_abrir_conversa_com_resposta_velha_em_andamento_e_recusado(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    nav.post(
        f"{BASE}/entrevistas",
        data={"titulo": "Renovação", "area": "Crédito PJ", "produto": "capital de giro", "segmento": "PJ",
              "data": "2026-11-30"},
    )  # fmt: skip
    solta = threading.Event()
    app.state.conversas.submeter("credito-pj/ENT-0001", lambda: solta.wait(5), **_PEDIDO)
    try:
        r = nav.post(f"{CONVERSA}/iniciar", data={"intencao": INTENCAO}, follow_redirects=False)
        assert r.status_code == 409 and "Aguarde o entrevistador" in unescape(r.text)
    finally:
        solta.set()
        _esperar(app)
    ws = app.state.estudio.workspace("credito-pj")
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.CRIADA


def test_falha_do_pedido_de_diagrama_aparece_e_a_conversa_segue(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    llm = estudio.llm

    class SemDiagrama:
        info = llm.info

        def gerar_json(self, tarefa, *a):
            if tarefa == "ilustrar":
                raise ErroProvedor("provedor fora do ar", status=503)
            return llm.gerar_json(tarefa, *a)

    estudio.llm = SemDiagrama()
    assert _na_conversa(nav, "ilustrar").status_code == 303
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "O diagrama pedido não chegou: Falha no modelo de linguagem" in html
    assert 'name="texto"' in html and "O entrevistador não respondeu" not in html
    assert nav.get(f"{CONVERSA}?formato=json").json()["esperando"] is False


def test_formulario_da_aba_velha_nao_cai_na_conversa_nova(app):
    ana, bruno, admin = (Navegador(TestClient(app)) for _ in range(3))
    ana.entrar("ana")
    _ate_elicitar(ana, app)
    aba_velha = ana.get(CONVERSA).text
    assert 'name="texto"' in aba_velha
    admin.entrar("admin")
    r = _descartar(admin, "Conversa presa; a área recomeça.")
    assert r.status_code == 303, r.text
    bruno.entrar("bruno")
    assert (
        bruno.post(f"{CONVERSA}/iniciar", data={"intencao": INTENCAO}, follow_redirects=False).status_code
        == 303
    )
    _esperar(app)
    assert _na_conversa(bruno, "enquadramento", ENQUADRAMENTO).status_code == 303
    _esperar(app)
    estudio = app.state.estudio
    nova = estudio.conversa("credito-pj", "ENT-0001")

    for acao, dados in (("falas", {"texto": "Fala digitada na conversa descartada."}), ("encerrar", None),
                        ("ilustrar", None), ("responder", None)):  # fmt: skip
        r = _na_conversa(ana, acao, dados, pagina=aba_velha)
        assert r.status_code == 409, (acao, r.status_code)
        assert "mudou desde que a página foi aberta" in unescape(r.text)
    _esperar(app)
    assert estudio.conversa("credito-pj", "ENT-0001") == nova
    assert all(t.por == "bruno" for t in nova.turnos if isinstance(t, TurnoFala))


def test_descarte_confere_a_tarefa_ativa_sob_a_trava(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    na_rota, seguir, porta = threading.Event(), threading.Event(), threading.Event()
    redigir = estudio._redigir

    def parar_depois_da_rota(texto):
        if texto.startswith("Corrida"):
            na_rota.set()
            seguir.wait(10)
        return redigir(texto)

    estudio._redigir = parar_depois_da_rota
    admin = Navegador(TestClient(app))
    admin.entrar("admin")
    resposta = {}

    def descartar() -> None:
        resposta["r"] = _descartar(admin, "Corrida: descarta durante a tarefa.")

    fio = threading.Thread(target=descartar)
    fio.start()
    try:
        assert na_rota.wait(10)
        t = app.state.tarefas.submeter(
            tipo="teste", titulo="Tarefa longa", usuario="ana", projeto_id="credito-pj", entrevista_id=None,
            etapas=[], trabalho=lambda: porta.wait(10) and Resultado("ok"),
        )  # fmt: skip
        seguir.set()
        fio.join(10)
    finally:
        seguir.set()
        porta.set()
    assert resposta["r"].status_code == 409, resposta["r"].status_code
    assert "em andamento" in unescape(resposta["r"].text)
    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.EM_ENTREVISTA
    assert estudio.conversas.arquivo("credito-pj", "ENT-0001").exists()
    assert app.state.tarefas.aguardar(t.id, 10).estado is EstadoTarefa.CONCLUIDA


def test_expiracao_espera_a_resposta_do_entrevistador_terminar(tmp_path, monkeypatch):
    monkeypatch.setattr(app_web, "INTERVALO_EXPIRACAO", timedelta(milliseconds=20))
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    nav = Navegador(TestClient(app))
    porta, entrou = threading.Event(), threading.Event()
    with TestClient(app), ExitStack() as fim:
        fim.callback(porta.set)
        nav.entrar("ana")
        _ate_elicitar(nav, app)
        llm = estudio.llm

        class Lento:
            info = llm.info

            def gerar_json(self, tarefa, *a):
                if tarefa == "entrevistar" and not porta.is_set():
                    entrou.set()
                    porta.wait(30)
                return llm.gerar_json(tarefa, *a)

        estudio.llm = Lento()
        assert _na_conversa(nav, "falas", {"texto": FALAS[0]}).status_code == 303
        assert entrou.wait(10)
        voltas = threading.Semaphore(0)
        varrer = estudio.expirar_conversas

        def contar(*a, **kw):
            try:
                return varrer(*a, **kw)
            finally:
                voltas.release()

        estudio.expirar_conversas = contar
        real = estudio.relogio
        estudio.relogio = lambda: real() + 2 * estudio.prazo_conversa
        assert voltas.acquire(timeout=10) and voltas.acquire(timeout=10)
        ws = estudio.workspace("credito-pj")
        assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.EM_ENTREVISTA
        porta.set()
        assert _esperar(app).situacao is SituacaoTurno.CONCLUIDO
        assert estudio.conversa("credito-pj", "ENT-0001").turnos[-1].tipo == "pergunta"


class _Fora:
    def __init__(self, llm, tarefas: tuple[str, ...] = ()):
        self.info = llm.info
        self._llm = llm
        self._tarefas = tarefas

    def gerar_json(self, tarefa, *a):
        if not self._tarefas or tarefa in self._tarefas:
            raise ErroProvedor("provedor fora do ar", status=503)
        return self._llm.gerar_json(tarefa, *a)


def test_falha_da_resposta_nao_vira_aviso_de_diagrama_nem_passa_do_descarte(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    llm, estudio.llm = estudio.llm, _Fora(estudio.llm)
    _na_conversa(nav, "falas", {"texto": FALAS[0]})
    _esperar(app)
    estudio.llm = llm
    html = unescape(nav.get(CONVERSA).text)
    assert "O entrevistador não respondeu: Falha no modelo de linguagem" in html
    assert "O diagrama pedido não chegou" not in html

    nav.entrar("admin")
    r = _descartar(nav, "Conversa presa; recomeça.")
    assert r.status_code == 303, r.text
    assert app.state.conversas.estado("credito-pj/ENT-0001") is None
    nav.entrar("ana")
    html = unescape(nav.get(CONVERSA).text)
    assert "A conversa ainda não começou" in html
    assert "O diagrama pedido não chegou" not in html and "O entrevistador não respondeu" not in html


def test_falha_do_diagrama_some_quando_a_conversa_anda(nav: Navegador, app):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    for fala in FALAS:
        assert _na_conversa(nav, "falas", {"texto": fala}).status_code == 303
        _esperar(app)
    estudio = app.state.estudio
    llm, estudio.llm = estudio.llm, _Fora(estudio.llm, ("ilustrar",))
    assert _na_conversa(nav, "ilustrar").status_code == 303
    _esperar(app)
    assert "O diagrama pedido não chegou" in unescape(nav.get(CONVERSA).text)
    estudio.llm = llm

    assert _na_conversa(nav, "encerrar").status_code == 303
    html = unescape(nav.get(CONVERSA).text)
    assert "A conversa terminou" in html and "O diagrama pedido não chegou" not in html


def test_expiracao_limpa_o_estado_do_turno_da_conversa(tmp_path, monkeypatch):
    monkeypatch.setattr(app_web, "INTERVALO_EXPIRACAO", timedelta(milliseconds=20))
    app = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    nav = Navegador(TestClient(app))
    with TestClient(app):
        nav.entrar("ana")
        _ate_elicitar(nav, app)
        llm, estudio.llm = estudio.llm, _Fora(estudio.llm)
        _na_conversa(nav, "falas", {"texto": FALAS[0]})
        assert _esperar(app).situacao is SituacaoTurno.FALHOU
        estudio.llm = llm
        voltas = threading.Semaphore(0)
        varrer = estudio.expirar_conversas

        def contar(*a, **kw):
            try:
                return varrer(*a, **kw)
            finally:
                voltas.release()

        estudio.expirar_conversas = contar
        real = estudio.relogio
        estudio.relogio = lambda: real() + 2 * estudio.prazo_conversa
        assert all(voltas.acquire(timeout=10) for _ in range(3))
        assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.CRIADA
        assert app.state.conversas.estado("credito-pj/ENT-0001") is None


def test_pagina_le_o_turno_antes_da_conversa_e_nao_acusa_falta_de_resposta(nav: Navegador, app, monkeypatch):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    porta = threading.Event()
    responder = estudio.responder_conversa

    def segurar(*a, **kw):
        porta.wait(10)
        return responder(*a, **kw)

    monkeypatch.setattr(estudio, "responder_conversa", segurar)
    assert _na_conversa(nav, "falas", {"texto": FALAS[0]}).status_code == 303
    ler = type(estudio).conversa

    def ler_e_deixar_o_turno_terminar(self, projeto_id, entrevista_id):
        c = ler(self, projeto_id, entrevista_id)
        if not porta.is_set():
            porta.set()
            _esperar(app)
        return c

    monkeypatch.setattr(type(estudio), "conversa", ler_e_deixar_o_turno_terminar)
    html = unescape(nav.get(CONVERSA).text)
    monkeypatch.undo()
    assert app.state.conversas.estado("credito-pj/ENT-0001").situacao is SituacaoTurno.CONCLUIDO
    assert "O entrevistador não respondeu" not in html and "data-esperando" in html
    assert "O entrevistador não respondeu" not in unescape(nav.get(CONVERSA).text)


@pytest.mark.parametrize("falha_no_diagrama", [False, True])
def test_falha_da_resposta_encoberta_pelo_diagrama_nao_vira_reinicio(nav: Navegador, app, falha_no_diagrama):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    estudio.llm = _Fora(estudio.llm, ("entrevistar", "ilustrar") if falha_no_diagrama else ("entrevistar",))
    assert _na_conversa(nav, "falas", {"texto": FALAS[0]}).status_code == 303
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "O entrevistador não respondeu: Falha no modelo de linguagem" in html
    assert _na_conversa(nav, "ilustrar", pagina=html).status_code == 303
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)
    assert "O servidor pode ter reiniciado" not in html
    assert "O entrevistador não respondeu. A resposta não chegou; peça de novo." in html
    assert f'action="{CONVERSA}/responder"' in html
    assert ("O diagrama pedido não chegou: Falha no modelo de linguagem" in html) is falha_no_diagrama


def test_fala_sem_resposta_depois_do_reinicio_avisa_o_reinicio(nav: Navegador, app, tmp_path):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    ana = Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))
    app.state.estudio.falar(ana, "credito-pj", "ENT-0001", FALAS[0])
    reiniciado = criar_app(
        ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=True),
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    nav = Navegador(TestClient(reiniciado))
    nav.entrar("ana")
    html = unescape(nav.get(CONVERSA).text)
    aviso = "O entrevistador não respondeu. O servidor pode ter reiniciado; a sua mensagem ficou gravada."
    assert aviso in html


def test_descarte_da_aba_velha_do_admin_nao_apaga_a_conversa_nova(app):
    ana, bruno, admin, outro_admin = (Navegador(TestClient(app)) for _ in range(4))
    ana.entrar("ana")
    _ate_elicitar(ana, app)
    admin.entrar("admin")
    aba_velha = admin.get(CONVERSA).text
    outro_admin.entrar("admin")
    assert _descartar(outro_admin, "Conversa presa; a área recomeça.").status_code == 303
    bruno.entrar("bruno")
    r = bruno.post(f"{CONVERSA}/iniciar", data={"intencao": INTENCAO}, follow_redirects=False)
    assert r.status_code == 303
    _esperar(app)
    assert _na_conversa(bruno, "enquadramento", ENQUADRAMENTO).status_code == 303
    _esperar(app)
    estudio = app.state.estudio
    nova = estudio.conversa("credito-pj", "ENT-0001")
    assert len(nova.turnos) == 4 and nova.turnos[0].por == "bruno"

    r = _descartar(admin, "Descarto a conversa da Ana que estava aberta.", pagina=aba_velha)
    assert r.status_code == 409 and "mudou desde que a página foi aberta" in unescape(r.text)
    assert estudio.conversa("credito-pj", "ENT-0001") == nova
    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.EM_ENTREVISTA


@pytest.mark.parametrize("estrago", ["adulterada", "apagar_interrompido"])
def test_admin_descarta_conversa_que_nao_se_le_com_a_versao_da_auditoria(nav: Navegador, app, estrago):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    estudio = app.state.estudio
    arquivo = estudio.conversas.arquivo("credito-pj", "ENT-0001")
    if estrago == "adulterada":
        arquivo.write_bytes(arquivo.read_bytes().replace(b"capital de giro", b"capital de risco"))
    else:
        arquivo.replace(arquivo.with_suffix(".apagando"))
    nav.entrar("admin")
    pagina = nav.get(CONVERSA).text
    assert _VERSAO_DESCARTE.search(pagina).group(1).startswith("4-")
    assert _descartar(nav, "Conversa estragada; a área recomeça.", pagina).status_code == 303
    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.CRIADA
    assert list(arquivo.parent.iterdir()) == []


def test_descarte_com_a_pagina_que_nao_mostrou_a_ultima_fala_e_recusado(app, monkeypatch):
    ana, admin = Navegador(TestClient(app)), Navegador(TestClient(app))
    ana.entrar("ana")
    _ate_elicitar(ana, app)
    admin.entrar("admin")
    pagina_da_ana = ana.get(CONVERSA).text
    estudio = app.state.estudio
    ler = type(estudio).conversa

    def ler_e_deixar_a_fala_entrar(self, projeto_id, entrevista_id):
        c = ler(self, projeto_id, entrevista_id)
        monkeypatch.setattr(type(estudio), "conversa", ler)
        assert _na_conversa(ana, "falas", {"texto": FALAS[0]}, pagina_da_ana).status_code == 303
        _esperar(app)
        return c

    monkeypatch.setattr(type(estudio), "conversa", ler_e_deixar_a_fala_entrar)
    pagina_do_admin = unescape(admin.get(CONVERSA).text)
    monkeypatch.undo()
    assert FALAS[0] not in pagina_do_admin
    antes = estudio.conversa("credito-pj", "ENT-0001")
    r = _descartar(admin, "Descarto o que vi na página.", pagina_do_admin)
    assert r.status_code == 409 and "mudou desde que a página foi aberta" in unescape(r.text)
    assert estudio.conversa("credito-pj", "ENT-0001") == antes
    assert estudio.workspace("credito-pj").ler_entrevista("ENT-0001").status is StatusEntrevista.EM_ENTREVISTA


def test_resposta_pedida_entre_o_turno_e_a_conversa_mostra_espera_e_nao_falta_de_resposta(app, monkeypatch):
    ana, bruno = Navegador(TestClient(app)), Navegador(TestClient(app))
    ana.entrar("ana")
    _ate_elicitar(ana, app)
    bruno.entrar("bruno")
    pagina_da_ana = ana.get(CONVERSA).text
    estudio = app.state.estudio
    porta = threading.Event()
    responder = estudio.responder_conversa

    def segurar(*a, **kw):
        porta.wait(10)
        return responder(*a, **kw)

    monkeypatch.setattr(estudio, "responder_conversa", segurar)
    ler = type(estudio).conversa

    def deixar_a_fala_entrar_e_ler(self, projeto_id, entrevista_id):
        monkeypatch.setattr(type(estudio), "conversa", ler)
        assert _na_conversa(ana, "falas", {"texto": FALAS[0]}, pagina_da_ana).status_code == 303
        return ler(self, projeto_id, entrevista_id)

    monkeypatch.setattr(type(estudio), "conversa", deixar_a_fala_entrar_e_ler)
    try:
        html = unescape(bruno.get(CONVERSA).text)
        assert app.state.conversas.estado("credito-pj/ENT-0001").ativo
    finally:
        porta.set()
    _esperar(app)
    assert FALAS[0] in html
    assert "O entrevistador não respondeu" not in html and "data-esperando" in html
    assert f'action="{CONVERSA}/responder"' not in html


def test_so_a_pagina_de_quem_pode_descartar_le_a_versao_na_auditoria(app, monkeypatch):
    ana, admin = Navegador(TestClient(app)), Navegador(TestClient(app))
    ana.entrar("ana")
    _ate_elicitar(ana, app)
    admin.entrar("admin")
    estudio = app.state.estudio
    ler, leituras = type(estudio).versao_registrada, []

    def contar(self, projeto_id, entrevista_id):
        leituras.append(entrevista_id)
        return ler(self, projeto_id, entrevista_id)

    monkeypatch.setattr(type(estudio), "versao_registrada", contar)
    ana.get(CONVERSA)
    ana.get(f"{CONVERSA}?formato=json")
    admin.get(f"{CONVERSA}?formato=json")
    assert leituras == []
    admin.get(CONVERSA)
    assert leituras == ["ENT-0001"]


def test_a_conversa_mostra_os_temas_do_negocio_que_faltam(nav: Navegador, app):
    """F4: a pessoa vê quantos temas já respondeu e quais faltam, com o texto do checklist das skills."""
    from estudio.prompts import checklist

    temas = checklist("bancario")
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    cartao = unescape(nav.get(CONVERSA).text).split("Temas do negócio", 1)[1].split("</section>", 1)[0]
    assert f"0 de {len(temas)}" in cartao and temas[0].texto in cartao

    assert _na_conversa(nav, "falas", {"texto": FALAS[0]}).status_code == 303
    _esperar(app)
    cartao = unescape(nav.get(CONVERSA).text).split("Temas do negócio", 1)[1].split("</section>", 1)[0]
    respondidos = len(app.state.estudio.conversa("credito-pj", "ENT-0001").cobertura)
    assert respondidos > 0 and f"{respondidos} de {len(temas)}" in cartao
    assert re.search(r"respondido</span>\s*" + re.escape(temas[0].texto), cartao)


_ABAS = re.compile(r'<nav class="abas" aria-label="Partes da entrevista[^"]*">(.*?)</nav>', re.DOTALL)


def _abas(html: str) -> dict[str, bool]:
    """Cada aba da entrevista pelo href, com True quando ela é a página atual."""
    (nav,) = _ABAS.findall(html)
    return {
        href: atual == "page"
        for href, atual in re.findall(r'<a href="([^"]+)"(?: aria-current="(\w+)")?', nav)
    }


def test_aba_conversa_marca_a_pagina_da_conversa_e_nenhuma_outra(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    nav.post(
        f"{BASE}/entrevistas",
        data={"titulo": "Renovação", "area": "Crédito PJ", "produto": "capital de giro", "segmento": "PJ",
              "data": "2026-11-30"},
    )  # fmt: skip
    entrevista = f"{BASE}/entrevistas/ENT-0001"
    na_conversa = _abas(nav.get(CONVERSA).text)
    assert na_conversa[CONVERSA] is True
    assert [h for h, atual in na_conversa.items() if atual] == [CONVERSA]
    na_visao = _abas(nav.get(entrevista).text)
    assert na_visao[CONVERSA] is False and na_visao[entrevista] is True
    assert list(na_visao)[:2] == [entrevista, CONVERSA], "Conversa vem logo depois da visão geral"


def _texto(trecho: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", trecho).split())


def test_conversa_mostra_a_abertura_as_rodadas_com_contagem_e_a_pergunta_em_aberto_por_ultimo(
    nav: Navegador, app
):
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    _na_conversa(nav, "falas", {"texto": FALAS[0]})
    _esperar(app)
    html = unescape(nav.get(CONVERSA).text)

    cabecas = [_texto(h) for h in re.findall(r'<h3 class="bloco-cabeca">(.*?)</h3>', html, re.DOTALL)]
    assert len(cabecas) == 3, cabecas
    assert "Abertura · Enquadramento" in cabecas[0] and "3 falas" in cabecas[0]
    assert "Rodada 1" in cabecas[1] and "2 falas" in cabecas[1] and "em aberto" not in cabecas[1]
    assert "Rodada 2" in cabecas[2] and "1 fala" in cabecas[2] and "em aberto" in cabecas[2]

    falas = re.findall(r'<li class="fala ([^"]*)"([^>]*)>(.*?)</li>', html, re.DOTALL)
    em_aberto = [i for i, (classe, attrs, _) in enumerate(falas) if 'id="pergunta-aberta"' in attrs]
    assert em_aberto == [len(falas) - 1], "a pergunta em aberto é a última fala"
    assert "Que regras, limites ou prazos" in _texto(falas[-1][2])
    assert INTENCAO in _texto(html.split('class="abertura"', 1)[1].split('class="rodada', 1)[0])


_BARRA = re.compile(r'<div class="cobertura" role="img" aria-label="([^"]*)">(.*?)</div>', re.DOTALL)
_SITUACAO_DO_SELO = {"respondido": "coberto", "não sabe": "nao_sabe", "falta": "pendente"}


def _temas_na_tela(html: str) -> tuple[str, list[str], list[str]]:
    """O rótulo da barra de cobertura, a situação de cada quadro da barra e a de cada selo da lista, em ordem."""
    cartao = unescape(html).split("Temas do negócio", 1)[1].split("</section>", 1)[0]
    ((rotulo, quadros),) = _BARRA.findall(cartao)
    selos = re.findall(r"(respondido|não sabe|falta)</span>", cartao.split('<ul class="temas">', 1)[1])
    return rotulo, re.findall(r'<i class="(\w+)"></i>', quadros), [_SITUACAO_DO_SELO[s] for s in selos]


def test_a_barra_de_cobertura_pinta_cada_tema_na_ordem_da_lista_e_conta_no_rotulo(nav: Navegador, app):
    """Protótipo cabine: acima da lista, um quadro por tema mostra a situação dele, e o leitor de tela ouve a conta."""
    nav.entrar("ana")
    _ate_elicitar(nav, app)
    assert _na_conversa(nav, "falas", {"texto": FALAS[0]}).status_code == 303
    _esperar(app)
    rotulo, quadros, lista = _temas_na_tela(nav.get(CONVERSA).text)
    assert quadros == lista and {"coberto", "pendente"} == set(lista)
    assert rotulo == (
        f"Cobertura: {lista.count('coberto')} respondidos, 0 com não sei, {lista.count('pendente')} faltam"
    )

    assert _na_conversa(nav, "falas", {"texto": "Só isso, pode encerrar."}).status_code == 303
    _esperar(app)
    rotulo, quadros, lista = _temas_na_tela(nav.get(CONVERSA).text)
    assert quadros == lista and {"coberto", "nao_sabe"} == set(lista)
    assert rotulo == (
        f"Cobertura: {lista.count('coberto')} respondidos, {lista.count('nao_sabe')} com não sei, nenhum falta"
    )
