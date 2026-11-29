"""Medição de uso em todos os provedores, tabela de preços e escolha de modelo por tarefa."""

import httpx
import pytest
from pydantic import SecretStr

from estudio.domain.models import UsoLLM
from estudio.llm import (
    PRECOS_PADRAO,
    ConfiguracaoLLM,
    ErroProvedor,
    LLMConfigurado,
    LLMInfo,
    Preco,
    RespostaLLM,
    criar_llm,
    precificar,
)
from estudio.llm.anthropic import AnthropicLLM
from estudio.llm.fake import LLMFake
from estudio.llm.openai_compat import OpenAICompatLLM
from estudio.pipeline.tarefas import SaidaGlossario

SCHEMA = SaidaGlossario.model_json_schema()


def _transporte(corpo: dict) -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: httpx.Response(200, json=corpo))


def _uso(**campos) -> UsoLLM:
    return UsoLLM(
        **{"provedor": "p", "modelo": "claude-opus-5-5", "tarefa": "t", "prompt_versao": "", **campos}
    )


def test_anthropic_le_usage_da_resposta():
    corpo = {
        "stop_reason": "tool_use",
        "content": [{"type": "tool_use", "name": "saida_glossario", "input": {"termos": []}}],
        "usage": {
            "input_tokens": 1200,
            "output_tokens": 300,
            "cache_read_input_tokens": 50,
            "cache_creation_input_tokens": 10,
        },
    }
    r = AnthropicLLM("claude-opus-5-5", SecretStr("k"), transport=_transporte(corpo)).gerar_json(
        "glossario", "s", "u", SCHEMA
    )
    assert (r.uso.provedor, r.uso.modelo, r.uso.tarefa) == ("anthropic", "claude-opus-5-5", "glossario")
    assert (r.uso.tokens_entrada, r.uso.tokens_saida) == (1200, 300)
    assert (r.uso.tokens_cache_leitura, r.uso.tokens_cache_escrita) == (50, 10)
    assert r.uso.custo_origem == "desconhecido"  # o adaptador não precifica; a fábrica sim


def test_truncamento_leva_o_uso_no_erro():
    corpo = {
        "stop_reason": "max_tokens",
        "content": [],
        "usage": {"input_tokens": 10, "output_tokens": 16000},
    }
    with pytest.raises(ErroProvedor) as exc:
        AnthropicLLM("m", SecretStr("k"), transport=_transporte(corpo)).gerar_json(
            "glossario", "s", "u", SCHEMA
        )
    assert exc.value.uso is not None and exc.value.uso.tokens_saida == 16000


def test_openai_compat_separa_tokens_de_cache():
    corpo = {
        "choices": [{"finish_reason": "stop", "message": {"content": '{"termos": []}'}}],
        "usage": {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "prompt_tokens_details": {"cached_tokens": 400},
        },
    }
    r = OpenAICompatLLM("gpt-x", None, base_url="http://x/v1", transport=_transporte(corpo)).gerar_json(
        "glossario", "s", "u", SCHEMA
    )
    assert (r.uso.tokens_entrada, r.uso.tokens_cache_leitura, r.uso.tokens_saida) == (600, 400, 200)


def test_fake_estima_tokens_e_custa_zero():
    r = LLMFake().gerar_json("glossario", "s" * 40, "# Contexto\n```json\n{}\n```", SCHEMA)
    assert r.uso.tokens_entrada == (40 + len("# Contexto\n```json\n{}\n```")) // 4
    assert r.uso.tokens_saida > 0
    assert (r.uso.custo_usd, r.uso.custo_origem) == (0.0, "provedor")


def test_precos_padrao_dos_modelos_claude():
    assert set(PRECOS_PADRAO) == {
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "claude-fable-5-2",
    }
    assert PRECOS_PADRAO["claude-opus-5-5"] == Preco(
        entrada=4.0, saida=20.0, cache_leitura=0.2, cache_escrita=5.0
    )


def test_precificar_pela_tabela():
    uso = _uso(tokens_entrada=1_000_000, tokens_saida=100_000, tokens_cache_leitura=500_000)
    p = precificar(uso, PRECOS_PADRAO)
    assert p.custo_origem == "tabela"
    assert p.custo_usd == pytest.approx(4.0 + 2.0 + 0.1)


def test_custo_do_provedor_vence_a_tabela():
    uso = _uso(tokens_entrada=1_000_000, custo_usd=0.5, custo_origem="provedor")
    assert precificar(uso, PRECOS_PADRAO) == uso


@pytest.mark.parametrize(
    "tabela",
    [
        {},  # modelo fora da tabela
        {"claude-opus-5-5": Preco()},  # entrada vazia
        {"claude-opus-5-5": Preco(entrada=4.0, saida=20.0)},  # usou cache, sem preço de cache
    ],
)
def test_preco_vazio_vira_desconhecido(tabela):
    uso = _uso(tokens_entrada=10, tokens_saida=10, tokens_cache_leitura=5)
    p = precificar(uso, tabela)
    assert (p.custo_usd, p.custo_origem) == (0.0, "desconhecido")


class _Fixo:
    def __init__(self, modelo: str):
        self.info = LLMInfo("anthropic", modelo)
        self.tarefas: list[str] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.tarefas.append(tarefa)
        return RespostaLLM(
            {"ok": True}, _uso(modelo=self.info.modelo, tarefa=tarefa, tokens_entrada=1_000_000)
        )


def test_configurado_roteia_por_tarefa_e_precifica():
    opus, sonnet = _Fixo("claude-opus-5-5"), _Fixo("claude-sonnet-5-5")
    llm = LLMConfigurado(opus, {"glossario": sonnet}, PRECOS_PADRAO)
    assert llm.info == opus.info
    assert llm.gerar_json("glossario", "s", "u", {}).uso.custo_usd == pytest.approx(2.0)
    assert llm.gerar_json("requisitos", "s", "u", {}).uso.custo_usd == pytest.approx(4.0)
    assert (opus.tarefas, sonnet.tarefas) == (["requisitos"], ["glossario"])


def test_fabrica_cria_um_llm_por_modelo_de_tarefa(monkeypatch):
    cfg = ConfiguracaoLLM(
        _env_file=None,
        provedor="anthropic",
        api_key="k",
        modelo="claude-opus-5-5",
        modelos_por_tarefa={"glossario": "claude-haiku-5-5", "requisitos": "claude-opus-5-5"},
    )
    llm = criar_llm(cfg)
    assert llm.info.modelo == "claude-opus-5-5"
    assert {t: m.info.modelo for t, m in llm._por_tarefa.items()} == {"glossario": "claude-haiku-5-5"}


def test_tarefa_desconhecida_no_modelo_por_tarefa_e_recusada():
    with pytest.raises(ValueError, match="tarefas desconhecidas"):
        ConfiguracaoLLM(_env_file=None, provedor="fake", modelos_por_tarefa={"inventada": "x"})
