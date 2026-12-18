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
    "requisitos": (
        "requisitos@1.3.0+comum@1.2.0+dominio:bancario@1.2.0",
        "5a01d2ada6809445",
    ),
    "processos": (
        "processos@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "07579e15f65f781f",
    ),
    "sequencias": (
        "sequencias@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "2415e4d446b7b69a",
    ),
    "workflows": (
        "workflows@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "44de009ff4a2b170",
    ),
    "jornadas": (
        "jornadas@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "95557a79e5299417",
    ),
    "perguntas": (
        "perguntas@1.5.0+comum@1.2.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0",
        "ede5c9d775a75454",
    ),
    "sugerir_rnf": (
        "sugerir_rnf@1.0.2+comum@1.2.0+dominio:bancario@1.2.0",
        "eb88fec219cece15",
    ),
    "materializar_rnf": (
        "materializar_rnf@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "63ed98689efcf357",
    ),
    "glossario": (
        "glossario@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "c876c0da127441e5",
    ),
    "incorporar_resposta": (
        "incorporar_resposta@1.2.0+comum@1.2.0+dominio:bancario@1.2.0",
        "6a059aeeed2ea38c",
    ),
    "resolver_fato": (
        "resolver_fato@1.0.2+comum@1.2.0+dominio:bancario@1.2.0",
        "5becfcf7ca879b01",
    ),
    "avaliar_impacto": (
        "avaliar_impacto@1.0.0+comum@1.2.0+dominio:bancario@1.2.0",
        "bf20a791c0b72cea",
    ),
    "enquadrar": (
        "enquadrar@1.1.0+comum@1.2.0+dominio:bancario@1.2.0",
        "af052fda387e9a44",
    ),
    "entrevistar": (
        "entrevistar@1.3.0+comum@1.2.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0",
        "8e7d40d9caa4f3ce",
    ),
    "entrevistar_fundacao": (
        "entrevistar_fundacao@1.0.0+comum@1.2.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0",
        "1b801498b7b8371c",
    ),
    "entrevistar_skill": (
        "entrevistar_skill@1.0.0+comum@1.2.0+dominio:bancario@1.2.0+metodo:grilling@1.0.0",
        "4e5441b979774b92",
    ),
    "ilustrar": (
        "ilustrar@1.0.0+comum@1.2.0+dominio:bancario@1.2.0",
        "766ce3f1bf9a5e5a",
    ),
    "verdades": (
        "verdades@1.0.0+comum@1.2.0+dominio:bancario@1.2.0",
        "acc3468f750fbbab",
    ),
    "skill_projeto": (
        "skill_projeto@1.0.0+comum@1.2.0+dominio:bancario@1.2.0",
        "89a7f918d3a023b6",
    ),
    "aceite_processos": (
        "aceite_processos@1.0.0+processos@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "d134cbb6209cfcf0",
    ),
    "aceite_sequencias": (
        "aceite_sequencias@1.0.0+sequencias@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "c47f3539b99ea4d8",
    ),
    "aceite_workflows": (
        "aceite_workflows@1.0.0+workflows@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "f65db6527d75496e",
    ),
    "aceite_jornadas": (
        "aceite_jornadas@1.0.0+jornadas@1.0.1+comum@1.2.0+dominio:bancario@1.2.0",
        "6fd5f39a8143e231",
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
    assert (
        "Cartão de crédito tem fatura" in extra and "Quem contesta a compra?" not in extra
    )  # F4: vira checklist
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
