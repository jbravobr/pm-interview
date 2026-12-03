import re

from core.conftest import rejeitar_conflitos
from fastapi.testclient import TestClient

from estudio.domain.models import StatusRequisito
from estudio.servicos import Arquivo
from estudio.web.config import usuarios_dev

from .conftest import SAMPLES, Navegador
from .test_fluxo import concluir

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


def test_previa_mostra_o_rnf_que_sai_da_aprovacao_ou_pode_ser_rejeitado_e_quem_foi_rejeitado(app):
    estudio = app.state.estudio
    dev = usuarios_dev(app.state.cfg_web.usuarios_dev)
    ana, bruno, carla = dev["ana"], dev["bruno"], dev["carla"]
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
    estudio.responder_perguntas(bruno, projeto, ent, {s1: "sim", s2: "2"})
    (rnf,) = [r for r in ws.listar_requisitos() if ws.ler_pergunta(s1).decisao_id in r.decisoes]
    assert rnf.status is StatusRequisito.RASCUNHO
    nav = Navegador(TestClient(app))
    nav.entrar("bruno")
    base = f"/projetos/{projeto}/entrevistas/{ent}"

    def previa(campos: dict[str, str]) -> str:
        r = nav.post(
            f"{base}/perguntas/{s1}/alterar/avaliar", {**campos, "motivo": "Mudou."}, follow_redirects=False
        )
        return concluir(nav, app, r)[1]

    def secao(html: str, ident: str) -> str:
        return html.split(f'id="{ident}"', 1)[1].split("</div>", 1)[0]

    def kpi(html: str) -> str:
        return re.search(r"Perdem a aprovação</span>.*?kpi-valor\">(\d+)<", html, re.DOTALL).group(1)

    rascunho = previa({f"escolha-{s1}": "outra", f"texto-{s1}": "Não, o canal é só interno."})
    assert rnf.id in secao(rascunho, "t-rejeitar-se-recusa") and 'id="t-revisar-ou-rejeitar"' not in rascunho
    assert "; 1 podem ser rejeitados, conforme a leitura da resposta" in rascunho and kpi(rascunho) == "0"

    rejeitar_conflitos(estudio, bruno, projeto, ent)
    estudio.confirmar_entendimento(bruno, projeto, ent)
    estudio.aceitar(carla, projeto, ent)
    assert ws.ler_requisito(rnf.id).status is StatusRequisito.APROVADO

    livre = previa({f"escolha-{s1}": "outra", f"texto-{s1}": "Adotar, mas só no app."})
    assert rnf.id in secao(livre, "t-revisar-ou-rejeitar")
    assert 'id="t-revisar-certos"' not in livre and 'id="t-rejeitar"' not in livre
    assert "1 perdem a aprovação e voltam a rascunho ou são rejeitados" in livre and kpi(livre) == "1"

    recusa = previa({f"escolha-{s1}": "2"})
    assert rnf.id in secao(recusa, "t-rejeitar") and 'id="t-revisar-ou-rejeitar"' not in recusa
    assert "; 1 são rejeitados" in recusa and kpi(recusa) == "1"
    token = re.search(r'name="avaliacao" value="([^"]+)"', recusa).group(1)
    r = nav.post(f"{base}/perguntas/{s1}/alterar/confirmar", {"avaliacao": token}, follow_redirects=False)
    t, _ = concluir(nav, app, r)
    assert f"Rejeitados: {rnf.id}." in t.mensagem
