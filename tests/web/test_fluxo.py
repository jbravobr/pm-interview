"""Fluxo completo pela web, com os três samples numa entrevista, LLM fake e conectores fake."""

from __future__ import annotations

import re
import subprocess
from html import unescape

from core.apoio_auditoria import ajuste
from core.conftest import rejeitar_conflitos
from fastapi.testclient import TestClient

from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import StatusEntrevista, StatusRequisito
from estudio.llm import ConfiguracaoLLM
from estudio.pipeline.questionamento import ConflitoAberto
from estudio.servicos import Arquivo
from estudio.tarefas import Tarefa
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb, usuarios_dev

from .conftest import SAMPLES, Navegador

ARQUIVOS = ["a-capital-giro-pj.txt", "b-contestacao-cartao-pf.vtt", "c-suitability-crm-pf.txt"]


def concluir(nav: Navegador, app, r) -> tuple[Tarefa, str]:
    assert r.status_code == 303, r.text
    url = r.headers["location"]
    assert url.startswith("/tarefas/"), url
    t = app.state.tarefas.aguardar(url.rsplit("/", 1)[1], 30)
    assert t.estado.value == "concluida", t.falha
    assert "Ver o resultado" in nav.get(url).text
    pagina = nav.get(t.link)
    assert pagina.status_code == 200, pagina.text
    return t, pagina.text


def _botao(html: str, texto: str) -> str:
    m = re.search(rf"(<button[^>]*>)(?:(?!</?button).)*?{texto}</button>", html, re.DOTALL)
    assert m, f"botão {texto!r} ausente"
    return m.group(1)


def _perguntas_abertas(html: str) -> list[tuple[str, list[str]]]:
    """(pergunta, valores de escolha) de cada pergunta aberta no formulário da rodada."""
    ids = re.findall(r'name="escolha-(PRG-\d{4})" value="sim"', html)
    return [(pid, re.findall(rf'name="escolha-{pid}" value="([^"]+)"', html)) for pid in ids]


def _criar_ate_analisada(nav: Navegador, app) -> tuple[str, str]:
    nav.entrar("ana")
    r = nav.post(
        "/projetos",
        {
            "nome": "Atendimento Integrado",
            "descricao": "Três áreas.",
            "segmento": "AMBOS",
            "produtos": "capital de giro, cartão de crédito",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    projeto = r.headers["location"].rsplit("/", 1)[1]
    r = nav.post(
        f"/projetos/{projeto}/entrevistas",
        {
            "titulo": "Rodada com três áreas",
            "area": "Crédito PJ, Cartões PF e Investimentos PF",
            "entrevistados": "Fábio (Crédito), Camila (Cartões)",
            "produto": "capital de giro",
            "segmento": "AMBOS",
            "data": "2026-11-20",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    entrevista = r.headers["location"].rsplit("/", 1)[1]
    assert entrevista == "ENT-0001"

    pagina = nav.get(f"/projetos/{projeto}/entrevistas/{entrevista}").text
    assert 'type="file" multiple' in pagina and 'accept=".docx,.md,.txt,.vtt"' in pagina
    arquivos = [("arquivos", (n, (SAMPLES / n).read_bytes(), "text/plain")) for n in ARQUIVOS]
    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/transcricoes", files=arquivos)
    assert r.status_code == 200 and "3 transcrição(ões) carregada(s): TRN-0001, TRN-0002, TRN-0003" in r.text
    assert "836.159.274-19" not in r.text and "investidor.teste@exemplo.com.br" not in r.text
    assert 'id="TRN-0002-6"' in r.text, "segmento com âncora"

    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/analisar", follow_redirects=False)
    t, pagina = concluir(nav, app, r)
    assert t.titulo == f"Análise de {entrevista}" and t.mensagem.startswith("Análise concluída")
    assert t.link == f"/projetos/{projeto}/entrevistas/{entrevista}#relatorio"
    assert "Relatório da análise" in pagina and "Candidatos a conflito" in pagina
    return projeto, entrevista


def test_fluxo_completo_ate_publicar(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav, app)
    base = f"/projetos/{projeto}/entrevistas/{ent}"
    estudio = app.state.estudio
    ws = estudio.workspace(projeto)

    t, pagina = concluir(nav, app, nav.post(f"{base}/questionamento/iniciar", follow_redirects=False))
    assert t.mensagem.startswith("Rodada 1 aberta") and "Rodada 1" in pagina
    assert "Fatos resolvidos pelas fontes" in pagina
    assert f'href="/projetos/{projeto}/perguntas/PRG-' in pagina.split('id="t-confirmar"', 1)[1], (
        "bloqueio leva à pergunta"
    )
    tela = nav.get(f"{base}/confirmar").text
    assert "disabled" in _botao(tela, "Confirmar entendimento compartilhado")
    exportado = nav.get(f"{base}/questionamento/rodadas/1")
    assert exportado.status_code == 200 and exportado.headers["content-type"].startswith("text/markdown")
    assert "attachment" in exportado.headers["content-disposition"] and "## Como responder" in exportado.text

    nav.entrar("bruno")
    pagina = nav.get(f"{base}/questionamento").text
    rodadas = 0
    while abertas := _perguntas_abertas(pagina):
        rodadas += 1
        assert rodadas < 10, "o questionamento não converge"
        respostas = {}
        for k, (pid, escolhas) in enumerate(abertas):
            if k == 1 and "1" in escolhas:
                respostas[f"escolha-{pid}"] = "1"
            elif k == 2:
                respostas[f"escolha-{pid}"] = "outra"
                respostas[f"texto-{pid}"] = "Prazo de 5 dias úteis, conforme a área."
            else:
                respostas[f"escolha-{pid}"] = "sim"
        r = nav.post(f"{base}/questionamento/responder", respostas, follow_redirects=False)
        t, pagina = concluir(nav, app, r)
        assert "resposta(s) registrada(s) como decisão" in t.mensagem
        assert t.titulo == f"Respostas da rodada {rodadas} de {ent}"
    assert rodadas >= 1
    assert "Fronteira vazia" in pagina
    lacunas = pagina.split('id="t-lacunas"', 1)[1].split("</section>", 1)[0]
    tecnica = next(p for p in ws.listar_perguntas(ent) if p.natureza.value == "tecnica")
    assert tecnica.id in lacunas and tecnica.recomendacao in unescape(lacunas), (
        "a lacuna técnica fica à vista"
    )
    tela = nav.get(f"{base}/confirmar").text
    assert "disabled" in _botao(tela, "Confirmar entendimento compartilhado"), "os samples têm conflitos"
    while conflito := next(
        (b for b in estudio.bloqueios(ws, ws.ler_entrevista(ent)) if isinstance(b, ConflitoAberto)), None
    ):
        assert f'href="/projetos/{projeto}/requisitos/{conflito.com}"' in pagina
        r = nav.post(f"/projetos/{projeto}/requisitos/{conflito.com}/transicoes", {"evento": "rejeitar"})
        assert r.status_code == 200 and f"{conflito.com} agora está rejeitado" in r.text
        pagina = nav.get(f"{base}/questionamento").text
    assert f'href="{base}/confirmar">' in pagina and "Revisar o desfecho e confirmar" in pagina
    tela = nav.get(f"{base}/confirmar").text
    assert "disabled" not in _botao(tela, "Confirmar entendimento compartilhado")
    assert (
        f"Desfecho da entrevista {ent}" in tela
        and "Confirmar o entendimento compartilhado é concordar" in tela
    )
    assert tela.index("Desfecho da entrevista") < tela.index(f'action="{base}/confirmar"'), (
        "desfecho antes do botão"
    )
    decisoes = ws.listar_decisoes()
    assert decisoes and all(d.decidido_por == "bruno" for d in decisoes)
    assert any(d.decisao == "Prazo de 5 dias úteis, conforme a área." for d in decisoes)
    fatos = [p for p in ws.listar_perguntas(ent) if p.evidencia]
    for p in fatos:
        assert unescape(p.evidencia) in unescape(pagina)
    if fatos:
        href = re.search(r'href="(/projetos/[^"]+/evidencias\?url=[^"]+)"', pagina).group(1)
        assert nav.get(unescape(href)).status_code == 200

    r = nav.post(f"{base}/confirmar")
    assert r.status_code == 200 and "Entendimento compartilhado confirmado" in r.text
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    assert ws.ler_desfecho(ent) == estudio.desfecho(ws, ws.ler_entrevista(ent))

    assert f'action="{base}/aceitar"' not in r.text, "a área não aceita"
    rid = next(r.id for r in ws.listar_requisitos() if r.decisoes)
    url = f"/projetos/{projeto}/requisitos/{rid}"
    pagina = nav.get(url).text
    assert ">Rejeitar</button>" not in pagina and "Aprovar" not in pagina
    assert "o desfecho confirmado não muda até o aceite" in pagina
    r = nav.post(f"{url}/transicoes", {"evento": "rejeitar"})
    assert r.status_code == 409 and "o desfecho confirmado não muda até o aceite" in r.text
    r = nav.post(f"{url}/transicoes", {"evento": "validar"})
    assert r.status_code == 409 and "Ação não permitida agora" in r.text and "Traceback" not in r.text
    nav.entrar("carla")
    r = nav.post(f"{url}/transicoes", {"evento": "aprovar"})
    assert r.status_code == 409 and "aceite da entrevista" in r.text
    assert "Publicar exige o papel de aprovador e a entrevista aceita" in nav.get(f"{base}/publicar").text
    pagina = nav.get(base).text
    assert f'href="{base}/aceitar"' in pagina and "quem participou" not in pagina
    tela = nav.get(f"{base}/aceitar").text
    assert "disabled" not in _botao(tela, "Aceitar entrevista") and f'action="{base}/devolver"' in tela
    assert f"Desfecho da entrevista {ent}" in tela and f"entrevistas/{ent}/desfecho.md" in tela
    aprovados = [
        q.id
        for q in estudio.requisitos_da_entrevista(ws, ws.ler_entrevista(ent))
        if q.status is StatusRequisito.RASCUNHO
    ]
    outra = estudio.criar_entrevista(
        usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"],
        projeto,
        titulo="Ainda sem aceite",
        area="Cartões PF",
        entrevistados=["Camila"],
        produto="cartão de crédito",
        segmento="PF",
        data="2026-11-21",
    )
    r = nav.post(f"{base}/aceitar", follow_redirects=False)
    t, tela = concluir(nav, app, r)
    assert t.titulo == f"Aceite de {ent}" and t.link == f"{base}/aceitar"
    assert t.mensagem.startswith(f"Entrevista aceita: {len(aprovados)} requisito(s) aprovado(s)")
    assert [e.chave for e in t.etapas] == [
        "aceite_processos",
        "aceite_sequencias",
        "aceite_workflows",
        "aceite_jornadas",
        "gravar",
    ]
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ACEITA
    aceite = ws.ler_aceite(ent)
    assert aceite.tag == "aceite/ENT-0001" == t.resultado["tag"] and "<code>aceite/ENT-0001</code>" in tela
    assert "o projeto não tem repositório remoto configurado" in tela and "Reenviar" not in tela
    marcado = subprocess.run(
        ["git", "-C", str(ws.dir), "rev-parse", "aceite/ENT-0001^{commit}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert marcado.stdout.strip() == ws.head()
    pastas = {"PRC": "processos", "SEQ": "sequencias", "WFL": "workflows", "JOR": "jornadas"}
    na_tag = set(ws.arquivos(aceite.tag))
    for did in aceite.diagramas:
        assert f'href="/projetos/{projeto}/diagramas/{did}"' in tela
        assert {f"{pastas[did[:3]]}/{did}.{x}" for x in ("json", "md")} <= na_tag
    assert ws.ler_em(f"{pastas[aceite.diagramas[0][:3]]}/{aceite.diagramas[0]}.json", aceite.tag)
    agents = ws.ler_em("AGENTS.md", aceite.tag)
    pronto = agents.split("## Pronto para desenvolvimento", 1)[1].split("\n## ", 1)[0]
    assert f"### {ent} — " in pronto and outra.id not in pronto and "`aceite/ENT-0001`" in pronto
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO
    r = nav.post(f"{url}/transicoes", {"evento": "revisar"})
    assert r.status_code == 409 and "quando uma resposta o muda ou revoga a decisão que o sustenta" in r.text

    tela = nav.get(f"{base}/publicar").text
    assert f'/requisitos/{rid}">{rid}</a>' in tela and 'name="chave_rastreador" value="REQ"' in tela
    assert "Publicar é opcional" in tela and "vale sem publicar" in tela
    r = nav.post(f"{base}/publicar", {"chave_rastreador": "CRED"}, follow_redirects=False)
    t, pagina = concluir(nav, app, r)
    assert f"{len(aprovados)} requisito(s) publicado(s)" in t.mensagem and t.cancelavel is False
    publicado = ws.ler_requisito(rid)
    assert publicado.status is StatusRequisito.APROVADO
    assert publicado.publicacoes["wiki"] == f"memoria://wiki/{projeto}/requisitos/{rid}"
    assert publicado.publicacoes["rastreador"].startswith("memoria://rastreador/CRED/CRED-")
    assert publicado.publicacoes["rastreador"] in pagina and publicado.publicacoes["wiki"] in pagina
    assert ("CRED", f"req-{rid}") in estudio.conectores.rastreador.itens
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ACEITA
    assert "memoria://wiki/" in nav.get(url).text

    autores = [(c.autor, c.mensagem.split("(")[0]) for c in reversed(ws.historico())]
    assert autores[:5] == [
        ("Ana Souza", "projeto: cria Atendimento Integrado"),
        ("Ana Souza", "entrevista"),
        ("Ana Souza", "transcricoes"),
        ("Ana Souza", "analisar"),
        ("Ana Souza", "questionar"),
    ]
    assert autores[-2:] == [("Carla Aprovadora", "aceitar"), ("Carla Aprovadora", "publicar")]
    assert {a for a, _ in autores} == {"Ana Souza", "Bruno Lima", "Carla Aprovadora"}


def test_quem_participou_ve_o_motivo_e_nao_aceita(tmp_path):
    cfg = ConfiguracaoWeb(
        _env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="ana=area+aprovador,carla=aprovador"
    )
    app = criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    ana = usuarios_dev(cfg.usuarios_dev)["ana"]
    projeto = estudio.criar_projeto(ana, nome="Aceite", descricao="x", segmento="PJ", produtos=["giro"])
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Giro",
        area="Crédito PJ",
        entrevistados=["Fábio"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    )
    estudio.carregar_transcricoes(
        ana, projeto.id, ent.id, [Arquivo(ARQUIVOS[0], (SAMPLES / ARQUIVOS[0]).read_bytes())]
    )
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(ana, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas})
    rejeitar_conflitos(estudio, ana, projeto.id, ent.id)
    estudio.confirmar_entendimento(ana, projeto.id, ent.id)
    nav = Navegador(TestClient(app))
    base = f"/projetos/{projeto.id}/entrevistas/{ent.id}"

    nav.entrar("ana")
    pagina = nav.get(base).text
    assert "quem participou não pode aceitá-la" in pagina and f'href="{base}/aceitar"' not in pagina
    tela = nav.get(f"{base}/aceitar").text
    assert "quem participou não pode aceitá-la" in tela and f'action="{base}/aceitar"' not in tela
    r = nav.post(f"{base}/aceitar")
    assert r.status_code == 403 and "quem participou da entrevista não pode aceitá-la" in r.text
    assert (
        estudio.workspace(projeto.id).ler_entrevista(ent.id).status
        is StatusEntrevista.ENTENDIMENTO_CONFIRMADO
    )

    nav.entrar("carla")
    assert f'action="{base}/aceitar"' in nav.get(f"{base}/aceitar").text
    t, _ = concluir(nav, app, nav.post(f"{base}/aceitar", follow_redirects=False))
    assert t.mensagem.startswith("Entrevista aceita")


def test_aprovador_devolve_pela_tela_de_aceite_e_a_area_nao(tmp_path):
    cfg = ConfiguracaoWeb(
        _env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="ana=area,carla=aprovador"
    )
    app = criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    ana = usuarios_dev(cfg.usuarios_dev)["ana"]
    projeto = estudio.criar_projeto(ana, nome="Devolução", descricao="x", segmento="PJ", produtos=["giro"])
    ent = estudio.criar_entrevista(
        ana,
        projeto.id,
        titulo="Giro",
        area="Crédito PJ",
        entrevistados=["Fábio"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    )
    estudio.carregar_transcricoes(
        ana, projeto.id, ent.id, [Arquivo(ARQUIVOS[0], (SAMPLES / ARQUIVOS[0]).read_bytes())]
    )
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(ana, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas})
    rejeitar_conflitos(estudio, ana, projeto.id, ent.id)
    estudio.confirmar_entendimento(ana, projeto.id, ent.id)
    ws = estudio.workspace(projeto.id)
    nav = Navegador(TestClient(app))
    base = f"/projetos/{projeto.id}/entrevistas/{ent.id}"

    nav.entrar("ana")
    assert f'action="{base}/devolver"' not in nav.get(f"{base}/aceitar").text
    r = nav.post(f"{base}/devolver", {"motivo": "Quero rever."})
    assert r.status_code == 409 and "não podem disparar 'devolver'" in unescape(r.text)

    nav.entrar("carla")
    tela = nav.get(f"{base}/aceitar").text
    assert f'action="{base}/devolver"' in tela and 'name="afeta" value="RF-0001"' in tela
    assert 'name="afeta" value="RF-0009"' not in tela, "rejeitado não entra na lista"
    r = nav.post(f"{base}/devolver", {"motivo": "Detalhar o limite.", "afeta": ["RF-0001", "RF-0404"]})
    assert r.status_code == 400 and "fora da entrevista" in r.text
    assert nav.post(f"{base}/devolver", {"motivo": "   "}).status_code == 400

    r = nav.post(
        f"{base}/devolver", {"motivo": "Detalhar o limite.", "afeta": ["RF-0001"]}, follow_redirects=False
    )

    assert (r.status_code, r.headers["location"]) == (303, base)
    assert "Entrevista devolvida à área" in nav.get(base).text
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.EM_QUESTIONAMENTO
    (aberta,) = [
        p for p in ws.listar_perguntas(ent.id) if p.status.value == "aberta" and p.natureza.value != "tecnica"
    ]
    assert aberta.titulo == "Devolução da engenharia: Detalhar o limite?" and aberta.afeta == ["RF-0001"]
    assert "Entrevista devolvida à área" in nav.get(f"/projetos/{projeto.id}/auditoria").text


def test_aprovador_ve_aviso_de_requisito_sem_dona_e_o_aceite_nao_o_aprova(tmp_path):
    cfg = ConfiguracaoWeb(
        _env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="ana=area,carla=aprovador"
    )
    app = criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
    )
    estudio = app.state.estudio
    ana = usuarios_dev(cfg.usuarios_dev)["ana"]
    projeto = estudio.criar_projeto(ana, nome="Sem dona", descricao="x", segmento="PJ", produtos=["giro"])

    def entrevista(titulo):
        ent = estudio.criar_entrevista(
            ana,
            projeto.id,
            titulo=titulo,
            area="Crédito PJ",
            entrevistados=["Fábio"],
            produto="giro",
            segmento="PJ",
            data="2026-11-20",
        )
        conteudo = (SAMPLES / ARQUIVOS[0]).read_bytes()
        (trn,) = estudio.carregar_transcricoes(ana, projeto.id, ent.id, [Arquivo(ARQUIVOS[0], conteudo)])
        return ent, trn

    ent, _ = entrevista("Giro")
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(ana, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas})
    _, da_outra = entrevista("Outra")
    ws = estudio.workspace(projeto.id)
    r = ws.listar_requisitos()[0]
    fonte = r.fontes[0].model_copy(update={"transcricao_id": da_outra.id})
    with ajuste(ws, ana, "teste: fonte também na outra entrevista") as w:
        w.salvar_requisito(r.model_copy(update={"fontes": [*r.fontes, fonte]}))
    rejeitar_conflitos(estudio, ana, projeto.id, ent.id)
    estudio.confirmar_entendimento(ana, projeto.id, ent.id)
    nav = Navegador(TestClient(app))
    base = f"/projetos/{projeto.id}/entrevistas/{ent.id}"

    nav.entrar("ana")
    assert "sem entrevista dona" not in nav.get(base).text, "o aviso é para quem aceita"
    nav.entrar("carla")
    pagina = nav.get(base).text
    assert "1 requisito(s) em rascunho sem entrevista dona" in pagina
    assert f'href="/projetos/{projeto.id}/requisitos/{r.id}">{r.id}</a>' in pagina
    t, _ = concluir(nav, app, nav.post(f"{base}/aceitar", follow_redirects=False))
    assert t.mensagem.startswith("Entrevista aceita")
    assert ws.ler_requisito(r.id).status is StatusRequisito.RASCUNHO


def test_telas_de_leitura(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav, app)
    ws = app.state.estudio.workspace(projeto)

    visao = nav.get(f"/projetos/{projeto}").text
    for secao in ("Entrevistas", "Requisitos", "Diagramas", "Glossário", "Decisões", "Histórico recente"):
        assert f">{secao}</h2>" in visao

    lista = nav.get(f"/projetos/{projeto}/requisitos").text
    total = len(ws.listar_requisitos())
    assert f"{total} de {total} requisitos" in lista
    rnf = [r for r in ws.listar_requisitos() if r.tipo.value == "nao_funcional"]
    filtrada = nav.get(
        f"/projetos/{projeto}/requisitos", params={"tipo": "nao_funcional", "segmento": "AMBOS"}
    ).text
    assert f"{len(rnf)} de {total} requisitos" in filtrada
    assert nav.get(f"/projetos/{projeto}/requisitos", params={"tipo": "inventado"}).status_code == 400

    secao_rnf = nav.get(f"/projetos/{projeto}/requisitos/nao-funcionais").text
    assert "Requisitos não funcionais" in secao_rnf and "Métrica" in secao_rnf
    assert '<li class="cartao cartao-rnf' in secao_rnf
    for r in rnf:
        assert f'href="/projetos/{projeto}/requisitos/{r.id}"' in secao_rnf

    r = ws.listar_requisitos()[0]
    detalhe = nav.get(f"/projetos/{projeto}/requisitos/{r.id}").text
    f = r.fontes[0]
    assert f'href="/projetos/{projeto}/entrevistas/{ent}#{f.transcricao_id}-{f.segmento}"' in detalhe
    assert "Critérios de aceite" in detalhe and "Dado" in detalhe
    entrevista = nav.get(f"/projetos/{projeto}/entrevistas/{ent}").text
    assert f'id="{f.transcricao_id}-{f.segmento}"' in entrevista

    for d in ws.listar_diagramas():
        tela = nav.get(f"/projetos/{projeto}/diagramas/{d.id}")
        assert tela.status_code == 200 and "Explicação numerada" in tela.text
        assert (
            'data-notacao="bpmn"' in tela.text
            if d.id.startswith("PRC")
            else 'data-notacao="mmd"' in tela.text
        )
        fonte = nav.get(f"/projetos/{projeto}/diagramas/{d.id}/fonte")
        assert fonte.status_code == 200 and "attachment" not in fonte.headers.get("content-disposition", "")
        baixada = nav.get(f"/projetos/{projeto}/diagramas/{d.id}/fonte", params={"baixar": "true"})
        extensao = "bpmn" if d.id.startswith("PRC") else "mmd"
        assert f'filename="{d.id}.{extensao}"' in baixada.headers["content-disposition"]

    commits = ws.historico()
    hist = nav.get(f"/projetos/{projeto}/historico").text
    assert all(c.mensagem.split(":")[0] in unescape(hist) for c in commits)
    commit = nav.get(f"/projetos/{projeto}/historico/{commits[0].sha}").text
    assert "Arquivos alterados" in commit and "AGENTS.md" in commit
    antigo = nav.get(
        f"/projetos/{projeto}/arquivo", params={"caminho": "AGENTS.md", "rev": commits[-1].sha}
    ).text
    assert "AGENTS.md — Atendimento Integrado" in unescape(antigo)
    diff = nav.get(
        f"/projetos/{projeto}/arquivo", params={"caminho": "AGENTS.md", "rev": commits[0].sha, "diff": "true"}
    ).text
    assert 'class="diff-add"' in diff
