"""O chat conhece o projeto: verdades, glossário e fontes conectadas entram em cada turno do entrevistador."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from estudio.connectors.base import CausaErro, ErroConector, ResultadoBusca
from estudio.domain.models import (
    Enquadramento,
    Projeto,
    Segmento,
    TermoGlossario,
    TurnoAbertura,
    TurnoEnquadramento,
    TurnoFala,
    TurnoProposta,
    UsoLLM,
    Verdade,
)
from estudio.llm import LLMInfo, RespostaLLM
from estudio.pipeline.conversa import Conhecimento, Pesquisa, conversa_de, entrevistar, temas_da

AGORA = datetime(2026, 12, 19, tzinfo=UTC)
ALCADA = ResultadoBusca(
    "confluence", "Alçadas", "Até R$ 500 mil, o gerente aprova.", "https://wiki/alcadas", "C-1"
)


class Fonte:
    def __init__(self, nome="confluence", achados=(), erro=None):
        self.nome, self.achados, self.erro, self.consultas = nome, list(achados), erro, []

    def buscar(self, consulta, limite):
        self.consultas.append(consulta)
        if self.erro:
            raise ErroConector(self.nome, self.erro, "fora do ar")
        return self.achados[:limite]


class LLMRoteirizado:
    info = LLMInfo(provedor="teste", modelo="teste")

    def __init__(self, *saidas):
        self.saidas, self.contextos, self.sistemas = list(saidas), [], []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        inicio = usuario.index("{")
        self.contextos.append(json.JSONDecoder().raw_decode(usuario[inicio:])[0])
        self.sistemas.append(sistema)
        uso = UsoLLM(provedor="teste", modelo="teste", tarefa=tarefa, prompt_versao="")
        return RespostaLLM(self.saidas.pop(0), uso)


def saida(**extra):
    return {"pergunta": "Como funciona hoje?", "levantado": [], "cobertura": [], **extra}


def conversa(*falas, temas=()):
    q = Enquadramento(
        titulo="Renovar capital de giro",
        area="Crédito",
        produto="Capital de giro",
        segmento=Segmento.PJ,
        temas=list(temas),
    )
    return conversa_de(
        [
            TurnoAbertura(ts=AGORA, por="ana", nome="Ana", texto="Quero renovar o capital de giro sozinho"),
            TurnoProposta(ts=AGORA, enquadramento=q),
            TurnoEnquadramento(ts=AGORA, por="ana", enquadramento=q),
            *falas,
        ]
    )


PROJETO = Projeto(
    id="credito",
    nome="Crédito",
    descricao="",
    segmento=Segmento.PJ,
    produtos=[],
    criado_em=AGORA,
    criado_por="ana",
)
CONHECIMENTO = Conhecimento(
    verdades=[Verdade(id="VRD-0001", texto="Toda contratação exige assinatura digital.")],
    glossario=[TermoGlossario(termo="Alçada", definicao="Limite de aprovação", evitar=["teto"])],
)


def conduzir(llm, c, pesquisa):
    return entrevistar(llm, c, PROJETO, dominio="bancario", conhecimento=CONHECIMENTO, pesquisa=pesquisa)


def test_o_entrevistador_recebe_verdades_glossario_e_fatos_desde_a_primeira_pergunta():
    fonte, llm = Fonte(achados=[ALCADA]), LLMRoteirizado(saida())
    conduzir(llm, conversa(), Pesquisa([fonte]))
    ctx = llm.contextos[0]
    assert ctx["verdades_vigentes"] == [
        {"id": "VRD-0001", "texto": "Toda contratação exige assinatura digital."}
    ]
    assert ctx["glossario"][0] == {"termo": "Alçada", "definicao": "Limite de aprovação", "evitar": ["teto"]}
    assert "capital de giro" in fonte.consultas[0].lower()
    assert ctx["fontes"]["conectadas"] == ["confluence"]
    assert ctx["fatos"][0]["evidencia"] == "https://wiki/alcadas"


def test_o_entrevistador_pede_uma_busca_e_so_responde_depois_de_ver_o_resultado():
    c = conversa(
        *conduzida_ate_a_fala(),
    )
    fonte = Fonte(achados=[ALCADA])
    final = saida(
        rodada=[
            {
                "titulo": "Mantemos a alçada?",
                "recomendacao": "Manter o gerente até R$ 500 mil.",
                "evidencias": ["https://wiki/alcadas", "https://inventada"],
            }
        ]
    )
    llm = LLMRoteirizado(saida(consultas=["alçada de aprovação"]), final)
    pesquisa = Pesquisa([fonte])
    s = conduzir(llm, c, pesquisa)
    assert fonte.consultas == ["alçada de aprovação"]
    assert llm.contextos[0]["fatos"] == [] and llm.contextos[1]["fatos"]
    assert s.rodada[0].evidencias == ["https://wiki/alcadas"]  # a inventada sai
    assert [f.titulo for f in pesquisa.novos] == ["Alçadas"]


def conduzida_ate_a_fala():
    from estudio.domain.models import TurnoPergunta

    return (
        TurnoPergunta(ts=AGORA, texto="Como funciona hoje?"),
        TurnoFala(ts=AGORA, por="ana", nome="Ana", texto="O gerente aprova até 800 mil"),
    )


def test_a_busca_para_quando_o_modelo_insiste():
    insistente = [saida(consultas=[f"consulta {n}"]) for n in range(6)]
    fonte = Fonte()
    fonte.buscar = lambda consulta, limite: [ResultadoBusca("jira", consulta, "texto", f"u/{consulta}", "")]
    llm = LLMRoteirizado(*insistente)
    conduzir(llm, conversa(*conduzida_ate_a_fala()), Pesquisa([fonte]))
    assert len(llm.contextos) == 3


def test_fonte_fora_do_ar_aparece_no_contexto_e_nao_derruba_o_turno():
    llm = LLMRoteirizado(saida())
    pesquisa = Pesquisa([Fonte("jira", erro=CausaErro.INDISPONIVEL)])
    conduzir(llm, conversa(), pesquisa)
    assert llm.contextos[0]["fontes"]["sem_resposta"] == ["jira"]
    assert pesquisa.sem_resposta == ["jira"]


def test_os_temas_da_necessidade_entram_no_checklist_e_travam_o_fim():
    c = conversa(temas=["O que acontece se o cliente tem restrição?"])
    assert temas_da(c, ())[0].id == "necessidade#1"
    llm = LLMRoteirizado(saida())
    conduzir(llm, c, Pesquisa([]))
    assert "necessidade#1" in [t["id"] for t in llm.contextos[0]["checklist"]]
