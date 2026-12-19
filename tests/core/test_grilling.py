"""A skill grilling (mattpocock/skills, MIT) conduz as tarefas que fazem perguntas: rodadas pela fronteira da árvore,
recomendação em cada pergunta e fatos que não travam a conversa quando não há fonte."""

from pathlib import Path

import pytest

from estudio.prompts import DominioInvalido, SelecaoSkills, carregar, dominios, skills_disponiveis

SKILL = Path(__file__).parents[2] / "src" / "estudio" / "skills" / "grilling"


def test_a_grilling_e_uma_skill_de_metodo_com_a_licenca_e_o_original():
    grilling = next(s for s in skills_disponiveis() if s.id == "grilling")
    assert grilling.tipo == "metodo"
    licenca = (SKILL / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in licenca and "Matt Pocock" in licenca
    assert "Interview the user relentlessly" in (SKILL / "ORIGINAL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("tarefa", ["entrevistar", "perguntas"])
def test_as_tarefas_que_perguntam_seguem_a_grilling_e_a_versao_mostra_isso(tarefa):
    prompt = carregar(tarefa, "bancario")
    assert prompt.versao.endswith("+metodo:grilling@1.1.0")
    assert "## Método de condução: Grilling" in prompt.texto
    assert "fronteira" in prompt.texto and "recomendação" in prompt.texto


def test_sem_fonte_de_conhecimento_a_grilling_manda_propor_e_seguir():
    texto = carregar("entrevistar", "bancario").texto
    assert "sem fonte" in texto.lower()


def test_as_tarefas_que_nao_perguntam_ficam_sem_metodo():
    assert "metodo:" not in carregar("requisitos", "bancario").versao
    assert "Método de condução" not in carregar("glossario", "bancario").texto


def test_a_grilling_nao_e_perfil_nem_conhecimento_que_a_entrevista_escolhe():
    assert "grilling" not in dominios()
    with pytest.raises(DominioInvalido):
        carregar("requisitos", SelecaoSkills("bancario", ("grilling",)))
