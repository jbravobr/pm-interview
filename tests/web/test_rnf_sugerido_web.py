from fastapi.testclient import TestClient

from estudio.servicos import Arquivo
from estudio.web.config import usuarios_dev

from .conftest import SAMPLES, Navegador

SELO = "Sugerido pelo modelo"


def _cartao(html: str, ident: str) -> str:
    return html.split(f'id="{ident}"', 1)[1].split('<li class="', 1)[0]


def test_rnf_sugerido_mostra_a_origem_da_pergunta_ao_requisito(app):
    estudio = app.state.estudio
    dev = usuarios_dev(app.state.cfg_web.usuarios_dev)
    ana, bruno = dev["ana"], dev["bruno"]
    projeto = estudio.criar_projeto(ana, nome="Giro", descricao="x", segmento="PJ", produtos=["giro"]).id
    ent = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Giro",
        area="Crédito PJ",
        entrevistados=["Fábio"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    ).id
    conteudo = (SAMPLES / "a-capital-giro-pj.txt").read_bytes()
    estudio.carregar_transcricoes(ana, projeto, ent, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto, ent)
    rodada = estudio.iniciar_questionamento(ana, projeto, ent)
    ws = estudio.workspace(projeto)
    while not all(p.rnf_sugerido for p in rodada.perguntas):
        rodada = estudio.responder_perguntas(bruno, projeto, ent, {p.id: "sim" for p in rodada.perguntas})
    s1, s2 = (p.id for p in rodada.perguntas)
    nav = Navegador(TestClient(app))
    nav.entrar("bruno")
    base = f"/projetos/{projeto}/entrevistas/{ent}"

    tela = nav.get(f"{base}/questionamento").text
    for s in (s1, s2):
        cartao = _cartao(tela, s)
        assert SELO in cartao and "não foi dito na entrevista" in cartao
    exportado = nav.get(f"{base}/questionamento/rodadas/{rodada.numero}").text
    assert "## RNF sugeridos pelo modelo" in exportado

    estudio.responder_perguntas(bruno, projeto, ent, {s1: "sim", s2: "2"})
    adotou = ws.ler_pergunta(s1).decisao_id
    (rnf,) = [r for r in ws.listar_requisitos() if adotou in r.decisoes]
    rnfs = nav.get(f"/projetos/{projeto}/requisitos/nao-funcionais").text
    cartao = _cartao(rnfs, rnf.id)
    assert SELO in cartao and "Não foi dito na entrevista" in cartao and adotou in cartao
    outros = [r for r in ws.listar_requisitos() if r.tipo.value == "nao_funcional" and r.id != rnf.id]
    for r in outros:
        assert SELO not in _cartao(rnfs, r.id)


def test_a_origem_aparece_na_resposta_no_requisito_na_alteracao_e_na_recusa(app):
    estudio = app.state.estudio
    dev = usuarios_dev(app.state.cfg_web.usuarios_dev)
    ana, bruno = dev["ana"], dev["bruno"]
    projeto = estudio.criar_projeto(ana, nome="Giro", descricao="x", segmento="PJ", produtos=["giro"]).id
    ent = estudio.criar_entrevista(
        ana,
        projeto,
        titulo="Giro",
        area="Crédito PJ",
        entrevistados=["Fábio"],
        produto="giro",
        segmento="PJ",
        data="2026-11-20",
    ).id
    conteudo = (SAMPLES / "a-capital-giro-pj.txt").read_bytes()
    estudio.carregar_transcricoes(ana, projeto, ent, [Arquivo("a.txt", conteudo)])
    estudio.analisar_entrevista(ana, projeto, ent)
    rodada = estudio.iniciar_questionamento(ana, projeto, ent)
    ws = estudio.workspace(projeto)
    while not all(p.rnf_sugerido for p in rodada.perguntas):
        rodada = estudio.responder_perguntas(bruno, projeto, ent, {p.id: "sim" for p in rodada.perguntas})
    s1, _ = (p.id for p in rodada.perguntas)
    estudio.responder_perguntas(bruno, projeto, ent, {s1: "sim"})
    (rnf,) = [r for r in ws.listar_requisitos() if ws.ler_pergunta(s1).decisao_id in r.decisoes]
    nav = Navegador(TestClient(app))
    nav.entrar("bruno")
    base = f"/projetos/{projeto}/entrevistas/{ent}"

    assert SELO in _cartao(nav.get(f"{base}/questionamento").text, s1)
    requisito = nav.get(f"/projetos/{projeto}/requisitos/{rnf.id}").text
    assert SELO in requisito and "Não foi dito na entrevista" in requisito
    assert SELO in nav.get(f"{base}/perguntas/{s1}/alterar").text

    estudio.alterar_resposta(bruno, projeto, s1, "2", "A área desistiu.")

    cartao = _cartao(nav.get(f"/projetos/{projeto}/requisitos/nao-funcionais").text, rnf.id)
    assert SELO in cartao and "a área adotou" not in cartao and "foi rejeitado" in cartao
