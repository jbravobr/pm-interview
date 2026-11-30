"""Fluxo completo pela web, com os três samples numa entrevista, LLM fake e conectores fake."""

from __future__ import annotations

import re
from html import unescape

from estudio.domain.models import StatusEntrevista, StatusRequisito

from .conftest import SAMPLES, Navegador

ARQUIVOS = ["a-capital-giro-pj.txt", "b-contestacao-cartao-pf.vtt", "c-suitability-crm-pf.txt"]


def _perguntas_abertas(html: str) -> list[tuple[str, list[str]]]:
    """(pergunta, valores de escolha) de cada pergunta aberta no formulário da rodada."""
    ids = re.findall(r'name="escolha-(PRG-\d{4})" value="sim"', html)
    return [(pid, re.findall(rf'name="escolha-{pid}" value="([^"]+)"', html)) for pid in ids]


def _criar_ate_analisada(nav: Navegador) -> tuple[str, str]:
    nav.entrar("ana")
    r = nav.post(
        "/projetos",
        {
            "nome": "Atendimento Integrado",
            "descricao": "Três áreas.",
            "segmento": "AMBOS",
            "produtos": "capital de giro, cartão de crédito",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    projeto = r.headers["location"].rsplit("/", 1)[1]
    r = nav.post(
        f"/projetos/{projeto}/entrevistas",
        {
            "titulo": "Rodada com três áreas",
            "area": "Crédito PJ, Cartões PF e Investimentos PF",
            "entrevistados": "Fábio (Crédito), Camila (Cartões)",
            "produto": "capital de giro",
            "segmento": "AMBOS",
            "data": "2026-11-20",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    entrevista = r.headers["location"].rsplit("/", 1)[1]
    assert entrevista == "ENT-0001"

    pagina = nav.get(f"/projetos/{projeto}/entrevistas/{entrevista}").text
    assert 'type="file" multiple' in pagina and 'accept=".docx,.md,.txt,.vtt"' in pagina
    arquivos = [("arquivos", (n, (SAMPLES / n).read_bytes(), "text/plain")) for n in ARQUIVOS]
    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/transcricoes", files=arquivos)
    assert r.status_code == 200 and "3 transcrição(ões) carregada(s): TRN-0001, TRN-0002, TRN-0003" in r.text
    assert "836.159.274-19" not in r.text and "investidor.teste@exemplo.com.br" not in r.text
    assert 'id="TRN-0002-6"' in r.text, "segmento com âncora"

    r = nav.post(f"/projetos/{projeto}/entrevistas/{entrevista}/analisar")
    assert r.status_code == 200 and "Análise concluída" in r.text
    assert "Relatório da análise" in r.text and "Candidatos a conflito" in r.text
    return projeto, entrevista


def test_fluxo_completo_ate_publicar(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav)
    base = f"/projetos/{projeto}/entrevistas/{ent}"
    estudio = app.state.estudio
    ws = estudio.workspace(projeto)

    r = nav.post(f"{base}/questionamento/iniciar")
    assert r.status_code == 200 and "Rodada 1" in r.text
    assert "Fatos resolvidos pelas fontes" in r.text
    assert (
        "Confirmar entendimento compartilhado</button>" in r.text
        and "disabled" in r.text.split("Confirmar entendimento")[0][-200:]
    )
    exportado = nav.get(f"{base}/questionamento/rodadas/1")
    assert exportado.status_code == 200 and exportado.headers["content-type"].startswith("text/markdown")
    assert "attachment" in exportado.headers["content-disposition"] and "## Como responder" in exportado.text

    nav.entrar("bruno")
    pagina = nav.get(f"{base}/questionamento").text
    rodadas = 0
    while abertas := _perguntas_abertas(pagina):
        rodadas += 1
        assert rodadas < 10, "o questionamento não converge"
        respostas = {}
        for k, (pid, escolhas) in enumerate(abertas):
            if k == 1 and "1" in escolhas:
                respostas[f"escolha-{pid}"] = "1"
            elif k == 2:
                respostas[f"escolha-{pid}"] = "outra"
                respostas[f"texto-{pid}"] = "Prazo de 5 dias úteis, conforme a área."
            else:
                respostas[f"escolha-{pid}"] = "sim"
        r = nav.post(f"{base}/questionamento/responder", respostas)
        assert r.status_code == 200, r.text
        assert "resposta(s) registrada(s) como decisão" in r.text
        pagina = r.text
    assert rodadas >= 1
    assert "Fronteira vazia" in pagina
    assert re.search(r'<button class="botao" type="submit">Confirmar entendimento compartilhado', pagina)
    decisoes = ws.listar_decisoes()
    assert decisoes and all(d.decidido_por == "bruno" for d in decisoes)
    assert any(d.decisao == "Prazo de 5 dias úteis, conforme a área." for d in decisoes)
    fatos = [p for p in ws.listar_perguntas(ent) if p.evidencia]
    for p in fatos:
        assert unescape(p.evidencia) in unescape(pagina)
    if fatos:
        href = re.search(r'href="(/projetos/[^"]+/evidencias\?url=[^"]+)"', pagina).group(1)
        assert nav.get(unescape(href)).status_code == 200

    r = nav.post(f"{base}/confirmar")
    assert r.status_code == 200 and "Entendimento compartilhado confirmado" in r.text
    assert ws.ler_entrevista(ent).status is StatusEntrevista.ENTENDIMENTO_CONFIRMADO

    rid = next(r.id for r in ws.listar_requisitos() if r.decisoes)
    url = f"/projetos/{projeto}/requisitos/{rid}"
    pagina = nav.get(url).text
    assert "Enviar para revisão" not in pagina, "área de negócio não envia para revisão"
    r = nav.post(f"{url}/transicoes", {"evento": "validar"})
    assert r.status_code == 409 and "Ação não permitida agora" in r.text and "Traceback" not in r.text

    nav.entrar("ana")
    assert nav.post(f"{url}/transicoes", {"evento": "enviar_revisao"}).status_code == 200
    nav.entrar("bruno")
    assert "Validar" in nav.get(url).text
    assert nav.post(f"{url}/transicoes", {"evento": "validar"}).status_code == 200
    r = nav.post(f"{url}/transicoes", {"evento": "aprovar"})
    assert r.status_code == 409 and "não podem disparar" in r.text
    nav.entrar("carla")
    r = nav.post(f"{url}/transicoes", {"evento": "aprovar"})
    assert r.status_code == 200 and "agora está aprovado" in r.text
    r = nav.post(f"{url}/transicoes", {"evento": "publicar"})
    assert r.status_code == 409 and "publicação da entrevista" in r.text
    assert ws.ler_requisito(rid).status is StatusRequisito.APROVADO

    tela = nav.get(f"{base}/publicar").text
    assert f"<code>{rid}</code>" in tela and 'name="chave_rastreador" value="REQ"' in tela
    r = nav.post(f"{base}/publicar", {"chave_rastreador": "CRED"})
    assert r.status_code == 200 and "1 requisito(s) publicado(s)" in r.text
    assert (
        "memoria://rastreador/CRED/CRED-1" in r.text
        and f"memoria://wiki/{projeto}/requisitos/{rid}" in r.text
    )
    publicado = ws.ler_requisito(rid)
    assert publicado.status is StatusRequisito.PUBLICADO
    assert publicado.publicacoes == {
        "rastreador": "memoria://rastreador/CRED/CRED-1",
        "wiki": f"memoria://wiki/{projeto}/requisitos/{rid}",
    }
    assert ("CRED", f"req-{rid}") in estudio.conectores.rastreador.itens
    assert ws.ler_entrevista(ent).status is StatusEntrevista.PUBLICADA
    assert "memoria://wiki/" in nav.get(url).text

    autores = [(c.autor, c.mensagem.split("(")[0]) for c in reversed(ws.historico())]
    assert autores[:5] == [
        ("Ana Analista", "projeto: cria Atendimento Integrado"),
        ("Ana Analista", "entrevista"),
        ("Ana Analista", "transcricoes"),
        ("Ana Analista", "analisar"),
        ("Ana Analista", "questionar"),
    ]
    assert autores[-1] == ("Carla Aprovadora", "publicar")
    assert {a for a, _ in autores} == {"Ana Analista", "Bruno Negócio", "Carla Aprovadora"}


def test_telas_de_leitura(nav: Navegador, app):
    projeto, ent = _criar_ate_analisada(nav)
    ws = app.state.estudio.workspace(projeto)

    visao = nav.get(f"/projetos/{projeto}").text
    for secao in ("Entrevistas", "Requisitos", "Diagramas", "Glossário", "Decisões", "Histórico recente"):
        assert f">{secao}</h2>" in visao

    lista = nav.get(f"/projetos/{projeto}/requisitos").text
    total = len(ws.listar_requisitos())
    assert f"{total} de {total} requisitos" in lista
    rnf = [r for r in ws.listar_requisitos() if r.tipo.value == "nao_funcional"]
    filtrada = nav.get(
        f"/projetos/{projeto}/requisitos", params={"tipo": "nao_funcional", "segmento": "AMBOS"}
    ).text
    assert f"{len(rnf)} de {total} requisitos" in filtrada
    assert nav.get(f"/projetos/{projeto}/requisitos", params={"tipo": "inventado"}).status_code == 400

    secao_rnf = nav.get(f"/projetos/{projeto}/requisitos/nao-funcionais").text
    assert "Requisitos não funcionais" in secao_rnf and "Métrica" in secao_rnf
    assert '<li class="cartao cartao-rnf' in secao_rnf
    for r in rnf:
        assert f'href="/projetos/{projeto}/requisitos/{r.id}"' in secao_rnf

    r = ws.listar_requisitos()[0]
    detalhe = nav.get(f"/projetos/{projeto}/requisitos/{r.id}").text
    f = r.fontes[0]
    assert f'href="/projetos/{projeto}/entrevistas/{ent}#{f.transcricao_id}-{f.segmento}"' in detalhe
    assert "Critérios de aceite" in detalhe and "Dado" in detalhe
    entrevista = nav.get(f"/projetos/{projeto}/entrevistas/{ent}").text
    assert f'id="{f.transcricao_id}-{f.segmento}"' in entrevista

    for d in ws.listar_diagramas():
        tela = nav.get(f"/projetos/{projeto}/diagramas/{d.id}")
        assert tela.status_code == 200 and "Explicação numerada" in tela.text
        assert (
            'data-notacao="bpmn"' in tela.text
            if d.id.startswith("PRC")
            else 'data-notacao="mmd"' in tela.text
        )
        fonte = nav.get(f"/projetos/{projeto}/diagramas/{d.id}/fonte")
        assert fonte.status_code == 200 and "attachment" not in fonte.headers.get("content-disposition", "")
        baixada = nav.get(f"/projetos/{projeto}/diagramas/{d.id}/fonte", params={"baixar": "true"})
        extensao = "bpmn" if d.id.startswith("PRC") else "mmd"
        assert f'filename="{d.id}.{extensao}"' in baixada.headers["content-disposition"]

    commits = ws.historico()
    hist = nav.get(f"/projetos/{projeto}/historico").text
    assert all(c.mensagem.split(":")[0] in unescape(hist) for c in commits)
    commit = nav.get(f"/projetos/{projeto}/historico/{commits[0].sha}").text
    assert "Arquivos alterados" in commit and "AGENTS.md" in commit
    antigo = nav.get(
        f"/projetos/{projeto}/arquivo", params={"caminho": "AGENTS.md", "rev": commits[-1].sha}
    ).text
    assert "AGENTS.md — Atendimento Integrado" in unescape(antigo)
    diff = nav.get(
        f"/projetos/{projeto}/arquivo", params={"caminho": "AGENTS.md", "rev": commits[0].sha, "diff": "true"}
    ).text
    assert 'class="diff-add"' in diff
