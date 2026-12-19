"""Conversa no Edge: a linha "Em aberto, rodada N" do rodapé fica numa linha só, mesmo com a rodada longa da grilling
(TurnoPergunta.com_rodada põe na pergunta a abertura, os itens e as recomendações), nas duas peles.

Marcado como `visual` (precisa do Edge).
"""

from __future__ import annotations

import pytest

from estudio.domain.models import Segmento

from .telas import INTENCAO_CHAT, EdgeAusente, U, edge, entrar, servidor

pytestmark = pytest.mark.visual

ITEM_LONGO = {
    "titulo": (
        "Qual prazo o Crédito tem para devolver o parecer da renovação do limite de capital de giro, contado a partir de "
        "quando, e qual é o horário de corte do dia útil para a proposta que chega depois do expediente?"
    ),
    "corpo": (
        "Você disse que a regra combinada é de 2 dias úteis, mas o acordo de nível de serviço diz 5 dias úteis. Falta "
        "dizer a partir de quando o prazo conta e o que acontece com a proposta enviada depois das 18 horas."
    ),
    "recomendacao": (
        "Adotar 5 dias úteis, como está no acordo vigente, contados do envio da proposta com todos os documentos; o "
        "que chegar depois das 18 horas conta no dia útil seguinte."
    ),
}


class ComRodada:
    """Repassa ao LLM do cenário e põe na pergunta do entrevistador uma rodada de três perguntas longas."""

    def __init__(self, llm):
        self._llm = llm
        self.info = llm.info

    def gerar_json(self, tarefa, sistema, usuario, schema):
        r = self._llm.gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "entrevistar":
            r.dados["rodada"] = [ITEM_LONGO] * 3
        return r


@pytest.fixture(scope="module")
def bancada():
    try:
        with servidor(cenario=False) as s, edge() as navegador:
            est, ana = s.estudio, U["ana"]
            p = est.criar_projeto(
                ana,
                nome="Crédito PJ",
                descricao="Renovação de capital de giro.",
                segmento=Segmento.PJ,
                produtos=["giro"],
            )
            e = est.iniciar_conversa(ana, p.id, INTENCAO_CHAT)
            est.responder_conversa(ana, p.id, e.id)
            est.confirmar_enquadramento(ana, p.id, e.id, est.conversa(p.id, e.id).proposta)
            est.llm = ComRodada(est.llm)
            est.responder_conversa(ana, p.id, e.id)
            s.ids.update(projeto=p.id, conversa=e.id)
            yield s, navegador
    except EdgeAusente as e:
        pytest.skip(str(e))


# Mostra a linha (ela só aparece quando a pergunta sai de vista) e compara a altura dela com a de uma cópia que tem
# só o rótulo, que ocupa uma linha com certeza.
_LINHA_EM_ABERTO = """() => {
  const linha = document.querySelector('[data-aberta]');
  linha.hidden = false;
  const copia = linha.cloneNode(false);
  copia.textContent = 'Em aberto';
  linha.after(copia);
  const r = linha.getBoundingClientRect(), c = copia.getBoundingClientRect();
  const ver = linha.querySelector('[data-ver-aberta]').getBoundingClientRect();
  copia.remove();
  return {altura: r.height, umaLinha: c.height, texto: linha.textContent, verDentro: ver.width > 0 && ver.left >= r.left - 0.5
          && ver.right <= r.right + 0.5 && ver.top >= r.top - 0.5 && ver.bottom <= r.bottom + 0.5};
}"""


@pytest.mark.parametrize("layout", ["cabine", "tui"])
@pytest.mark.parametrize("largura", [1366, 390])
def test_linha_em_aberto_fica_numa_linha_mesmo_com_rodada_longa(bancada, layout, largura):
    s, navegador = bancada
    pagina = entrar(navegador, s.base, "ana", largura=largura, layout=layout)
    pagina.goto(f"{s.base}/projetos/{s.ids['projeto']}/entrevistas/{s.ids['conversa']}/conversa")
    pagina.wait_for_load_state("networkidle")
    assert ITEM_LONGO["recomendacao"] in pagina.locator("#pergunta-aberta").inner_text(), (
        "a rodada está em aberto"
    )
    m = pagina.evaluate(_LINHA_EM_ABERTO)
    assert m["texto"].startswith("Em aberto, rodada 1:")
    assert m["altura"] <= m["umaLinha"] + 0.5, f"uma linha só: {m['altura']} px contra {m['umaLinha']} px"
    assert m["verDentro"], "o link Ver a pergunta fica inteiro na linha"
    assert pagina.erros == []
    pagina.context.close()
