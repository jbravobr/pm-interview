import hashlib
import re
from dataclasses import replace

import pytest

from estudio.connectors import ConfiguracaoConectores
from estudio.llm import ConfiguracaoLLM
from estudio.llm.fake import LLMFake
from estudio.prompts import (
    TAREFAS,
    DominioInvalido,
    carregar,
    compor,
    dominios,
    ler_perfil,
    montar_usuario,
)
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb


def test_bancario_esta_entre_os_dominios():
    assert "bancario" in dominios()


def test_dominio_sem_perfil_falha():
    with pytest.raises(DominioInvalido, match="inexistente"):
        carregar("requisitos", "inexistente")


def test_marcador_sem_trecho_no_perfil_falha():
    bancario = ler_perfil("bancario")
    falta = replace(bancario, trechos={c: t for c, t in bancario.trechos.items() if c != "persona"})
    with pytest.raises(DominioInvalido, match="persona"):
        compor("requisitos", falta)


def test_trecho_com_marcador_falha():
    bancario = ler_perfil("bancario")
    aninhado = replace(bancario, trechos={**bancario.trechos, "persona": "{{persona}}"})
    with pytest.raises(DominioInvalido, match="requisitos"):
        compor("requisitos", aninhado)


def test_trecho_que_nenhum_prompt_usa_falha():
    bancario = ler_perfil("bancario")
    sobra = replace(bancario, trechos={**bancario.trechos, "sobra": "texto"})
    with pytest.raises(DominioInvalido, match="sobra"):
        compor("requisitos", sobra)


def test_perfil_em_outro_diretorio_compoe_todas_as_tarefas(tmp_path):
    secoes = "".join(f"## {chave}\nTrecho de {chave}.\n\n" for chave in ler_perfil("bancario").trechos)
    _skill(tmp_path, "teste", f"versao: 0.1.0\n  nome: Teste\n---\n{secoes}")
    assert dominios(tmp_path) == ["teste"]
    perfil = ler_perfil("teste", tmp_path)
    for tarefa in TAREFAS:
        p = compor(tarefa, perfil)
        assert "{{" not in p.texto
        assert p.versao.removesuffix("+metodo:grilling@1.0.0").endswith("+dominio:teste@0.1.0")
    assert compor("requisitos", perfil).texto.startswith("Trecho de persona. Você lê transcrições")


def test_secao_repetida_falha(tmp_path):
    _skill(tmp_path, "teste", "versao: 1\n  nome: T\n---\n## a\nx\n## a\ny\n")
    with pytest.raises(DominioInvalido, match="repetida"):
        ler_perfil("teste", tmp_path)


def test_estudio_dominio_desconhecido_falha_na_montagem(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_DOMINIO", "inexistente")
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path)
    with pytest.raises(DominioInvalido, match="inexistente"):
        criar_app(
            cfg,
            llm=ConfiguracaoLLM(_env_file=None, provedor="fake"),
            conectores=ConfiguracaoConectores(_env_file=None),
        )


@pytest.mark.parametrize("tipo", ["processos", "sequencias", "workflows", "jornadas"])
def test_variante_do_aceite_e_a_tarefa_do_diagrama_mais_a_base_do_desfecho(tipo):
    base = carregar(tipo, "bancario")
    variante = carregar(f"aceite_{tipo}", "bancario")
    assert variante.texto.startswith(base.texto)
    assert "Variante do aceite" in variante.texto and "Variante do aceite" not in base.texto
    assert re.fullmatch(
        rf"aceite_{tipo}@[\d.]+\+{tipo}@[\d.]+\+comum@[\d.]+\+dominio:bancario@[\d.]+", variante.versao
    )
    llm = LLMFake()
    saida = llm.gerar_json(f"aceite_{tipo}", variante.texto, montar_usuario({"requisitos": []}), {})
    assert set(saida.dados) == {tipo}


def test_so_a_tarefa_de_sugerir_rnf_usa_a_lista_base_de_rnf():
    base = ler_perfil("bancario").trechos["rnf_base"]
    assert [t for t in TAREFAS if base in carregar(t, "bancario").texto] == ["sugerir_rnf"]


def _skill(raiz, nome, resto):
    """Uma skill no formato padrão: `<nome>/SKILL.md`, com `name`, `description` e `metadata` no cabeçalho."""
    (raiz / nome).mkdir()
    cabecalho = f"---\nname: {nome}\ndescription: Skill de teste.\nmetadata:\n  "
    (raiz / nome / "SKILL.md").write_text(cabecalho + resto, encoding="utf-8")


# F3: o hash de cada prompt composto com o perfil bancário antes da migração para skill.
PROMPTS_ANTES_DA_SKILL = {
    "requisitos": ("requisitos@1.3.0+comum@1.1.0+dominio:bancario@1.2.0", "fedecfd449cb9758"),
    "processos": ("processos@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "61b9d3639ed18edd"),
    "sequencias": ("sequencias@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "5db9568f3bd8f940"),
    "workflows": ("workflows@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "e31e47ac307e7999"),
    "jornadas": ("jornadas@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "612af8bdd836bc6c"),
    "perguntas": ("perguntas@1.3.0+comum@1.1.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0", "f16e1a3b43e94540"),
    "sugerir_rnf": ("sugerir_rnf@1.0.2+comum@1.1.0+dominio:bancario@1.2.0", "24dd67096cafdf09"),
    "materializar_rnf": ("materializar_rnf@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "6c89df1fc41fd43b"),
    "glossario": ("glossario@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "a7ac9b19c7f1dbfa"),
    "incorporar_resposta": (
        "incorporar_resposta@1.2.0+comum@1.1.0+dominio:bancario@1.2.0",
        "08fdcce29e0a2d32",
    ),
    "resolver_fato": ("resolver_fato@1.0.1+comum@1.1.0+dominio:bancario@1.2.0", "04c60362702a6a6b"),
    "avaliar_impacto": ("avaliar_impacto@1.0.0+comum@1.1.0+dominio:bancario@1.2.0", "70b735ac77484136"),
    "enquadrar": ("enquadrar@1.1.0+comum@1.1.0+dominio:bancario@1.2.0", "4599d0f579a9f9a0"),
    "entrevistar": ("entrevistar@1.2.0+comum@1.1.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0", "1346ffecb6eacc0f"),
    "ilustrar": ("ilustrar@1.0.0+comum@1.1.0+dominio:bancario@1.2.0", "a6d65d8d4b1c9ea2"),
    "verdades": ("verdades@1.0.0+comum@1.1.0+dominio:bancario@1.2.0", "29d67c85f5100b34"),
    "aceite_processos": (
        "aceite_processos@1.0.0+processos@1.0.1+comum@1.1.0+dominio:bancario@1.2.0",
        "a0ed82f031211754",
    ),
    "aceite_sequencias": (
        "aceite_sequencias@1.0.0+sequencias@1.0.1+comum@1.1.0+dominio:bancario@1.2.0",
        "d41f4c49cb1e2786",
    ),
    "aceite_workflows": (
        "aceite_workflows@1.0.0+workflows@1.0.1+comum@1.1.0+dominio:bancario@1.2.0",
        "f098619373e82f41",
    ),
    "aceite_jornadas": (
        "aceite_jornadas@1.0.0+jornadas@1.0.1+comum@1.1.0+dominio:bancario@1.2.0",
        "4497e55befccf2f3",
    ),
}


def test_skill_bancario_compoe_os_mesmos_prompts_de_antes():
    """F3: migrar o perfil para skill não muda nenhum prompt que vai ao LLM."""
    agora = {
        t: (
            carregar(t, "bancario").versao,
            hashlib.sha256(carregar(t, "bancario").texto.encode()).hexdigest()[:16],
        )
        for t in TAREFAS
    }
    assert agora == PROMPTS_ANTES_DA_SKILL


def test_bancario_e_uma_skill_no_formato_padrao():
    import yaml

    from estudio.prompts import _SKILLS

    bruto = (_SKILLS / "bancario" / "SKILL.md").read_text(encoding="utf-8")
    cabecalho = yaml.safe_load(bruto.split("---\n")[1])
    assert cabecalho["name"] == "bancario" and len(cabecalho["description"]) > 20
    assert cabecalho["metadata"] == {"versao": "1.2.0", "nome": "Bancário"}


@pytest.fixture
def skills(tmp_path, monkeypatch):
    """As skills do app numa pasta de teste: o perfil bancário de verdade e uma skill de conhecimento."""
    import shutil

    from estudio import prompts

    shutil.copytree(prompts._SKILLS / "bancario", tmp_path / "bancario")
    _skill(
        tmp_path,
        "cartoes",
        "versao: 1.0.0\n  nome: Cartões\n  tipo: conhecimento\n---\n"
        "Cartão de crédito tem fatura, anuidade e limite.\n\n## Checklist\n- Quem contesta a compra?\n",
    )
    monkeypatch.setattr(prompts, "_SKILLS", tmp_path)
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()
    yield tmp_path
    prompts.ler_perfil.cache_clear()
    prompts.carregar.cache_clear()


def test_selecao_so_com_o_perfil_compoe_o_mesmo_prompt_do_dominio(skills):
    from estudio.prompts import SelecaoSkills

    for tarefa in TAREFAS:
        assert carregar(tarefa, SelecaoSkills("bancario")) == carregar(tarefa, "bancario")


def test_skill_de_conhecimento_entra_numa_secao_propria_e_na_versao(skills):
    """F3: a skill de conhecimento não disputa os marcadores do perfil; o texto dela vai numa seção própria."""
    from estudio.prompts import SelecaoSkills

    base = carregar("entrevistar", "bancario")
    p = carregar("entrevistar", SelecaoSkills("bancario", ("cartoes",)))

    assert p.texto.startswith(base.texto)
    extra = p.texto.removeprefix(base.texto)
    assert extra.startswith("\n\n## Conhecimento das skills desta entrevista\n\n### Cartões\n")
    assert "Cartão de crédito tem fatura" in extra and "Quem contesta a compra?" not in extra  # F4: vira checklist
    assert p.versao == f"{base.versao}+skills:cartoes@1.0.0"


def test_perfil_e_conhecimento_nao_trocam_de_lugar(skills):
    from estudio.prompts import SelecaoSkills

    with pytest.raises(DominioInvalido, match="não é perfil"):
        carregar("requisitos", SelecaoSkills("cartoes"))
    with pytest.raises(DominioInvalido, match="não é de conhecimento"):
        carregar("requisitos", SelecaoSkills("bancario", ("bancario",)))
    with pytest.raises(DominioInvalido, match="sem skill"):
        carregar("requisitos", SelecaoSkills("bancario", ("inexistente",)))


def test_skills_disponiveis_dizem_o_tipo(skills):
    from estudio.prompts import skills_disponiveis

    assert [(s.id, s.nome, s.tipo) for s in skills_disponiveis()] == [
        ("bancario", "Bancário", "perfil"),
        ("cartoes", "Cartões", "conhecimento"),
    ]
