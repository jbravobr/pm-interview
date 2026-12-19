"""F7: a skill do projeto no prompt das entrevistas dele. Ela entra pelo conteúdo já lido, não só pelo id: a versão
nova vale logo depois do aceite, e a skill de um projeto nunca aparece no prompt de outro."""

import re

import pytest

from estudio.prompts import (
    TAREFAS,
    DominioInvalido,
    ItemChecklist,
    SelecaoSkills,
    carregar,
    checklist,
    ler_skills_do_projeto,
)
from estudio.store.workspace import Workspace

from .apoio_auditoria import ajuste, criar_auditado
from .test_skill_projeto import HOSTIS, S, item, skill

PERGUNTA = "Em que dia de atraso a cobrança começa?"


def _regra(texto: str) -> list:
    return [item(S.REGRA, texto), item(S.PERGUNTA, PERGUNTA)]


def _aceita(ws, usuario, s):
    with ajuste(ws, usuario, f"skill {s.id} {s.versao}") as w:
        w.salvar_skill(s)
    return next(x for x in ler_skills_do_projeto(ws.dir_skills) if x.id == s.id)


@pytest.fixture
def outro_ws(tmp_path, projeto, ana) -> Workspace:
    w = Workspace(tmp_path / "workspaces", "cartoes-pf")
    criar_auditado(w, projeto.model_copy(update={"id": "cartoes-pf"}), ana)
    return w


def test_a_skill_do_projeto_entra_na_secao_de_conhecimento_com_a_versao(ws, ana):
    s = _aceita(ws, ana, skill())
    base = carregar("entrevistar", "bancario")

    p = carregar("entrevistar", SelecaoSkills("bancario", (s,)))

    assert p.texto.startswith(base.texto)
    extra = p.texto.removeprefix(base.texto)
    assert extra.startswith(
        "\n\n## Conhecimento das skills desta entrevista\n\n### Cobrança\n#### Quando usar"
    )
    assert "- A cobrança começa no quinto dia de atraso." in extra
    assert PERGUNTA not in extra, "o tema vai no checklist do contexto, não no texto do prompt"
    assert p.versao == f"{base.versao}+skills:cobranca@1.0.0"


def test_a_versao_nova_vale_sem_reiniciar(ws, ana):
    v1 = _aceita(ws, ana, skill(itens=_regra("A cobrança começa no quinto dia.")))
    antes = carregar("requisitos", SelecaoSkills("bancario", (v1,)))
    v2 = _aceita(ws, ana, skill(versao="1.1.0", itens=_regra("A cobrança começa no décimo dia.")))

    depois = carregar("requisitos", SelecaoSkills("bancario", (v2,)))

    assert "quinto dia" in antes.texto and "décimo dia" not in antes.texto
    assert "décimo dia" in depois.texto and "quinto dia" not in depois.texto
    assert depois.versao.endswith("+skills:cobranca@1.1.0")


def test_skills_de_mesmo_id_e_versao_em_dois_projetos_nao_se_misturam(ws, outro_ws, ana):
    daqui = _aceita(ws, ana, skill(itens=_regra("Regra do projeto de crédito.")))
    de_la = _aceita(outro_ws, ana, skill(itens=_regra("Regra do projeto de cartões.")))
    assert (daqui.id, daqui.versao) == (de_la.id, de_la.versao)

    prompts = [carregar("perguntas", SelecaoSkills("bancario", (s,))).texto for s in (daqui, de_la, daqui)]

    assert ["de crédito." in p for p in prompts] == [True, False, True]
    assert ["de cartões." in p for p in prompts] == [False, True, False]


def test_a_skill_do_projeto_soma_com_a_do_app_na_ordem_escolhida(ws, ana, skills):
    s = _aceita(ws, ana, skill())

    p = carregar("entrevistar", SelecaoSkills("bancario", (s, "cartoes")))

    assert p.versao.endswith("+skills:cobranca@1.0.0,cartoes@1.0.0")
    assert p.texto.index("### Cobrança") < p.texto.index("### Cartões")


def test_o_tema_da_skill_do_projeto_leva_a_versao_no_id(ws, ana):
    """A posição de um tema muda quando outro sai da skill. Sem a versão no id, a conversa em andamento daria por
    respondido um tema que ninguém perguntou."""
    v1 = _aceita(ws, ana, skill())
    assert checklist(SelecaoSkills("bancario", (v1,)))[-1] == ItemChecklist("cobranca@1.0.0#1", PERGUNTA)
    v2 = _aceita(ws, ana, skill(versao="1.1.0"))
    assert checklist(SelecaoSkills("bancario", (v2,)))[-1].id == "cobranca@1.1.0#1"


@pytest.mark.parametrize("texto", HOSTIS)
def test_texto_hostil_da_skill_nao_quebra_a_composicao_nem_abre_secao(ws, ana, texto):
    s = _aceita(ws, ana, skill(nome=f"Cobrança {texto}"[:80], itens=[item(S.REGRA, texto)]))
    for tarefa in TAREFAS:
        base = carregar(tarefa, "bancario")
        p = carregar(tarefa, SelecaoSkills("bancario", (s,)))
        extra = p.texto.removeprefix(base.texto)
        assert p.texto.startswith(base.texto)
        assert " ".join(texto.split()) in extra, "o texto chega como a pessoa escreveu, sem virar marcador"
        assert re.findall(r"^#{1,3} .*$", extra, re.MULTILINE) == [
            "## Conhecimento das skills desta entrevista",
            f"### {s.nome}",
        ]


def test_so_skill_de_conhecimento_entra_pelo_projeto(ws, ana):
    s = _aceita(ws, ana, skill())
    arquivo = ws.dir_skills / s.id / "SKILL.md"
    arquivo.write_text(
        arquivo.read_text(encoding="utf-8").replace("conhecimento", "metodo"), encoding="utf-8"
    )
    with pytest.raises(DominioInvalido, match="não é de conhecimento"):
        carregar("requisitos", SelecaoSkills("bancario", tuple(ler_skills_do_projeto(ws.dir_skills))))


def test_projeto_sem_skill_nao_tem_o_que_listar(ws):
    assert ler_skills_do_projeto(ws.dir_skills) == []
