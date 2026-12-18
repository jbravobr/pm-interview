"""F7: as telas da skill do projeto. O projeto lista as skills aceitas e abre a entrevista que escreve uma nova; a tela
da entrevista propõe a skill e o aprovador a aceita; o seletor de skills mostra as do projeto, e só as dele."""

from __future__ import annotations

import re
from html import unescape

from core.apoio_auditoria import ajuste
from core.test_aceite import _git

from estudio.domain.models import StatusEntrevista, TipoEntrevista
from estudio.web.config import usuarios_dev

from .conftest import Navegador
from .test_conversa_web import BASE, _esperar, _projeto, _versao
from .test_fluxo import concluir
from .test_skills_web import NOVA, _skills_marcadas

ENT = f"{BASE}/entrevistas/ENT-0001"
REGRA = "A cobrança sempre começa no quinto dia de atraso."
PERGUNTA = "Pergunte em que dia de atraso a área começa a cobrar."
USO = "Use este guia quando a conversa tratar de parcela em atraso."
TRANSCRICAO = "".join(
    f"[00:00:0{n}] Rui Prates (Cobrança PJ): {f}\n" for n, f in enumerate((USO, REGRA, PERGUNTA), start=1)
)
SO_REGRA = f"[00:00:01] Rui Prates (Cobrança PJ): {REGRA}\n"


def _criar(nav: Navegador, nome="Cobrança", **campos):
    return nav.post(f"{BASE}/skills", data={"nome": nome, **campos}, follow_redirects=False)


def _carregar(nav: Navegador, texto=TRANSCRICAO, ent=ENT) -> None:
    r = nav.post(
        f"{ent}/transcricoes",
        files={"arquivos": ("skill.txt", texto.encode(), "text/plain")},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text


def _proposta(nav: Navegador, app, texto=TRANSCRICAO) -> str:
    _projeto(nav)
    assert _criar(nav).status_code == 303
    _carregar(nav, texto)
    _, tela = concluir(nav, app, nav.post(f"{ENT}/skill/propor", follow_redirects=False))
    return unescape(tela)


def _aceita(nav: Navegador, app, texto=TRANSCRICAO) -> None:
    nav.entrar("ana")
    _proposta(nav, app, texto)
    nav.entrar("carla")
    assert nav.post(f"{ENT}/skill/aceitar", follow_redirects=False).status_code == 303
    nav.entrar("ana")


def _secao(tela: str, ident: str) -> str:
    m = re.search(rf'<section[^>]*id="{ident}".*?</section>', tela, re.DOTALL)
    assert m, f"seção {ident} ausente"
    return m.group(0)


def _vigente(app):
    return app.state.estudio.workspace("credito-pj")


# ---------- a tela do projeto ----------


def test_o_projeto_sem_skill_explica_e_so_quem_cria_abre_a_entrevista(nav: Navegador):
    nav.entrar("ana")
    _projeto(nav)
    skills = _secao(unescape(nav.get(BASE).text), "skills")
    assert "Skills do projeto" in skills and "ainda não tem skills" in skills
    assert f'action="{BASE}/skills"' in skills

    nav.entrar("carla")
    skills = _secao(unescape(nav.get(BASE).text), "skills")
    assert "ainda não tem skills" in skills and f'action="{BASE}/skills"' not in skills


def test_a_area_cria_a_entrevista_de_skill_pelo_nome(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)

    r = _criar(nav, "Cobrança de Atrasados")

    assert r.status_code == 303 and r.headers["location"] == ENT
    ent = _vigente(app).ler_entrevista("ENT-0001")
    assert ent.tipo is TipoEntrevista.SKILL and ent.skill_alvo.id == "cobranca-de-atrasados"
    assert [p.nome for p in ent.entrevistados] == ["Ana Souza"], "em branco, quem ensina é quem criou"
    assert _criar(nav, "Garantias", entrevistado="Rui Prates").status_code == 303
    assert [p.nome for p in _vigente(app).ler_entrevista("ENT-0002").entrevistados] == ["Rui Prates"]


def test_nome_que_ja_existe_volta_com_a_explicacao(nav: Navegador, app, skills):
    nav.entrar("ana")
    _projeto(nav)
    r = _criar(nav, "Cartoes")
    assert r.status_code == 400 and "já existe no Estúdio" in unescape(r.text)
    assert _criar(nav).status_code == 303
    r = _criar(nav)
    assert r.status_code == 409 and "ENT-0001" in r.text and "outro nome" in unescape(r.text)


def test_o_projeto_lista_a_skill_aceita_com_a_versao_e_o_caminho_para_mudar(nav: Navegador, app):
    nav.entrar("ana")
    _proposta(nav, app)
    assert "ainda não tem skills" in _secao(unescape(nav.get(BASE).text), "skills"), "proposta não é skill"
    nav.entrar("carla")
    nav.post(f"{ENT}/skill/aceitar", follow_redirects=False)

    skills = _secao(unescape(nav.get(BASE).text), "skills")
    assert "Cobrança" in skills and "1.0.0" in skills and USO in skills
    assert f'href="{ENT}#skill"' in skills
    assert f'href="{ENT}#novo-ciclo"' not in skills, "só a área muda a skill"

    nav.entrar("ana")
    assert f'href="{ENT}#novo-ciclo"' in _secao(unescape(nav.get(BASE).text), "skills")


# ---------- a tela da entrevista ----------


def test_a_tela_da_entrevista_propoe_a_skill_em_vez_de_analisar(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    _criar(nav)
    _carregar(nav)
    tela = unescape(nav.get(ENT).text)
    assert f'action="{ENT}/skill/propor"' in tela
    for acao in ("/analisar", "/skills", "/verdades/propor"):
        assert f'action="{ENT}{acao}"' not in tela

    _, tela = concluir(nav, app, nav.post(f"{ENT}/skill/propor", follow_redirects=False))

    proposta = _secao(unescape(tela), "skill")
    assert _vigente(app).ler_entrevista("ENT-0001").status is StatusEntrevista.ANALISADA
    assert "Skill proposta" in proposta and "1.0.0" in proposta
    posicoes = [proposta.index(t) for t in ("Quando usar", USO, "Regras que sempre valem", REGRA, PERGUNTA)]
    assert posicoes == sorted(posicoes)
    assert "O que sempre perguntar" in proposta and "checklist" not in proposta
    assert 'href="#TRN-0001-2"' in proposta, "cada item leva ao trecho que o sustenta"
    assert f'action="{ENT}/skill/aceitar"' not in tela


def test_o_descarte_e_o_que_sai_aparecem_na_proposta(nav: Navegador, app):
    _aceita(nav, app)
    ws = _vigente(app)
    p = ws.ler_proposta_skill("ENT-0001")
    ana = usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"]
    with ajuste(ws, ana, "proposta com descarte") as w:
        w.salvar_proposta_skill(
            p.model_copy(update={"descartes": ["Juro de mora: nenhum trecho"], "retirados": ["Regra velha."]})
        )
    proposta = _secao(unescape(nav.get(ENT).text), "skill")
    assert "Juro de mora: nenhum trecho" in proposta and "1 item descartado" in proposta
    assert "Regra velha." in proposta


def test_o_aprovador_aceita_a_skill_e_o_seletor_passa_a_oferece_la(nav: Navegador, app, skills):
    nav.entrar("ana")
    _proposta(nav, app)
    nav.entrar("carla")
    assert f'action="{ENT}/skill/aceitar"' in nav.get(ENT).text

    r = nav.post(f"{ENT}/skill/aceitar", follow_redirects=False)

    assert r.status_code == 303 and r.headers["location"] == f"{ENT}#skill"
    tela = unescape(nav.get(ENT).text)
    assert "Skill aceita" in tela and f'action="{ENT}/skill/aceitar"' not in tela
    nav.entrar("ana")
    pagina = unescape(nav.get(BASE).text)
    opcao = re.search(r'<label class="opcao"><input type="checkbox" name="skills" value="cobranca".*?</label>', pagina)
    assert opcao and "do projeto" in opcao.group(0) and USO in opcao.group(0)
    do_app = re.search(r'<label class="opcao"><input type="checkbox" name="skills" value="cartoes".*?</label>', pagina)
    assert do_app and "do projeto" not in do_app.group(0)

    r = nav.post(
        f"{BASE}/entrevistas", {**NOVA, "skills": ["bancario", "cobranca"]}, follow_redirects=False
    )
    assert r.status_code == 303, r.text
    tela = nav.get(f"{BASE}/entrevistas/ENT-0002").text
    assert _skills_marcadas(tela, "/skills") == ["bancario", "cobranca"]


def test_a_skill_nao_aparece_no_seletor_de_outro_projeto(nav: Navegador, app):
    _aceita(nav, app)
    nav.post(
        "/projetos",
        {"nome": "Cartões PF", "descricao": "d", "segmento": "PF", "produtos": "cartão"},
        follow_redirects=False,
    )
    assert 'value="cobranca"' in nav.get(BASE).text
    outro = nav.get("/projetos/cartoes-pf")
    assert outro.status_code == 200 and 'value="cobranca"' not in outro.text
    r = nav.post("/projetos/cartoes-pf/entrevistas", {**NOVA, "skills": ["cobranca"]}, follow_redirects=False)
    assert r.status_code == 400


def test_quem_participou_nao_ve_o_aceite_da_skill(nav: Navegador, app):
    nav.entrar("admin")
    _proposta(nav, app)
    tela = unescape(nav.get(ENT).text)
    assert f'action="{ENT}/skill/aceitar"' not in tela
    assert "quem participou não pode aceitá-la" in tela


def test_proposta_vazia_nao_oferece_o_aceite(nav: Navegador, app):
    nav.entrar("ana")
    _proposta(nav, app, "[00:00:01] Rui Prates (Cobrança PJ): Bom dia, tudo bem com você?\n")
    nav.entrar("carla")
    tela = unescape(nav.get(ENT).text)
    assert f'action="{ENT}/skill/aceitar"' not in tela
    assert "não trouxe nenhum item" in tela
    assert nav.post(f"{ENT}/skill/aceitar", follow_redirects=False).status_code == 409


def test_o_envio_do_aceite_da_skill_aparece_e_reenvia(nav: Navegador, app, tmp_path):
    nav.entrar("ana")
    _proposta(nav, app)
    remoto = tmp_path / "ainda-nao-existe.git"
    _git(_vigente(app).dir, "remote", "add", "origin", str(remoto))
    nav.entrar("carla")
    nav.post(f"{ENT}/skill/aceitar", follow_redirects=False)
    tela = unescape(nav.get(ENT).text)
    assert "envio ao repositório remoto falhou" in tela and f'action="{ENT}/enviar"' in tela

    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    t, tela = concluir(nav, app, nav.post(f"{ENT}/enviar", follow_redirects=False))

    assert t.link == f"{ENT}#skill"
    assert "Repositório e tag enviados ao repositório remoto." in unescape(tela)


# ---------- a conversa e o ciclo ----------


def _conversar(nav: Navegador, app, fala: str, ent=ENT) -> str:
    """Uma resposta da pessoa que encerra: o entrevistador fake propõe encerrar quando ela diz que é só isso."""
    estudio = app.state.estudio
    u = usuarios_dev(app.state.cfg_web.usuarios_dev)["ana"]
    ident = ent.rsplit("/", 1)[1]
    estudio.falar(u, "credito-pj", ident, fala)
    estudio.responder_conversa(u, "credito-pj", ident)
    return unescape(nav.get(f"{ent}/conversa").text)


def test_a_conversa_encerrada_propoe_a_skill(nav: Navegador, app):
    nav.entrar("ana")
    _projeto(nav)
    _criar(nav)
    tela = unescape(nav.get(f"{ENT}/conversa").text)
    assert "O que você quer ensinar" in tela
    r = nav.post(
        f"{ENT}/conversa/iniciar",
        data={"intencao": "Quero ensinar como a cobrança funciona."},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    _esperar(app)

    tela = _conversar(nav, app, f"{REGRA} É só isso.")
    assert "Concordo: encerrar e propor a skill" in tela
    assert "verdades" not in tela and "encerrar e analisar" not in tela

    concluir(
        nav,
        app,
        nav.post(f"{ENT}/conversa/encerrar", data={"versao": _versao(tela)}, follow_redirects=False),
    )

    ws = _vigente(app)
    assert ws.ler_entrevista("ENT-0001").status is StatusEntrevista.ANALISADA
    assert [i.texto for i in ws.ler_proposta_skill("ENT-0001").skill.itens] == [REGRA]


def test_mudar_a_skill_abre_um_ciclo_e_mostra_o_que_ja_valia(nav: Navegador, app):
    _aceita(nav, app, SO_REGRA)
    assert f'action="{ENT}/ciclos"' in nav.get(ENT).text

    r = nav.post(
        f"{ENT}/ciclos", data={"intencao": "Mudou o que se pergunta na cobrança."}, follow_redirects=False
    )

    assert r.status_code == 303, r.text
    _esperar(app, "credito-pj/ENT-0002")
    ciclo_url = f"{BASE}/entrevistas/ENT-0002"
    ciclo = _vigente(app).ler_entrevista("ENT-0002")
    assert ciclo.tipo is TipoEntrevista.SKILL and ciclo.ciclo_de == "ENT-0001"
    skills = _secao(unescape(nav.get(BASE).text), "skills")
    assert f'href="{ciclo_url}"' in skills and f'href="{ENT}#novo-ciclo"' not in skills

    tela = _conversar(nav, app, f"{PERGUNTA} É só isso.", ciclo_url)
    concluir(
        nav,
        app,
        nav.post(f"{ciclo_url}/conversa/encerrar", data={"versao": _versao(tela)}, follow_redirects=False),
    )
    proposta = _secao(unescape(nav.get(ciclo_url).text), "skill")
    assert "1.1.0" in proposta and REGRA in proposta and PERGUNTA in proposta
    assert f'href="{ENT}#TRN-0001-1"' in proposta, "o trecho herdado está na entrevista que o ouviu"
    assert 'href="#TRN-0002-3"' in proposta, "o novo, na própria conversa"
    assert proposta.count("Novo neste ciclo") == 1


def test_a_auditoria_resume_os_eventos_da_skill(nav: Navegador, app):
    _aceita(nav, app)
    nav.entrar("carla")
    tela = unescape(nav.get(f"{BASE}/auditoria").text)
    assert "Skill do projeto proposta" in tela and "Versão da skill passou a valer" in tela
    assert "Cobrança 1.0.0 · 3 itens" in tela
