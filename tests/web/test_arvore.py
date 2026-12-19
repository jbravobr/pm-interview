"""Árvore de decisão, alteração com pré-visualização, rodadas anteriores e rascunho pela web."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from core.apoio_auditoria import ajuste
from core.conftest import rejeitar_conflitos

from estudio.domain.models import Papel, Pergunta, StatusEntrevista, StatusPergunta, StatusRequisito, Usuario
from estudio.web.apresentacao import arvore

from .conftest import Navegador
from .test_fluxo import _criar_ate_analisada, concluir

ANA = Usuario(login="ana", nome="Ana", papeis=frozenset({Papel.AREA}))


def _questionamento(nav: Navegador, app) -> tuple[str, str, object]:
    """Entrevista analisada, com PRG-0004 também dependente de PRG-0003 (DAG) e PRG-0006 neta de PRG-0002."""
    projeto, ent = _criar_ate_analisada(nav, app)
    ws = app.state.estudio.workspace(projeto)
    with ajuste(ws, ANA, "teste: DAG") as w:
        p4, p6 = w.ler_pergunta("PRG-0004"), w.ler_pergunta("PRG-0006")
        w.salvar_pergunta(p4.model_copy(update={"depende_de": ["PRG-0002", "PRG-0003"]}))
        w.salvar_pergunta(p6.model_copy(update={"depende_de": ["PRG-0004"]}))
    base = f"/projetos/{projeto}/entrevistas/{ent}"
    concluir(nav, app, nav.post(f"{base}/questionamento/iniciar", follow_redirects=False))
    return projeto, base, ws


def _responder_tudo(nav: Navegador, app, base: str) -> None:
    pagina = nav.get(f"{base}/questionamento").text
    for _ in range(10):
        ids = re.findall(r'name="escolha-(PRG-\d{4})" value="sim"', pagina)
        if not ids:
            return
        respostas = {f"escolha-{pid}": "sim" for pid in ids}
        _, pagina = concluir(
            nav, app, nav.post(f"{base}/questionamento/responder", respostas, follow_redirects=False)
        )
    raise AssertionError("o questionamento não converge")


def test_arvore_com_dag_alteracao_previa_e_confirmacao(nav: Navegador, app):
    _projeto, base, ws = _questionamento(nav, app)
    nav.entrar("bruno")
    _responder_tudo(nav, app, base)

    pagina = nav.get(f"{base}/arvore").text
    assert 'role="tree"' in pagina and 'role="treeitem"' in pagina and "Rodada 1" in pagina
    no4 = pagina.split('id="no-PRG-0004"')[1].split('id="no-PRG-0005"')[0]
    assert "Também depende de" in no4 and "PRG-0003" in no4, "DAG: o segundo pai aparece no nó"
    assert 'id="no-PRG-0006"' in no4, "PRG-0006 fica sob o primeiro pai, PRG-0004"
    assert re.search(r'class="selo selo-respondida">.*?Respondida</span>', pagina) and "bruno ·" in pagina
    assert '<script src="/static/js/arvore.js"></script>' in pagina and "<script>" not in pagina

    painel = nav.get(f"{base}/arvore?no=PRG-0002").text
    assert 'aria-selected="true"' in painel and "Histórico de respostas" in painel
    assert "Alterar esta resposta" in painel and "vigente" in painel

    form = nav.get(f"{base}/perguntas/PRG-0002/alterar").text
    assert "Avaliar impacto" in form and 'name="motivo"' in form
    r = nav.post(
        f"{base}/perguntas/PRG-0002/alterar/avaliar",
        {"escolha-PRG-0002": "outra", "texto-PRG-0002": "Só os regulatórios.", "motivo": "Mudou o escopo."},
        follow_redirects=False,
    )
    t, previa = concluir(nav, app, r)
    assert t.titulo == "Impacto da alteração de PRG-0002" and "?avaliacao=" in t.link
    token = re.search(r'name="avaliacao" value="([^"]+)"', previa).group(1)
    assert "serão reabertas" in previa and "Ficam suspensas" in previa
    reabertas = previa.split('id="t-reabertas"')[1].split("</ul>")[0]
    assert "PRG-0004" in reabertas and "PRG-0005" in reabertas and "PRG-0006" not in reabertas
    assert "0 requisito(s) voltam a rascunho. Fica tudo" in previa, "sem requisitos, sem as outras cláusulas"
    assert ws.ler_pergunta("PRG-0004").status is StatusPergunta.RESPONDIDA, "a prévia não grava"

    nav.entrar("ana")
    outro = nav.post(f"{base}/perguntas/PRG-0002/alterar/confirmar", {"avaliacao": token})
    assert outro.status_code == 403
    nav.entrar("bruno")
    r = nav.post(f"{base}/perguntas/PRG-0002/alterar/confirmar", {"avaliacao": token}, follow_redirects=False)
    t, painel = concluir(nav, app, r)
    assert t.link.endswith("/arvore?no=PRG-0002#painel") and 'aria-selected="true"' in painel
    assert t.mensagem.startswith("Resposta de PRG-0002 alterada")
    assert "Reabertas: PRG-0004, PRG-0005" in t.mensagem and "Suspensas: PRG-0006" in t.mensagem
    assert ws.ler_pergunta("PRG-0006").status is StatusPergunta.SUSPENSA
    assert ws.ler_pergunta("PRG-0002").historico[0].motivo == "alterada pelo usuário: Mudou o escopo."
    vencido = nav.post(f"{base}/perguntas/PRG-0002/alterar/confirmar", {"avaliacao": token})
    assert vencido.status_code == 409 and "Avaliação vencida" in vencido.text

    q = nav.get(f"{base}/questionamento").text
    assert "Reaberta pela alteração de" in q and "Suspensas" in q and "1 suspensa(s)" in q
    anteriores = nav.get(f"{base}/questionamento?aba=anteriores").text
    assert "Rodada 1" in anteriores and f'href="{base}/perguntas/PRG-0002/alterar">alterar' in anteriores
    assert "Antes da rodada 1: fatos resolvidos pelas fontes" in anteriores, (
        "o fato da fonte também é alterável"
    )
    assert f'href="{base}/perguntas/PRG-0001/alterar">alterar' in anteriores


def test_previa_separa_os_requisitos_pelo_momento_em_que_voltam_a_rascunho(nav: Navegador, app):
    _projeto, base, ws = _questionamento(nav, app)
    nav.entrar("bruno")
    _responder_tudo(nav, app, base)
    with ajuste(ws, ANA, "teste: requisitos aprovados") as w:
        p2, p4 = w.ler_pergunta("PRG-0002"), w.ler_pergunta("PRG-0004")
        livres = [r for r in w.listar_requisitos() if r.id not in p2.afeta]
        certo, possivel_e_depois, *outros = livres[:7]
        so_possiveis, so_depois = outros[:2], outros[2:]
        decisoes = {
            certo.id: [p2.decisao_id, p4.decisao_id],
            possivel_e_depois.id: [p4.decisao_id],
            **{r.id: [] for r in so_possiveis},
            **{r.id: [p4.decisao_id] for r in so_depois},
        }
        afeta = [certo.id, possivel_e_depois.id, *(r.id for r in so_possiveis)]
        w.salvar_pergunta(p2.model_copy(update={"afeta": [*p2.afeta, *afeta]}))
        for r in livres[:7]:
            w.salvar_requisito(
                r.model_copy(update={"status": StatusRequisito.APROVADO, "decisoes": decisoes[r.id]})
            )

    r = nav.post(
        f"{base}/perguntas/PRG-0002/alterar/avaliar",
        {"escolha-PRG-0002": "outra", "texto-PRG-0002": "Só os regulatórios.", "motivo": "Mudou o escopo."},
        follow_redirects=False,
    )
    _, previa = concluir(nav, app, r)

    def secao(rotulo: str) -> str:
        return previa.split(f'id="t-{rotulo}"')[1].split("</div>")[0]

    def requisitos(rotulo: str) -> list[str]:
        return sorted(re.findall(r'/requisitos/([A-Z]+-\d{4})"', secao(f"revisar-{rotulo}")))

    assert requisitos("certos") == [certo.id]
    assert requisitos("possiveis") == sorted([possivel_e_depois.id, *(r.id for r in so_possiveis)])
    assert requisitos("reabertas") == sorted([possivel_e_depois.id, *(r.id for r in so_depois)])
    assert re.search(r"Perdem a aprovação</span>.*?kpi-valor\">(\d+)<", previa, re.DOTALL).group(1) == "1"
    assert "PRG-0004" in secao("reabertas")
    sugeridas = [p.id for p in ws.listar_perguntas() if p.rnf_sugerido]
    assert len(sugeridas) == 2 and all(s in secao("reabertas") for s in sugeridas), "dependem de todas"
    dialogo = re.search(r'data-confirmar="([^"]*)"', previa).group(1)
    assert (
        "4 pergunta(s) voltam para a área e 1 requisito(s) voltam a rascunho;"
        " outros 3 voltam se a incorporação os mudar;"
        " 4 voltam se a pergunta reaberta que cada um cita for respondida de novo."
    ) in dialogo
    assert "validação" not in previa
    assert "na confirmação" in secao("revisar-certos")
    assert "Na confirmação, perdem a aprovação se a incorporação" in secao("revisar-possiveis")
    assert "voltam a rascunho se ela for respondida de novo" in secao("revisar-reabertas")
    assert "PRG-0006" in secao("suspensas")
    assert (
        "Requisitos aprovados que citam a decisão de uma suspensa voltam a rascunho se ela for reaberta"
        " e respondida de novo." in secao("suspensas")
    )


def test_alterar_depois_de_aceita_pela_web(nav: Navegador, app):
    projeto, base, ws = _questionamento(nav, app)
    nav.entrar("bruno")
    _responder_tudo(nav, app, base)
    rejeitar_conflitos(app.state.estudio, ANA, projeto, base.rsplit("/", 1)[1])
    assert nav.post(f"{base}/confirmar").status_code == 200
    with ajuste(ws, ANA, "teste: aceita") as w:
        e = w.ler_entrevista(base.rsplit("/", 1)[1])
        w.salvar_entrevista(e.model_copy(update={"status": StatusEntrevista.ACEITA}))

    anteriores = nav.get(f"{base}/questionamento?aba=anteriores").text
    assert "alterar</a>" in anteriores, "rodadas anteriores continuam alteráveis depois do aceite"
    r = nav.post(
        f"{base}/perguntas/PRG-0005/alterar/avaliar",
        {"escolha-PRG-0005": "outra", "texto-PRG-0005": "Fica para a segunda entrega.", "motivo": "Prazo."},
        follow_redirects=False,
    )
    _, previa = concluir(nav, app, r)
    token = re.search(r'name="avaliacao" value="([^"]+)"', previa).group(1)
    reabertas = previa.split('id="t-reabertas"')[1].split("</div>")[0]
    sugeridas = {p.id for p in ws.listar_perguntas() if p.rnf_sugerido}
    assert set(re.findall(r"PRG-\d{4}", reabertas)) - {"PRG-0005"} == sugeridas, (
        "só as de RNF sugerido dependem da PRG-0005"
    )
    r = nav.post(f"{base}/perguntas/PRG-0005/alterar/confirmar", {"avaliacao": token}, follow_redirects=False)
    concluir(nav, app, r)
    assert ws.ler_entrevista(base.rsplit("/", 1)[1]).status is StatusEntrevista.EM_QUESTIONAMENTO


def test_aprovador_nao_altera_nem_rascunha(nav: Navegador, app):
    _projeto, base, ws = _questionamento(nav, app)
    nav.entrar("carla")
    assert nav.post(f"{base}/perguntas/PRG-0002/rascunho", {"texto": "sem papel"}).status_code == 403
    nav.entrar("bruno")
    _responder_tudo(nav, app, base)
    nav.entrar("carla")
    assert "Alterar esta resposta" not in nav.get(f"{base}/arvore?no=PRG-0002").text
    r = nav.post(
        f"{base}/perguntas/PRG-0002/alterar/avaliar", {"escolha-PRG-0002": "1", "motivo": "Sem papel."}
    )
    assert r.status_code == 409 and ws.ler_pergunta("PRG-0002").historico == []


def test_rascunho_por_fetch_retomado_por_outro_login(nav: Navegador, app):
    projeto, base, ws = _questionamento(nav, app)
    nav.entrar("bruno")
    pagina = nav.get(f"{base}/questionamento").text
    assert "data-rascunhos" in pagina and '<script src="/static/js/rascunho.js"></script>' in pagina
    pid = re.search(r'data-rascunho="[^"]+/perguntas/(PRG-\d{4})/rascunho"', pagina).group(1)
    url = f"{base}/perguntas/{pid}/rascunho"

    sem_csrf = nav.c.post(url, data={"texto": "sem token"})
    assert sem_csrf.status_code == 403
    r = nav.c.post(url, data={"texto": "Prazo de 3 dias"}, headers={"X-CSRF-Token": nav.token})
    assert r.status_code == 200 and r.json() == {"gravado": True, "espera_s": 0}
    r = nav.c.post(url, data={"texto": "Prazo de 3 dias úteis"}, headers={"X-CSRF-Token": nav.token})
    assert r.json()["gravado"] is False and r.json()["espera_s"] > 0
    beacon = nav.post(url, {"texto": "Prazo de 3 dias úteis", "forcar": "1"})
    assert beacon.json()["gravado"] is True
    assert ws.ler_pergunta(pid).rascunho == "Prazo de 3 dias úteis"

    inicio = nav.get("/projetos").text
    assert "Continuar de onde parou" in inicio and "Seu último rascunho" in inicio and pid in inicio
    assert re.search(r"\d+ de \d+ respondidas · 0 suspensa\(s\) · 1 com rascunho", inicio)

    nav.entrar("ana")
    pagina = nav.get(f"{base}/questionamento").text
    assert ">Prazo de 3 dias úteis</textarea>" in pagina
    assert f'id="{pid}-outra" name="escolha-{pid}" value="outra" data-texto="{pid}-texto" checked' in pagina
    assert "Rascunho de bruno salvo em" in pagina and "com rascunho" in pagina
    projeto_pagina = nav.get(f"/projetos/{projeto}").text
    assert "Continuar de onde parou" in projeto_pagina and "Seu último rascunho" not in projeto_pagina


def test_arvore_pura_usa_o_primeiro_pai_e_agrupa_por_rodada():
    agora = datetime(2026, 11, 29, tzinfo=UTC)

    def p(pid, deps=(), rodada=1, status="respondida"):
        return Pergunta(
            id=pid,
            entrevista_id="ENT-0001",
            titulo=f"{pid}?",
            corpo=".",
            recomendacao="Sim.",
            natureza="decisao",
            depende_de=list(deps),
            rodada=rodada,
            status=status,
            resposta=None if status == "aberta" else "r",
            respondida_por=None if status == "aberta" else "bruno",
            respondida_em=None if status == "aberta" else agora,
        )

    grupos = arvore(
        [
            p("PRG-0001"),
            p("PRG-0002", ["PRG-0001"], 2, "aberta"),
            p("PRG-0003", ["PRG-0002", "PRG-0001"], 3, "suspensa"),
            p("PRG-0004", rodada=2),
            p("PRG-0005", ["PRG-0001"], status="descartada"),
        ]
    )
    assert [(g.rodada, [n.pergunta.id for n in g.nos]) for g in grupos] == [
        (1, ["PRG-0001"]),
        (2, ["PRG-0004"]),
    ]
    (filho,) = grupos[0].nos[0].filhos
    (neto,) = filho.filhos
    assert (neto.pergunta.id, neto.outros_pais, neto.aguarda) == ("PRG-0003", ["PRG-0001"], ["PRG-0002"])
