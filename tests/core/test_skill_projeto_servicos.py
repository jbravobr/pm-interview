"""F7: a pessoa de negócio cria uma skill do projeto por entrevista. A proposta cita trecho conferido, o aceite é de
quem não participou, e a skill aceita guia as entrevistas do mesmo projeto, e só as dele."""

from datetime import UTC, datetime

import pytest

from estudio.connectors import Conectores
from estudio.connectors.fake import RastreadorFake, WikiFake
from estudio.domain.models import Papel, SecaoSkill, StatusEntrevista, TipoEntrevista, Usuario
from estudio.domain.states import TransicaoInvalida
from estudio.llm import SaidaInvalida
from estudio.llm.fake import LLMFake
from estudio.pipeline.desfecho import sha256
from estudio.prompts import DominioInvalido, ler_usuario
from estudio.servicos import AcessoNegado, Arquivo, EstadoEnvio, Estudio, ParticipouDaEntrevista

from .conftest import renderizar_falso
from .test_aceite import _git

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
FALAS = [
    "Use este guia quando a conversa tratar de parcela em atraso.",
    "A cobrança começa no quinto dia de atraso.",
    "O banco sempre avisa o cliente antes de negativar.",
    "Pergunte em que dia de atraso a área começa a cobrar.",
]
PERGUNTA = "Em que dia de atraso a cobrança começa?"


def _texto(falas) -> bytes:
    return "\n".join(
        f"[00:00:{n:02d}] Rui Prates (Cobrança PJ): {f}" for n, f in enumerate(falas, start=1)
    ).encode()


def _item(secao, texto, trecho, substitui=None, segmento=1, transcricao="TRN-0001"):
    return {
        "secao": secao,
        "texto": texto,
        "fontes": [{"transcricao_id": transcricao, "segmento": segmento, "trecho": trecho}],
        "substitui": substitui,
    }


ITENS = [
    _item("uso", "Use quando a conversa tratar de parcela em atraso.", FALAS[0]),
    _item("regra", "A cobrança começa no quinto dia de atraso.", FALAS[1], segmento=2),
    _item("regra", "O banco avisa o cliente antes de negativar.", FALAS[2], segmento=3),
    _item("pergunta", PERGUNTA, FALAS[3], segmento=4),
]


class LLMDaSkill(LLMFake):
    """O fake, com a saída da tarefa `skill_projeto` trocada quando o teste pede, e com as chamadas guardadas."""

    def __init__(self):
        super().__init__()
        self.saida: dict | None = None
        self.guardadas: list[tuple[str, str, str]] = []
        self.antes_de_responder = lambda tarefa: None

    def gerar_json(self, tarefa, sistema, usuario, schema):
        self.guardadas.append((tarefa, sistema, usuario))
        self.antes_de_responder(tarefa)
        resposta = super().gerar_json(tarefa, sistema, usuario, schema)
        if tarefa == "skill_projeto" and self.saida is not None:
            resposta.dados.clear()
            resposta.dados.update(self.saida)
        return resposta

    def da_tarefa(self, tarefa):
        return [(s, u) for t, s, u in self.guardadas if t == tarefa]


@pytest.fixture
def llm():
    return LLMDaSkill()


@pytest.fixture
def estudio(tmp_path, llm, skills):
    return Estudio(
        tmp_path / "dados",
        llm,
        renderizar_falso,
        Conectores([], RastreadorFake(), WikiFake()),
        dominio="bancario",
        relogio=lambda: T0,
    )


@pytest.fixture
def admin():
    return Usuario(login="adriana", nome="Adriana", papeis=frozenset({Papel.ADMIN}))


def _projeto(estudio, ana, nome="Crédito PJ"):
    return estudio.criar_projeto(ana, nome=nome, descricao="d", segmento="PJ", produtos=["giro"]).id


@pytest.fixture
def pid(estudio, ana):
    return _projeto(estudio, ana)


def _criar(estudio, ana, pid, nome="Cobrança"):
    return estudio.criar_skill(ana, pid, nome=nome, entrevistados=["Rui Prates"], data="2026-11-20")


def _propor(estudio, llm, ana, pid, ent, itens=ITENS, retirados=(), falas=FALAS):
    estudio.carregar_transcricoes(ana, pid, ent.id, [Arquivo("skill.txt", _texto(falas))])
    llm.saida = {"itens": itens, "retirados": list(retirados)}
    return estudio.propor_skill(ana, pid, ent.id)


def _aceita(estudio, llm, ana, aprovador, pid, nome="Cobrança", itens=ITENS):
    ent = _criar(estudio, ana, pid, nome)
    _propor(estudio, llm, ana, pid, ent, itens)
    estudio.aceitar_skill(aprovador, pid, ent.id)
    return ent


def _negocio(estudio, ana, pid, skills=()):
    return estudio.criar_entrevista(
        ana,
        pid,
        titulo="Renegociação",
        area="Crédito",
        entrevistados=["Rui"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
        skills=list(skills),
    )


# ---------- criar ----------


def test_a_entrevista_de_skill_nasce_com_o_nome_e_o_id_que_sai_dele(estudio, ana, pid):
    ent = _criar(estudio, ana, pid, "Cobrança de Atrasados")

    assert ent.tipo is TipoEntrevista.SKILL
    assert (ent.skill_alvo.id, ent.skill_alvo.nome) == ("cobranca-de-atrasados", "Cobrança de Atrasados")
    assert estudio.workspace(pid).ler_entrevista(ent.id) == ent
    (evento,) = estudio.auditoria(pid).consultar(acao="entrevista.criar")
    assert evento.detalhes["tipo"] == "skill"
    assert evento.detalhes["skill"] == {"id": "cobranca-de-atrasados", "nome": "Cobrança de Atrasados"}


def test_um_projeto_tem_varias_skills_cada_uma_com_a_propria_entrevista(estudio, llm, ana, aprovador, pid):
    uma = _aceita(estudio, llm, ana, aprovador, pid)
    outra = _aceita(estudio, llm, ana, aprovador, pid, "Garantias")
    assert uma.id != outra.id
    assert [s.skill.id for s in estudio.skills_do_projeto(pid)] == ["cobranca", "garantias"]


@pytest.mark.parametrize("nome", ["Cartoes", "Bancário", "grilling"])
def test_nome_que_colide_com_skill_do_app_e_recusado(estudio, ana, pid, nome):
    with pytest.raises(ValueError, match="já existe no Estúdio.*outro nome"):
        _criar(estudio, ana, pid, nome)
    assert estudio.workspace(pid).listar_entrevistas() == []


def test_nome_que_colide_com_outra_skill_do_projeto_diz_onde_ela_esta(estudio, llm, ana, aprovador, pid):
    ent = _criar(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match=f"{ent.id}.*outro nome"):
        _criar(estudio, ana, pid, "COBRANÇA!")
    _propor(estudio, llm, ana, pid, ent)
    estudio.aceitar_skill(aprovador, pid, ent.id)
    with pytest.raises(TransicaoInvalida, match=f"{ent.id}.*ciclo novo"):
        _criar(estudio, ana, pid)


@pytest.mark.parametrize("nome", ["", "  ", "!!!", "é", "x" * 81])
def test_nome_que_nao_da_um_id_e_recusado(estudio, ana, pid, nome):
    with pytest.raises(ValueError, match="nome da skill"):
        _criar(estudio, ana, pid, nome)


def test_o_nome_passa_pela_remocao_de_dados_pessoais(estudio, ana, pid):
    ent = _criar(estudio, ana, pid, "Cobrança do 529.982.247-25")
    assert "529" not in ent.skill_alvo.nome and "529" not in ent.skill_alvo.id and "529" not in ent.titulo


def test_so_a_area_cria_skill(estudio, aprovador, pid):
    with pytest.raises(AcessoNegado):
        _criar(estudio, aprovador, pid)


def test_a_entrevista_de_skill_nao_vira_requisito_e_a_de_negocio_nao_propoe_skill(estudio, llm, ana, pid):
    ent = _criar(estudio, ana, pid)
    _propor(estudio, llm, ana, pid, ent)
    with pytest.raises(TransicaoInvalida):
        estudio.analisar_entrevista(ana, pid, ent.id)
    with pytest.raises(TransicaoInvalida):
        estudio.propor_verdades(ana, pid, ent.id)
    negocio = _negocio(estudio, ana, pid)
    estudio.carregar_transcricoes(ana, pid, negocio.id, [Arquivo("f.txt", _texto(FALAS))])
    with pytest.raises(TransicaoInvalida):
        estudio.propor_skill(ana, pid, negocio.id)


# ---------- propor ----------


def test_a_proposta_so_guarda_item_e_tema_com_trecho_da_transcricao(estudio, llm, ana, pid):
    ent = _criar(estudio, ana, pid)
    inventados = [
        _item("regra", "O juro de mora é de dois por cento.", "o juro de mora é de dois por cento"),
        _item("pergunta", "Quem autoriza o desconto?", "pergunte quem autoriza o desconto"),
    ]

    p = _propor(estudio, llm, ana, pid, ent, [*ITENS, *inventados])

    assert [(i.secao.value, i.texto) for i in p.skill.itens] == [(i["secao"], i["texto"]) for i in ITENS]
    assert all(i.fontes for i in p.skill.itens)
    assert [d.split(":")[0] for d in p.descartes] == [i["texto"] for i in inventados]
    assert all("nenhum trecho citado existe na transcrição" in d for d in p.descartes)
    assert (p.skill.id, p.skill.nome, p.skill.versao) == ("cobranca", "Cobrança", "1.0.0")
    ws = estudio.workspace(pid)
    assert ws.ler_proposta_skill(ent.id) == p
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA
    (evento,) = estudio.auditoria(pid).consultar(acao="entrevista.propor_skill")
    assert evento.alvo == ent.id
    assert evento.detalhes["skill"] == "cobranca" and evento.detalhes["versao"] == "1.0.0"
    assert (evento.detalhes["itens"], evento.detalhes["descartes"]) == (4, 2)
    assert evento.detalhes["versao_prompt"].startswith("skill_projeto@")


def test_a_skill_proposta_ainda_nao_existe_para_as_entrevistas(estudio, llm, ana, pid):
    _propor(estudio, llm, ana, pid, _criar(estudio, ana, pid))
    assert not estudio.workspace(pid).dir_skills.exists()
    assert estudio.skills_do_projeto(pid) == []
    with pytest.raises(DominioInvalido, match="sem skill 'cobranca'"):
        _negocio(estudio, ana, pid, ["cobranca"])


def test_o_fake_do_sandbox_propoe_itens_do_que_a_pessoa_disse(estudio, llm, ana, pid):
    ent = _criar(estudio, ana, pid)
    estudio.carregar_transcricoes(ana, pid, ent.id, [Arquivo("skill.txt", _texto(FALAS))])
    p = estudio.propor_skill(ana, pid, ent.id)
    assert [(i.secao, i.texto) for i in p.skill.itens] == [
        (SecaoSkill.USO, FALAS[0]),
        (SecaoSkill.REGRA, FALAS[2]),
        (SecaoSkill.PERGUNTA, FALAS[3]),
    ]
    assert p.descartes == []


# ---------- aceitar ----------


def test_o_aceite_publica_a_skill_com_auditoria_hash_commit_e_tag(estudio, llm, ana, aprovador, pid):
    ent = _criar(estudio, ana, pid)
    _propor(estudio, llm, ana, pid, ent)

    r = estudio.aceitar_skill(aprovador, pid, ent.id)

    ws = estudio.workspace(pid)
    assert ws.ler_entrevista(ent.id).status is StatusEntrevista.ACEITA
    assert r.aceite.tag == f"aceite/{ent.id}"
    arquivos = _git(ws.dir, "show", "--name-only", "--format=", r.aceite.tag).split()
    assert "skills/cobranca/SKILL.md" in arquivos and "AGENTS.md" in arquivos
    assert ws.ler_aceite(ent.id) == r.aceite
    assert r.aceite.desfecho_sha256 == sha256(ws.ler_texto(f"entrevistas/{ent.id}/skill.yaml"))
    log = estudio.auditoria(pid)
    (vigente,) = log.consultar(acao="skill.vigente")
    assert vigente.alvo == "cobranca" and vigente.entrevista_id == ent.id
    assert vigente.detalhes["versao"] == "1.0.0"
    assert vigente.detalhes["sha256"] == sha256(ws.ler_texto("skills/cobranca/SKILL.md"))
    (aceite,) = log.consultar(acao="entrevista.aceitar")
    assert aceite.detalhes["skill"] == "cobranca" and aceite.detalhes["versao"] == "1.0.0"
    assert aceite.detalhes["desfecho_sha256"] == r.aceite.desfecho_sha256
    assert r.aceite.auditoria_hash == aceite.hash
    assert log.verificar_integridade().ok
    (s,) = estudio.skills_do_projeto(pid)
    assert (s.skill.id, s.skill.versao, s.entrevista_id, s.mudanca_id) == ("cobranca", "1.0.0", ent.id, None)


def test_o_aceite_da_skill_vai_ao_remoto_como_o_das_verdades(
    estudio, llm, ana, aprovador, pid, tmp_path
):
    remoto = tmp_path / "remoto.git"
    _git(tmp_path, "init", "--bare", str(remoto))
    _git(estudio.workspace(pid).dir, "remote", "add", "origin", str(remoto))
    ent = _criar(estudio, ana, pid)
    _propor(estudio, llm, ana, pid, ent)

    r = estudio.aceitar_skill(aprovador, pid, ent.id)

    assert r.envio.estado is EstadoEnvio.ENVIADO
    assert f"aceite/{ent.id}" in _git(remoto, "tag")


def test_quem_participou_da_entrevista_de_skill_nao_a_aceita(estudio, llm, admin, pid):
    ent = _criar(estudio, admin, pid)
    _propor(estudio, llm, admin, pid, ent)
    with pytest.raises(ParticipouDaEntrevista, match="participou"):
        estudio.aceitar_skill(admin, pid, ent.id)
    assert estudio.skills_do_projeto(pid) == []


def test_a_area_nao_aceita_skill(estudio, llm, ana, pid):
    ent = _criar(estudio, ana, pid)
    _propor(estudio, llm, ana, pid, ent)
    with pytest.raises(TransicaoInvalida, match="não podem disparar"):
        estudio.aceitar_skill(ana, pid, ent.id)


def test_proposta_sem_nenhum_item_nao_vira_skill(estudio, llm, ana, aprovador, pid):
    ent = _criar(estudio, ana, pid)
    _propor(estudio, llm, ana, pid, ent, [])
    with pytest.raises(TransicaoInvalida, match="nenhum item"):
        estudio.aceitar_skill(aprovador, pid, ent.id)
    assert estudio.workspace(pid).ler_entrevista(ent.id).status is StatusEntrevista.ANALISADA


# ---------- usar ----------


def test_a_skill_aceita_guia_a_entrevista_que_a_escolhe_e_aparece_na_auditoria(
    estudio, llm, ana, aprovador, pid
):
    _aceita(estudio, llm, ana, aprovador, pid)
    com, sem = _negocio(estudio, ana, pid, ["cobranca", "cartoes"]), _negocio(estudio, ana, pid)
    assert com.skills.conhecimento == ["cobranca", "cartoes"]
    for ent in (com, sem):
        estudio.abrir_conversa(ana, pid, ent.id, "Quero renegociar a parcela em atraso.")
        estudio.responder_conversa(ana, pid, ent.id)

    com_skill, sem_skill = (s for s, _ in llm.da_tarefa("enquadrar"))
    assert "### Cobrança" in com_skill and "quinto dia de atraso" in com_skill
    assert "Conhecimento das skills" not in sem_skill
    temas = estudio.temas_da_conversa(pid, com.id, estudio.conversa(pid, com.id))
    assert ("cobranca@1.0.0#1", PERGUNTA) in [(t.id, t.texto) for t, _ in temas]
    (uso,) = [
        e.uso_llm for e in estudio.auditoria(pid).consultar(acao="llm.chamada", entrevista_id=com.id)
    ]
    assert uso.prompt_versao.endswith("+skills:cobranca@1.0.0,cartoes@1.0.0")


def test_a_skill_de_um_projeto_nao_existe_no_outro(estudio, llm, ana, aprovador, pid):
    _aceita(estudio, llm, ana, aprovador, pid)
    outro = _projeto(estudio, ana, "Cartões PF")

    assert estudio.skills_do_projeto(outro) == []
    with pytest.raises(DominioInvalido, match="sem skill 'cobranca'") as erro:
        _negocio(estudio, ana, outro, ["cobranca"])
    assert "cobranca," not in str(erro.value).split("skills:")[1]
    ent = _negocio(estudio, ana, outro)
    with pytest.raises(DominioInvalido, match="sem skill 'cobranca'"):
        estudio.definir_skills(ana, outro, ent.id, ["cobranca"])


def test_skills_de_mesmo_id_em_dois_projetos_levam_cada_uma_o_seu_texto(estudio, llm, ana, aprovador, pid):
    outro = _projeto(estudio, ana, "Cartões PF")
    do_outro = [_item("regra", "Aqui a cobrança começa no décimo dia.", FALAS[1], segmento=2)]
    _aceita(estudio, llm, ana, aprovador, pid)
    _aceita(estudio, llm, ana, aprovador, outro, itens=do_outro)

    for projeto in (pid, outro, pid):
        ent = _negocio(estudio, ana, projeto, ["cobranca"])
        estudio.abrir_conversa(ana, projeto, ent.id, "Quero renegociar a parcela em atraso.")
        estudio.responder_conversa(ana, projeto, ent.id)

    sistemas = [s for s, _ in llm.da_tarefa("enquadrar")]
    assert ["quinto dia de atraso" in s for s in sistemas] == [True, False, True]
    assert ["décimo dia" in s for s in sistemas] == [False, True, False]


# ---------- mudar ----------


def _mudar(estudio, ana, pid, ent):
    return estudio.mudar_skill(ana, pid, entrevistados=["Rui Prates"], data="2026-12-01", ciclo_de=ent.id)


NOVA_FALA = ["Agora a cobrança começa no décimo dia de atraso.", "Não avisamos mais o cliente antes de negativar."]


def test_mudar_a_skill_e_um_ciclo_que_parte_do_vigente_e_sobe_a_versao(estudio, llm, ana, aprovador, pid):
    ent = _aceita(estudio, llm, ana, aprovador, pid)
    ciclo = _mudar(estudio, ana, pid, ent)
    assert ciclo.skill_alvo == ent.skill_alvo and ciclo.ciclo_de == ent.id
    assert [(s.entrevista_id, s.mudanca_id) for s in estudio.skills_do_projeto(pid)] == [(ent.id, ciclo.id)]
    novo = _item("regra", "A cobrança começa no décimo dia de atraso.", NOVA_FALA[0], "I2", transcricao="TRN-0002")

    p = _propor(estudio, llm, ana, pid, ciclo, [novo], ["I3"], NOVA_FALA)

    ctx, _ = ler_usuario(llm.da_tarefa("skill_projeto")[-1][1])
    assert ctx["skill"] == {"nome": "Cobrança", "versao": "1.1.0"}
    assert [(i["id"], i["texto"]) for i in ctx["itens_vigentes"]] == [
        (f"I{n}", i["texto"]) for n, i in enumerate(ITENS, start=1)
    ]
    assert p.skill.versao == "1.1.0" and p.skill.id == "cobranca"
    assert [i.texto for i in p.skill.itens] == [ITENS[0]["texto"], novo["texto"], PERGUNTA]
    assert p.retirados == [ITENS[1]["texto"], ITENS[2]["texto"]]
    assert "quinto dia" in estudio.workspace(pid).ler_texto("skills/cobranca/SKILL.md"), "a vigente vale até o aceite"

    em_uso = _negocio(estudio, ana, pid, ["cobranca"])
    estudio.aceitar_skill(aprovador, pid, ciclo.id)

    estudio.abrir_conversa(ana, pid, em_uso.id, "Quero renegociar a parcela em atraso.")
    estudio.responder_conversa(ana, pid, em_uso.id)
    ((sistema, _),) = llm.da_tarefa("enquadrar")
    assert "décimo dia de atraso" in sistema and "quinto dia" not in sistema
    (s,) = estudio.skills_do_projeto(pid)
    assert (s.skill.versao, s.entrevista_id, s.mudanca_id) == ("1.1.0", ciclo.id, None)


def test_troca_sem_trecho_verificado_deixa_o_item_vigente_no_lugar(estudio, llm, ana, aprovador, pid):
    ciclo = _mudar(estudio, ana, pid, _aceita(estudio, llm, ana, aprovador, pid))
    inventado = _item("regra", "A cobrança começa no trigésimo dia.", "começa no trigésimo dia", "I2")

    p = _propor(estudio, llm, ana, pid, ciclo, [inventado], (), NOVA_FALA)

    assert [i.texto for i in p.skill.itens] == [i["texto"] for i in ITENS]
    assert p.retirados == [] and len(p.descartes) == 1


@pytest.mark.parametrize(
    ("substitui", "retirados", "motivo"),
    [("I9", [], "I9"), (None, ["I9"], "I9"), ("I2", ["I2"], "mais de uma troca")],
)
def test_troca_de_item_que_nao_e_vigente_e_recusada(
    estudio, llm, ana, aprovador, pid, substitui, retirados, motivo
):
    ciclo = _mudar(estudio, ana, pid, _aceita(estudio, llm, ana, aprovador, pid))
    item = _item("regra", "A cobrança começa no décimo dia.", NOVA_FALA[0], substitui, transcricao="TRN-0002")
    with pytest.raises(SaidaInvalida, match=motivo):
        _propor(estudio, llm, ana, pid, ciclo, [item], retirados, NOVA_FALA)


def test_o_ciclo_de_skill_so_parte_de_uma_entrevista_de_skill(estudio, ana, pid):
    negocio = _negocio(estudio, ana, pid)
    with pytest.raises(TransicaoInvalida, match="não é uma entrevista de skill"):
        _mudar(estudio, ana, pid, negocio)


def test_a_auditoria_guarda_a_versao_que_foi_ao_modelo(estudio, llm, ana, aprovador, pid):
    """O aceite de uma versão nova no meio da chamada não troca a versão registrada."""
    ciclo = _mudar(estudio, ana, pid, _aceita(estudio, llm, ana, aprovador, pid))
    _propor(estudio, llm, ana, pid, ciclo, [], ["I3"], NOVA_FALA)
    ent = _negocio(estudio, ana, pid, ["cobranca"])
    estudio.abrir_conversa(ana, pid, ent.id, "Quero renegociar a parcela em atraso.")
    llm.antes_de_responder = lambda tarefa: (
        estudio.aceitar_skill(aprovador, pid, ciclo.id) if tarefa == "enquadrar" else None
    )

    estudio.responder_conversa(ana, pid, ent.id)

    ((sistema, _),) = llm.da_tarefa("enquadrar")
    assert "avisa o cliente antes de negativar" in sistema
    (uso,) = [
        e.uso_llm for e in estudio.auditoria(pid).consultar(acao="llm.chamada", entrevista_id=ent.id)
    ]
    assert uso.prompt_versao.endswith("+skills:cobranca@1.0.0")


def test_skill_do_app_instalada_depois_com_o_mesmo_id_nao_toma_o_lugar_da_do_projeto(
    estudio, llm, ana, aprovador, pid, skills
):
    _aceita(estudio, llm, ana, aprovador, pid)
    (skills / "cobranca").mkdir()
    (skills / "cobranca" / "SKILL.md").write_text(
        "---\nname: cobranca\ndescription: A do app.\nmetadata:\n  versao: 9.0.0\n  nome: Outra\n"
        "  tipo: conhecimento\n---\nTexto do app.\n",
        encoding="utf-8",
    )
    ent = _negocio(estudio, ana, pid, ["cobranca"])
    estudio.abrir_conversa(ana, pid, ent.id, "Quero renegociar a parcela em atraso.")
    estudio.responder_conversa(ana, pid, ent.id)
    ((sistema, _),) = llm.da_tarefa("enquadrar")
    assert "quinto dia de atraso" in sistema and "Texto do app." not in sistema
