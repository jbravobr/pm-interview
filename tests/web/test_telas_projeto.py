"""Telas da frente de projeto: painel, entrevistados estruturados, URL estável da pergunta, âncoras do requisito
e download de sequência em partes."""

from __future__ import annotations

import io
import re
import threading
import zipfile
from html import unescape

from core.apoio_auditoria import ajuste

from estudio.diagrams import renderizar
from estudio.domain.models import (
    DiagramaSequencia,
    Entrevistado,
    Mensagem,
    Papel,
    Participante,
    UsoLLM,
    Usuario,
)
from estudio.servicos import slug
from estudio.store.auditoria import ACAO_LLM, log_do_projeto
from estudio.store.workspace import partes_mermaid
from estudio.tarefas import Resultado

from .conftest import Navegador
from .test_fluxo import _criar_ate_analisada

ANA = Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))
ENTREVISTA = {
    "titulo": "Renovação de limite",
    "area": "Crédito PJ",
    "produto": "capital de giro",
    "segmento": "PJ",
    "data": "2026-11-20",
}


def _projeto(nav: Navegador) -> str:
    nav.entrar("ana")
    r = nav.post("/projetos", {"nome": "Crédito PJ", "segmento": "PJ"}, follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"].rsplit("/", 1)[1]


# ---------- entrevistados estruturados ----------


def test_formulario_tem_duas_linhas_sem_js_e_o_modelo_para_adicionar(nav: Navegador):
    pid = _projeto(nav)
    html = nav.get(f"/projetos/{pid}").text
    for n in (1, 2):
        for campo in ("nome", "cargo", "area", "contato"):
            assert f'id="entrevistados-{n}-{campo}" name="entrevistados-{n}-{campo}"' in html
    assert 'id="entrevistados-3-nome"' not in html
    assert "<template data-modelo-entrevistado>" in html and 'name="entrevistados-__n__-nome"' in html
    assert "E-mail ou login corporativo; não use contato pessoal." in html
    assert 'aria-describedby="entrevistados-1-contato-ajuda"' in html
    assert '<script src="/static/js/entrevistados.js"></script>' in html
    assert "data-adicionar-entrevistado hidden" in html, "sem JS o botão de adicionar não aparece"


def test_entrevistados_estruturados_ignoram_linha_vazia_e_aceitam_contato_opcional(nav: Navegador, app):
    pid = _projeto(nav)
    r = nav.post(
        f"/projetos/{pid}/entrevistas",
        {
            **ENTREVISTA,
            "entrevistados-1-nome": "Fábio Souza",
            "entrevistados-1-cargo": "Gerente de crédito",
            "entrevistados-1-area": "Crédito PJ",
            "entrevistados-1-contato": "fabio.souza@banco.com.br",
            "entrevistados-2-nome": " ",
            "entrevistados-2-cargo": "",
            "entrevistados-2-area": "",
            "entrevistados-2-contato": "",
            "entrevistados-3-nome": "Camila Reis",
            "entrevistados-3-area": "Cartões PF",
            "entrevistados-3-contato": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    e = app.state.estudio.workspace(pid).ler_entrevista("ENT-0001")
    assert e.entrevistados == [
        Entrevistado(
            nome="Fábio Souza",
            cargo="Gerente de crédito",
            area="Crédito PJ",
            contato="fabio.souza@banco.com.br",
        ),
        Entrevistado(nome="Camila Reis", area="Cartões PF"),
    ]


def test_linha_sem_nome_e_contato_pessoal_sao_recusados_com_mensagem_clara(nav: Navegador, app):
    pid = _projeto(nav)
    r = nav.post(
        f"/projetos/{pid}/entrevistas",
        {**ENTREVISTA, "entrevistados-1-nome": "Fábio", "entrevistados-2-cargo": "Gerente"},
    )
    assert r.status_code == 400
    assert "Entrevistado 2: informe o nome." in unescape(r.text)
    r = nav.post(
        f"/projetos/{pid}/entrevistas",
        {**ENTREVISTA, "entrevistados-1-nome": "Fábio", "entrevistados-1-contato": "(11) 99999-0000"},
    )
    assert r.status_code == 400 and "o contato aceita só e-mail ou login corporativo" in unescape(r.text)
    assert app.state.estudio.workspace(pid).listar_entrevistas() == []


def test_campo_antigo_de_entrevistados_em_texto_ainda_vale(nav: Navegador, app):
    pid = _projeto(nav)
    r = nav.post(
        f"/projetos/{pid}/entrevistas",
        {
            **ENTREVISTA,
            "entrevistados": "Fábio (Crédito), Camila (Cartões)",
            "entrevistados-1-nome": "Rita Lima",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    e = app.state.estudio.workspace(pid).ler_entrevista("ENT-0001")
    assert [x.nome for x in e.entrevistados] == ["Fábio (Crédito)", "Camila (Cartões)", "Rita Lima"]


def test_escrita_no_projeto_com_tarefa_ativa_e_recusada(nav: Navegador, app):
    pid = _projeto(nav)
    liberar = threading.Event()

    def trabalho() -> Resultado:
        liberar.wait(5)
        return Resultado("ok", f"/projetos/{pid}")

    t = app.state.tarefas.submeter(
        tipo="analisar", titulo="Análise", usuario="ana", projeto_id=pid, entrevista_id=None,
        etapas=[("gravar", "Gravar")], trabalho=trabalho,
    )  # fmt: skip
    try:
        r = nav.post(f"/projetos/{pid}/entrevistas", {**ENTREVISTA, "entrevistados-1-nome": "Fábio"})
        assert r.status_code == 409 and "Já há uma tarefa em andamento" in r.text
        r = nav.post(f"/projetos/{pid}/requisitos/RF-0001/transicoes", {"evento": "rejeitar"})
        assert r.status_code == 409 and "Já há uma tarefa em andamento" in r.text
    finally:
        liberar.set()
    app.state.tarefas.aguardar(t.id, 5)
    assert app.state.estudio.workspace(pid).listar_entrevistas() == []


# ---------- URL estável da pergunta e âncoras do requisito ----------


def test_url_estavel_da_pergunta_abre_a_arvore_com_ela_selecionada(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav, app)
    p = app.state.estudio.workspace(projeto).listar_perguntas()[0]
    r = nav.get(f"/projetos/{projeto}/perguntas/{p.id}", follow_redirects=False)
    destino = f"/projetos/{projeto}/entrevistas/{ent}/arvore?no={p.id}#painel"
    assert (r.status_code, r.headers["location"]) == (303, destino)
    arvore = nav.get(destino)
    assert arvore.status_code == 200 and 'id="painel"' in arvore.text and p.id in arvore.text
    assert nav.get(f"/projetos/{projeto}/perguntas/PRG-9999", follow_redirects=False).status_code == 404
    assert nav.get(f"/projetos/{projeto}/perguntas/PRG-1", follow_redirects=False).status_code == 400


def test_requisito_tem_as_ancoras_estaveis_e_o_link_para_copiar(nav: Navegador, app):
    projeto, _ = _criar_ate_analisada(nav, app)
    r = next(x for x in app.state.estudio.workspace(projeto).listar_requisitos() if x.fontes)
    url = f"/projetos/{projeto}/requisitos/{r.id}"
    html = nav.get(url).text
    for ancora in ("descricao", "criterios", "fontes", "decisoes", "conflitos", "publicacoes", "versoes"):
        assert f'id="{ancora}"' in html, ancora
    for n in range(1, len(r.criterios_aceite) + 1):
        assert f'id="criterio-{n}"' in html and f'href="#criterio-{n}"' in html
    for n in range(1, len(r.fontes) + 1):
        assert f'id="fonte-{n}"' in html
    assert f'id="criterio-{len(r.criterios_aceite) + 1}"' not in html and 'id="criterio-0"' not in html
    assert f'data-copiar="{url}" hidden' in html
    campos_com_ancora = re.findall(
        r'<(?:input|select|textarea)[^>]*\bid="(descricao|criterios|fontes|decisoes|conflitos|publicacoes|versoes)"',
        html,
    )
    assert campos_com_ancora == [], "campo de formulário não usa id de âncora"


def test_lista_de_requisitos_vira_cartoes_com_id_por_linha(nav: Navegador, app):
    projeto, _ = _criar_ate_analisada(nav, app)
    requisitos = app.state.estudio.workspace(projeto).listar_requisitos()
    html = nav.get(f"/projetos/{projeto}/requisitos").text
    assert 'class="tabela tabela-cartoes' in html
    for r in requisitos:
        assert f'<tr id="{r.id}">' in html
    assert 'data-rotulo="Situação"' in html and 'data-rotulo="Tipo"' in html
    assert f'href="/projetos/{projeto}/requisitos?status=rascunho"' in html, (
        "a barra de situação filtra a lista"
    )


# ---------- diagramas: download por parte e .zip ----------


def _sequencia_longa(app, pid: str) -> list[str]:
    d = DiagramaSequencia(
        id="SEQ-0001",
        titulo="Contestação longa",
        objetivo="Mostrar a divisão em partes",
        participantes=[
            Participante(id="C", nome="Cliente", tipo="ator"),
            Participante(id="S", nome="Sistema", tipo="sistema"),
        ],
        passos=[
            Mensagem(
                de="C" if k % 2 else "S", para="S" if k % 2 else "C", texto=f"passo {k}", tipo="sincrona"
            )
            for k in range(1, 21)
        ],
        requisitos=["RF-0001"],
    )
    ws = app.state.estudio.workspace(pid)
    with ajuste(ws, ANA, "analisar(ENT-0001): sequência longa") as w:
        w.salvar_diagrama(d, renderizar(d))
    return partes_mermaid(ws.ler_texto("sequencias/SEQ-0001.mmd"))


def test_sequencia_em_partes_baixa_uma_parte_ou_todas_num_zip(nav: Navegador, app):
    pid = _projeto(nav)
    partes = _sequencia_longa(app, pid)
    assert len(partes) == 2
    fonte = f"/projetos/{pid}/diagramas/SEQ-0001/fonte"

    inteira = nav.get(fonte, params={"baixar": "true"})
    assert 'filename="SEQ-0001.mmd"' in inteira.headers["content-disposition"]
    assert inteira.text == "".join(partes) or inteira.text.count("sequenceDiagram") == 2

    for k, parte in enumerate(partes, start=1):
        r = nav.get(fonte, params={"baixar": "true", "parte": str(k)})
        assert r.status_code == 200 and r.text == parte
        assert r.headers["content-disposition"] == f'attachment; filename="SEQ-0001-parte-{k}.mmd"'
        assert r.text.startswith(f"%% Parte {k} de 2\n")
    assert "content-disposition" not in nav.get(fonte, params={"parte": "1"}).headers

    z = nav.get(fonte, params={"formato": "zip"})
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert z.headers["content-disposition"] == 'attachment; filename="SEQ-0001-partes.zip"'
    with zipfile.ZipFile(io.BytesIO(z.content)) as arquivo:
        assert arquivo.namelist() == ["SEQ-0001-parte-1.mmd", "SEQ-0001-parte-2.mmd"]
        assert [arquivo.read(n).decode("utf-8") for n in arquivo.namelist()] == partes
    assert nav.get(fonte, params={"formato": "zip"}).content == z.content, "o mesmo conteúdo dá o mesmo .zip"

    assert nav.get(fonte, params={"parte": "3"}).status_code == 404
    assert nav.get(fonte, params={"parte": "0"}).status_code == 400
    assert nav.get(fonte, params={"formato": "tar"}).status_code == 400

    tela = nav.get(f"/projetos/{pid}/diagramas/SEQ-0001").text
    assert 'id="explicacao"' in tela and 'id="versoes"' in tela
    assert f'href="{fonte}?baixar=true&amp;parte=2"' in tela and f'href="{fonte}?formato=zip"' in tela
    for marca in (
        'id="visor"',
        'class="visor-moldura"',
        'id="erro-visor"',
        'data-zoom="mais"',
        "diagrama-empilhado",
    ):
        assert marca in tela, marca
    lista = nav.get(f"/projetos/{pid}/diagramas").text
    assert f'href="/projetos/{pid}/requisitos/RF-0001"' in lista and "Contestação longa" in lista


# ---------- painel ----------


def test_painel_sem_projetos_explica_e_convida_a_criar(nav: Navegador):
    nav.entrar("ana")
    html = nav.get("/projetos").text
    assert "<h1>Painel</h1>" in html and "Nenhum projeto ainda" in html and 'href="#novo-projeto"' in html
    nav.entrar("carla")
    html = nav.get("/projetos").text
    assert "Peça à área de negócio" in html and 'id="novo-projeto"' not in html


def test_painel_mostra_graficos_custo_do_mes_e_cartoes_de_projeto(nav: Navegador, app):
    projeto, _ = _criar_ate_analisada(nav, app)
    estudio = app.state.estudio
    agora = estudio.relogio()
    log = log_do_projeto(estudio.workspace(projeto), lambda: agora)
    uso = UsoLLM(
        provedor="anthropic",
        modelo="m",
        tarefa="analisar",
        prompt_versao="1",
        custo_usd=1.25,
        custo_origem="tabela",
    )
    log.registrar("ana", ACAO_LLM, uso_llm=uso)

    html = nav.get("/projetos").text
    assert '<a href="/projetos" aria-current="page">' in html, "item Painel ativo no trilho"
    assert "Entrevistas por etapa" in html and "serie-ciclo-1" in html and "serie-negativa" in html
    assert f'href="/projetos/{projeto}/requisitos?status=' in html
    assert "US$ 1,25" in html and "Estimativa pela tabela de preços" in html
    assert '<svg class="grafico grafico-colunas"' in html and '<title id="grafico-custo-t">' in html
    assert "Ver o custo de cada dia em tabela" in html
    assert f'<a href="/projetos/{projeto}">Atendimento Integrado</a>' in html
    assert "R$" not in html.split('id="custo-mes"')[1].split("</section>")[0], "sem taxa, só dólar"

    estudio.configuracao.definir_taxa_usd_brl(
        Usuario(login="admin", nome="Admin", papeis=frozenset({Papel.ADMIN})), 5.0
    )
    html = nav.get("/projetos").text
    assert "R$ 6,25" in html


def test_visao_do_projeto_tem_ancoras_de_termo_e_cartoes_de_entrevista(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav, app)
    ws = app.state.estudio.workspace(projeto)
    html = nav.get(f"/projetos/{projeto}").text
    termos = ws.ler_glossario()
    assert termos, "a análise fake gera glossário"
    for t in termos:
        assert f'id="termo-{slug(t.termo)}"' in html and f'href="#termo-{slug(t.termo)}"' in html
    assert f'href="/projetos/{projeto}/entrevistas/{ent}"' in html and "Etapa 3 de 6" in html
    assert f'href="/projetos/{projeto}/custo"' in html
    assert 'class="linha-tempo"' in html
