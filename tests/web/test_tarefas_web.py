"""Rotas das tarefas em segundo plano: página, JSON do polling, visibilidade, cancelamento e trava do projeto."""

from __future__ import annotations

import threading

from estudio import progresso
from estudio.tarefas import Resultado

from .conftest import Navegador


def _projeto(nav: Navegador) -> str:
    r = nav.post("/projetos", {"nome": "Crédito PJ", "segmento": "PJ"}, follow_redirects=False)
    return r.headers["location"].rsplit("/", 1)[1]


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
    assert "Já há uma tarefa em andamento" in bloqueado.text or bloqueado.status_code in (404, 409)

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
