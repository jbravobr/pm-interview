"""Segredos cifrados em repouso e nunca devolvidos em claro pela API pública."""

import json
import logging

import httpx
import pytest
from cryptography.fernet import Fernet

from estudio.config import ConfiguracaoNegada, ConfiguracaoStore, ErroConfiguracao
from estudio.llm import LLMConfigurado, criar_llm
from estudio.llm.anthropic import AnthropicLLM

from .conftest import ADMIN, ANALISTA

SEGREDO = "sk-ant-api03-segredo-que-nunca-pode-vazar-9f8e7d"
TOKEN_JIRA = "ATATT3xFfGF0-token-jira-que-nao-pode-vazar"


def _guardar(store: ConfiguracaoStore) -> None:
    store.salvar_perfil_llm(
        ADMIN, "anthropic", campos={"modelo": "claude-opus-5-5"}, segredos={"api_key": SEGREDO}
    )
    store.salvar_conexao(
        ADMIN,
        "jira",
        habilitada=True,
        campos={"url": "https://banco.atlassian.net", "email": "svc@banco.com.br"},
        segredos={"token": TOKEN_JIRA},
    )


def _capturar(capturados: list):
    def fabrica(cfg, precos):
        capturados.append(cfg)
        return criar_llm(cfg, precos)

    return fabrica


def test_segredo_fica_cifrado_no_arquivo_e_abre_na_montagem(tmp_path, caplog):
    capturados: list = []
    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=_capturar(capturados))
    with caplog.at_level(logging.WARNING):
        _guardar(store)
    bruto = (tmp_path / "config" / "conexoes.json").read_text(encoding="utf-8")
    assert SEGREDO not in bruto and TOKEN_JIRA not in bruto
    token = json.loads(bruto)["perfis"]["anthropic"]["segredos"]["api_key"]
    chave = (tmp_path / "config" / ".chave").read_bytes()
    assert Fernet(chave).decrypt(token.encode()).decode() == SEGREDO
    assert "chave da configuração gerada" in caplog.text and chave.decode() not in caplog.text

    store.ativar_llm(ADMIN, "anthropic")
    store.montar_llm()
    assert capturados[-1].api_key.get_secret_value() == SEGREDO


def test_segredo_nunca_aparece_na_api_publica_nem_no_log(store, caplog):
    with caplog.at_level(logging.DEBUG):
        _guardar(store)
        visao = store.visao()
    textos = [
        repr(store),
        repr(visao),
        str(visao.model_dump()),
        visao.model_dump_json(),
        caplog.text,
        store.auditoria.arquivo.read_text(encoding="utf-8"),
    ]
    for texto in textos:
        assert SEGREDO not in texto and TOKEN_JIRA not in texto
    (chave,) = [c for p in visao.perfis if p.tipo == "anthropic" for c in p.campos if c.nome == "api_key"]
    assert (chave.definido, chave.valor, chave.mascara, chave.origem) == (True, None, "••••••••", "arquivo")


def test_erro_de_validacao_nao_ecoa_valor(store):
    _guardar(store)
    with pytest.raises(ErroConfiguracao) as exc:
        store.salvar_perfil_llm(ADMIN, "anthropic", campos={"base_url": f"nao-e-url-{SEGREDO}"})
    assert SEGREDO not in str(exc.value) and "URL válida" in str(exc.value)
    assert exc.value.campo == "base_url"
    with pytest.raises(ErroConfiguracao, match="campo desconhecido") as exc:
        store.salvar_perfil_llm(ADMIN, "anthropic", campos={"api_key": SEGREDO})
    assert exc.value.campo == "api_key" and SEGREDO not in str(exc.value)


def test_teste_de_llm_nao_vaza_a_chave_ecoada_pelo_provedor(tmp_path):
    def fabrica(cfg, precos):
        corpo = {"error": {"message": f"invalid x-api-key: {cfg.api_key.get_secret_value()}"}}
        transporte = httpx.MockTransport(lambda r: httpx.Response(401, json=corpo))
        llm = AnthropicLLM(cfg.modelo, cfg.api_key, transport=transporte, tentativas=1)
        return LLMConfigurado(llm, {}, precos)

    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=fabrica)
    _guardar(store)
    r = store.testar_llm(ADMIN, "anthropic")
    assert (r.ok, r.causa) == (False, "autenticacao")
    assert SEGREDO not in r.model_dump_json() and "[redigido]" in r.detalhe
    assert SEGREDO not in store.auditoria.arquivo.read_text(encoding="utf-8")


def test_remover_e_manter_segredo(store):
    _guardar(store)
    store.salvar_perfil_llm(
        ADMIN, "anthropic", campos={"modelo": "claude-sonnet-5-5"}
    )  # sem segredos: mantém
    perfil = next(p for p in store.visao().perfis if p.tipo == "anthropic")
    assert next(c for c in perfil.campos if c.nome == "api_key").definido
    store.salvar_perfil_llm(ADMIN, "anthropic", segredos={"api_key": None})
    perfil = next(p for p in store.visao().perfis if p.tipo == "anthropic")
    assert perfil.faltando == ["Chave de API"]
    eventos = store.auditoria.consultar(acao="config.alterar")
    assert eventos[-1].detalhes["segredos_removidos"] == ["api_key"]
    assert eventos[0].detalhes["segredos_trocados"] == ["api_key"]


def test_chave_obrigatoria_fora_do_modo_dev(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_MODO_DEV", "false")
    store = ConfiguracaoStore(tmp_path, env_file=None)
    with pytest.raises(ErroConfiguracao, match="ESTUDIO_CHAVE_CONFIG é obrigatória"):
        _guardar(store)
    monkeypatch.setenv("ESTUDIO_CHAVE_CONFIG", Fernet.generate_key().decode())
    _guardar(ConfiguracaoStore(tmp_path, env_file=None))
    assert not (tmp_path / "config" / ".chave").exists()


def test_chave_trocada_da_erro_amigavel(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_CHAVE_CONFIG", Fernet.generate_key().decode())
    _guardar(ConfiguracaoStore(tmp_path, env_file=None))
    monkeypatch.setenv("ESTUDIO_CHAVE_CONFIG", Fernet.generate_key().decode())
    store = ConfiguracaoStore(tmp_path, env_file=None)
    store.ativar_llm(ADMIN, "anthropic")
    with pytest.raises(ErroConfiguracao, match="não abre com a chave atual"):
        store.montar_llm()
    r = store.testar_llm(ADMIN)
    assert (r.ok, r.causa) == (False, "configuracao")


def test_chave_invalida_no_ambiente(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_CHAVE_CONFIG", "curta-demais")
    with pytest.raises(ErroConfiguracao, match="inválida") as exc:
        _guardar(ConfiguracaoStore(tmp_path, env_file=None))
    assert "curta-demais" not in str(exc.value)


def test_so_admin_altera(store):
    with pytest.raises(ConfiguracaoNegada):
        store.ativar_llm(ANALISTA, "fake")
    with pytest.raises(ConfiguracaoNegada):
        store.salvar_conexao(ANALISTA, "jira", habilitada=True)


def test_testes_de_conexao_exigem_admin(store):
    with pytest.raises(ConfiguracaoNegada):
        store.testar_llm(ANALISTA, "fake")
    with pytest.raises(ConfiguracaoNegada):
        store.testar_conexao(ANALISTA, "fake")
    assert not store.auditoria.arquivo.exists()


def test_limite_de_testes_por_usuario_por_minuto(tmp_path):
    agora = [1000.0]
    chamadas: list[str] = []

    def fabrica(cfg, precos):
        chamadas.append(cfg.provedor)
        return criar_llm(cfg, precos)

    store = ConfiguracaoStore(tmp_path, env_file=None, fabrica_llm=fabrica, relogio_testes=lambda: agora[0])
    resultados = [store.testar_llm(ADMIN, "fake") for _ in range(6)]
    resultados += [store.testar_conexao(ADMIN, "fake") for _ in range(5)]
    assert [r.ok for r in resultados] == [True] * 10 + [False]
    assert resultados[-1].causa == "limite_taxa" and "10 testes por minuto" in resultados[-1].mensagem
    assert len(chamadas) == 6
    agora[0] += 60
    assert store.testar_conexao(ADMIN, "fake").ok
    eventos = store.auditoria.consultar(acao="config")
    assert [e.acao for e in eventos].count("config.testar_llm") == 6
    assert [e.acao for e in eventos].count("config.testar_conexao") == 6
    assert eventos[10].detalhes == {"ok": False, "causa": "limite_taxa", "latencia_ms": 0}
