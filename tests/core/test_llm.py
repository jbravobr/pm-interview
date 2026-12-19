import base64
import json

import httpx
import pytest
from pydantic import SecretStr

from estudio.domain.models import Enquadramento, SegmentoTranscricao, Transcricao, UsoLLM
from estudio.llm import (
    ConfiguracaoLLM,
    ErroProvedor,
    LLMInfo,
    RespostaLLM,
    RespostaMalformada,
    SaidaInvalida,
    criar_llm,
    gerar_validado,
)
from estudio.llm.anthropic import AnthropicLLM
from estudio.llm.fake import LLMFake
from estudio.llm.openai_compat import OpenAICompatLLM
from estudio.pipeline.tarefas import SaidaGlossario, SaidaPerguntas, SaidaRequisitos
from estudio.prompts import TAREFAS, carregar, ler_usuario, montar_usuario

CHAVE = "sk-segredo-que-nao-pode-vazar-123"
SCHEMA = SaidaGlossario.model_json_schema()


def _mock(respostas: list[httpx.Response]):
    pedidos: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return respostas.pop(0)

    return httpx.MockTransport(handler), pedidos


def _anthropic_ok(entrada: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "stop_reason": "tool_use",
            "content": [
                {"type": "text", "text": "ok"},
                {"type": "tool_use", "id": "t1", "name": "saida_glossario", "input": entrada},
            ],
        },
    )


def test_prompts_tem_versao_e_texto_comum():
    for tarefa in TAREFAS:
        p = carregar(tarefa, "bancario")
        assert p.versao.startswith(f"{tarefa}@") and "+comum@" in p.versao
        assert "+dominio:bancario@" in p.versao
        assert "Nada inventado" in p.texto


def test_formato_do_usuario_ida_e_volta():
    t = Transcricao(
        id="TRN-0001",
        entrevista_id="ENT-0001",
        nome_arquivo="a.txt",
        formato="txt",
        segmentos=[
            SegmentoTranscricao(n=1, falante="Ana (Gerente PJ)", inicio="00:00:05", texto="Olá: tudo bem."),
            SegmentoTranscricao(n=2, falante=None, inicio=None, texto="Sem falante."),
        ],
        pii_removidas=0,
        carregada_por="ana",
        carregada_em="2026-11-29T10:00:00Z",
    )
    ctx, linhas = ler_usuario(montar_usuario({"produto": "Pix"}, [t]))
    assert ctx == {"produto": "Pix"}
    assert [(linha.transcricao_id, linha.segmento) for linha in linhas] == [
        ("TRN-0001", s) for s in t.segmentos
    ]


def test_anthropic_formato_do_pedido_e_parsing():
    transporte, pedidos = _mock([_anthropic_ok({"termos": []})])
    llm = AnthropicLLM(
        "claude-opus-5-5",
        SecretStr(CHAVE),
        base_url="https://recurso.services.ai.azure.com/anthropic/",
        auth="api-key",
        transport=transporte,
    )
    assert llm.gerar_json("glossario", "sistema", "usuario", SCHEMA).dados == {"termos": []}
    (req,) = pedidos
    assert str(req.url) == "https://recurso.services.ai.azure.com/anthropic/v1/messages"
    assert req.headers["api-key"] == CHAVE and "x-api-key" not in req.headers
    assert req.headers["anthropic-version"] == "2023-06-01"
    corpo = json.loads(req.content)
    assert corpo["model"] == "claude-opus-5-5"
    assert corpo["tools"][0] == {
        "name": "saida_glossario",
        "description": "Registra a saída estruturada da tarefa 'glossario'.",
        "input_schema": SCHEMA,
    }
    assert corpo["tool_choice"] == {"type": "auto"}
    assert corpo["messages"] == [{"role": "user", "content": "usuario"}]
    assert "temperature" not in corpo


def test_anthropic_auth_padrao_e_bearer():
    t1, p1 = _mock([_anthropic_ok({"termos": []})])
    AnthropicLLM("m", SecretStr(CHAVE), transport=t1).gerar_json("glossario", "s", "u", SCHEMA)
    assert p1[0].headers["x-api-key"] == CHAVE
    assert str(p1[0].url) == "https://api.anthropic.com/v1/messages"
    t2, p2 = _mock([_anthropic_ok({"termos": []})])
    AnthropicLLM("m", SecretStr(CHAVE), auth="bearer", transport=t2).gerar_json("glossario", "s", "u", SCHEMA)
    assert p2[0].headers["authorization"] == f"Bearer {CHAVE}"


def test_anthropic_sem_tool_use_e_malformada():
    transporte, _ = _mock(
        [httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}]})]
    )
    with pytest.raises(RespostaMalformada):
        AnthropicLLM("m", SecretStr(CHAVE), transport=transporte).gerar_json("glossario", "s", "u", SCHEMA)


@pytest.mark.parametrize("parada", ["refusal", "max_tokens"])
def test_anthropic_recusa_e_truncamento_sao_erro_de_provedor(parada):
    transporte, _ = _mock([httpx.Response(200, json={"stop_reason": parada, "content": []})])
    with pytest.raises(ErroProvedor):
        AnthropicLLM("m", SecretStr(CHAVE), transport=transporte).gerar_json("glossario", "s", "u", SCHEMA)


def test_retry_em_429_e_5xx_respeita_retry_after():
    esperas: list[float] = []
    transporte, pedidos = _mock(
        [
            httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "rate"}}),
            httpx.Response(503, json={"error": {"message": "indisponível"}}),
            _anthropic_ok({"termos": []}),
        ]
    )
    llm = AnthropicLLM("m", SecretStr(CHAVE), transport=transporte, espera=esperas.append, tentativas=3)
    assert llm.gerar_json("glossario", "s", "u", SCHEMA).dados == {"termos": []}
    assert len(pedidos) == 3
    assert esperas == [7.0, 2.0]


def test_erro_4xx_nao_repete_e_nao_vaza_segredo(caplog):
    corpo = {"error": {"message": f"Incorrect API key provided: {CHAVE}"}}
    transporte, pedidos = _mock([httpx.Response(401, json=corpo)])
    llm = OpenAICompatLLM("gpt", SecretStr(CHAVE), base_url="https://x/v1", transport=transporte)
    with pytest.raises(ErroProvedor) as exc:
        llm.gerar_json("glossario", "s", "u", SCHEMA)
    assert exc.value.status == 401 and len(pedidos) == 1
    assert CHAVE not in str(exc.value) and CHAVE not in caplog.text
    assert CHAVE not in repr(ConfiguracaoLLM(api_key=CHAVE))


def test_rede_falha_ate_esgotar_tentativas():
    def handler(request):
        raise httpx.ConnectTimeout("timeout", request=request)

    llm = OpenAICompatLLM(
        "m",
        None,
        base_url="http://localhost:11434/v1",
        transport=httpx.MockTransport(handler),
        espera=lambda s: None,
    )
    with pytest.raises(ErroProvedor, match="falha de rede"):
        llm.gerar_json("glossario", "s", "u", SCHEMA)


def test_openai_compat_formato_do_pedido_e_parsing():
    resposta = {
        "choices": [{"finish_reason": "stop", "message": {"content": '```json\n{"termos": []}\n```'}}]
    }
    transporte, pedidos = _mock([httpx.Response(200, json=resposta)])
    llm = OpenAICompatLLM(
        "gpt-x",
        SecretStr(CHAVE),
        base_url="https://recurso.services.ai.azure.com/openai/v1",
        auth="api-key",
        transport=transporte,
    )
    assert llm.gerar_json("glossario", "sis", "usu", SCHEMA).dados == {"termos": []}
    (req,) = pedidos
    assert str(req.url) == "https://recurso.services.ai.azure.com/openai/v1/chat/completions"
    assert req.headers["api-key"] == CHAVE and "authorization" not in req.headers
    corpo = json.loads(req.content)
    assert corpo["messages"] == [{"role": "system", "content": "sis"}, {"role": "user", "content": "usu"}]
    assert corpo["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "saida_glossario", "schema": SCHEMA, "strict": False},
    }


def test_openai_compat_conteudo_invalido_e_truncado():
    ruim = {"choices": [{"finish_reason": "stop", "message": {"content": "não é json"}}]}
    t1, _ = _mock([httpx.Response(200, json=ruim)])
    with pytest.raises(RespostaMalformada):
        OpenAICompatLLM("m", None, base_url="http://x/v1", transport=t1).gerar_json(
            "glossario", "s", "u", SCHEMA
        )
    cortado = {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}
    t2, _ = _mock([httpx.Response(200, json=cortado)])
    with pytest.raises(ErroProvedor, match="truncada"):
        OpenAICompatLLM("m", None, base_url="http://x/v1", transport=t2).gerar_json(
            "glossario", "s", "u", SCHEMA
        )


class Roteiro:
    """LLM que devolve respostas pré-definidas e guarda as mensagens recebidas."""

    def __init__(self, *respostas):
        self.info = LLMInfo("roteiro", "r1")
        self.respostas = list(respostas)
        self.usuarios: list[str] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.usuarios.append(usuario)
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return RespostaLLM(r, UsoLLM(provedor="roteiro", modelo="r1", tarefa=tarefa, prompt_versao=""))


def test_validacao_repete_uma_vez_enviando_os_erros():
    llm = Roteiro({"termos": [{"termo": "x"}]}, {"termos": [{"termo": "alçada", "definicao": "limite"}]})
    saida = gerar_validado(llm, "glossario", "s", "u", SaidaGlossario)
    assert saida.termos[0].termo == "alçada"
    assert "termos.0.definicao" in llm.usuarios[1] and llm.usuarios[1].startswith("u\n")


def test_validacao_falha_tipada_apos_segunda_tentativa():
    llm = Roteiro(RespostaMalformada("sem ferramenta"), {"termos": "errado"})
    with pytest.raises(SaidaInvalida) as exc:
        gerar_validado(llm, "glossario", "s", "u", SaidaGlossario)
    assert exc.value.tarefa == "glossario" and "sem ferramenta" in llm.usuarios[1]


def test_fabrica_le_ambiente(monkeypatch):
    monkeypatch.setenv("ESTUDIO_LLM_PROVEDOR", "anthropic")
    monkeypatch.setenv("ESTUDIO_LLM_API_KEY", CHAVE)
    monkeypatch.setenv("ESTUDIO_LLM_BASE_URL", "https://recurso.services.ai.azure.com/anthropic")
    llm = criar_llm()
    assert llm.info == LLMInfo("anthropic", "claude-opus-5-5")
    monkeypatch.setenv("ESTUDIO_LLM_PROVEDOR", "nao-existe")
    with pytest.raises(ValueError, match="desconhecido"):
        criar_llm()
    assert criar_llm(ConfiguracaoLLM(provedor="fake")).info == LLMFake().info


def test_fake_gera_saida_valida_a_partir_do_texto():
    t = Transcricao(
        id="TRN-0001",
        entrevista_id="ENT-0001",
        nome_arquivo="a.txt",
        formato="txt",
        segmentos=[
            SegmentoTranscricao(
                n=1,
                falante="Ana (Gerente PJ)",
                inicio=None,
                texto="Bom dia. A tela precisa responder em até 3 segundos. O limite não pode passar da alçada.",
            ),
            SegmentoTranscricao(
                n=2, falante="Rui (Crédito)", inicio=None, texto="O sistema deve gravar o rating."
            ),
        ],
        pii_removidas=0,
        carregada_por="ana",
        carregada_em="2026-11-29T10:00:00Z",
    )
    ctx = {"entrevista_id": "ENT-0001", "produto": "Capital de giro", "segmento": "PJ", "area": "Crédito PJ"}
    fake = LLMFake()
    reqs = gerar_validado(fake, "requisitos", "", montar_usuario(ctx, [t]), SaidaRequisitos).requisitos
    assert [(r.id, r.tipo.value, r.ator) for r in reqs] == [
        ("RNF-0001", "nao_funcional", "Gerente PJ"),
        ("RN-0001", "regra_negocio", "Gerente PJ"),
        ("RF-0001", "funcional", "Crédito"),
    ]
    assert reqs[0].fontes[0].trecho == "A tela precisa responder em até 3 segundos."
    ctx["requisitos"] = [{"id": r.id, "titulo": r.titulo} for r in reqs]
    perguntas = gerar_validado(fake, "perguntas", "", montar_usuario(ctx, [t]), SaidaPerguntas).perguntas
    assert 3 <= len(perguntas) <= 6
    assert any(p.natureza.value == "fato" for p in perguntas)
    assert any(p.depende_de for p in perguntas)


def test_openai_compat_usuario_e_senha_vao_no_cabecalho_basic():
    resposta = {"choices": [{"finish_reason": "stop", "message": {"content": '{"termos": []}'}}]}
    transporte, pedidos = _mock([httpx.Response(200, json=resposta)])
    llm = OpenAICompatLLM(
        "gpt-x",
        SecretStr("s3nha:com:dois-pontos"),
        base_url="https://gateway.banco/v1",
        auth="basic",
        usuario="svc-estudio",
        transport=transporte,
    )

    llm.gerar_json("glossario", "sis", "usu", SCHEMA)

    (req,) = pedidos
    esperado = base64.b64encode(b"svc-estudio:s3nha:com:dois-pontos").decode()
    assert req.headers["authorization"] == f"Basic {esperado}"


def test_openai_compat_chave_de_api_continua_bearer():
    resposta = {"choices": [{"finish_reason": "stop", "message": {"content": '{"termos": []}'}}]}
    transporte, pedidos = _mock([httpx.Response(200, json=resposta)])
    llm = OpenAICompatLLM(
        "gpt-x", SecretStr(CHAVE), base_url="https://api.openai.com/v1", transport=transporte
    )

    llm.gerar_json("glossario", "sis", "usu", SCHEMA)

    assert pedidos[0].headers["authorization"] == f"Bearer {CHAVE}"


@pytest.mark.parametrize(
    ("usuario", "senha"), [("", "s3nha"), ("svc", None)], ids=["sem-usuario", "sem-senha"]
)
def test_openai_compat_basic_incompleto_e_erro_ao_montar(usuario, senha):
    cfg = ConfiguracaoLLM(
        _env_file=None,
        provedor="openai_compat",
        modelo="gpt-x",
        base_url="https://gateway.banco/v1",
        auth="basic",
        usuario=usuario,
        api_key=senha,
    )

    with pytest.raises(ValueError, match="usuário e a senha"):
        criar_llm(cfg)


def test_llm_de_demonstracao_encurta_o_titulo_de_uma_intencao_longa():
    contexto = {"intencao": "O limite que o aplicativo decide sozinho baixa " + "de novo " * 20}
    r = gerar_validado(LLMFake(), "enquadrar", "x", montar_usuario(contexto), Enquadramento)
    assert len(r.titulo) <= 140 and r.titulo.startswith("O limite que o aplicativo")
