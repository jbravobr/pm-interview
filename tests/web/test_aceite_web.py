"""Tela de aceite: o desfecho divergente bloqueia, o resultado mostra a tag e o envio ao remoto pode ser refeito."""

from __future__ import annotations

import re
import subprocess
from html import unescape

from core.conftest import rejeitar_conflitos
from fastapi.testclient import TestClient
from pydantic import SecretStr

from estudio.config.repositorio import TrocarCredencial
from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import (
    CategoriaRNF,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    Usuario,
)
from estudio.llm import ConfiguracaoLLM
from estudio.pipeline.desfecho import sha256
from estudio.pipeline.questionamento import fronteira
from estudio.servicos import Arquivo
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb, usuarios_dev

from .conftest import SAMPLES, Navegador
from .test_fluxo import concluir

ARQUIVO = "a-capital-giro-pj.txt"


def _pronta(dados):
    """App com a entrevista ENT-0001 respondida, pronta para concluir, e `carla` logada."""
    cfg = ConfiguracaoWeb(
        _env_file=None, dados=dados, modo_dev=True, usuarios_dev="ana=Ana Souza,carla=Carla Dias"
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
        ana, projeto.id, ent.id, [Arquivo(ARQUIVO, (SAMPLES / ARQUIVO).read_bytes())]
    )
    estudio.analisar_entrevista(ana, projeto.id, ent.id)
    rodada = estudio.iniciar_questionamento(ana, projeto.id, ent.id)
    while rodada:
        rodada = estudio.responder_perguntas(ana, projeto.id, ent.id, {p.id: "sim" for p in rodada.perguntas})
    rejeitar_conflitos(estudio, ana, projeto.id, ent.id)
    nav = Navegador(TestClient(app))
    nav.entrar("carla")
    return app, ana, estudio.workspace(projeto.id), nav, f"/projetos/{projeto.id}/entrevistas/{ent.id}"


def test_envio_que_falhou_aparece_na_tela_e_o_reenvio_completa(tmp_path):
    app, _, ws, nav, base = _pronta(tmp_path / "dados")
    remoto = tmp_path / "remoto.git"
    subprocess.run(["git", "-C", str(ws.dir), "remote", "add", "origin", str(remoto)], check=True)

    r = nav.post(f"{base}/aceitar", follow_redirects=False)

    url = r.headers["location"]
    t = app.state.tarefas.aguardar(url.rsplit("/", 1)[1], 30)
    assert t.estado.value == "concluida" and t.resultado["ok"] is False and t.resultado["envio"] == "falhou"
    assert "Entrega gravada; envio ao repositório remoto falhou: git push falhou" in t.mensagem
    assert "Tentar o envio de novo" in nav.get(url).text
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.ACEITA
    tela = unescape(nav.get(t.link).text)
    assert "Entrega gravada; envio ao repositório remoto falhou: git push falhou" in tela
    assert f'action="{base}/enviar"' in tela and "Reenviar ao repositório remoto" in tela

    subprocess.run(["git", "init", "-q", "--bare", str(remoto)], check=True)
    t, tela = concluir(nav, app, nav.post(f"{base}/enviar", follow_redirects=False))

    assert t.cancelavel is False and t.mensagem == "Repositório e tag enviados ao repositório remoto."
    assert (
        "Repositório e tag enviados ao repositório remoto" in tela and f'action="{base}/enviar"' not in tela
    )
    na_tag = subprocess.run(
        ["git", "-C", str(remoto), "rev-parse", "aceite/ENT-0001^{commit}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert na_tag.stdout.strip() == ws.head()
    auditoria = nav.get(f"/projetos/{ws.slug}/auditoria").text
    assert "Envio ao repositório remoto" in auditoria and "Falhou: git push falhou" in unescape(auditoria)


def _sha_da_tela(html: str) -> str:
    return re.search(r'name="desfecho" value="([0-9a-f]{64})"', html).group(1)


def test_aceitar_com_o_desfecho_de_uma_tela_velha_e_recusado(tmp_path):
    app, ana, ws, nav, base = _pronta(tmp_path)
    estudio = app.state.estudio
    visto = _sha_da_tela(nav.get(f"{base}/aceitar").text)
    assert visto == sha256(estudio.desfecho(ws, ws.ler_entrevista("ENT-0001")))
    rid = next(r.id for r in ws.listar_requisitos() if r.status is StatusRequisito.RASCUNHO)
    estudio.transicionar_requisito(ana, ws.slug, rid, "rejeitar")

    r = nav.post(f"{base}/aceitar", {"desfecho": visto}, follow_redirects=False)

    assert r.status_code == 409 and "O desfecho mudou desde que a tela foi aberta" in r.text
    assert app.state.tarefas.ativa(ws.slug) is None, "recusado antes de virar tarefa e de chamar o modelo"
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.EM_QUESTIONAMENTO


def test_push_no_aceite_desligado_diz_que_fica_local_e_mantem_o_botao_de_enviar(tmp_path):
    app, _, _, nav, base = _pronta(tmp_path / "dados")
    admin = Usuario(login="admin", nome="Administração")
    app.state.estudio.configuracao.salvar_repositorio(
        admin,
        provedor="generico",
        modelo_url="http://127.0.0.1:9/{projeto}.git",
        credencial=TrocarCredencial(SecretStr("x")),
        push_no_aceite=False,
    )
    assert "O envio automático está desligado" in unescape(nav.get(f"{base}/aceitar").text)

    t, _ = concluir(nav, app, nav.post(f"{base}/aceitar", follow_redirects=False))

    assert t.resultado["envio"] == "pendente" and "O envio automático está desligado" in t.mensagem
    tela = unescape(nav.get(f"{base}/aceitar").text)
    assert "O envio automático está desligado" in tela
    assert f'action="{base}/enviar"' in tela and "Enviar ao repositório remoto" in tela


def test_reaceite_mostra_no_cartao_e_no_dialogo_a_tag_que_vai_ser_criada(tmp_path):
    _, _, ws, nav, base = _pronta(tmp_path)
    assert "<code>aceite/ENT-0001</code>" in nav.get(f"{base}/aceitar").text
    subprocess.run(["git", "-C", str(ws.dir), "tag", "aceite/ENT-0001"], check=True)

    tela = nav.get(f"{base}/aceitar").text

    assert "<code>aceite/ENT-0001-2</code>" in tela and "a tag aceite/ENT-0001-2 marca o commit" in tela
    assert "<code>aceite/ENT-0001</code>" not in tela


def _categoria_crua(monkeypatch) -> None:
    monkeypatch.setattr(CategoriaRNF, "nome", property(lambda c: c.value))


def test_aceita_com_a_categoria_crua_publica_e_reaceita_depois_da_cedilha(tmp_path, monkeypatch):
    _categoria_crua(monkeypatch)
    app, ana, ws, nav, base = _pronta(tmp_path)
    concluir(nav, app, nav.post(f"{base}/aceitar", follow_redirects=False))
    primeiro = ws.ler_aceite("ENT-0001")
    monkeypatch.undo()
    estudio = app.state.estudio
    assert "(seguranca)" in ws.ler_desfecho("ENT-0001")

    assert "O desfecho mudou" not in nav.get(f"{base}/aceitar").text
    t, _ = concluir(
        nav, app, nav.post(f"{base}/publicar", {"chave_rastreador": "CRED"}, follow_redirects=False)
    )
    assert "requisito(s) publicado(s)" in t.mensagem
    wiki = "\n".join(p.markdown for p in estudio.conectores.wiki.paginas.values())
    assert "(segurança)" in wiki and "(seguranca)" not in wiki

    p = next(
        q
        for q in ws.listar_perguntas("ENT-0001")
        if q.status is StatusPergunta.RESPONDIDA and len(q.opcoes) >= 2 and not q.rnf_sugerido
    )
    estudio.alterar_resposta(ana, ws.slug, p.id, "2", "A área mudou de ideia.")
    while abertas := fronteira(ws.listar_perguntas("ENT-0001")):
        estudio.responder_perguntas(ana, ws.slug, "ENT-0001", {q.id: "sim" for q in abertas})
    rejeitar_conflitos(estudio, ana, ws.slug, "ENT-0001")
    tela = nav.get(f"{base}/aceitar").text
    assert "O desfecho mudou" not in tela and f'action="{base}/aceitar"' in tela
    concluir(nav, app, nav.post(f"{base}/aceitar", {"desfecho": _sha_da_tela(tela)}, follow_redirects=False))

    segundo = ws.ler_aceite("ENT-0001")
    assert (primeiro.tag, segundo.tag) == ("aceite/ENT-0001", "aceite/ENT-0001-2")
    assert "(segurança)" in ws.ler_desfecho("ENT-0001")
