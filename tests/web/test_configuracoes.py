"""Telas de Configurações: só admin, desenhadas pelos metadados, segredo mascarado, teste de LLM em segundo plano,
remontagem do Estúdio a cada mudança e erro de validação devolvido na própria tela com o campo destacado."""

from __future__ import annotations

import os
import re

import httpx
import pytest

from estudio.config import DESCRITORES_CONEXAO, DESCRITORES_LLM, Campo, ConfiguracaoStore, Descritor
from estudio.config import store as modulo_store
from estudio.diagrams import renderizar
from estudio.domain.models import Usuario
from estudio.llm import LLMConfigurado, criar_llm
from estudio.llm.anthropic import AnthropicLLM
from estudio.servicos import Estudio
from estudio.tarefas import Resultado
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb

from .conftest import Navegador

SEGREDO = "sk-ant-SEGREDO-DE-TESTE-123"
ADMIN = Usuario(login="admin", nome="Administração")
TELAS = ["/configuracoes/llm", "/configuracoes/conexoes", "/configuracoes/custos"]
JIRA = {"url": "https://banco.atlassian.net", "email": "svc@banco.com.br", "implantacao": "cloud"}


@pytest.fixture(autouse=True)
def _sem_variaveis_estudio(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in list(os.environ):
        if nome.upper().startswith("ESTUDIO_"):
            monkeypatch.delenv(nome)


def _fabrica(cfg, precos):
    """Anthropic sem rede: o provedor recusa a chave e a ecoa na mensagem de erro, como um gateway faria."""
    if cfg.provedor != "anthropic":
        return criar_llm(cfg, precos)
    corpo = {"error": {"message": f"invalid x-api-key: {cfg.api_key.get_secret_value()}"}}
    transporte = httpx.MockTransport(lambda r: httpx.Response(401, json=corpo))
    llm = AnthropicLLM(cfg.modelo or "claude-opus-5-5", cfg.api_key, transport=transporte, tentativas=1)
    return LLMConfigurado(llm, {}, precos)


@pytest.fixture
def app(tmp_path):
    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=_fabrica)
    store.ativar_llm(ADMIN, "fake")  # o padrão depende de o Claude Code estar instalado na máquina
    estudio = Estudio(
        tmp_path,
        store.montar_llm(),
        renderizar,
        store.montar_conectores(),
        dominio="bancario",
        configuracao=store,
    )
    return criar_app(
        ConfiguracaoWeb(
            _env_file=None, dados=tmp_path, modo_dev=True, usuarios_dev="ana=Ana Souza,admin=Administração"
        ),
        estudio=estudio,
    )


@pytest.fixture
def admin(nav: Navegador) -> Navegador:
    nav.entrar("admin")
    return nav


def _store(app) -> ConfiguracaoStore:
    return app.state.estudio.configuracao


def _tag(html: str, id_: str) -> str:
    m = re.search(rf'<(?:input|select)\b[^>]*\bid="{re.escape(id_)}"[^>]*>', html)
    assert m, f"campo {id_} não está na página"
    return m.group(0)


def _testar_llm(admin: Navegador, app, tipo: str) -> dict:
    r = admin.post(f"/configuracoes/llm/{tipo}/testar", headers={"Accept": "application/json"})
    assert r.status_code == 202, r.text
    corpo = r.json()
    app.state.tarefas.aguardar(corpo["tarefa"], 5)
    return corpo


# ---------- acesso ----------

GETS = [
    "/configuracoes",
    *TELAS,
    "/configuracoes/llm/testes/" + "0" * 32,
]
POSTS = [
    ("/configuracoes/llm/fake/ativar", {}),
    ("/configuracoes/llm/anthropic", {"modelo": "x", "api_key": SEGREDO}),
    ("/configuracoes/llm/fake/testar", {}),
    ("/configuracoes/conexoes/jira", {"habilitada": "sim", **JIRA}),
    ("/configuracoes/conexoes/fake/testar", {}),
    ("/configuracoes/publicacao", {"rastreador": "fake"}),
    ("/configuracoes/custos/taxa", {"usd_brl": "5,42"}),
    ("/configuracoes/custos/precos", {"modelo": "gpt-x", "entrada": "1"}),
    ("/configuracoes/custos/precos/padrao", {"modelo": "claude-opus-5-5"}),
]


def test_admin_ve_as_tres_telas_e_as_abas(admin: Navegador):
    r = admin.get("/configuracoes", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/configuracoes/llm"
    for url in TELAS:
        r = admin.get(url)
        assert r.status_code == 200, url
        assert r.text.count("<h1") == 1 and 'aria-label="Partes da configuração"' in r.text
        assert 'href="/configuracoes/auditoria"' in r.text
        assert ('<script src="/static/js/configuracoes.js">' in r.text) is (not url.endswith("custos"))
        assert re.search(r'<a href="/configuracoes"[^>]*aria-current="page"', r.text), url


# ---------- tudo pelos metadados ----------


def test_um_cartao_por_descritor_com_os_campos_dos_metadados(admin: Navegador):
    llm = admin.get("/configuracoes/llm").text
    for d in DESCRITORES_LLM.values():
        assert f'id="llm-{d.tipo}"' in llm and d.rotulo in llm
        for c in d.campos:
            assert f'id="llm-{d.tipo}-{c.nome}"' in llm, (d.tipo, c.nome)
        if d.documentacao:
            assert f'href="{d.documentacao}"' in llm
    for tarefa in ("requisitos", "avaliar_impacto"):
        assert 'name="tarefa:' + tarefa + '"' in llm
    conexoes = admin.get("/configuracoes/conexoes").text
    for d in DESCRITORES_CONEXAO.values():
        assert f'id="conexao-{d.tipo}"' in conexoes and f'id="conexao-{d.tipo}-habilitada"' in conexoes
        assert 'role="switch"' in conexoes
        for c in d.campos:
            assert f'id="conexao-{d.tipo}-{c.nome}"' in conexoes, (d.tipo, c.nome)


def test_descritor_novo_aparece_sem_template_novo(admin: Navegador, monkeypatch):
    novo = Descritor(
        tipo="servicenow",
        rotulo="ServiceNow",
        descricao="Busca incidentes para responder perguntas de fato.",
        documentacao="https://developer.servicenow.com/",
        papeis=["fonte"],
        secao="servicenow",
        campos=[
            Campo(
                nome="instancia",
                rotulo="Instância",
                tipo="url",
                obrigatorio=True,
                exemplo="https://x.service-now.com",
            ),
            Campo(nome="senha", rotulo="Senha da integração", tipo="segredo", obrigatorio=True),
            Campo(nome="modo", rotulo="Modo", tipo="selecao", opcoes=["tabela", "busca"], padrao="busca"),
        ],
    )
    monkeypatch.setitem(DESCRITORES_CONEXAO, "servicenow", novo)
    monkeypatch.setitem(
        DESCRITORES_LLM, "gemini", novo.model_copy(update={"tipo": "gemini", "rotulo": "Gemini"})
    )
    conexoes = admin.get("/configuracoes/conexoes").text
    assert 'id="conexao-servicenow"' in conexoes and "ServiceNow" in conexoes
    assert 'type="url" name="instancia"' in _tag(conexoes, "conexao-servicenow-instancia")
    assert 'type="password"' in _tag(conexoes, "conexao-servicenow-senha")
    assert '<option value="tabela">' in conexoes and "Padrão (busca)" in conexoes
    assert "Para habilitar, preencha:</strong> Instância, Senha da integração" in conexoes
    llm = admin.get("/configuracoes/llm").text
    assert 'id="llm-gemini"' in llm and 'id="llm-gemini-instancia"' in llm


# ---------- segredo ----------


def test_segredo_nunca_aparece_no_html(admin: Navegador, app, monkeypatch):
    r = admin.post("/configuracoes/llm/anthropic", {"modelo": "claude-opus-5-5", "api_key": SEGREDO})
    assert r.status_code == 200 and "configuração salva" in r.text
    r = admin.post("/configuracoes/conexoes/jira", {"habilitada": "sim", **JIRA, "token": SEGREDO})
    assert r.status_code == 200 and "habilitada e salva" in r.text
    invalido = admin.post("/configuracoes/conexoes/jira", {**JIRA, "url": "nao-e-url", "token": SEGREDO})
    assert invalido.status_code == 400

    corpo = _testar_llm(admin, app, "anthropic")
    paginas = [admin.get(url).text for url in TELAS]
    paginas += [
        invalido.text,
        admin.get(corpo["url"]).text,
        admin.get(corpo["estado"]).text,
        admin.get(corpo["resultado"]).text,
        admin.post("/configuracoes/conexoes/jira/testar", headers={"Accept": "application/json"}).text,
    ]
    for texto in paginas:
        assert SEGREDO not in texto
    llm = paginas[0]
    chave = _tag(llm, "llm-anthropic-api_key")
    assert 'type="password"' in chave and "value=" not in chave and "Deixe em branco para manter" in chave
    assert "Remover o segredo salvo" in llm and "••••••••" in llm
    assert "Credencial recusada" in paginas[-2]

    _store(app).ativar_llm(ADMIN, "anthropic")
    monkeypatch.setenv("ESTUDIO_LLM_API_KEY", "sk-ant-do-ambiente-456")
    llm = admin.get("/configuracoes/llm").text
    assert "definido por ambiente" in llm.lower() and "<code>ESTUDIO_LLM_API_KEY</code>" in llm
    assert (
        "sk-ant-do-ambiente-456" not in llm
        and 'name="api_key"' not in llm.split('id="llm-anthropic"')[1].split("</article>")[0]
    )


def test_remover_o_segredo_salvo(admin: Navegador, app):
    admin.post("/configuracoes/llm/anthropic", {"api_key": SEGREDO})
    admin.post("/configuracoes/llm/anthropic", {"api_key": "", "remover:api_key": "sim"})
    perfil = next(p for p in _store(app).visao().perfis if p.tipo == "anthropic")
    assert perfil.faltando == ["Chave de API"]
    assert "Falta preencher:</strong> Chave de API" in admin.get("/configuracoes/llm").text


# ---------- remontagem ----------


def test_mudanca_remonta_o_estudio(admin: Navegador, app):
    assert app.state.estudio.llm.info.provedor == "fake"
    admin.post("/configuracoes/llm/anthropic", {"modelo": "claude-sonnet-5-5", "api_key": SEGREDO})
    r = admin.post("/configuracoes/llm/anthropic/ativar")
    assert "agora é o provedor em uso" in r.text
    assert (app.state.estudio.llm.info.provedor, app.state.estudio.llm.info.modelo) == (
        "anthropic",
        "claude-sonnet-5-5",
    )
    admin.post("/configuracoes/llm/fake/ativar")
    assert app.state.estudio.llm.info.provedor == "fake"
    assert '<code title="Provedor">fake</code>' in admin.get("/configuracoes/llm").text


def test_remontagem_que_falha_salva_e_avisa(admin: Navegador, app):
    r = admin.post("/configuracoes/llm/foundry_claude/ativar")
    assert r.status_code == 200
    assert (
        "Configuração salva, mas o Estúdio não conseguiu montar o provedor ativo: Claude no Microsoft Foundry: "
        "preencha Endpoint, Deployment, Chave ou token Entra ID. Ele segue com a configuração anterior até você corrigir."
    ) in r.text
    assert _store(app).visao().llm_ativo == "foundry_claude"
    assert app.state.estudio.llm.info.provedor == "fake"
    assert "O provedor em uso tem campos faltando" in r.text


def test_toda_mudanca_chama_recarregar(admin: Navegador, app, monkeypatch):
    chamadas: list[int] = []
    monkeypatch.setattr(app.state.estudio, "recarregar_configuracao", lambda: chamadas.append(1))
    for url, dados in POSTS:
        if not url.endswith("/testar"):
            assert admin.post(url, dados, follow_redirects=False).status_code == 303, url
    assert len(chamadas) == len([u for u, _ in POSTS if not u.endswith("/testar")])
    admin.post("/configuracoes/conexoes/fake/testar")
    assert len(chamadas) == 7


# ---------- erro de validação na própria tela ----------


def test_url_invalida_volta_400_com_o_campo_destacado(admin: Navegador, app):
    antes = _store(app).arquivo.read_bytes()
    r = admin.post(
        "/configuracoes/conexoes/jira",
        {"habilitada": "sim", **JIRA, "url": "banco.atlassian", "token": SEGREDO, "tipo_issue": "Bug"},
    )
    assert r.status_code == 400
    url = _tag(r.text, "conexao-jira-url")
    assert 'aria-invalid="true"' in url and "autofocus" in url and 'value="banco.atlassian"' in url
    descrito = re.search(r'aria-describedby="([^"]+)"', url).group(1).split()
    assert "conexao-jira-url-erro" in descrito
    assert 'id="conexao-jira-url-erro"' in r.text and "URL do site não é uma URL válida." in r.text
    assert 'value="svc@banco.com.br"' in _tag(r.text, "conexao-jira-email")
    assert 'value="Bug"' in _tag(r.text, "conexao-jira-tipo_issue")
    assert 'aria-invalid="true"' not in _tag(r.text, "conexao-jira-email")
    assert SEGREDO not in r.text and "Nada foi salvo." in r.text
    assert _store(app).arquivo.read_bytes() == antes


def test_numero_e_selecao_invalidos_no_llm(admin: Navegador):
    r = admin.post("/configuracoes/llm/azure_openai", {"timeout": "dez", "auth": "senha"})
    assert r.status_code == 400
    assert 'aria-invalid="true"' in _tag(r.text, "llm-azure_openai-auth")
    assert 'aria-invalid="true"' not in _tag(r.text, "llm-azure_openai-timeout")
    assert 'value="dez"' in _tag(r.text, "llm-azure_openai-timeout")


# ---------- teste de LLM em segundo plano ----------


def test_teste_de_llm_vira_tarefa_com_latencia_e_mensagem(admin: Navegador, app):
    sem_js = admin.post("/configuracoes/llm/fake/testar", follow_redirects=False)
    assert sem_js.status_code == 303 and sem_js.headers["location"].startswith("/tarefas/")

    corpo = _testar_llm(admin, app, "fake")
    estado = admin.get(corpo["estado"]).json()
    assert estado["estado"] == "concluida" and estado["tipo"] == "testar_llm:fake"
    assert [e["chave"] for e in estado["etapas"]] == ["teste_conexao"] and estado["etapas"][0][
        "estado"
    ] == "feita"
    r = estado["resultado"]
    assert r["ok"] is True and isinstance(r["latencia_ms"], int)
    assert r["mensagem"].startswith("Demonstração (offline) respondeu")
    fragmento = admin.get(corpo["resultado"]).text
    assert "Conexão funcionando" in fragmento and "Latência" in fragmento and r["mensagem"] in fragmento
    assert "Conexão funcionando" in admin.get("/configuracoes/llm").text.split('id="llm-fake"')[1]
    assert "Demonstração (offline) respondeu" in admin.get(corpo["url"]).text


def test_limite_de_testes_por_minuto(admin: Navegador, app, monkeypatch):
    monkeypatch.setattr(modulo_store, "LIMITE_TESTES_POR_MINUTO", 1)
    _testar_llm(admin, app, "fake")
    corpo = _testar_llm(admin, app, "fake")
    r = admin.get(corpo["estado"]).json()["resultado"]
    assert r["causa"] == "limite_taxa" and "Limite de 1 testes por minuto" in r["mensagem"]
    fragmento = admin.get(corpo["resultado"]).text
    assert 'data-causa="limite_taxa"' in fragmento and "#i-clock" in fragmento and "aviso-alerta" in fragmento
    assert "Limite de requisições atingido" in fragmento
    assert "O teste não passou: Limite de 1 testes" in admin.get(corpo["url"]).text


# ---------- fontes e publicação ----------


def test_habilitar_conector_e_definir_destino(admin: Navegador, app):
    r = admin.post("/configuracoes/conexoes/jira", {"habilitada": "sim", **JIRA, "token": SEGREDO})
    assert "Jira: habilitada e salva." in r.text
    assert "checked" in _tag(r.text, "conexao-jira-habilitada")
    assert '<option value="jira"' in r.text.split('id="publicacao-rastreador"')[1].split("</select>")[0]

    r = admin.post("/configuracoes/publicacao", {"rastreador": "jira", "wiki": "fake"})
    assert "Destino da publicação salvo." in r.text
    visao = _store(app).visao()
    assert (visao.rastreador, visao.wiki) == ("jira", "fake") and "jira" in visao.fontes
    assert type(app.state.estudio.conectores.rastreador).__name__ != "RastreadorFake"
    assert "Destino: rastreador" in r.text

    r = admin.post("/configuracoes/conexoes/jira", {**JIRA})
    assert r.status_code == 400 and "destino de publicação" in r.text
    assert 'aria-invalid="true"' in _tag(r.text, "conexao-jira-habilitada")

    r = admin.post("/configuracoes/publicacao", {"wiki": "jira"})
    assert r.status_code == 400 and "não serve como wiki" in r.text
    assert 'aria-invalid="true"' in _tag(r.text, "publicacao-wiki")


def test_testar_conexao_com_e_sem_javascript(admin: Navegador):
    r = admin.post("/configuracoes/conexoes/fake/testar", headers={"Accept": "application/json"})
    dados = r.json()
    assert dados["resultado"]["ok"] is True and "Conexão funcionando" in dados["html"]
    r = admin.post("/configuracoes/conexoes/fake/testar")
    cartao = r.text.split('id="conexao-fake"')[1].split("</article>")[0]
    assert "Conexão funcionando" in cartao and "resultado(s) na busca de teste" in cartao
    assert "Conexão funcionando" not in admin.get("/configuracoes/conexoes").text
    r = admin.post("/configuracoes/conexoes/jira/testar", headers={"Accept": "application/json"})
    assert r.json()["resultado"]["causa"] == "configuracao" and "Configuração incompleta" in r.json()["html"]


# ---------- preços e câmbio ----------


def test_taxa_de_cambio(admin: Navegador, app):
    r = admin.post("/configuracoes/custos/taxa", {"usd_brl": "5,42"})
    assert "Taxa USD→BRL salva." in r.text and _store(app).visao().usd_brl == 5.42
    assert "R$ 5,42" in r.text and 'value="5,42"' in _tag(r.text, "cambio-usd_brl")
    assert "estimativa" in r.text.lower()
    for valor in ("cinco", "0"):
        r = admin.post("/configuracoes/custos/taxa", {"usd_brl": valor})
        assert r.status_code == 400 and 'aria-invalid="true"' in _tag(r.text, "cambio-usd_brl")
        assert f'value="{valor}"' in _tag(r.text, "cambio-usd_brl")
    admin.post("/configuracoes/custos/taxa", {"usd_brl": ""})
    assert _store(app).visao().usd_brl is None


def test_taxa_do_ambiente_fica_so_para_leitura(admin: Navegador, monkeypatch):
    monkeypatch.setenv("ESTUDIO_USD_BRL", "5.1")
    r = admin.get("/configuracoes/custos").text
    assert "R$ 5,10" in r and "<code>ESTUDIO_USD_BRL</code>" in r and 'name="usd_brl"' not in r


def test_precos_incluir_editar_e_voltar_ao_padrao(admin: Navegador, app):
    def linha(modelo):
        return next(p for p in _store(app).visao().precos if p.modelo == modelo)

    r = admin.post(
        "/configuracoes/custos/precos",
        {"novo": "sim", "modelo": "gpt-deploy", "entrada": "1,5", "saida": "6"},
    )
    assert "Preço de gpt-deploy salvo." in r.text
    assert linha("gpt-deploy").preco.entrada == 1.5 and linha("gpt-deploy").origem == "arquivo"

    admin.post("/configuracoes/custos/precos", {"modelo": "claude-opus-5-5", "entrada": "4", "saida": "25"})
    assert (linha("claude-opus-5-5").preco.saida, linha("claude-opus-5-5").origem) == (25.0, "arquivo")
    r = admin.get("/configuracoes/custos").text
    assert "Voltar ao padrão" in r and "Remover o preço" in r and "Editado" in r

    admin.post("/configuracoes/custos/precos/padrao", {"modelo": "claude-opus-5-5"})
    assert (linha("claude-opus-5-5").preco.saida, linha("claude-opus-5-5").origem) == (20.0, "padrao")

    r = admin.post("/configuracoes/custos/precos", {"novo": "sim", "modelo": " ", "entrada": "2"})
    assert r.status_code == 400 and 'aria-invalid="true"' in _tag(r.text, "preco-novo-modelo")
    assert 'value="2"' in _tag(r.text, "preco-novo-entrada")
    r = admin.post("/configuracoes/custos/precos", {"modelo": "gpt-deploy", "saida": "-1"})
    assert r.status_code == 400
    linha_erro = r.text.split('data-rotulo="Modelo"><code>gpt-deploy</code>')[1].split("</tr>")[0]
    assert (
        'aria-invalid="true"' in linha_erro
        and "Saída precisa ser um número maior ou igual a zero." in linha_erro
    )


def test_resultado_do_teste_de_llm_so_para_quem_o_iniciou(nav, app):
    t = app.state.tarefas.submeter(
        tipo="testar_llm:fake",
        titulo="Teste",
        usuario="admin",
        projeto_id=None,
        entrevista_id=None,
        etapas=[],
        trabalho=lambda: Resultado(
            "ok",
            dados={
                "ok": True,
                "latencia_ms": 1,
                "mensagem": "MSG-DA-ANA",
                "causa": None,
                "detalhe": None,
                "uso": None,
            },
        ),
    )
    app.state.tarefas.aguardar(t.id, 5)
    nav.entrar("admin")
    assert "MSG-DA-ANA" in nav.get(f"/configuracoes/llm/testes/{t.id}").text
    nav.entrar("ana")
    r = nav.get(f"/configuracoes/llm/testes/{t.id}")
    assert r.status_code == 404 and "MSG-DA-ANA" not in r.text
