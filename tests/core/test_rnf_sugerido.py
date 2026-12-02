"""RNF sugerido pelo modelo: vira pergunta de decisão para a área e só vira requisito depois da decisão."""

import pytest
from pydantic import ValidationError

from estudio.domain.models import NaturezaPergunta, Pergunta, RNFSugerido, UsoLLM
from estudio.llm import RespostaLLM, gerar_validado
from estudio.llm.fake import LLMFake
from estudio.pipeline.analisar import executar_tarefas
from estudio.pipeline.impacto import Alteracao, avaliar_impacto
from estudio.pipeline.tarefas import SaidaSugerirRNF
from estudio.prompts import montar_usuario

from .test_analisar import _entrevista_e_transcricao

SUGESTAO = {
    "titulo": "Registrar quem consultou o rating do cliente",
    "descricao": "Cada consulta ao rating fica registrada com usuário, data e cliente.",
    "categoria_rnf": "auditabilidade",
    "criterios_aceite": ["Dado um gerente Quando consulta o rating Então a consulta fica registrada"],
    "prioridade": "should",
    "ator": "Gerente PJ",
    "motivo": "A área consulta o rating, e a lista base pede trilha de acesso a dado de crédito.",
    "motivado_por": ["RF-0001"],
}


def _pergunta(**kw) -> Pergunta:
    base = {
        "id": "PRG-0001",
        "entrevista_id": "ENT-0001",
        "titulo": "Adotar o requisito?",
        "corpo": "c",
        "recomendacao": "Adotar.",
        "natureza": "decisao",
    }
    return Pergunta.model_validate({**base, **kw})


def test_pergunta_com_rnf_sugerido_so_existe_como_decisao():
    assert _pergunta(rnf_sugerido=SUGESTAO).rnf_sugerido == RNFSugerido.model_validate(SUGESTAO)
    with pytest.raises(ValidationError, match="decisão"):
        _pergunta(rnf_sugerido=SUGESTAO, natureza=NaturezaPergunta.FATO)
    with pytest.raises(ValidationError, match="criterios_aceite"):
        RNFSugerido.model_validate({**SUGESTAO, "criterios_aceite": []})


class LLMQueSugereNasPerguntas(LLMFake):
    """Põe um RNF sugerido em cada pergunta de decisão que o fake gera, nas perguntas e no impacto."""

    def gerar_json(self, tarefa, sistema, usuario, schema):
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "perguntas":
            for p in resposta.dados["perguntas"]:
                if p["natureza"] == "decisao":
                    p["rnf_sugerido"] = SUGESTAO
        return resposta


def test_rnf_sugerido_nas_perguntas_do_llm_nao_passa_da_fronteira():
    e, t = _entrevista_e_transcricao()
    bruto = executar_tarefas(e, [t], LLMQueSugereNasPerguntas(), dominio="bancario")
    assert any(p.natureza is NaturezaPergunta.DECISAO for p in bruto.perguntas)
    assert [p.rnf_sugerido for p in bruto.perguntas] == [None] * len(bruto.perguntas)


def test_rnf_sugerido_nas_perguntas_novas_do_impacto_nao_passa_da_fronteira():
    class NovaComSugestao:
        info = LLMFake().info

        def gerar_json(self, tarefa, sistema, usuario, schema):
            nova = _pergunta(rnf_sugerido=SUGESTAO).model_dump(mode="json")
            uso = UsoLLM(provedor="teste", modelo="teste", tarefa=tarefa, prompt_versao="")
            return RespostaLLM({"veredictos": [], "novas_perguntas": [nova]}, uso)

    imp = avaliar_impacto(
        Alteracao(_pergunta(), "a", "b", "m"), [], [], [], NovaComSugestao(), dominio="bancario"
    )
    assert [n.rnf_sugerido for n in imp.novas] == [None]


def test_fake_sugere_ate_duas_categorias_ausentes_motivadas_pelo_primeiro_rf():
    contexto = {
        "produto": "Giro",
        "requisitos": [
            {"id": "RNF-0001", "tipo": "nao_funcional", "titulo": "Abrir em 3 s", "categoria_rnf": "desempenho"},
            {"id": "RN-0001", "tipo": "regra_negocio", "titulo": "Alçada", "categoria_rnf": None},
            {"id": "RF-0002", "tipo": "funcional", "titulo": "Mostrar rating", "categoria_rnf": None},
        ],
        "rnf_vigentes": [{"id": "RNF-0009", "titulo": "Funcionar 24x7", "categoria_rnf": "disponibilidade"}],
        "recusadas": [{**SUGESTAO, "categoria_rnf": "seguranca"}],
    }
    saida = gerar_validado(LLMFake(), "sugerir_rnf", "", montar_usuario(contexto), SaidaSugerirRNF)
    assert [(s.categoria_rnf.value, s.motivado_por) for s in saida.sugestoes] == [
        ("privacidade", ["RF-0002"]),
        ("usabilidade", ["RF-0002"]),
    ]
