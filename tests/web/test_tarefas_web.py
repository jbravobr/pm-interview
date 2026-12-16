"""Rotas das tarefas em segundo plano: página, JSON do polling, visibilidade, cancelamento e trava do projeto."""

from __future__ import annotations

import re
import threading
import time

from core.apoio_auditoria import ajuste

from estudio import progresso
from estudio.domain.models import Papel, Pergunta, Usuario
from estudio.tarefas import Resultado

from .conftest import SAMPLES, Navegador
from .test_fluxo import _criar_ate_analisada, concluir

_ANA = Usuario(login="ana", nome="Ana", papeis=frozenset({Papel.AREA}))
_PERGUNTA = Pergunta(
    id="PRG-0001", entrevista_id="ENT-0001", titulo="Qual o prazo?", corpo="Prazo de análise.",
    recomendacao="Dois dias úteis.", natureza="decisao", rodada=1, status="aberta",
)  # fmt: skip


def _projeto(nav: Navegador) -> str:
    r = nav.post("/projetos", {"nome": "Crédito PJ", "segmento": "PJ"}, follow_redirects=False)
    return r.headers["location"].rsplit("/", 1)[1]


class LLMLento:
    def __init__(self, llm, atraso_s: float, pausar_em: str):
        self.info = llm.info
        self._llm = llm
        self.atraso_s = atraso_s
        self.pausar_em = pausar_em
        self.chegou = threading.Event()
        self.liberar = threading.Event()

    def gerar_json(self, tarefa, sistema, usuario, schema):
        if tarefa == self.pausar_em:
            self.chegou.set()
            self.liberar.wait(10)
        time.sleep(self.atraso_s)
        return self._llm.gerar_json(tarefa, sistema, usuario, schema)


def _entrevista_carregada(nav: Navegador) -> str:
    projeto = _projeto(nav)
    r = nav.post(
        f"/projetos/{projeto}/entrevistas",
        {"titulo": "Capital de giro", "area": "Crédito PJ", "produto": "capital de giro", "segmento": "PJ",
         "data": "2026-11-20"},
        follow_redirects=False,
    )  # fmt: skip
    base = r.headers["location"]
    nome = "a-capital-giro-pj.txt"
    arquivos = [("arquivos", (nome, (SAMPLES / nome).read_bytes(), "text/plain"))]
    assert nav.post(f"{base}/transcricoes", files=arquivos).status_code == 200
    return base


def test_analise_pela_web_roda_em_segundo_plano_com_latencia(nav: Navegador, app):
    nav.entrar("ana")
    base = _entrevista_carregada(nav)
    estudio = app.state.estudio
    lento = LLMLento(estudio.llm, 0.03, pausar_em="processos")
    estudio.llm = lento
    try:
        r = nav.post(f"{base}/analisar", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/tarefas/")
        url = r.headers["location"]
        assert lento.chegou.wait(10), "a análise não chegou aos processos"

        pagina = nav.get(url).text
        assert "Análise de ENT-0001" in pagina and "Agora: Processos BPMN" in pagina
        dados = nav.get(f"{url}?formato=json").json()
        assert dados["estado"] == "rodando" and dados["etapa_atual"] == "Processos BPMN"
        assert [e["estado"] for e in dados["etapas"][:3]] == ["feita", "rodando", "pendente"]
        assert dados["etapas"][-1]["rotulo"] == "Gravar no repositório do projeto"

        segunda = nav.post(f"{base}/analisar")
        assert segunda.status_code == 409 and "Já há uma tarefa em andamento" in segunda.text
        assert "Análise de ENT-0001" in segunda.text and "ana" in segunda.text
        assert nav.post(f"{base}/confirmar").status_code == 409, "escrita síncrona também espera"
        visao = nav.get(base).text
        assert "Acompanhar o progresso" in visao and f'href="{url}"' in visao, (
            "a entrevista leva ao progresso"
        )
    finally:
        lento.liberar.set()

    t = app.state.tarefas.aguardar(url.rsplit("/", 1)[1], 30)
    dados = nav.get(f"{url}?formato=json").json()
    assert dados["estado"] == "concluida" and dados["fracao"] == 1, t.falha
    assert dados["link"] == f"{base}#relatorio" and dados["mensagem"].startswith("Análise concluída")
    assert {e["estado"] for e in dados["etapas"]} <= {"feita", "pulada"}
    assert dados["etapas"][-1]["estado"] == "feita"
    assert "Relatório da análise" in nav.get(dados["link"]).text


def test_autosave_com_tarefa_no_projeto_nao_grava_e_explica(nav: Navegador, app):
    nav.entrar("ana")
    base = _entrevista_carregada(nav)
    projeto = base.split("/")[2]
    liberar = threading.Event()
    t = app.state.tarefas.submeter(
        tipo="analisar", titulo="Análise de ENT-0001", usuario="ana", projeto_id=projeto, entrevista_id="ENT-0001",
        etapas=[("gravar", "Gravar")], trabalho=lambda: (liberar.wait(5), Resultado("ok"))[1],
    )  # fmt: skip
    try:
        with ajuste(app.state.estudio.workspace(projeto), _ANA, "teste: pergunta") as w:
            w.salvar_pergunta(_PERGUNTA)
        r = nav.c.post(
            f"{base}/perguntas/PRG-0001/rascunho",
            data={"texto": "Prazo"},
            headers={"X-CSRF-Token": nav.token},
        )
        assert r.status_code == 200
        dados = r.json()
        assert dados["gravado"] is False and dados["espera_s"] == 15
        assert "Análise de ENT-0001" in dados["motivo"] and "continua nesta página" in dados["motivo"]
    finally:
        liberar.set()
    app.state.tarefas.aguardar(t.id, 5)


def _rodada_pausada(nav: Navegador, app) -> tuple[str, str, str, LLMLento]:
    projeto, ent = _criar_ate_analisada(nav, app)
    base = f"/projetos/{projeto}/entrevistas/{ent}"
    concluir(nav, app, nav.post(f"{base}/questionamento/iniciar", follow_redirects=False))
    nav.entrar("bruno")
    pagina = nav.get(f"{base}/questionamento").text
    pid = re.search(r'name="escolha-(PRG-\d{4})" value="sim"', pagina).group(1)
    lento = LLMLento(app.state.estudio.llm, 0.0, pausar_em="incorporar_resposta")
    app.state.estudio.llm = lento
    r = nav.post(f"{base}/questionamento/responder", {f"escolha-{pid}": "sim"}, follow_redirects=False)
    assert lento.chegou.wait(10), "a rodada não chegou à incorporação"
    return projeto, base, r.headers["location"], lento


def test_rodada_em_segundo_plano_nao_prende_as_leituras_do_projeto(nav: Navegador, app):
    _projeto, base, url, lento = _rodada_pausada(nav, app)
    try:
        inicio = time.monotonic()
        assert "Agora: Incorporar resposta da área" in nav.get(url).text
        assert nav.get(base).status_code == 200 and nav.get(f"{base}/arvore").status_code == 200
        assert time.monotonic() - inicio < 3, "a leitura esperou a trava da tarefa"
    finally:
        lento.liberar.set()
    t = app.state.tarefas.aguardar(url.rsplit("/", 1)[1], 30)
    assert t.estado.value == "concluida", t.falha


def test_commit_durante_a_rodada_recusa_a_gravacao_em_vez_de_sobrescrever(nav: Navegador, app):
    projeto, _base, url, lento = _rodada_pausada(nav, app)
    estudio = app.state.estudio
    ws = estudio.workspace(projeto)
    antes = {p.id: p.status for p in ws.listar_perguntas("ENT-0001")}
    try:
        rid = ws.listar_requisitos()[0].id
        estudio.transicionar_requisito(_ANA, projeto, rid, "rejeitar")
    finally:
        lento.liberar.set()
    t = app.state.tarefas.aguardar(url.rsplit("/", 1)[1], 30)
    assert t.estado.value == "falhou" and t.falha.status == 409 and "O projeto mudou" in t.falha.titulo
    assert {p.id: p.status for p in ws.listar_perguntas("ENT-0001")} == antes, "nada da rodada foi gravado"
    assert ws.ler_requisito(rid).status.value == "rejeitado", "o commit do meio continua valendo"


def test_progresso_por_json_e_pagina_ate_concluir(nav: Navegador, app):
    nav.entrar("ana")
    projeto = _projeto(nav)
    liberar, na_etapa = threading.Event(), threading.Event()

    def trabalho() -> Resultado:
        progresso.notificar("requisitos")
        na_etapa.set()
        liberar.wait(5)
        progresso.notificar("gravar")
        return Resultado("Análise concluída: 3 requisitos.", f"/projetos/{projeto}")

    executor = app.state.tarefas
    t = executor.submeter(
        tipo="analisar",
        titulo="Análise de ENT-0001",
        usuario="ana",
        projeto_id=projeto,
        entrevista_id=None,
        etapas=[("requisitos", "Requisitos"), ("processos", "Processos BPMN"), ("gravar", "Gravar")],
        trabalho=trabalho,
    )
    assert na_etapa.wait(5)

    dados = nav.get(f"/tarefas/{t.id}?formato=json").json()
    assert dados["estado"] == "rodando" and dados["etapa_atual"] == "Requisitos"
    assert [e["estado"] for e in dados["etapas"]] == ["rodando", "pendente", "pendente"]
    assert dados["cancelavel"] is True and 0 <= dados["fracao"] < 1

    pagina = nav.get(f"/tarefas/{t.id}").text
    assert (
        'data-tarefa="/tarefas/' in pagina
        and "Agora: Requisitos" in pagina
        and 'role="progressbar"' in pagina
    )
    assert [x["titulo"] for x in nav.get("/tarefas/ativas").json()["tarefas"]] == ["Análise de ENT-0001"]

    bloqueado = nav.post(f"/projetos/{projeto}/entrevistas/ENT-0001/questionamento/iniciar")
    assert bloqueado.status_code == 409 and "Já há uma tarefa em andamento" in bloqueado.text

    liberar.set()
    executor.aguardar(t.id, 5)
    dados = nav.get(f"/tarefas/{t.id}?formato=json").json()
    assert dados["estado"] == "concluida" and dados["fracao"] == 1
    assert dados["mensagem"] == "Análise concluída: 3 requisitos." and dados["link"] == f"/projetos/{projeto}"
    assert [e["estado"] for e in dados["etapas"]] == ["feita", "pulada", "feita"]
    assert "Ver o resultado" in nav.get(f"/tarefas/{t.id}").text


def test_cancelar_so_o_dono_ou_admin(nav: Navegador, app):
    nav.entrar("ana")
    projeto = _projeto(nav)
    liberar = threading.Event()

    def trabalho() -> Resultado:
        liberar.wait(5)
        progresso.notificar("gravar")
        return Resultado("feito")

    t = app.state.tarefas.submeter(
        tipo="analisar", titulo="Análise", usuario="ana", projeto_id=projeto, entrevista_id=None,
        etapas=[("gravar", "Gravar")], trabalho=trabalho,
    )  # fmt: skip
    nav.entrar("bruno")
    r = nav.post(f"/tarefas/{t.id}/cancelar")
    assert r.status_code == 403 and "Só quem iniciou a tarefa" in r.text

    nav.entrar("ana")
    r = nav.post(f"/tarefas/{t.id}/cancelar")
    assert r.status_code == 200 and "Cancelamento pedido" in r.text
    liberar.set()
    assert app.state.tarefas.aguardar(t.id, 5).estado.value == "cancelada"


def test_tarefa_sem_projeto_so_para_o_dono_e_admin(nav: Navegador, app):
    t = app.state.tarefas.submeter(
        tipo="testar_llm", titulo="Teste do LLM", usuario="admin", projeto_id=None, entrevista_id=None,
        etapas=[], trabalho=lambda: Resultado("ok", dados={"ok": True}),
    )  # fmt: skip
    app.state.tarefas.aguardar(t.id, 5)
    nav.entrar("ana")
    assert nav.get(f"/tarefas/{t.id}?formato=json").status_code == 404
    nav.entrar("admin")
    assert nav.get(f"/tarefas/{t.id}?formato=json").json()["resultado"] == {"ok": True}
    assert nav.get("/tarefas/" + "0" * 32).status_code == 404
    assert nav.get("/tarefas/nao-e-id").status_code == 400


def test_desfecho_da_tarefa_so_para_o_dono_e_admin(nav: Navegador, app):
    nav.entrar("ana")
    projeto = _projeto(nav)
    executor = app.state.tarefas

    def submeter(trabalho):
        t = executor.submeter(
            tipo="analisar", titulo="Análise de ENT-0001", usuario="ana", projeto_id=projeto,
            entrevista_id=None, etapas=[], trabalho=trabalho,
        )  # fmt: skip
        return executor.aguardar(t.id, 5)

    def falhar() -> Resultado:
        raise RuntimeError("detalhe interno")

    ok = submeter(lambda: Resultado("3 requisitos", f"/projetos/{projeto}/requisitos", dados={"ok": True}))
    falhou = submeter(falhar)
    assert falhou.estado.value == "falhou" and falhou.falha is not None

    for login in ("ana", "admin"):
        nav.entrar(login)
        dados = nav.get(f"/tarefas/{ok.id}?formato=json").json()
        assert (dados["resultado"], dados["mensagem"]) == ({"ok": True}, "3 requisitos"), login
        assert dados["link"] == f"/projetos/{projeto}/requisitos"
        assert nav.get(f"/tarefas/{falhou.id}?formato=json").json()["falha"] is not None
        assert "Ver o resultado" in nav.get(f"/tarefas/{ok.id}").text

    nav.entrar("bruno")
    dados = nav.get(f"/tarefas/{ok.id}?formato=json").json()
    assert (dados["tipo"], dados["estado"]) == ("analisar", "concluida")
    assert (dados["resultado"], dados["mensagem"], dados["link"], dados["falha"]) == ({}, None, None, None)
    pagina = nav.get(f"/tarefas/{ok.id}").text
    assert "Ver o resultado" not in pagina and "3 requisitos" not in pagina
    assert "só para quem iniciou a tarefa" in pagina
    assert nav.get(f"/tarefas/{falhou.id}?formato=json").json()["falha"] is None
    falha = nav.get(f"/tarefas/{falhou.id}")
    assert falha.status_code == 200 and falhou.falha.titulo not in falha.text


def test_admin_cancela_tarefa_de_outro(nav: Navegador, app):
    nav.entrar("ana")
    projeto = _projeto(nav)
    liberar = threading.Event()

    def trabalho() -> Resultado:
        liberar.wait(5)
        progresso.notificar("gravar")
        return Resultado("feito")

    t = app.state.tarefas.submeter(
        tipo="analisar", titulo="Análise", usuario="ana", projeto_id=projeto, entrevista_id=None,
        etapas=[("gravar", "Gravar")], trabalho=trabalho,
    )  # fmt: skip
    nav.entrar("bruno")
    assert nav.get(f"/tarefas/{t.id}?formato=json").json()["cancelavel"] is False
    nav.entrar("admin")
    assert nav.get(f"/tarefas/{t.id}?formato=json").json()["cancelavel"] is True
    assert nav.post(f"/tarefas/{t.id}/cancelar").status_code == 200
    liberar.set()
    assert app.state.tarefas.aguardar(t.id, 5).estado.value == "cancelada"
