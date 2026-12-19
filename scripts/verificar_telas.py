"""Fluxo completo da interface no Edge headless, com o LLM fake e latência injetada, e a medição de cada tela.

Depois fotografa cada tela visitada em 1440, 1024, 768 e 390 px (e no tema escuro a 1440) e mede, por tela e
largura: rolagem horizontal da página, erros de console e de CSP, `pageerror` e as violações graves ou críticas do
axe-core (a 1440 e a 390).

Uso: uv run python scripts/verificar_telas.py [--saida PASTA] [--atraso 0.25] [--larguras 1440,1024,768,390]
     [--layout cabine|tui]

Grava as screenshots e `medicao.json` na pasta de saída e sai com 1 se alguma medição falhar.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tests"))

from core.conftest import rejeitar_conflitos
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as Esgotado
from web.telas import SAMPLES, U, axe, edge, entrar, graves, rolagem_horizontal, servidor

TEMPO_TAREFA_MS = 120_000
ENVIAR_FALA = "form.compor .compor-acoes button[type=submit]:not([form])"
PEDIR_DIAGRAMA = "button[form='pedir-diagrama']"
TEMAS_DA_NECESSIDADE = (
    "Que documentos a empresa envia para abrir a conta pelo app",
    "Como o limite inicial do cartão PJ é definido",
)


@dataclass
class Tela:
    nome: str
    login: str
    url: str
    escuro: bool = False
    agora: bool = False  # medida no momento do fluxo: o estado não volta ao revisitar a URL


@dataclass
class Medida:
    tela: str
    largura: int
    tema: str
    rolagem_px: int
    console: list[str] = field(default_factory=list)
    axe_graves: list[dict] = field(default_factory=list)
    axe_outras: int = 0

    @property
    def ok(self) -> bool:
        return self.rolagem_px == 0 and not self.console and not self.axe_graves


class Percurso:
    """Guarda as telas visitadas no fluxo, com a URL relativa, para fotografar em todas as larguras depois."""

    def __init__(self, base: str, saida: Path, larguras: list[int], layout: str | None = None):
        self.base = base
        self.layout = layout
        self.saida = saida
        self.larguras = larguras
        self.telas: list[Tela] = []
        self.medidas: list[Medida] = []

    def marcar(
        self, pagina: Page, nome: str, login: str, *, escuro: bool = False, agora: bool = False
    ) -> None:
        """`agora`: tela de estado passageiro (tarefa em andamento, prévia de uso único, resultado na tela).
        Fotografa e mede já, em todas as larguras, sem navegar de novo."""
        url = pagina.url.removeprefix(self.base)
        self.telas.append(Tela(nome, login, url, escuro, agora))
        pagina.screenshot(
            path=str(self.saida / "fluxo" / f"{len(self.telas):02d}-{nome}.png"), full_page=True
        )
        print(f"  {len(self.telas):02d} {nome}: {url}")
        if agora:
            original = pagina.viewport_size
            for largura in self.larguras:
                pagina.erros.clear()  # type: ignore[attr-defined]
                pagina.set_viewport_size({"width": largura, "height": 900})
                pagina.wait_for_timeout(250)
                pagina.screenshot(path=str(self.saida / f"{nome}-{largura}.png"), full_page=True)
                m = Medida(nome, largura, "light", rolagem_horizontal(pagina), list(pagina.erros))  # type: ignore[attr-defined]
                if largura in (1440, 390):
                    violacoes = axe(pagina)
                    m.axe_graves = graves(violacoes)
                    m.axe_outras = len(violacoes) - len(m.axe_graves)
                self.medidas.append(m)
            pagina.set_viewport_size(original)


def esperar_tarefa(pagina: Page) -> None:
    """Na página da tarefa, espera o fim e segue o link do resultado. Falha com o texto da tela se falhou."""
    pagina.wait_for_url(re.compile(r".*/tarefas/[0-9a-f]{32}$"))
    pagina.wait_for_selector(
        "[data-tarefa]:not([data-estado=na_fila]):not([data-estado=rodando])", timeout=TEMPO_TAREFA_MS
    )
    estado = pagina.get_attribute("[data-tarefa]", "data-estado")
    if estado != "concluida":
        raise RuntimeError(f"tarefa terminou {estado}: {pagina.inner_text('[data-tarefa-resultado]')}")
    link = pagina.locator("[data-tarefa-resultado] a")
    if link.count():
        link.first.click()
        pagina.wait_for_load_state()


def enviar(pagina: Page, seletor: str) -> None:
    """Clica e, se o diálogo de confirmação abrir, confirma."""
    pagina.locator(seletor).first.click()
    dialogo = pagina.locator("#dialogo-confirmar[open]")
    try:
        dialogo.wait_for(timeout=1500)
    except Esgotado:
        return
    pagina.click("[data-dialogo-confirmar]")


def responder_tudo(pagina: Page, base_entrevista: str, rodadas: int = 10) -> None:
    for _ in range(rodadas):
        pagina.goto(f"{base_entrevista}/questionamento")
        radios = pagina.locator("form[data-rascunhos] input[type=radio][value=sim]")
        if not radios.count():
            return
        for k in range(radios.count()):
            radios.nth(k).check(force=True)
        enviar(pagina, "form[data-rascunhos] button[type=submit]")
        esperar_tarefa(pagina)


def fluxo(s, nav, p: Percurso) -> dict[str, str]:
    base = s.base
    # --- Login, painel, projeto novo, entrevista com entrevistados, upload, análise ---
    anon = nav.new_context(viewport={"width": 1440, "height": 900}, locale="pt-BR").new_page()
    anon.goto(f"{base}/entrar")
    p.telas.append(Tela("login", "", "/entrar"))
    anon.screenshot(path=str(p.saida / "fluxo" / "00-login.png"), full_page=True)
    anon.context.close()

    ana = entrar(nav, base, "ana", layout=p.layout)
    p.marcar(ana, "painel", "ana")
    ana.fill("form[action='/projetos'] [name=nome]", "Onboarding PJ")
    ana.fill(
        "form[action='/projetos'] [name=descricao]",
        "Abertura de conta PJ digital, com KYC e limites iniciais.",
    )
    ana.fill("form[action='/projetos'] [name=produtos]", "conta PJ, cartão PJ")
    ana.select_option("form[action='/projetos'] [name=segmento]", "PJ")
    enviar(ana, "form[action='/projetos'] button[type=submit]")
    ana.wait_for_url(re.compile(r".*/projetos/onboarding-pj$"))
    projeto = "onboarding-pj"
    p.marcar(ana, "projeto-novo", "ana")

    # --- Verdade e termo cadastrados na página do projeto ---
    ana.fill("#nv-texto", "Toda contratação exige assinatura digital dos sócios.")
    enviar(ana, "#nova-verdade button[type=submit]")
    ana.wait_for_selector("#verdades .lista-verdades")
    ana.locator("#novo-termo").evaluate("d => { d.open = true; }")
    ana.fill("#ng-termo", "KYC")
    ana.fill("#ng-evitar", "cadastro, conheça seu cliente")
    ana.fill("#ng-definicao", "Conferência de quem é a empresa e quem são os sócios, antes de abrir a conta.")
    enviar(ana, "#novo-termo button[type=submit]")
    ana.wait_for_selector("#glossario .termo")
    ana.locator(".edicao-inline, #nova-verdade, #novo-termo, #nova-fundacao").evaluate_all(
        "ds => ds.forEach(d => { d.open = true; })"
    )
    p.marcar(ana, "projeto-cadastros-abertos", "ana", agora=True)

    form = f"form[action='/projetos/{projeto}/entrevistas']"
    ana.locator(f"{form}").evaluate("f => { const d = f.closest('details'); if (d) d.open = true; }")
    ana.fill(f"{form} [name=titulo]", "Abertura de conta com KYC")
    ana.fill(f"{form} [name=area]", "Onboarding PJ")
    ana.fill(f"{form} [name=produto]", "conta PJ")
    ana.fill(f"{form} [name=data]", "2026-11-26")
    ana.fill(f"{form} [name='entrevistados-1-nome']", "Marina Duarte")
    ana.fill(f"{form} [name='entrevistados-1-cargo']", "Gerente de produto PJ")
    ana.fill(f"{form} [name='entrevistados-1-area']", "Produtos PJ")
    ana.fill(f"{form} [name='entrevistados-1-contato']", "mduarte")
    ana.fill(f"{form} [name='entrevistados-2-nome']", "Otávio Lima")
    ana.fill(f"{form} [name='entrevistados-2-cargo']", "Analista de compliance")
    ana.click(f"{form} [data-adicionar-entrevistado]")
    ana.fill(f"{form} [name='entrevistados-3-nome']", "Beatriz Nunes")
    ana.fill(f"{form} [name='entrevistados-3-area']", "Risco operacional")
    p.marcar(ana, "nova-entrevista-form", "ana")
    enviar(ana, f"{form} button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-0001$"))
    ent = f"{base}/projetos/{projeto}/entrevistas/ENT-0001"
    p.marcar(ana, "entrevista-criada", "ana")

    nomes = ["a-capital-giro-pj.txt", "b-contestacao-cartao-pf.vtt", "c-suitability-crm-pf.txt"]
    ana.set_input_files("input[type=file][name=arquivos]", [str(SAMPLES / n) for n in nomes])
    p.marcar(ana, "upload-escolhidos", "ana")
    enviar(ana, "form[action$='/transcricoes'] button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-0001(#.*)?$"))
    p.marcar(ana, "transcricoes-carregadas", "ana")

    atraso = s.estudio.llm.atraso_s
    s.estudio.llm.atraso_s = 2.5
    enviar(ana, "form[action$='/analisar'] button[type=submit]")
    ana.wait_for_selector("[data-tarefa-etapas] .etapa-rodando", timeout=TEMPO_TAREFA_MS)
    ana.wait_for_timeout(1200)
    p.marcar(ana, "analise-em-andamento", "ana", agora=True)
    s.estudio.llm.atraso_s = atraso
    tarefa_analise = ana.url.removeprefix(base)
    esperar_tarefa(ana)
    p.marcar(ana, "entrevista-analisada", "ana")

    enviar(ana, "form[action$='/questionamento/iniciar'] button[type=submit]")
    esperar_tarefa(ana)
    p.marcar(ana, "questionamento-rodada-1", "ana")

    # --- Rascunho, retomada e respostas ---
    ana.goto(f"{ent}/questionamento")
    primeira = ana.locator("form[data-rascunhos] fieldset[data-rascunho]").first
    pid = primeira.locator("input[type=radio][value=sim]").get_attribute("name").removeprefix("escolha-")
    ana.locator(f"#{pid}-outra").check(force=True)
    ana.fill(f"#{pid}-texto", "Prazo de 3 dias úteis, com exceção aprovada pelo comitê.")
    ana.wait_for_function(
        f"() => /Rascunho salvo/.test(document.querySelector('#{pid}').innerText)", timeout=15_000
    )
    p.marcar(ana, "questionamento-rascunho", "ana", agora=True)
    ana.reload()
    assert "Prazo de 3 dias úteis" in ana.input_value(f"#{pid}-texto"), "rascunho não voltou depois do reload"
    p.marcar(ana, "questionamento-retomado", "ana")
    radios = ana.locator("form[data-rascunhos] input[type=radio][value=sim]")
    for k in range(radios.count()):
        if radios.nth(k).get_attribute("name") != f"escolha-{pid}":
            radios.nth(k).check(force=True)
    s.estudio.llm.atraso_s = 2.5
    enviar(ana, "form[data-rascunhos] button[type=submit]")
    ana.wait_for_selector("[data-tarefa-etapas] .etapa-rodando", timeout=TEMPO_TAREFA_MS)
    p.marcar(ana, "rodada-em-andamento", "ana", agora=True)
    s.estudio.llm.atraso_s = atraso
    esperar_tarefa(ana)
    responder_tudo(ana, ent)
    ana.goto(f"{ent}/questionamento")
    p.marcar(ana, "questionamento-fronteira-vazia", "ana")
    ana.goto(f"{ent}/questionamento?aba=anteriores")
    p.marcar(ana, "rodadas-anteriores", "ana")

    # --- Árvore, alteração com prévia e confirmação ---
    ana.goto(f"{ent}/arvore?no={pid}#painel")
    p.marcar(ana, "arvore", "ana")
    ana.goto(f"{ent}/perguntas/{pid}/alterar")
    ana.locator("form[action$='/alterar/avaliar'] input[type=radio]").first.check(force=True)
    ana.fill("#motivo", "A área revisou a política: vale a recomendação.")
    p.marcar(ana, "alterar-formulario", "ana")
    enviar(ana, "form[action$='/alterar/avaliar'] button[type=submit]")
    esperar_tarefa(ana)
    p.marcar(ana, "alterar-previa", "ana", agora=True)
    enviar(ana, "form[action$='/alterar/confirmar'] button[type=submit]")
    esperar_tarefa(ana)
    p.marcar(ana, "arvore-depois-da-alteracao", "ana")
    responder_tudo(ana, ent)

    rejeitar_conflitos(s.estudio, U["ana"], projeto, "ENT-0001")

    # --- Requisitos, não funcionais, conclusão ---
    ana.goto(f"{base}/projetos/{projeto}/requisitos")
    p.marcar(ana, "requisitos", "ana")
    ana.goto(f"{base}/projetos/{projeto}/requisitos/nao-funcionais")
    p.marcar(ana, "nao-funcionais", "ana")
    ids = s.estudio.requisitos_da_entrevista(
        s.estudio.workspace(projeto), s.estudio.workspace(projeto).ler_entrevista("ENT-0001")
    )
    ana.goto(ent)
    p.marcar(ana, "entrevista-para-concluir", "ana", agora=True)
    ana.goto(f"{ent}/aceitar")
    p.marcar(ana, "conclusao", "ana", agora=True)
    s.estudio.llm.atraso_s = 2.5
    enviar(ana, "form[action$='/aceitar'] button[type=submit]")
    ana.wait_for_selector("[data-tarefa-etapas] .etapa-rodando", timeout=TEMPO_TAREFA_MS)
    p.marcar(ana, "conclusao-em-andamento", "ana", agora=True)
    s.estudio.llm.atraso_s = atraso
    esperar_tarefa(ana)
    p.marcar(ana, "conclusao-pronta", "ana")
    ana.goto(ent)
    p.marcar(ana, "entrevista-concluida", "ana")
    ana.goto(f"{base}/projetos/{projeto}/requisitos/{ids[0].id}")
    p.marcar(ana, "requisito-aprovado", "ana")

    ana.goto(f"{base}/projetos/{s.ids['projeto_b']}/entrevistas/{s.ids['entrevista_d']}/aceitar")
    p.marcar(ana, "conclusao-com-mudancas", "ana")

    # --- Diagramas ---
    ana.goto(f"{base}/projetos/{projeto}/diagramas")
    p.marcar(ana, "diagramas", "ana")
    seq = ana.locator("a[href*='/diagramas/SEQ-']").first
    seq.click()
    ana.wait_for_selector("#visor svg", timeout=30_000)
    p.marcar(ana, "diagrama-sequencia", "ana", escuro=True)
    ana.goto(f"{base}/projetos/{projeto}/diagramas")
    ana.locator("a[href*='/diagramas/PRC-']").first.click()
    ana.wait_for_selector("#visor svg", timeout=30_000)
    p.marcar(ana, "diagrama-bpmn", "ana", escuro=True)

    # --- Publicação ---
    ana.goto(f"{ent}/publicar")
    p.marcar(ana, "publicar", "ana")
    enviar(ana, "form[action$='/publicar'] button[type=submit]")
    esperar_tarefa(ana)
    p.marcar(ana, "publicados", "ana")

    ana.goto(f"{base}/projetos/{projeto}#nova-conversa")
    ana.locator("#nova-conversa").evaluate("d => { d.open = true; }")
    ana.fill(
        "#nc-intencao",
        "Quero que a empresa abra a conta PJ pelo app e já saia com o limite do cartão PJ aprovado.",
    )
    enviar(ana, "form[action$='/conversas'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    ana.fill("#eq-temas", "\n".join(TEMAS_DA_NECESSIDADE))
    p.marcar(ana, "conversa-enquadramento", "ana", agora=True)
    s.estudio.llm.atraso_s = 2.5
    enviar(ana, "form[action$='/conversa/enquadramento'] button[type=submit]")
    ana.wait_for_selector(".fala-esperando", timeout=TEMPO_TAREFA_MS)
    p.marcar(ana, "conversa-escrevendo", "ana", agora=True)
    s.estudio.llm.atraso_s = atraso
    falas = (
        "O cliente envia o contrato social pelo app e o compliance precisa validar em até um dia útil.",
        "O limite inicial do cartão PJ não pode passar de 10 mil reais sem análise de crédito.",
        "Se o KYC falhar, o gerente PJ tem que ligar para o cliente e registrar o motivo.",
    )
    for k, fala in enumerate(falas):
        ana.wait_for_selector("form[action$='/conversa/falas']", timeout=TEMPO_TAREFA_MS)
        if k == 1:
            p.marcar(ana, "conversa-elicitando", "ana", agora=True)
            enviar(ana, PEDIR_DIAGRAMA)
            ana.wait_for_selector("#visor svg", timeout=TEMPO_TAREFA_MS)
            p.marcar(ana, "conversa-ilustracao", "ana", agora=True)
        ana.fill("#texto", fala)
        enviar(ana, ENVIAR_FALA)
    ana.wait_for_selector("form[action$='/conversa/encerrar']", timeout=TEMPO_TAREFA_MS)
    p.marcar(ana, "conversa-propoe-encerrar", "ana", agora=True)
    enviar(ana, "form[action$='/conversa/encerrar'] button[type=submit]")
    esperar_tarefa(ana)
    p.marcar(ana, "conversa-analisada", "ana")
    ana.goto(f"{base}/projetos/{projeto}/entrevistas/ENT-0002/conversa")
    p.marcar(ana, "conversa-encerrada", "ana", escuro=True)
    ana.goto(f"{base}/projetos/{projeto}#nova-conversa")
    ana.locator("#nova-conversa").evaluate("d => { d.open = true; }")
    ana.fill("#nc-intencao", "Quero avisar o cliente PJ quando o limite do cartão estiver perto do fim.")
    enviar(ana, "form[action$='/conversas'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    ana.goto(f"{ent}#novo-ciclo")
    ana.locator("#novo-ciclo").evaluate("d => { d.open = true; }")
    p.marcar(ana, "novo-ciclo", "ana", agora=True)
    ana.fill("#ciclo-intencao", "Quero que o compliance valide o contrato social em até quatro horas.")
    enviar(ana, "form[action$='/ciclos'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    p.marcar(ana, "ciclo-enquadramento", "ana", agora=True)
    ana.goto(ana.url.split("/conversa")[0])
    p.marcar(ana, "ciclo", "ana")
    ana.goto(ent)
    p.marcar(ana, "entrevista-com-ciclo", "ana", agora=True)

    # --- Auditoria e custo ---
    ana.goto(f"{base}/projetos/{projeto}/auditoria")
    p.marcar(ana, "auditoria-projeto", "ana")
    ana.goto(f"{ent}/respostas")
    p.marcar(ana, "perguntas-e-respostas", "ana")
    ana.goto(f"{ent}/custo")
    p.marcar(ana, "custo-entrevista", "ana")
    ana.goto(f"{base}/projetos/{projeto}/custo")
    p.marcar(ana, "custo-projeto", "ana")
    ana.goto(f"{base}{tarefa_analise}")
    p.marcar(ana, "tarefa-concluida", "ana")
    ana.goto(f"{base}/projetos/{projeto}/historico")
    p.marcar(ana, "historico", "ana")
    ana.locator("main a[href*='/historico/']").first.click()
    ana.wait_for_load_state()
    p.marcar(ana, "commit", "ana")
    ana.locator("main a[href*='/arquivo?']").first.click()
    ana.wait_for_load_state()
    p.marcar(ana, "arquivo", "ana")
    ws = s.estudio.workspace(projeto)
    ana.goto(f"{base}/projetos/{projeto}/decisoes/{ws.listar_decisoes()[0].id}")
    p.marcar(ana, "decisao", "ana")
    evidencias = [q.evidencia for q in ws.listar_perguntas() if (q.evidencia or "").startswith("memoria://")]
    if evidencias:
        ana.goto(f"{base}/projetos/{projeto}/evidencias?url={quote(evidencias[0], safe='')}")
        p.marcar(ana, "evidencia", "ana")
    ana.goto(f"{base}/projetos/{projeto}")
    p.marcar(ana, "projeto-completo", "ana")
    ana.goto(f"{base}/projetos")
    p.marcar(ana, "painel-final", "ana", escuro=True)

    # --- Configurações e testes de conexão ---
    ana.goto(f"{base}/configuracoes/llm")
    ana.locator("form[action='/configuracoes/llm/fake/testar'] button[type=submit]").click()
    ana.wait_for_function(
        "() => /respondeu|não passou|Limite/.test(document.querySelector(\"form[action='/configuracoes/llm/fake/testar']\")"
        ".closest('section, article, .cartao').innerText)",
        timeout=TEMPO_TAREFA_MS,
    )
    p.marcar(ana, "config-llm-teste", "ana", agora=True)
    ana.goto(f"{base}/configuracoes/conexoes")
    teste = ana.locator("form[action='/configuracoes/conexoes/fake/testar'] button[type=submit]")
    if teste.count():
        teste.click()
        ana.wait_for_timeout(1500)
    p.marcar(ana, "config-conexoes", "ana", escuro=True)
    ana.goto(f"{base}/configuracoes/repositorio")
    p.marcar(ana, "config-repositorio", "ana", escuro=True)
    ana.goto(f"{base}/configuracoes/custos")
    p.marcar(ana, "config-precos", "ana")
    ana.goto(f"{base}/configuracoes/auditoria")
    p.marcar(ana, "auditoria-global", "ana")
    return {"projeto": projeto}


def medir(s, nav, p: Percurso, larguras: list[int]) -> list[Medida]:
    medidas: list[Medida] = []
    paginas: dict[tuple[str, str], Page] = {}

    def pagina(login: str, tema: str) -> Page:
        if (login, tema) not in paginas:
            if login:
                paginas[(login, tema)] = entrar(nav, s.base, login, tema=tema, layout=p.layout)
            else:
                ctx = nav.new_context(
                    viewport={"width": 1440, "height": 900}, locale="pt-BR", color_scheme=tema
                )
                pg = ctx.new_page()
                erros: list[str] = []
                pg.on("console", lambda m: m.type == "error" and erros.append(f"console: {m.text}"))
                pg.on("pageerror", lambda e: erros.append(f"pageerror: {e}"))
                pg.erros = erros  # type: ignore[attr-defined]
                paginas[(login, tema)] = pg
        return paginas[(login, tema)]

    vistas: set[str] = set()
    medidas += p.medidas
    for tela in p.telas:
        if tela.agora or tela.url in vistas:
            continue
        vistas.add(tela.url)
        combinacoes = [(largura, "light") for largura in larguras] + ([(1440, "dark")] if tela.escuro else [])
        if tela.nome in ("painel", "entrevista-analisada", "questionamento-retomado", "arvore", "requisitos"):
            combinacoes.append((1440, "dark"))
        for largura, tema in dict.fromkeys(combinacoes):
            pg = pagina(tela.login, tema)
            pg.erros.clear()  # type: ignore[attr-defined]
            pg.set_viewport_size({"width": largura, "height": 900})
            pg.goto(s.base + tela.url)
            pg.wait_for_load_state("networkidle")
            if "/diagramas/" in tela.url or pg.locator("#visor").count():
                pg.wait_for_selector("#visor svg", timeout=30_000)
            nome = f"{tela.nome}-{largura}{'-escuro' if tema == 'dark' else ''}.png"
            pg.screenshot(path=str(p.saida / nome), full_page=True)
            m = Medida(tela.nome, largura, tema, rolagem_horizontal(pg), list(pg.erros))  # type: ignore[attr-defined]
            if largura in (1440, 390) and tema == "light":
                violacoes = axe(pg)
                m.axe_graves = graves(violacoes)
                m.axe_outras = len(violacoes) - len(m.axe_graves)
            medidas.append(m)
            marca = "ok" if m.ok else "FALHA"
            print(f"  {marca} {tela.nome} {largura} {tema}: rolagem {m.rolagem_px}, console {len(m.console)}, "
                  f"axe graves {len(m.axe_graves)}")  # fmt: skip
    return medidas


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--saida", type=Path, default=RAIZ / "data" / "telas")
    args.add_argument("--atraso", type=float, default=0.25, help="segundos por chamada ao LLM fake")
    args.add_argument("--larguras", default="1440,1024,768,390")
    args.add_argument("--layout", choices=("cabine", "tui"), help="layout das telas (padrão: o do app)")
    opcoes = args.parse_args()
    larguras = [int(x) for x in opcoes.larguras.split(",")]
    (opcoes.saida / "fluxo").mkdir(parents=True, exist_ok=True)

    with servidor(atraso_s=opcoes.atraso) as s, edge() as nav:
        p = Percurso(s.base, opcoes.saida, larguras, opcoes.layout)
        print("Fluxo pela interface:")
        fluxo(s, nav, p)
        print(f"Medição de {len(p.telas)} telas em {larguras} px:")
        medidas = medir(s, nav, p, larguras)

    falhas = [m for m in medidas if not m.ok]
    relatorio = {
        "telas": [asdict(t) for t in p.telas],
        "medidas": [{**asdict(m), "ok": m.ok} for m in medidas],
        "resumo": {
            "medicoes": len(medidas),
            "falhas": len(falhas),
            "rolagem_maxima_px": max((m.rolagem_px for m in medidas), default=0),
            "erros_console": sum(len(m.console) for m in medidas),
            "axe_graves": sum(len(m.axe_graves) for m in medidas),
        },
    }
    (opcoes.saida / "medicao.json").write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps(relatorio["resumo"], ensure_ascii=False))
    for m in falhas:
        print(f"FALHA {m.tela} {m.largura} {m.tema}: rolagem {m.rolagem_px}; {m.console}; {m.axe_graves}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
