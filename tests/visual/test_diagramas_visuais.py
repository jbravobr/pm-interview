"""Prova visual: cada diagrama, desenhado no Edge como na tela do Estúdio, sai sem sobreposição.

Roda só com `uv run pytest -m visual` (a suíte normal pula). A falha guarda a screenshot do visor em
`data/visual/<tipo>/<caso>.png` e cita o caminho na mensagem.
"""

from __future__ import annotations

import math
from collections.abc import Iterator

import pytest
from diagrams.gerador import gerar_processo, gerar_sequencia

from estudio.diagrams import bpmn, exemplos, mermaid
from estudio.diagrams._texto import largura_texto, limpar
from estudio.domain.models import DiagramaSequencia, Jornada, ProcessoBPMN, Workflow

from . import bateria
from .bateria import BPMN_QUANTIDADE, SEMENTES, Bancada, Caso, EdgeAusente, Tipo, casos

pytestmark = pytest.mark.visual
CASOS = casos()


@pytest.fixture(scope="module")
def bancada() -> Iterator[Bancada]:
    b = Bancada()
    try:
        b.__enter__()
    except EdgeAusente as e:
        pytest.skip(str(e))
    yield b
    b.__exit__(None, None, None)


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.rotulo)
def test_diagrama_sem_sobreposicao(bancada: Bancada, caso: Caso) -> None:
    if isinstance(caso.modelo, ProcessoBPMN):
        # A afirmação sob prova: verificador geométrico vazio implica zero sobreposição no navegador.
        assert bpmn.verificar_layout(bpmn.layout(caso.modelo)) == []
    medicao = bancada.medir(caso)
    if not medicao.ok:
        pytest.fail(medicao.mensagem(), pytrace=False)


@pytest.mark.parametrize("exemplo", [exemplos.sequencia_kyc_pj, exemplos.workflow_proposta_credito])
def test_detector_acusa_linha_sobre_texto_sem_os_fundos(bancada: Bancada, exemplo) -> None:
    """Controle negativo: sem os fundos do diagrama.js, linha de vida e transição cruzam rótulos."""
    modelo = exemplo()
    tipo = Tipo.SEQUENCIA if isinstance(modelo, DiagramaSequencia) else Tipo.WORKFLOW
    medicao = bancada.medir(Caso(tipo, f"controle-{modelo.id}", modelo), sem_fundos=True)
    assert any(v.startswith("linha sobre texto") for v in medicao.violacoes), medicao.mensagem()


def _titulo_de_lane_em_duas_linhas(nome: str) -> int:
    """Dimensionamento de lane anterior a b6453cd: título em até 2 linhas na faixa de 30px."""
    return max(bpmn.LANE_ALTURA_MINIMA, math.ceil(largura_texto(limpar(nome), bpmn.FONTE_TAREFA) / 2) + 40)


@pytest.mark.parametrize(
    ("caso", "modulo", "nome", "valor", "acusacoes"),
    [
        (
            Caso(Tipo.SEQUENCIA, "controle-sem-wrap-19", gerar_sequencia(19)),
            mermaid,
            "_QUEBRA",
            "",
            ("texto cortado",),
        ),
        (
            Caso(Tipo.BPMN, "controle-titulo-191", gerar_processo(191)),
            bpmn,
            "_altura_para_titulo",
            _titulo_de_lane_em_duas_linhas,
            ("texto na borda",),
        ),
    ],
    ids=lambda v: v.nome if isinstance(v, Caso) else None,
)
def test_detector_acusa_defeito_ja_corrigido_quando_ele_volta(
    bancada: Bancada, monkeypatch, caso, modulo, nome, valor, acusacoes
) -> None:
    """Controle: com a correção desfeita, a bateria acusa de novo o que achou antes dela."""
    monkeypatch.setattr(modulo, nome, valor)
    violacoes = bancada.medir(caso).violacoes
    for acusacao in acusacoes:
        assert any(acusacao in v for v in violacoes), (acusacao, violacoes)


def test_detector_ve_aresta_sob_rotulo(bancada: Bancada, monkeypatch) -> None:
    """Controle da métrica de rótulo alheio: contando também o próprio rótulo, ela acha as arestas sob rótulos."""
    assert "id !== dono" in bateria.MEDICAO
    monkeypatch.setattr(bateria, "MEDICAO", bateria.MEDICAO.replace("id !== dono", "true"))
    modelo = exemplos.workflow_proposta_credito()
    medicao = bancada.medir(Caso(Tipo.WORKFLOW, "controle-aresta-sob-rotulo", modelo))
    assert sum(" passa sob " in v for v in medicao.violacoes) >= len(modelo.transicoes) // 2, (
        medicao.violacoes
    )


def _mensagens(d: DiagramaSequencia) -> int:
    return sum(1 for _ in mermaid._mensagens(d.passos))


def _profundidade(passos: list, nivel: int = 0) -> int:
    blocos = [p for p in passos if not hasattr(p, "texto")]
    return max([nivel, *(_profundidade(b.passos + (b.senao or []), nivel + 1) for b in blocos)])


def test_cobertura_da_bateria() -> None:
    """A bateria cobre o tamanho que o LLM produz em entrevista real, não só os exemplos pequenos."""
    por_tipo = {t: [c.modelo for c in CASOS if c.tipo is t] for t in Tipo}
    assert len(por_tipo[Tipo.SEQUENCIA]) >= len(SEMENTES[Tipo.SEQUENCIA]) + 1 >= 31
    assert len(por_tipo[Tipo.WORKFLOW]) >= len(SEMENTES[Tipo.WORKFLOW]) + 1 >= 21
    assert len(por_tipo[Tipo.JORNADA]) >= len(SEMENTES[Tipo.JORNADA]) + 1 >= 16
    assert len(por_tipo[Tipo.BPMN]) == BPMN_QUANTIDADE + len(exemplos.PROCESSOS) >= 18
    nomes = {c.nome for c in CASOS}
    assert {f"exemplo-{f().id}" for f in exemplos.TODOS} <= nomes

    sequencias: list[DiagramaSequencia] = por_tipo[Tipo.SEQUENCIA]
    mensagens = [_mensagens(d) for d in sequencias[1:]]
    assert min(mensagens) >= 15 and max(mensagens) >= 38
    assert sum(_profundidade(d.passos) >= 3 for d in sequencias) >= 5
    assert sum(len(d.participantes) >= 7 for d in sequencias) >= 5
    workflows: list[Workflow] = por_tipo[Tipo.WORKFLOW][1:]
    assert min(len(w.estados) for w in workflows) >= 10 and max(len(w.estados) for w in workflows) >= 19
    jornadas: list[Jornada] = por_tipo[Tipo.JORNADA][1:]
    assert min(len(j.etapas) for j in jornadas) >= 5 and max(len(j.etapas) for j in jornadas) == 8
    processos: list[ProcessoBPMN] = por_tipo[Tipo.BPMN][len(exemplos.PROCESSOS) :]
    assert min(len(p.nos) for p in processos) >= 20
