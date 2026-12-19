"""F4: o checklist de cobertura de negócio vem das skills da entrevista."""

import shutil

import pytest

from estudio import prompts
from estudio.prompts import DominioInvalido, ItemChecklist, SelecaoSkills, carregar, checklist


def _skill(raiz, nome, meta, corpo):
    (raiz / nome).mkdir()
    (raiz / nome / "SKILL.md").write_text(
        f"---\nname: {nome}\ndescription: Skill {nome}.\nmetadata:\n  versao: 1.0.0\n  nome: {nome.title()}\n"
        f"{meta}---\n{corpo}",
        encoding="utf-8",
    )


@pytest.fixture
def raiz(tmp_path, monkeypatch):
    shutil.copytree(prompts._SKILLS / "bancario", tmp_path / "bancario")
    _skill(
        tmp_path,
        "cartoes",
        "  tipo: conhecimento\n",
        "Cartão de crédito tem fatura e limite.\n\n## checklist\n- Quem contesta a compra?\n"
        "- Em quantos dias a contestação é respondida?\n",
    )
    monkeypatch.setattr(prompts, "_SKILLS", tmp_path)
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()
    yield tmp_path
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()


def test_o_perfil_bancario_traz_um_checklist_de_negocio():
    itens = checklist("bancario")
    assert len(itens) >= 8
    assert all(i.id == f"bancario#{n}" for n, i in enumerate(itens, start=1))
    assert all(i.texto.endswith("?") for i in itens)


def test_o_checklist_do_perfil_nao_vira_marcador_nem_muda_o_prompt(raiz):
    """O hash dos prompts (test_dominios) prova o mesmo para todas as tarefas; aqui, o texto não entra."""
    texto = carregar("entrevistar", "bancario").texto
    assert all(i.texto not in texto for i in checklist("bancario"))


def test_conhecimento_soma_os_itens_depois_dos_do_perfil_e_sai_do_corpo(raiz):
    selecao = SelecaoSkills("bancario", ("cartoes",))
    itens = checklist(selecao)
    assert itens[-2:] == (
        ItemChecklist("cartoes#1", "Quem contesta a compra?"),
        ItemChecklist("cartoes#2", "Em quantos dias a contestação é respondida?"),
    )
    assert itens[: len(checklist("bancario"))] == checklist("bancario")
    texto = carregar("entrevistar", selecao).texto
    assert "Cartão de crédito tem fatura" in texto and "Quem contesta a compra?" not in texto


def test_skill_sem_checklist_nao_soma_item(raiz):
    _skill(raiz, "pix", "  tipo: conhecimento\n", "Pix é instantâneo.\n")
    assert checklist(SelecaoSkills("bancario", ("pix",))) == checklist("bancario")


def test_item_do_checklist_fora_do_formato_falha(raiz):
    _skill(raiz, "seguros", "  tipo: conhecimento\n", "Seguro.\n\n## checklist\nQuem aciona o sinistro?\n")
    with pytest.raises(DominioInvalido, match="checklist"):
        checklist(SelecaoSkills("bancario", ("seguros",)))
