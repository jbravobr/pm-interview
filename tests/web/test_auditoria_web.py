"""Auditoria pela web: filtros na URL, selo de integridade, CSV, auditoria global e perguntas e respostas."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime

import pytest

from estudio.domain.models import EventoAuditoria, Papel, UsoLLM, Usuario
from estudio.servicos import Arquivo
from estudio.store.auditoria import log_do_projeto
from estudio.web.auditoria_visao import falhou as falhou_
from estudio.web.auditoria_visao import resumo, rotulo_acao

from .conftest import SAMPLES, Navegador

ANA = Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))
BRUNO = Usuario(login="bruno", nome="Bruno Lima", papeis=frozenset({Papel.AREA}))
PROJETO = "credito-pj"
BASE = f"/projetos/{PROJETO}/auditoria"
TOTAL = 6


def _linhas(html: str) -> set[int]:
    """Números de linha dos eventos que a linha do tempo mostrou."""
    return {int(n) for n in re.findall(r'class="aud-evento[^"]*" id="linha-(\d+)"', html)}


def _gravar(app, quando: datetime, usuario: str, acao: str, **kw) -> None:
    ws = app.state.estudio.workspace(PROJETO)
    log_do_projeto(ws, lambda: quando).registrar(usuario, acao, projeto=PROJETO, **kw)


@pytest.fixture
def projeto(app):
    """Linha 1 é o `projeto.criar`, com o relógio real; as linhas 2 a 6 têm data fixa."""
    app.state.estudio.criar_projeto(
        ANA, nome="Crédito PJ", descricao="Entrevistas.", segmento="PJ", produtos=["capital de giro"]
    )
    _gravar(
        app,
        datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        "ana",
        "entrevista.criar",
        entrevista_id="ENT-0001",
        alvo="ENT-0001",
        detalhes={"titulo": "Renovação", "area": "Crédito PJ", "produto": "giro", "entrevistados": 2},
    )
    _gravar(
        app,
        datetime(2026, 11, 21, 14, 30, tzinfo=UTC),
        "bruno",
        "pergunta.responder",
        entrevista_id="ENT-0001",
        alvo="PRG-0001",
        detalhes={"titulo": "Qual a alçada?", "resposta": "Até R$ 50 mil", "decisao_id": "DEC-0001"},
    )
    _gravar(
        app,
        datetime(2026, 11, 21, 15, 0, tzinfo=UTC),
        "bruno",
        "pergunta.rascunho",
        entrevista_id="ENT-0001",
        alvo="=HIPERLINK(1)",
        detalhes={"fase": "primeiro", "caracteres": 12},
    )
    _gravar(
        app,
        datetime(2026, 11, 22, 9, 0, tzinfo=UTC),
        "carla",
        "pergunta.alterar",
        entrevista_id="ENT-0002",
        alvo="PRG-0002",
        detalhes={"antes": "Sim", "depois": "Não", "motivo": "Comitê revisou", "decisao_id": "DEC-0002"},
    )
    _gravar(
        app,
        datetime(2026, 11, 22, 9, 5, tzinfo=UTC),
        "ana",
        "llm.chamada",
        entrevista_id="ENT-0002",
        alvo="requisitos",
        detalhes={"tarefa": "requisitos", "sucesso": True},
        uso_llm=UsoLLM(
            provedor="anthropic",
            modelo="claude-opus-5-5",
            tarefa="requisitos",
            prompt_versao="3",
            tokens_entrada=12000,
            tokens_saida=800,
            custo_usd=0.0123,
            custo_origem="tabela",
            duracao_ms=4200,
        ),
    )
    return PROJETO


@pytest.mark.parametrize(
    ("query", "esperadas"),
    [
        ("", {1, 2, 3, 4, 5, 6}),
        ("?usuario=bruno", {3, 4}),
        ("?acao=pergunta", {3, 4, 5}),
        ("?acao=pergunta.alterar", {5}),
        ("?entrevista=ENT-0002", {5, 6}),
        ("?desde=2026-11-21&ate=2026-11-21", {3, 4}),
        ("?usuario=bruno&acao=pergunta.responder&entrevista=ENT-0001&desde=2026-11-21&ate=2026-11-22", {3}),
        ("?usuario=bruno&entrevista=ENT-0002", set()),
    ],
)
def test_filtros_mudam_a_lista_e_a_contagem(nav: Navegador, projeto, query, esperadas):
    nav.entrar("ana")
    r = nav.get(BASE + query)
    assert r.status_code == 200
    assert _linhas(r.text) == esperadas
    assert f"{len(esperadas)} de {TOTAL} eventos" in r.text
    if not esperadas:
        assert "Nenhum evento com esses filtros" in r.text


def test_resumo_do_aceite_desfeito_e_dos_sem_dona():
    def evento(acao, detalhes):
        quando = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
        return EventoAuditoria(
            ts=quando,
            usuario="dora",
            acao=acao,
            entrevista_id="ENT-0001",
            detalhes=detalhes,
            hash_anterior="0",
            hash="1",
        )

    desfeito = evento(
        "entrevista.requisito_revisado",
        {"de": "aceita", "para": "entendimento_confirmado", "requisitos": ["RF-0003"], "origem": "ENT-0002"},
    )
    aceite = evento("entrevista.aceitar", {"aprovados": ["RF-0001"], "sem_dona": ["RF-0002"]})

    assert rotulo_acao(desfeito.acao) == "Aceite desfeito por requisito revisado"
    assert resumo(desfeito) == "RF-0003 voltou a rascunho por decisão da ENT-0002; falta um novo aceite"
    assert resumo(aceite) == "1 requisito aprovado · 1 sem entrevista dona, fora do aceite"


def test_resumo_da_transicao_cita_a_decisao_que_a_causou():
    def transicao(acao="requisito.transicionar", **detalhes):
        quando = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
        return EventoAuditoria(
            ts=quando, usuario="dora", acao=acao, detalhes=detalhes, hash_anterior="0", hash="1"
        )

    automatica = transicao(evento="rejeitar", de="aprovado", para="rejeitado", decisao_id="DEC-0008")
    manual = transicao(evento="rejeitar", de="rascunho", para="rejeitado")
    sem_decisao = transicao(evento="rejeitar", de="aprovado", para="rejeitado", decisao_id=None)
    revisado = transicao(
        "requisito.revisado", evento="revisar", de="aprovado", para="rascunho", decisao_id="DEC-0009"
    )

    assert resumo(automatica) == "De Aprovado para Rejeitado pela decisão DEC-0008"
    assert resumo(manual) == "De Rascunho para Rejeitado"
    assert resumo(sem_decisao) == "De Aprovado para Rejeitado"
    assert resumo(revisado) == "De Aprovado para Rascunho pela decisão DEC-0009"


def test_resumo_do_rejeitado_que_a_decisao_nao_muda():
    ignorado = EventoAuditoria(
        ts=datetime(2026, 11, 29, 16, 0, tzinfo=UTC),
        usuario="bruno",
        acao="requisito.rejeitado_ignorado",
        entrevista_id="ENT-0002",
        alvo="RF-0001",
        detalhes={"pergunta_id": "PRG-0010", "decisao_id": "DEC-0013"},
        hash_anterior="0",
        hash="1",
    )

    assert rotulo_acao(ignorado.acao) == "Requisito rejeitado mantido"
    assert resumo(ignorado) == "RF-0001 está rejeitado; a decisão DEC-0013 da PRG-0010 não o muda"


def test_filtro_invalido_vira_aviso_e_nao_erro(nav: Navegador, projeto):
    nav.entrar("ana")
    r = nav.get(BASE + "?desde=ontem&acao=DROP%20TABLE&entrevista=x")
    assert r.status_code == 200
    assert f"{TOTAL} de {TOTAL} eventos" in r.text
    assert "não foi entendida" in r.text and "não existe e foi ignorada" in r.text


def test_evento_mostra_rotulo_links_e_uso_do_llm(nav: Navegador, projeto):
    nav.entrar("ana")
    html = nav.get(BASE).text
    assert "Pergunta respondida" in html and "Resposta alterada" in html and "Chamada ao modelo" in html
    assert f'href="/projetos/{PROJETO}/perguntas/PRG-0001"' in html
    assert f'href="/projetos/{PROJETO}/decisoes/DEC-0001"' in html
    assert f'href="/projetos/{PROJETO}/entrevistas/ENT-0002"' in html
    llm = html.split('id="linha-6"', 1)[1].split("</article>", 1)[0]
    assert "Requisitos" in llm and "claude-opus-5-5" in llm and "12.000 entrada" in llm
    assert "US$ 0,01" in llm and "Estimativa pela tabela" in llm
    assert "Domingo, 22 de novembro de 2026" in html and "Sexta-feira, 20 de novembro de 2026" in html


def test_linha_do_tempo_vai_da_data_mais_recente_a_mais_antiga(nav: Navegador, projeto):
    """A linha 1 tem o relógio real e as outras, datas fixas de antes: a ordem segue a data, não o arquivo."""
    nav.entrar("ana")
    html = nav.get(BASE).text
    ordem = [int(n) for n in re.findall(r'class="aud-evento[^"]*" id="linha-(\d+)"', html)]
    assert ordem == [1, 6, 5, 4, 3, 2]
    dias = re.findall(r'class="aud-dia-titulo" id="dia-([\d-]+)"', html)
    assert dias == sorted(set(dias), reverse=True), "um grupo por dia, do mais novo ao mais velho"


def test_cadeia_integra(nav: Navegador, projeto):
    nav.entrar("ana")
    html = nav.get(BASE).text
    assert f"Cadeia íntegra: {TOTAL} eventos conferidos" in html
    assert "aud-evento-quebrado" not in html


def test_linha_adulterada_quebra_o_selo_e_fica_em_destaque(nav: Navegador, app, projeto):
    arquivo = app.state.estudio.workspace(PROJETO).arquivo_auditoria
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    dados = json.loads(linhas[2])
    dados["usuario"] = "mallory"  # conteúdo muda, hash fica: a linha 3 não confere mais
    linhas[2] = json.dumps(dados, ensure_ascii=False)
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")

    nav.entrar("ana")
    r = nav.get(BASE)
    assert r.status_code == 200
    assert "A cadeia quebra na linha 3: o conteúdo não casa com o hash da linha" in r.text
    assert "Cadeia íntegra" not in r.text
    assert re.search(r'class="aud-evento [^"]*aud-evento-quebrado" id="linha-3"', r.text)
    assert "Primeira linha quebrada" in r.text and 'href="#linha-3"' in r.text

    filtrada = nav.get(BASE + "?usuario=ana")
    assert "linha-3" not in re.findall(r'id="(linha-\d+)"', filtrada.text)
    assert f"{BASE}?limite=200#linha-3" in filtrada.text, "link para achar a linha fora do filtro"


def test_arquivo_ilegivel_mostra_o_selo_sem_erro_500(nav: Navegador, app, projeto):
    arquivo = app.state.estudio.workspace(PROJETO).arquivo_auditoria
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    linhas[2] = "{isto não é json"
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")

    nav.entrar("ana")
    r = nav.get(BASE)
    assert r.status_code == 200
    assert "A cadeia quebra na linha 3: a linha não é JSON" in r.text
    assert "Os eventos não podem ser listados" in r.text
    csv_ = nav.get(f"{BASE}.csv")
    assert csv_.status_code == 409 and "não pôde ser lido" in csv_.text
    custo = nav.get(f"/projetos/{PROJETO}/custo")
    assert custo.status_code == 200 and "não se lê" in custo.text


def test_csv_com_os_filtros_e_protecao_contra_formula(nav: Navegador, projeto):
    nav.entrar("ana")
    r = nav.get(f"{BASE}.csv?usuario=bruno")
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"].startswith('attachment; filename="auditoria-credito-pj-')
    linhas = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert [(c["usuario"], c["acao"]) for c in linhas] == [
        ("bruno", "pergunta.responder"),
        ("bruno", "pergunta.rascunho"),
    ]
    assert linhas[1]["alvo"] == "'=HIPERLINK(1)"
    assert "aud-evento" not in r.text

    tudo = nav.get(f"{BASE}.csv").content.decode("utf-8-sig")
    assert len(list(csv.DictReader(io.StringIO(tudo), delimiter=";"))) == TOTAL
    assert f'href="{BASE}.csv?usuario=bruno"' in nav.get(f"{BASE}?usuario=bruno").text


def test_lista_longa_mostra_200_e_mostrar_mais(nav: Navegador, app, projeto):
    ws = app.state.estudio.workspace(PROJETO)
    log = log_do_projeto(ws, lambda: datetime(2026, 11, 23, 8, 0, tzinfo=UTC))
    for n in range(200):
        log.registrar("ana", "requisito.transicionar", projeto=PROJETO, alvo=f"RF-{n + 1:04d}",
                      detalhes={"evento": "rejeitar", "de": "rascunho", "para": "rejeitado"})  # fmt: skip
    nav.entrar("ana")
    html = nav.get(BASE).text
    assert len(_linhas(html)) == 200 and max(_linhas(html)) == TOTAL + 200
    assert f"{TOTAL + 200} de {TOTAL + 200} eventos" in html
    assert "Mostrando os 200 eventos mais recentes de 206" in html and f'href="{BASE}?limite=400"' in html
    assert "De Rascunho para Rejeitado" in html
    assert len(_linhas(nav.get(BASE + "?limite=400").text)) == TOTAL + 200


# ---------- auditoria global ----------


def test_auditoria_global_so_para_admin(nav: Navegador):
    nav.entrar("ana")
    r = nav.get("/configuracoes/auditoria")
    assert r.status_code == 403 and "Configuração restrita à administração" in r.text
    assert nav.get("/configuracoes/auditoria.csv").status_code == 403


def test_admin_ve_o_login_na_auditoria_global(nav: Navegador):
    nav.entrar("bruno")
    nav.entrar("admin")
    r = nav.get("/configuracoes/auditoria")
    assert r.status_code == 200
    assert "Entrada no Estúdio" in r.text and "<code>auth.login</code>" in r.text
    assert 'href="/configuracoes/auditoria" aria-current="page"' in r.text
    assert re.search(r"Cadeia íntegra: \d+ eventos conferidos", r.text)
    so_bruno = nav.get("/configuracoes/auditoria?usuario=bruno&acao=auth.login")
    assert re.search(r"1 de \d+ eventos", so_bruno.text)
    csv_ = nav.get("/configuracoes/auditoria.csv?acao=auth").content.decode("utf-8-sig")
    assert {c["acao"] for c in csv.DictReader(io.StringIO(csv_), delimiter=";")} <= {
        "auth.login",
        "auth.logout",
    }


# ---------- perguntas e respostas ----------


def test_perguntas_e_respostas_mostram_horario_origem_e_resposta_anterior(nav: Navegador, app):
    estudio = app.state.estudio
    p = estudio.criar_projeto(ANA, nome="Crédito PJ", descricao="x", segmento="PJ", produtos=["giro"])
    e = estudio.criar_entrevista(
        ANA, p.id, titulo="Renovação", area="Crédito PJ", entrevistados=["Fábio"], produto="giro",
        segmento="PJ", data="2026-11-20",
    )  # fmt: skip
    url = f"/projetos/{p.id}/entrevistas/{e.id}/respostas"
    nav.entrar("bruno")
    vazio = nav.get(url)
    assert vazio.status_code == 200 and "As respostas aparecem quando o questionamento começa" in vazio.text

    nome = "a-capital-giro-pj.txt"
    estudio.carregar_transcricoes(ANA, p.id, e.id, [Arquivo(nome, (SAMPLES / nome).read_bytes())])
    estudio.analisar_entrevista(ANA, p.id, e.id)
    rodada = estudio.iniciar_questionamento(ANA, p.id, e.id)
    estudio.responder_perguntas(BRUNO, p.id, e.id, {q.id: "sim" for q in rodada.perguntas})
    alvo = estudio.workspace(p.id).ler_pergunta(rodada.perguntas[0].id)
    estudio.alterar_resposta(
        BRUNO, p.id, alvo.id, "A área decidiu outra regra.", "Política revista em comitê."
    )
    registros = estudio.perguntas_e_respostas(p.id, e.id)
    resposta = next(r for r in registros if r.pergunta_id == alvo.id and r.origem == "area")

    html = nav.get(url).text
    assert f'href="{url}" aria-current="page"' in html
    bloco = html.split(f'id="{alvo.id}"', 1)[1].split("</article>", 1)[0]
    assert resposta.respondida_em.strftime("%d/%m/%Y às %H:%M") in bloco
    assert "Resposta da área" in bloco and "Resposta alterada" in bloco
    assert "Resposta anterior" in bloco and alvo.resposta in bloco
    assert "A área decidiu outra regra." in bloco and "Política revista em comitê." in bloco
    assert "bruno" in bloco and f"/projetos/{p.id}/decisoes/DEC-" in bloco
    assert f'href="/projetos/{p.id}/perguntas/{alvo.id}"' in bloco


def test_resumo_do_aceite_com_tag_e_do_envio_ao_remoto():
    def evento(acao, detalhes):
        return EventoAuditoria(
            ts=datetime(2026, 11, 30, 9, 0, tzinfo=UTC),
            usuario="carla",
            acao=acao,
            entrevista_id="ENT-0001",
            detalhes=detalhes,
            hash_anterior="0",
            hash="1",
        )

    aceite = evento(
        "entrevista.aceitar",
        {
            "aprovados": ["RF-0001", "RF-0002"],
            "sem_dona": [],
            "diagramas": ["PRC-0003"],
            "tag": "aceite/ENT-0001",
        },
    )
    enviado = evento("entrevista.enviar", {"ok": True, "tag": "aceite/ENT-0001"})
    falhou = evento(
        "entrevista.enviar", {"ok": False, "tag": "aceite/ENT-0001", "erro": "git push falhou: fatal"}
    )

    assert resumo(aceite) == "2 requisitos aprovados · 1 diagrama definitivo · tag aceite/ENT-0001"
    assert rotulo_acao(enviado.acao) == "Envio ao repositório remoto"
    assert resumo(enviado) == "HEAD e tag aceite/ENT-0001 enviados ao remoto"
    assert resumo(falhou) == "Falhou: git push falhou: fatal" and falhou_(falhou) and not falhou_(enviado)
