"""F3: cada entrevista escolhe as suas skills. O perfil preenche os marcadores dos prompts; as skills de
conhecimento entram numa seção própria. A escolha fica gravada, entra na auditoria e trava depois da análise."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estudio import prompts
from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Segmento, SkillsEntrevista
from estudio.domain.states import TransicaoInvalida
from estudio.llm.fake import LLMFake
from estudio.prompts import DominioInvalido
from estudio.servicos import Arquivo, Estudio

from .conftest import renderizar_falso

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"
CARTOES = "### Cartões"


class LLMQueGuardaOSistema(LLMFake):
    def __init__(self) -> None:
        super().__init__()
        self.sistemas: list[tuple[str, str]] = []

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.sistemas.append((tarefa, sistema))
        return super().gerar_json(tarefa, sistema, usuario, schema)


@pytest.fixture
def skills(tmp_path, monkeypatch):
    """O perfil bancário de verdade, uma cópia dele como segundo perfil e uma skill de conhecimento."""
    raiz = tmp_path / "skills"
    raiz.mkdir()
    shutil.copytree(prompts._SKILLS / "bancario", raiz / "bancario")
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


@pytest.fixture
def llm():
    return LLMQueGuardaOSistema()


@pytest.fixture
def estudio(tmp_path, llm, skills):
    return Estudio(
        tmp_path / "dados",
        llm,
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: datetime(2026, 11, 29, 16, 0, tzinfo=UTC),
    )


@pytest.fixture
def pid(estudio, ana):
    return estudio.criar_projeto(
        ana, nome="Crédito PJ", descricao="Entrevistas.", segmento=Segmento.PJ, produtos=["capital de giro"]
    ).id


def _entrevista(estudio, ana, pid, **kw):
    return estudio.criar_entrevista(
        ana,
        pid,
        titulo="Capital de giro",
        area="Crédito PJ",
        entrevistados=["Gerente PJ"],
        produto="capital de giro",
        segmento=Segmento.PJ,
        data="2026-11-20",
        **kw,
    )


def _analisada(estudio, ana, pid, ent):
    arquivo = SAMPLES / "a-capital-giro-pj.txt"
    estudio.carregar_transcricoes(ana, pid, ent.id, [Arquivo(arquivo.name, arquivo.read_bytes())])
    estudio.analisar_entrevista(ana, pid, ent.id)


def test_cada_entrevista_usa_as_proprias_skills_em_toda_tarefa_e_na_auditoria(estudio, llm, ana, pid):
    com = _entrevista(estudio, ana, pid, skills=["cartoes"])
    sem = _entrevista(estudio, ana, pid)

    assert com.skills == SkillsEntrevista(perfil="bancario", conhecimento=["cartoes"])
    assert sem.skills == SkillsEntrevista(perfil="bancario"), "sem escolha, grava o perfil da instalação"
    _analisada(estudio, ana, pid, com)
    da_com, llm.sistemas[:] = list(llm.sistemas), []
    _analisada(estudio, ana, pid, sem)

    assert da_com and all(CARTOES in sistema for _, sistema in da_com)
    assert llm.sistemas and not any(CARTOES in sistema for _, sistema in llm.sistemas)
    log = estudio.auditoria(pid)
    criadas = {e.alvo: e.detalhes["skills"] for e in log.consultar(acao="entrevista.criar")}
    assert criadas[com.id] == {"perfil": "bancario", "conhecimento": ["cartoes"]}
    versoes = {e.uso_llm.prompt_versao for e in log.consultar(acao="llm.chamada", entrevista_id=com.id)}
    assert versoes and all(v.endswith("+skills:cartoes@1.0.0") for v in versoes)


def test_skills_mudam_antes_da_analise_e_travam_depois(estudio, ana, pid):
    ent = _entrevista(estudio, ana, pid)

    mudou = estudio.definir_skills(ana, pid, ent.id, ["seguros", "cartoes"])

    assert mudou.skills == SkillsEntrevista(perfil="seguros", conhecimento=["cartoes"])
    assert estudio.workspace(pid).ler_entrevista(ent.id).skills == mudou.skills
    (evento,) = estudio.auditoria(pid).consultar(acao="entrevista.skills")
    assert evento.detalhes == {
        "antes": {"perfil": "bancario", "conhecimento": []},
        "depois": {"perfil": "seguros", "conhecimento": ["cartoes"]},
    }
    _analisada(estudio, ana, pid, mudou)
    with pytest.raises(TransicaoInvalida, match="depois da análise"):
        estudio.definir_skills(ana, pid, ent.id, [])


@pytest.mark.parametrize(
    ("escolha", "motivo"),
    [
        (["inexistente"], "sem skill"),
        (["bancario", "seguros"], "um perfil"),
        (["cartoes", "cartoes"], "repetida"),
    ],
)
def test_escolha_invalida_de_skills_e_recusada(estudio, ana, pid, escolha, motivo):
    with pytest.raises(DominioInvalido, match=motivo):
        _entrevista(estudio, ana, pid, skills=escolha)
    assert estudio.workspace(pid).listar_entrevistas() == []


def test_entrevista_por_chat_tambem_escolhe_as_skills(estudio, llm, ana, pid):
    ent = estudio.iniciar_conversa(ana, pid, "Quero renovar o capital de giro pelo app.", skills=["cartoes"])

    estudio.responder_conversa(ana, pid, ent.id)

    assert ent.skills == SkillsEntrevista(perfil="bancario", conhecimento=["cartoes"])
    (enquadrar,) = [s for t, s in llm.sistemas if t == "enquadrar"]
    assert CARTOES in enquadrar
