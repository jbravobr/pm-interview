"""Fixtures compartilhadas entre as suítes core e web."""

import shutil

import pytest

from estudio import prompts


@pytest.fixture
def skills(tmp_path, monkeypatch):
    """O perfil bancário de verdade, uma cópia dele como segundo perfil e uma skill de conhecimento."""
    raiz = tmp_path / "skills"
    raiz.mkdir()
    shutil.copytree(prompts._SKILLS / "bancario", raiz / "bancario")
    shutil.copytree(prompts._SKILLS / "grilling", raiz / "grilling")
    seguros = (
        (raiz / "bancario" / "SKILL.md")
        .read_text(encoding="utf-8")
        .replace("name: bancario", "name: seguros")
    )
    (raiz / "seguros").mkdir()
    (raiz / "seguros" / "SKILL.md").write_text(seguros, encoding="utf-8")
    (raiz / "cartoes").mkdir()
    (raiz / "cartoes" / "SKILL.md").write_text(
        "---\nname: cartoes\ndescription: Conhecimento de cartões.\nmetadata:\n  versao: 1.0.0\n"
        "  nome: Cartões\n  tipo: conhecimento\n---\nCartão de crédito tem fatura, anuidade e limite.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(prompts, "_SKILLS", raiz)
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()
    yield raiz
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()
