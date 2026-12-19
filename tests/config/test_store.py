"""Precedência do ambiente, metadados, testes de conexão, destinos de publicação e preços."""

import httpx
import pytest
from pydantic import SecretStr

from estudio.config import (
    DESCRITORES_CONEXAO,
    DESCRITORES_LLM,
    TAREFAS_LLM,
    ConfiguracaoStore,
    ErroConfiguracao,
)
from estudio.config.metadados import metadados
from estudio.config.store import _PROVEDOR, TIPOS_CONEXAO, TIPOS_LLM, _ler_ambiente
from estudio.connectors import ConfiguracaoConectores
from estudio.connectors._http import ClienteHttp, PoliticaRetry
from estudio.connectors.jira import JiraConector
from estudio.connectors.registry import FONTES, RASTREADORES, WIKIS
from estudio.llm import REGISTRO, ConfiguracaoLLM, Preco, criar_llm
from estudio.prompts import TAREFAS

from .conftest import ADMIN

TOKEN = "token-do-jira-123456"


def _capturar(capturados: list):
    def fabrica(cfg, precos):
        capturados.append((cfg, precos))
        return criar_llm(cfg, precos)

    return fabrica


def _campo(visao, grupo: str, tipo: str, nome: str):
    itens = visao.perfis if grupo == "llm" else visao.conexoes
    return next(c for i in itens if i.tipo == tipo for c in i.campos if c.nome == nome)


# ---------- precedência ----------


def test_ambiente_vence_o_arquivo_campo_a_campo(tmp_path, monkeypatch):
    capturados: list = []
    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=_capturar(capturados))
    store.salvar_perfil_llm(
        ADMIN, "anthropic", campos={"modelo": "claude-sonnet-5-5"}, segredos={"api_key": "sk-arquivo"}
    )
    store.ativar_llm(ADMIN, "anthropic")
    monkeypatch.setenv("ESTUDIO_LLM_API_KEY", "sk-do-key-vault")
    visao = store.visao()
    chave, modelo = _campo(visao, "llm", "anthropic", "api_key"), _campo(visao, "llm", "anthropic", "modelo")
    assert (chave.origem, chave.definido, chave.valor, chave.variavel) == (
        "ambiente",
        True,
        None,
        "ESTUDIO_LLM_API_KEY",
    )
    assert (modelo.origem, modelo.valor) == ("arquivo", "claude-sonnet-5-5")
    store.montar_llm()
    cfg, _ = capturados[-1]
    assert cfg.api_key.get_secret_value() == "sk-do-key-vault" and cfg.modelo == "claude-sonnet-5-5"


def test_provedor_do_ambiente_escolhe_o_perfil_ativo(store, monkeypatch):
    store.ativar_llm(ADMIN, "anthropic")
    monkeypatch.setenv("ESTUDIO_LLM_PROVEDOR", "fake")
    visao = store.visao()
    assert (visao.llm_ativo, visao.llm_ativo_origem) == ("fake", "ambiente")
    assert store.montar_llm().info.provedor == "fake"
    monkeypatch.setenv("ESTUDIO_LLM_PROVEDOR", "inexistente")
    with pytest.raises(ErroConfiguracao, match="desconhecido"):
        store.visao()


def test_configuracao_so_por_ambiente_continua_funcionando(store, monkeypatch):
    for nome, valor in {
        "ESTUDIO_LLM_PROVEDOR": "anthropic",
        "ESTUDIO_LLM_API_KEY": "sk-env",
        "ESTUDIO_LLM_BASE_URL": "https://recurso.services.ai.azure.com/anthropic",
        "ESTUDIO_FONTES": "jira,fake",
        "ESTUDIO_RASTREADOR": "jira",
        "ESTUDIO_JIRA_URL": "https://banco.atlassian.net",
        "ESTUDIO_JIRA_EMAIL": "svc@banco.com.br",
        "ESTUDIO_JIRA_TOKEN": TOKEN,
    }.items():
        monkeypatch.setenv(nome, valor)
    llm = store.montar_llm()
    assert (llm.info.provedor, llm.info.modelo) == ("anthropic", "claude-opus-5-5")
    conectores = store.montar_conectores()
    assert isinstance(conectores.rastreador, JiraConector)
    assert conectores.fontes[0].nome == "jira"
    visao = store.visao()
    assert (visao.fontes, visao.fontes_origem, visao.rastreador_origem) == (
        ["jira", "fake"],
        "ambiente",
        "ambiente",
    )
    token = _campo(visao, "conexao", "jira", "token")
    assert (token.origem, token.valor, token.variavel) == ("ambiente", None, "ESTUDIO_JIRA_TOKEN")


def test_sem_arquivo_os_padroes(store, monkeypatch):
    monkeypatch.setattr("estudio.config.store.provedor_padrao", lambda: "fake")
    visao = store.visao()
    assert (visao.llm_ativo, visao.llm_ativo_origem) == ("fake", "padrao")
    assert (visao.fontes, visao.rastreador, visao.wiki) == (["fake"], "fake", "fake")
    assert visao.usd_brl is None and visao.usd_brl_origem == "vazio"


# ---------- metadados ----------


def test_metadados_completos_e_ligados_as_configuracoes_tipadas():
    assert set(DESCRITORES_LLM) == set(TIPOS_LLM) == set(_PROVEDOR)
    assert set(DESCRITORES_CONEXAO) == set(TIPOS_CONEXAO)
    assert set(_PROVEDOR.values()) <= set(REGISTRO)
    assert set(TAREFAS_LLM) == set(TAREFAS)
    secoes = ConfiguracaoConectores.model_fields
    for grupo in (DESCRITORES_LLM, DESCRITORES_CONEXAO):
        for tipo, d in grupo.items():
            assert d.tipo == tipo and d.rotulo and d.descricao, tipo
            assert tipo == "fake" or d.documentacao.startswith("https://"), tipo
            nomes = [c.nome for c in d.campos]
            assert len(nomes) == len(set(nomes)), tipo
            for c in d.campos:
                assert c.rotulo and c.tipo in ("texto", "url", "segredo", "selecao", "numero"), (tipo, c.nome)
                assert c.tipo != "selecao" or (c.opcoes and c.padrao in c.opcoes), (tipo, c.nome)
                assert c.obrigatorio or c.ajuda or c.padrao or c.exemplo, (tipo, c.nome)
                modelo = ConfiguracaoLLM if grupo is DESCRITORES_LLM else secoes[d.secao].annotation
                assert c.nome in modelo.model_fields, (tipo, c.nome)
    for tipo, d in DESCRITORES_CONEXAO.items():
        registros = {"fonte": FONTES, "rastreador": RASTREADORES, "wiki": WIKIS}
        assert {p for p, r in registros.items() if tipo in r} == set(d.papeis), tipo
    assert metadados().model_dump_json()  # serializável para a UI


# ---------- testar conexão ----------


def _http(servidor):
    def fabrica(nome, auth):
        return ClienteHttp(
            nome,
            auth,
            retry=PoliticaRetry(tentativas=1),
            transporte=httpx.MockTransport(servidor),
            dormir=lambda s: None,
        )

    return fabrica


def _jira(store: ConfiguracaoStore) -> None:
    store.salvar_conexao(
        ADMIN,
        "jira",
        habilitada=True,
        campos={"url": "https://banco.atlassian.net", "email": "svc@banco.com.br"},
        segredos={"token": TOKEN},
    )


def test_testar_conexao_ok_com_mock_transport(tmp_path):
    pedidos: list[httpx.Request] = []

    def servidor(req):
        pedidos.append(req)
        return httpx.Response(
            200, json={"issues": [{"id": "1", "key": "CRED-1", "fields": {"summary": "Limite"}}]}
        )

    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_http=_http(servidor))
    _jira(store)
    r = store.testar_conexao(ADMIN, "jira")
    assert r.ok and r.causa is None and "Jira respondeu" in r.mensagem
    assert pedidos[0].method == "GET" and pedidos[0].url.path == "/rest/api/3/search/jql"
    (evento,) = store.auditoria.consultar(acao="config.testar_conexao")
    assert (evento.alvo, evento.detalhes["ok"]) == ("conexao:jira", True)


def test_testar_conexao_credencial_recusada(tmp_path):
    corpo = {"errorMessages": [f"token {TOKEN} inválido"]}
    store = ConfiguracaoStore(
        tmp_path, env_file=None, fabrica_http=_http(lambda r: httpx.Response(401, json=corpo))
    )
    _jira(store)
    r = store.testar_conexao(ADMIN, "jira")
    assert (r.ok, r.causa) == (False, "autenticacao")
    assert "credencial" in r.mensagem and TOKEN not in r.model_dump_json()


def test_testar_conexao_incompleta_diz_o_que_falta(store):
    store.salvar_conexao(ADMIN, "azure_wiki", habilitada=True, campos={"organizacao": "banco"})
    r = store.testar_conexao(ADMIN, "azure_wiki")
    assert (r.ok, r.causa) == (False, "configuracao")
    assert "Projeto" in r.mensagem and "Wiki" in r.mensagem and "Personal access token" in r.mensagem


def test_testar_llm_fake_registra_uso(store):
    r = store.testar_llm(ADMIN, "fake")
    assert r.ok and r.uso is not None and r.uso.tarefa == "teste_conexao"
    (evento,) = store.auditoria.consultar(acao="config.testar_llm")
    assert evento.alvo == "llm:fake" and evento.uso_llm == r.uso


def test_testar_llm_sem_campos_obrigatorios(store):
    r = store.testar_llm(ADMIN, "foundry_claude")
    assert (r.ok, r.causa) == (False, "configuracao") and "Endpoint" in r.mensagem


# ---------- alterações ----------


def test_validacao_de_campos(store):
    with pytest.raises(ErroConfiguracao, match="aceita cloud, datacenter") as exc:
        store.salvar_conexao(ADMIN, "jira", campos={"implantacao": "nuvem"})
    assert exc.value.campo == "implantacao"
    with pytest.raises(ErroConfiguracao, match="número maior que zero") as exc:
        store.salvar_perfil_llm(ADMIN, "claude_code", campos={"timeout": "-1"})
    assert exc.value.campo == "timeout"
    with pytest.raises(ErroConfiguracao, match="não é uma URL válida") as exc:
        store.salvar_conexao(ADMIN, "jira", campos={"url": "nao-e-url"})
    assert exc.value.campo == "url"
    with pytest.raises(ErroConfiguracao, match="URL válida") as exc:
        store.salvar_perfil_llm(ADMIN, "anthropic", campos={"base_url": "ftp://banco.com.br"})
    assert exc.value.campo == "base_url"
    with pytest.raises(ErroConfiguracao, match="segredo desconhecido") as exc:
        store.salvar_conexao(ADMIN, "jira", segredos={"url": "x"})
    assert exc.value.campo == "url"
    with pytest.raises(ErroConfiguracao, match="tarefas desconhecidas") as exc:
        store.salvar_perfil_llm(ADMIN, "anthropic", modelos_por_tarefa={"inventada": "x"})
    assert exc.value.campo == "modelos_por_tarefa"
    with pytest.raises(ErroConfiguracao, match="maior que zero") as exc:
        store.definir_taxa_usd_brl(ADMIN, 0)
    assert exc.value.campo == "usd_brl"
    with pytest.raises(ErroConfiguracao, match="informe o modelo") as exc:
        store.definir_preco(ADMIN, "  ", None)
    assert exc.value.campo == "modelo"


def test_destinos_de_publicacao(store, tmp_path):
    with pytest.raises(ErroConfiguracao, match="habilite Jira") as exc:
        store.definir_publicacao(ADMIN, rastreador="jira")
    assert exc.value.campo == "rastreador"
    with pytest.raises(ErroConfiguracao, match="não serve como wiki") as exc:
        store.definir_publicacao(ADMIN, wiki="jira")
    assert exc.value.campo == "wiki"
    _jira(store)
    store.definir_publicacao(ADMIN, rastreador="jira")
    assert store.visao().rastreador == "jira"
    with pytest.raises(ErroConfiguracao, match="destino de publicação") as exc:
        store.salvar_conexao(ADMIN, "jira", habilitada=False)
    assert exc.value.campo == "habilitada"


def test_confluence_como_wiki_exige_espaco(tmp_path):
    store = ConfiguracaoStore(
        tmp_path, env_file=None, fabrica_http=_http(lambda r: httpx.Response(200, json={}))
    )
    store.salvar_conexao(
        ADMIN,
        "confluence",
        habilitada=True,
        campos={"url": "https://banco.atlassian.net", "email": "svc@banco.com.br"},
        segredos={"token": "tok-confluence"},
    )
    store.definir_publicacao(ADMIN, wiki="confluence")
    with pytest.raises(ErroConfiguracao, match="Espaço de publicação"):
        store.montar_conectores()
    store.salvar_conexao(ADMIN, "confluence", campos={"espaco": "REQ"})
    assert [type(f).__name__ for f in store.montar_conectores().fontes] == ["ConfluenceConector", "FonteFake"]


def test_modelo_por_tarefa_chega_a_fabrica(tmp_path):
    capturados: list = []
    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=_capturar(capturados))
    store.salvar_perfil_llm(
        ADMIN, "fake", modelos_por_tarefa={"glossario": "claude-haiku-5-5", "perguntas": " "}
    )
    store.ativar_llm(ADMIN, "fake")
    store.montar_llm()
    assert capturados[-1][0].modelos_por_tarefa == {"glossario": "claude-haiku-5-5"}


def test_tabela_de_precos_e_taxa(store, monkeypatch):
    store.salvar_perfil_llm(ADMIN, "foundry_openai", campos={"modelo": "gpt-banco"})
    visao = store.visao()
    gpt = next(p for p in visao.precos if p.modelo == "gpt-banco")
    assert gpt.preco == Preco() and gpt.origem == "padrao"  # sem preço inventado
    store.definir_preco(ADMIN, "gpt-banco", Preco(entrada=1.0, saida=4.0))
    store.definir_preco(
        ADMIN, "claude-opus-5-5", Preco(entrada=3.0, saida=15.0, cache_leitura=0.3, cache_escrita=3.75)
    )
    tabela = store.tabela_precos()
    assert tabela["gpt-banco"].entrada == 1.0 and tabela["claude-opus-5-5"].entrada == 3.0
    store.definir_preco(ADMIN, "claude-opus-5-5", None)
    assert store.tabela_precos()["claude-opus-5-5"].entrada == 4.0
    store.definir_taxa_usd_brl(ADMIN, 5.5)
    assert store.taxa_usd_brl() == 5.5
    monkeypatch.setenv("ESTUDIO_USD_BRL", "6.1")
    assert store.taxa_usd_brl() == 6.1 and store.visao().usd_brl_origem == "ambiente"
    with pytest.raises(ErroConfiguracao):
        store.definir_taxa_usd_brl(ADMIN, 0)


def test_cada_alteracao_vira_evento_global_encadeado(store):
    store.ativar_llm(ADMIN, "fake")
    _jira(store)
    store.definir_taxa_usd_brl(ADMIN, 5.0)
    eventos = store.auditoria.consultar(acao="config.alterar")
    assert [(e.usuario, e.alvo) for e in eventos] == [
        ("admin", "llm:ativo"),
        ("admin", "conexao:jira"),
        ("admin", "custos:usd_brl"),
    ]
    assert eventos[1].detalhes == {
        "campos": ["email", "url"],
        "segredos_trocados": ["token"],
        "segredos_removidos": [],
        "segredos_descartados": [],
        "habilitada": True,
    }
    assert store.auditoria.verificar_integridade().ok


def test_arquivo_corrompido_da_erro_amigavel(store):
    store.arquivo.parent.mkdir(parents=True, exist_ok=True)
    store.arquivo.write_text('{"versao": 1, "llm_ativo": "nenhum"}', encoding="utf-8")
    with pytest.raises(ErroConfiguracao, match="conexoes.json inválido"):
        store.visao()


def test_segredo_do_ambiente_e_secretstr_na_montagem(store, monkeypatch):
    _jira(store)
    monkeypatch.setenv("ESTUDIO_JIRA_TOKEN", TOKEN)
    cfg = store._config_conexao(store._ler(), _ler_ambiente(None), "jira")
    assert isinstance(cfg.jira.token, SecretStr) and cfg.jira.token.get_secret_value() == TOKEN


# ---------- o segredo não segue a URL para outro servidor ----------


def _com_servidor(tmp_path) -> tuple[ConfiguracaoStore, list[httpx.Request]]:
    pedidos: list[httpx.Request] = []

    def servidor(req):
        pedidos.append(req)
        return httpx.Response(200, json={"issues": []})

    return ConfiguracaoStore(tmp_path, env_file=None, fabrica_http=_http(servidor)), pedidos


@pytest.mark.parametrize("passos", [["https://outro.example"], ["", "https://outro.example"]])
def test_trocar_o_servidor_da_conexao_descarta_o_segredo_salvo(tmp_path, passos):
    store, pedidos = _com_servidor(tmp_path)
    _jira(store)

    for url in passos:
        store.salvar_conexao(ADMIN, "jira", campos={"url": url})
    r = store.testar_conexao(ADMIN, "jira")

    assert not r.ok and pedidos == [], "o token salvo para o banco não vai a outro servidor"
    evento = store.auditoria.consultar(acao="config.alterar")[1]
    assert evento.detalhes["segredos_descartados"] == ["token"]


def test_mudar_so_o_caminho_da_url_mantem_o_segredo(tmp_path):
    store, pedidos = _com_servidor(tmp_path)
    _jira(store)
    store.salvar_conexao(ADMIN, "jira", campos={"url": "https://BANCO.atlassian.net:443/"})
    assert store.testar_conexao(ADMIN, "jira").ok and pedidos[0].headers["authorization"]


def test_trocar_o_servidor_com_segredo_novo_grava_o_novo(tmp_path):
    store, pedidos = _com_servidor(tmp_path)
    _jira(store)
    store.salvar_conexao(
        ADMIN, "jira", campos={"url": "https://outro.example"}, segredos={"token": "token-novo-do-outro"}
    )
    assert store.testar_conexao(ADMIN, "jira").ok and pedidos[0].url.host == "outro.example"


def test_segredo_do_ambiente_so_aceita_url_do_ambiente(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_JIRA_TOKEN", "token-do-key-vault")
    store, pedidos = _com_servidor(tmp_path)
    with pytest.raises(ErroConfiguracao, match="ESTUDIO_JIRA_URL"):
        store.salvar_conexao(ADMIN, "jira", campos={"url": "https://outro.example", "email": "a@b.com"})
    monkeypatch.setenv("ESTUDIO_JIRA_URL", "https://banco.atlassian.net")
    store.salvar_conexao(ADMIN, "jira", habilitada=True, campos={"email": "svc@banco.com.br"})
    assert store.testar_conexao(ADMIN, "jira").ok and pedidos[0].url.host == "banco.atlassian.net"


def test_trocar_o_endpoint_do_llm_descarta_a_chave(store, monkeypatch):
    tipo = "openai_compat"
    store.salvar_perfil_llm(
        ADMIN, tipo, campos={"base_url": "https://gateway.banco/v1"}, segredos={"api_key": "sk-arquivo"}
    )
    store.salvar_perfil_llm(ADMIN, tipo, campos={"base_url": "https://outro.example/v1"})
    assert not _campo(store.visao(), "llm", tipo, "api_key").definido
    monkeypatch.setenv("ESTUDIO_LLM_API_KEY", "sk-do-key-vault")
    with pytest.raises(ErroConfiguracao, match="ESTUDIO_LLM_BASE_URL"):
        store.salvar_perfil_llm(ADMIN, tipo, campos={"base_url": "https://terceiro.example/v1"})
