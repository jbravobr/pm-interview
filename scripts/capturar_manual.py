from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ / "tests"))

from core.conftest import rejeitar_conflitos
from playwright.sync_api import Browser, Locator, Page
from verificar_telas import TEMPO_TAREFA_MS, enviar
from web.telas import SAMPLES, Servidor, U, edge, servidor
from web.telas import _configurar_instalacao as configurar_instalacao

from estudio.domain.models import StatusPergunta, StatusRequisito
from estudio.pipeline.questionamento import ConflitoAberto

PAPEL = {"": "sem login", "ana": "área", "bruno": "área", "carla": "aprovadora", "admin": "admin"}
EDGE_EM_PORTUGUES = ["--lang=pt-BR"]
REMOTO_PORTA_FECHADA = "http://127.0.0.1:9/{projeto}.git"
ROLAR_ATE_ABAIXO_DO_TOPO_FIXO = """e => window.scrollTo(
    0, e.getBoundingClientRect().top + window.scrollY - parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)
)"""
ENVIAR_FALA = "form.compor .compor-acoes button[type=submit]:not([form])"
PEDIR_DIAGRAMA = "button[form='pedir-diagrama']"
TRECHOS_VOLATEIS_DA_ROTA = (
    (re.compile(r"/tarefas/[0-9a-f]{32}"), "/tarefas/<id>"),
    (re.compile(r"/historico/[0-9a-f]{40}"), "/historico/<sha>"),
    (re.compile(r"avaliacao=[\w-]+"), "avaliacao=<token>"),
)


@dataclass(frozen=True)
class Rodada:
    pergunta: str
    fala: str
    recomendadas: tuple[tuple[str, str], ...] = ()


RENOVACAO_PELO_APP = (
    Rodada(
        "Quem participa da renovação hoje, e em que ordem cada um age?",
        "O gerente PJ abre a renovação, o crédito confere a documentação e roda o rating, e a alçada aprova.",
    ),
    Rodada(
        "Entendi quem participa e em que ordem. Faltam três pontos sobre as regras.",
        "1. Sim, o limite não pode subir mais de 20% sem nova análise do comitê. "
        "2. Não. O crédito tem que responder em 3 dias úteis. 3. Sim.",
        (
            (
                "Até quanto o limite renovado sobe sem voltar ao comitê de crédito?",
                "Até 20% acima do limite atual. Acima disso, o comitê analisa de novo.",
            ),
            (
                "Em quantos dias o crédito dá o parecer?",
                "Em 5 dias úteis, contados do envio com todos os documentos.",
            ),
            (
                "O cliente acompanha o pedido pelo app?",
                "Sim, com um aviso a cada mudança de etapa.",
            ),
        ),
    ),
    Rodada(
        "Anotei o limite de 20% e os 3 dias úteis. Falta o que foge da regra.",
        "1. Sim. O gerente avisa o cliente pelo app no mesmo dia.",
        (
            (
                "E se o rating cair durante a renovação?",
                "A renovação vai para o comitê de crédito, e o gerente avisa o cliente.",
            ),
        ),
    ),
)
FUNDACAO_DO_PROJETO = (
    Rodada(
        "Que regras valem para o projeto inteiro, e de onde cada uma vem?",
        "Toda renovação respeita a alçada do comitê de crédito. O contrato é assinado sempre no canal digital.",
    ),
    Rodada(
        "Anotei a alçada e a assinatura digital. Faltam três pontos que valem para o projeto inteiro.",
        "1. Sim. Todo dado do cliente segue a LGPD. 2. Sim. O projeto nunca atende pessoa física. "
        "3. Não. Quem muda a regra é o comitê de crédito. É só isso.",
        (
            (
                "Que norma vale para os dados do cliente?",
                "A LGPD: o projeto usa só os dados necessários à renovação.",
            ),
            (
                "Que clientes ficam fora do projeto?",
                "Pessoa física. O projeto atende só empresas.",
            ),
            (
                "Quem muda uma dessas regras, se for preciso?",
                "A diretoria de Crédito PJ, com registro em ata.",
            ),
        ),
    ),
)
SKILL_DE_GARANTIAS = (
    Rodada(
        "Em que conversas este guia ajuda, e que regra da garantia vem primeiro?",
        "Use este guia quando a conversa tratar de garantia no capital de giro. Cessão fiduciária quer dizer passar o "
        "recebível ao banco até a quitação. A garantia sempre cobre no mínimo 100% do limite.",
    ),
    Rodada(
        "Entendi quando o guia ajuda e a cobertura mínima. Faltam três pontos.",
        "1. Sim. A cobertura sobe para 120%, exceto para cliente com rating A ou B. "
        "2. Sim. Quem aprova a troca da garantia é a superintendência de risco. "
        "3. Um erro comum é contar duas vezes o mesmo recebível. "
        "Pergunte que garantias o cliente já tem registradas. É só isso.",
        (
            (
                "Para que rating a cobertura mínima muda?",
                "Abaixo de B, a cobertura sobe para 120% do limite.",
            ),
            (
                "Que área aprova a troca da garantia?",
                "A superintendência de risco, com registro na proposta.",
            ),
            (
                "Que engano aparece mais nas propostas?",
                "Contar como garantia um recebível que já garante outra operação.",
            ),
        ),
    ),
)
TROCA_DE_GARANTIA = (
    Rodada(
        "Como a troca da garantia acontece hoje, do pedido à aprovação?",
        "O cliente pede a troca ao gerente, o crédito confere o recebível novo e a superintendência de risco aprova.",
    ),
    Rodada(
        "Entendi o caminho da troca. Faltam três pontos para ela caber no app.",
        "",
        (
            (
                "Que garantias o cliente já tem registradas quando pede a troca?",
                "O app mostra as garantias registradas e o valor que cada uma cobre.",
            ),
            (
                "A garantia antiga sai antes de a nova ser aprovada?",
                "Não. A antiga só sai depois do registro da nova.",
            ),
            (
                "Como o cliente sabe que a troca terminou?",
                "Por um aviso no app, com a data e a garantia que ficou registrada.",
            ),
        ),
    ),
)


@dataclass
class Foto:
    arquivo: str
    descricao: str
    rota: str
    login: str
    secao: str


class Album:
    def __init__(self, saida: Path, base: str):
        self.saida = saida
        self.base = base
        self.fotos: list[Foto] = []
        self.secao = ""
        self.logins: dict[Page, str] = {}

    def entrar(
        self,
        nav: Browser,
        login: str,
        *,
        tema: str = "light",
        celular: bool = False,
        layout: str | None = None,
    ) -> Page:
        if celular:
            ctx = nav.new_context(
                viewport={"width": 390, "height": 844},
                device_scale_factor=3,
                is_mobile=True,
                has_touch=True,
                locale="pt-BR",
                color_scheme=tema,
            )
        else:
            ctx = nav.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2,
                locale="pt-BR",
                color_scheme=tema,
            )
        if layout:
            ctx.add_init_script(f"localStorage.setItem('estudio.layout', '{layout}')")
        pagina = ctx.new_page()
        self.logins[pagina] = login
        pagina.goto(f"{self.base}/entrar")
        if login:
            pagina.check(f"#login-{login}", force=True)
            pagina.click("form[action='/entrar'] button[type=submit]")
            pagina.wait_for_load_state()
        return pagina

    def foto(
        self, pagina: Page, nome: str, descricao: str, *, alvo: str | None = None, avisos: bool = False
    ) -> None:
        if alvo:
            pagina.locator(alvo).first.evaluate(ROLAR_ATE_ABAIXO_DO_TOPO_FIXO)
        else:
            pagina.evaluate("window.scrollTo(0, 0)")
        if not avisos:
            pagina.evaluate("document.querySelector('#toasts')?.replaceChildren()")
        pagina.mouse.move(0, 0)
        pagina.wait_for_timeout(400)
        arquivo = f"{len(self.fotos) + 1:02d}-{nome}.png"
        pagina.screenshot(path=str(self.saida / arquivo))
        rota = rota_estavel(pagina.url.removeprefix(self.base))
        self.fotos.append(Foto(arquivo, descricao, rota, self.logins[pagina], self.secao))
        print(f"  {arquivo}: {rota}")

    def indice(self) -> str:
        linhas = [
            "# Índice das imagens do manual",
            "",
            (
                "O `scripts/capturar_manual.py` captura estas imagens no percurso do manual, na aplicação real com o "
                "LLM de demonstração (`fake`). Para gerar de novo, rode na raiz do repositório:"
            ),
            "",
            "```",
            "uv run python scripts/capturar_manual.py",
            "```",
            "",
            (
                "O script apaga os PNG numerados desta pasta, captura tudo de novo e reescreve este índice. Ele "
                "precisa do Microsoft Edge instalado, para o Playwright."
            ),
            "",
            "As imagens seguem estas convenções:",
            "",
            "- Desktop: 3840x2160 pixels. O viewport é de 1920x1080, com escala 2.",
            "- Celular: 1170x2532 pixels. O viewport é de 390x844, com escala 3. O nome termina em `-celular`.",
            "- Tema escuro: o nome termina em `-escuro`.",
            "- Layout TUI: o nome termina em `-tui`. As outras imagens usam o layout Cabine.",
            "- Notificações passageiras: ficam fora, salvo nas imagens que as mostram de propósito.",
            "- Textos, perguntas e números vêm do LLM de demonstração. Com um modelo real, eles mudam.",
            (
                "- Rodadas da conversa: o LLM de demonstração não recomenda resposta. As perguntas e as recomendações "
                "das rodadas estão escritas no script, no formato que o modelo real devolve."
            ),
            "- Armazenamento: os PNG ficam no Git LFS. Se um PNG abrir como texto, rode `git lfs pull`.",
            "",
            f"São {len(self.fotos)} imagens.",
            "",
            "| Arquivo | O que mostra | Rota | Pessoa (papel) | Seção do manual |",
            "| --- | --- | --- | --- | --- |",
        ]
        for f in self.fotos:
            pessoa = f"{f.login} ({PAPEL[f.login]})" if f.login else PAPEL[f.login]
            rota = f.rota.replace("|", "%7C")
            linhas.append(
                f"| [`{f.arquivo}`]({f.arquivo}) | {f.descricao} | `{rota}` | {pessoa} | {f.secao} |"
            )
        return "\n".join(linhas) + "\n"


def rota_estavel(rota: str) -> str:
    for volatil, marcador in TRECHOS_VOLATEIS_DA_ROTA:
        rota = volatil.sub(marcador, rota)
    return rota


def exigir_tela(apareceu: object, falta: str) -> None:
    if not apareceu:
        raise RuntimeError(f"a tela esperada não apareceu: {falta}")


def terminar_tarefa(pagina: Page) -> None:
    pagina.wait_for_url(re.compile(r".*/tarefas/[0-9a-f]{32}$"))
    pagina.wait_for_selector(
        "[data-tarefa]:not([data-estado=na_fila]):not([data-estado=rodando])", timeout=TEMPO_TAREFA_MS
    )
    estado = pagina.get_attribute("[data-tarefa]", "data-estado")
    if estado != "concluida":
        raise RuntimeError(f"tarefa terminou {estado}: {pagina.inner_text('[data-tarefa-resultado]')}")


def seguir_resultado(pagina: Page) -> None:
    link = pagina.locator("[data-tarefa-resultado] a")
    if link.count():
        link.first.click()
        pagina.wait_for_load_state()


def com_dialogo(album: Album, pagina: Page, seletor: str, nome: str, descricao: str) -> None:
    pagina.locator(seletor).first.click()
    pagina.locator("#dialogo-confirmar[open]").wait_for(timeout=5000)
    album.foto(pagina, nome, descricao, alvo=None)
    pagina.click("[data-dialogo-confirmar]")


def marcar_pelo_dom(opcao: Locator) -> None:
    opcao.evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")


@contextmanager
def llm_lento(s: Servidor) -> Iterator[None]:
    s.estudio.llm.atraso_s = 2.5
    try:
        yield
    finally:
        s.estudio.llm.atraso_s = 0.0


@contextmanager
def entrevistador_em_rodadas(s: Servidor, rodadas: tuple[Rodada, ...]) -> Iterator[None]:
    llm = s.estudio.llm
    original = llm.gerar_json

    def gerar_json(tarefa, sistema, usuario, schema):
        r = original(tarefa, sistema, usuario, schema)
        if tarefa.startswith("entrevistar") and not r.dados["basta"]:
            rodada = rodadas[len(r.dados["levantado"])]
            r.dados["pergunta"] = rodada.pergunta
            r.dados["rodada"] = [{"titulo": t, "recomendacao": rec} for t, rec in rodada.recomendadas]
        return r

    llm.gerar_json = gerar_json
    try:
        yield
    finally:
        llm.gerar_json = original


def esperar_pergunta(pagina: Page, rodada: Rodada) -> None:
    pagina.locator("#pergunta-aberta", has_text=rodada.pergunta).wait_for(timeout=TEMPO_TAREFA_MS)


def falar(pagina: Page, fala: str) -> None:
    pagina.fill("#texto", fala)
    enviar(pagina, ENVIAR_FALA)


def conversar_ate_a_proposta(
    s: Servidor,
    album: Album,
    pagina: Page,
    *,
    intencao: str,
    rodadas: tuple[Rodada, ...],
    nome: str,
    descricao: str,
    proposta: str,
) -> None:
    pagina.locator(".passos a[href$='/conversa']").first.click()
    pagina.fill("#intencao", intencao)
    with entrevistador_em_rodadas(s, rodadas):
        enviar(pagina, "form[action$='/conversa/iniciar'] button[type=submit]")
        for rodada in rodadas:
            esperar_pergunta(pagina, rodada)
            if rodada is rodadas[-1]:
                album.foto(pagina, nome, descricao)
            falar(pagina, rodada.fala)
        pagina.wait_for_selector("form[action$='/conversa/encerrar']", timeout=TEMPO_TAREFA_MS)
    enviar(pagina, "form[action$='/conversa/encerrar'] button[type=submit]")
    terminar_tarefa(pagina)
    seguir_resultado(pagina)
    exigir_tela(
        "recomendação:" not in pagina.inner_text(proposta),
        "a proposta cita a recomendação do entrevistador como fala da área",
    )


def esperar_etapa_rodando(pagina: Page) -> None:
    pagina.wait_for_selector("[data-tarefa-etapas] .etapa-rodando", timeout=TEMPO_TAREFA_MS)
    pagina.wait_for_timeout(1200)


def responder_rodada(pagina: Page) -> bool:
    radios = pagina.locator("form[data-rascunhos] input[type=radio][value=sim]")
    if not radios.count():
        return False
    for k in range(radios.count()):
        marcar_pelo_dom(radios.nth(k))
    enviar(pagina, "form[data-rascunhos] button[type=submit]")
    terminar_tarefa(pagina)
    return True


def percurso(s: Servidor, nav: Browser, a: Album) -> None:
    base = s.base
    est = s.estudio

    a.secao = "Tutorial, passo 1"
    anon = a.entrar(nav, "")
    a.foto(anon, "entrar", "Tela Entrar com os usuários do cenário de demonstração e os papéis de cada um.")
    anon.context.close()
    ana = a.entrar(nav, "ana")
    a.foto(
        ana,
        "painel",
        "Painel com os indicadores de todos os projetos, as entrevistas por etapa e o custo do mês.",
    )

    a.secao = "Tutorial, passo 2"
    ana.fill("#np-nome", "Capital de Giro PJ")
    ana.select_option("#np-segmento", "PJ")
    ana.fill(
        "#np-descricao",
        "Renovação do limite de capital de giro para empresas, com rating, alçadas e garantias.",
    )
    ana.fill("#np-produtos", "capital de giro, conta garantida")
    a.foto(ana, "novo-projeto", "Formulário Novo projeto preenchido.", alvo="#novo-projeto")
    enviar(ana, "form[action='/projetos'] button[type=submit]")
    ana.wait_for_url(re.compile(r".*/projetos/capital-de-giro-pj$"))
    projeto = "capital-de-giro-pj"
    raiz = f"{base}/projetos/{projeto}"
    a.foto(
        ana,
        "projeto-criado",
        "Visão geral do projeto recém-criado, com os botões Entrevistar por chat e Nova entrevista.",
    )

    a.secao = "Tutorial, passo 3"
    form = f"form[action='/projetos/{projeto}/entrevistas']"
    ana.locator("#nova-entrevista").evaluate("d => { d.open = true; }")
    ana.fill("#ne-titulo", "Renovação do limite de capital de giro")
    ana.fill("#ne-area", "Crédito PJ")
    ana.fill("#ne-produto", "capital de giro")
    ana.select_option("#ne-segmento", "PJ")
    ana.fill("#ne-data", "2026-11-20")
    ana.fill(f"{form} [name='entrevistados-1-nome']", "Marcelo Tavares")
    ana.fill(f"{form} [name='entrevistados-1-cargo']", "Gerente PJ")
    ana.fill(f"{form} [name='entrevistados-1-area']", "Comercial PJ")
    ana.fill(f"{form} [name='entrevistados-1-contato']", "mtavares")
    ana.fill(f"{form} [name='entrevistados-2-nome']", "Patrícia Lemos")
    ana.fill(f"{form} [name='entrevistados-2-area']", "Crédito PJ")
    ana.click(f"{form} [data-adicionar-entrevistado]")
    ana.fill(f"{form} [name='entrevistados-3-nome']", "Fábio Nogueira")
    ana.fill(f"{form} [name='entrevistados-3-cargo']", "Coordenador de Crédito PJ")
    a.foto(
        ana, "nova-entrevista", "Formulário Nova entrevista com três entrevistados.", alvo="#nova-entrevista"
    )
    enviar(ana, f"{form} button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-0001$"))
    ent = f"{raiz}/entrevistas/ENT-0001"
    a.foto(
        ana,
        "entrevista-criada",
        "Entrevista ENT-0001 criada, com o ciclo da entrevista e os próximos passos.",
    )

    a.secao = "Tutorial, passo 4"
    ana.set_input_files("input[type=file][name=arquivos]", [str(SAMPLES / "a-capital-giro-pj.txt")])
    a.foto(
        ana, "upload-escolhido", "Área de envio com o arquivo escolhido, antes do envio.", alvo="#carregar"
    )
    enviar(ana, "form[action$='/transcricoes'] button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-0001(#.*)?$"))
    a.foto(
        ana,
        "transcricao-carregada",
        "Entrevista com a transcrição carregada e o passo Analisar transcrições.",
        avisos=True,
    )
    ana.locator("details#TRN-0001 summary").click()
    a.foto(
        ana,
        "transcricao-redigida",
        "Transcrição redigida, com os trechos numerados e os dados pessoais trocados por marcadores.",
        alvo="#TRN-0001",
    )

    a.secao = "Tutorial, passo 5"
    ana.goto(ent)
    with llm_lento(s):
        enviar(ana, "form[action$='/analisar'] button[type=submit]")
        esperar_etapa_rodando(ana)
        a.foto(ana, "analise-andamento", "Página da tarefa de análise, com a barra de progresso e as etapas.")
    terminar_tarefa(ana)
    a.foto(ana, "analise-concluida", "Análise concluída, com o resumo e o botão Ver o resultado.")
    seguir_resultado(ana)
    a.foto(
        ana,
        "relatorio",
        "Relatório da análise com os indicadores de requisitos, diagramas, perguntas, descartes e falhas.",
        alvo="#relatorio",
    )

    a.secao = "Tutorial, passo 6"
    ana.goto(f"{raiz}/requisitos")
    a.foto(ana, "requisitos", "Lista de requisitos do projeto, todos em Rascunho depois da análise.")
    ws = est.workspace(projeto)
    rf = next(r for r in ws.listar_requisitos() if r.id.startswith("RF-") and r.fontes)
    ana.goto(f"{raiz}/requisitos/{rf.id}")
    a.foto(ana, "requisito", f"Tela do requisito {rf.id} em Rascunho, com a descrição, os dados e as ações.")
    ana.locator("#fontes a[href*='#TRN-']").first.click()
    ana.wait_for_load_state()
    ana.wait_for_timeout(300)
    a.foto(
        ana,
        "fonte-no-trecho",
        "Transcrição aberta no trecho citado pelo requisito, com o trecho destacado.",
        alvo=":target",
    )

    a.secao = "Tutorial, passo 7"
    ana.goto(ent)
    enviar(ana, "form[action$='/questionamento/iniciar'] button[type=submit]")
    terminar_tarefa(ana)
    a.foto(ana, "iniciar-questionamento", "Tarefa Iniciar questionamento concluída, com a rodada 1 aberta.")
    seguir_resultado(ana)
    ana.goto(f"{ent}/questionamento")
    exigir_tela(ana.locator("#t-fatos").count(), "o questionamento não mostrou fatos resolvidos")
    a.foto(
        ana,
        "fatos-resolvidos",
        "Fatos resolvidos pelas fontes, com a resposta e a evidência de cada um.",
        alvo="#t-fatos",
    )
    evidencia = ana.locator("main a[href*='/evidencias?']")
    exigir_tela(evidencia.count(), "nenhum fato resolvido traz o link da evidência")
    evidencia.first.click()
    ana.wait_for_load_state()
    a.foto(ana, "evidencia", "Documento da fonte de demonstração que respondeu à pergunta de fato.")

    a.secao = "Tutorial, passo 8"
    bruno = a.entrar(nav, "bruno")
    bruno.goto(f"{ent}/questionamento")
    a.foto(bruno, "questionamento", "Aba Questionamento com o andamento das perguntas e a rodada 1.")
    a.foto(
        bruno,
        "pergunta",
        "Pergunta com o contexto, os itens afetados, a recomendação e as opções.",
        alvo=".pergunta-cartao",
    )

    a.secao = "Pausar e retomar o questionário"
    primeira = bruno.locator("form[data-rascunhos] fieldset[data-rascunho]").first
    pid = primeira.locator("input[type=radio][value=sim]").get_attribute("name").removeprefix("escolha-")
    marcar_pelo_dom(bruno.locator(f"#{pid}-outra"))
    bruno.fill(f"#{pid}-texto", "Prazo de 3 dias úteis, com exceção aprovada pelo comitê de crédito.")
    bruno.wait_for_function(
        f"() => /Rascunho salvo/.test(document.querySelector('#{pid}').innerText)", timeout=15_000
    )
    a.foto(
        bruno,
        "rascunho-salvo",
        "Pergunta com Outra resposta marcada, o texto livre e a nota de rascunho salvo.",
        alvo=f"#{pid}",
    )
    bruno.goto(f"{base}/projetos")
    a.foto(
        bruno,
        "continuar",
        "Painel com Continuar de onde parou e o último rascunho da pessoa.",
        alvo="#t-continuar",
    )
    bruno.locator("a[href$='#" + pid + "']").first.click()
    bruno.wait_for_load_state()
    a.foto(
        bruno,
        "rascunho-retomado",
        "A pergunta do rascunho, com a escolha e o texto recuperados.",
        alvo=f"#{pid}",
    )

    a.secao = "Tutorial, passo 8"
    radios = bruno.locator("form[data-rascunhos] input[type=radio][value=sim]")
    for k in range(radios.count()):
        if radios.nth(k).get_attribute("name") != f"escolha-{pid}":
            marcar_pelo_dom(radios.nth(k))
    a.foto(
        bruno,
        "registrar",
        "Barra de envio com o total de perguntas com resposta escolhida e o botão Registrar respostas.",
        alvo=".barra-envio",
    )
    with llm_lento(s):
        enviar(bruno, "form[data-rascunhos] button[type=submit]")
        esperar_etapa_rodando(bruno)
        a.foto(bruno, "rodada-andamento", "Tarefa Registrar respostas em andamento, com as etapas.")
    terminar_tarefa(bruno)

    rnf_visto = False
    for _ in range(12):
        bruno.goto(f"{ent}/questionamento")
        sugerida = bruno.locator("form[data-rascunhos] .pergunta-cartao:has-text('Sugerido pelo modelo')")
        if sugerida.count() and not rnf_visto:
            rnf_visto = True
            a.secao = "Decidir um requisito não funcional sugerido"
            a.foto(
                bruno,
                "rnf-sugerido",
                "Pergunta de RNF sugerido pelo modelo, com o selo Sugerido pelo modelo e as opções Adotar e Não adotar.",
                alvo="form[data-rascunhos] .pergunta-cartao:has-text('Sugerido pelo modelo')",
            )
            a.secao = "Tutorial, passo 8"
        if not responder_rodada(bruno):
            break
    exigir_tela(rnf_visto, "nenhuma pergunta de RNF sugerido apareceu no questionamento")

    a.secao = "Tutorial, passo 9"
    bruno.goto(f"{ent}/questionamento")
    a.foto(
        bruno,
        "portao-bloqueado",
        "Fronteira vazia, as Lacunas técnicas e o Portão de confirmação com o conflito que falta resolver.",
        alvo=".portao",
    )
    ws = est.workspace(projeto)
    conflitos = [b for b in est.bloqueios(ws, ws.ler_entrevista("ENT-0001")) if isinstance(b, ConflitoAberto)]
    exigir_tela(conflitos, "o portão não tem conflito aberto")
    bruno.goto(f"{raiz}/requisitos/{conflitos[0].requisito}")
    a.foto(
        bruno,
        "requisito-conflito",
        "Requisito com a seção Possíveis conflitos e a ação Rejeitar.",
        alvo="#conflitos",
    )
    rejeitar_conflitos(est, U["bruno"], projeto, "ENT-0001")
    bruno.goto(f"{ent}/questionamento")
    a.foto(
        bruno,
        "portao-liberado",
        "Portão de confirmação liberado, com o botão Revisar o desfecho e confirmar.",
        alvo=".portao",
    )
    bruno.goto(f"{ent}/confirmar")
    a.foto(
        bruno,
        "desfecho",
        "Tela de confirmação com o Desfecho: o que a entrevista decidiu e os requisitos que seguem para o aceite.",
    )
    enviar(bruno, "form[action$='/confirmar'] button[type=submit]")
    bruno.wait_for_load_state()
    a.foto(
        bruno,
        "entendimento-confirmado",
        "Entrevista em Entendimento confirmado, à espera do aceite.",
        avisos=True,
    )

    a.secao = "Tutorial, passo 10"
    carla = a.entrar(nav, "carla")
    carla.goto(ent)
    a.foto(
        carla, "entrevista-para-aceite", "Entrevista vista pela aprovadora, com o passo Aceitar entrevista."
    )
    carla.goto(f"{ent}/aceitar")
    a.foto(
        carla,
        "aceitar",
        "Tela de aceite, abaixo do Desfecho: as seções Aceitar e Devolver à área.",
        alvo="#t-aceitar",
    )
    com_dialogo(
        a,
        carla,
        "form[action$='/aceitar'] button[type=submit]",
        "aceitar-dialogo",
        "Diálogo de confirmação do aceite.",
    )
    with llm_lento(s):
        esperar_etapa_rodando(carla)
        a.foto(
            carla,
            "aceite-andamento",
            "Tarefa de aceite em andamento, com as etapas dos diagramas definitivos e a gravação.",
        )
    terminar_tarefa(carla)
    seguir_resultado(carla)
    carla.goto(f"{ent}/aceitar")
    a.foto(
        carla,
        "aceite-pronto",
        "Aceite gravado: Pronto para desenvolvimento, com a tag e o estado do envio ao remoto.",
        alvo="#t-pronto",
    )
    carla.goto(ent)
    a.foto(
        carla,
        "entrevista-aceita",
        "Entrevista Aceita, com os requisitos aprovados e o passo Publicar (opcional).",
    )
    ws = est.workspace(projeto)
    aprovado = next(
        r for r in ws.listar_requisitos() if r.id.startswith("RF-") and r.status is StatusRequisito.APROVADO
    )
    carla.goto(f"{raiz}/requisitos/{aprovado.id}")
    a.foto(carla, "requisito-aprovado", f"Requisito {aprovado.id} Aprovado pelo aceite.")

    a.secao = "Tutorial, passo 11"
    carla.goto(f"{ent}/publicar")
    a.foto(carla, "publicacao", "Aba Publicação com os destinos, os indicadores e o formulário Enviar.")
    com_dialogo(
        a,
        carla,
        "form[action$='/publicar'] button[type=submit]",
        "publicar-dialogo",
        "Diálogo Publicar agora, com o aviso de que o envio não pode ser cancelado.",
    )
    terminar_tarefa(carla)
    seguir_resultado(carla)
    carla.goto(f"{ent}/publicar")
    a.foto(
        carla,
        "publicados",
        "Tabela Publicados com os links do rastreador e da wiki de cada requisito.",
        alvo="#t-publicados",
    )
    carla.goto(f"{raiz}/requisitos/{aprovado.id}")
    a.foto(
        carla,
        "requisito-publicado",
        "Requisito aprovado com os links guardados em Publicações.",
        alvo="#publicacoes",
    )

    a.secao = "Decidir um requisito não funcional sugerido"
    ana.goto(f"{raiz}/requisitos/nao-funcionais")
    a.foto(
        ana,
        "nao-funcionais",
        "RNF adotados da sugestão do modelo, cada um na sua categoria, com o selo Sugerido pelo modelo e sem métrica.",
        alvo=".categoria-rnf:has(.selo-roxo)",
    )

    a.secao = "Entrevistar por chat"
    ana.goto(raiz)
    ana.locator("#nova-conversa").evaluate("d => { d.open = true; }")
    ana.fill(
        "#nc-intencao",
        "Quero que a empresa renove o capital de giro pelo app, sem ir à agência, com a alçada respeitada.",
    )
    a.foto(
        ana,
        "nova-conversa",
        "Formulário Entrevistar por chat, com a intenção escrita.",
        alvo="#nova-conversa",
    )
    enviar(ana, "form[action$='/conversas'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    a.foto(
        ana,
        "conversa-enquadramento",
        "Enquadramento proposto pelo modelo: título, área, produto e segmento para conferir.",
    )
    conversa = ana.url.split("#")[0]
    with entrevistador_em_rodadas(s, RENOVACAO_PELO_APP):
        with llm_lento(s):
            enviar(ana, "form[action$='/conversa/enquadramento'] button[type=submit]")
            ana.wait_for_selector(".fala-esperando", timeout=TEMPO_TAREFA_MS)
            a.foto(ana, "conversa-escrevendo", "O entrevistador escreve a primeira pergunta.")
        for k, rodada in enumerate(RENOVACAO_PELO_APP):
            esperar_pergunta(ana, rodada)
            if k == 1:
                a.foto(
                    ana,
                    "conversa-elicitando",
                    "Rodada 2 da conversa, com três perguntas numeradas e a recomendação de cada uma, ao lado dos "
                    "Temas do negócio.",
                )
                enviar(ana, PEDIR_DIAGRAMA)
                ana.wait_for_selector("#visor svg", timeout=TEMPO_TAREFA_MS)
                a.foto(
                    ana,
                    "conversa-ilustracao",
                    "Diagrama da conversa: o fluxo como o entrevistador entendeu até aqui.",
                    alvo="#ilustracao",
                )
            falar(ana, rodada.fala)
    ana.wait_for_selector("form[action$='/conversa/encerrar']", timeout=TEMPO_TAREFA_MS)
    a.foto(
        ana,
        "conversa-encerrar",
        "O entrevistador propõe encerrar, com o botão Concordo: encerrar e analisar.",
        alvo="#fala",
    )
    enviar(ana, "form[action$='/conversa/encerrar'] button[type=submit]")
    terminar_tarefa(ana)
    seguir_resultado(ana)
    ana.goto(conversa.removesuffix("/conversa"))
    ana.locator("#transcricoes details summary").first.click()
    a.foto(
        ana,
        "conversa-transcricao",
        "Entrevista por chat analisada: a transcrição de formato chat, com as falas da área e as perguntas do entrevistador como contexto.",
        alvo="#transcricoes",
    )
    ana.goto(conversa)
    a.foto(ana, "conversa-encerrada", "Conversa encerrada, guardada como foi, com o link para a entrevista.")

    a.secao = "Abrir um novo ciclo"
    ana.goto(f"{ent}#novo-ciclo")
    ana.locator("#novo-ciclo").evaluate("d => { d.open = true; }")
    ana.fill("#ciclo-intencao", "A alçada mudou: renovações acima de 2 milhões passam pelo comitê executivo.")
    a.foto(ana, "novo-ciclo", "Formulário Abrir novo ciclo na entrevista aceita.", alvo="#novo-ciclo")
    enviar(ana, "form[action$='/ciclos'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    ciclo = ana.url.split("#")[0]
    enviar(ana, "form[action$='/conversa/enquadramento'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/falas']", timeout=TEMPO_TAREFA_MS)
    a.foto(
        ana,
        "ciclo-conversa",
        "Conversa do novo ciclo ENT-0003, com o link Ciclo de ENT-0001, o enquadramento confirmado e a primeira "
        "pergunta do entrevistador.",
    )
    ana.goto(ciclo.removesuffix("/conversa"))
    a.foto(ana, "ciclo-entrevista", "Entrevista do novo ciclo, ligada à entrevista aceita de que partiu.")

    a.secao = "Descartar uma conversa"
    admin = a.entrar(nav, "admin")
    admin.goto(ciclo)
    admin.fill("#motivo-descarte", "A área pediu para recomeçar com outra pessoa.")
    a.foto(
        admin,
        "descartar-conversa",
        "Seção Descartar a conversa, só para a administração, com o motivo.",
        alvo="#t-descartar",
    )

    a.secao = "Devolver a entrevista à área"
    b = s.ids["projeto_b"]
    rb = f"{base}/projetos/{b}"
    carla.goto(f"{rb}/entrevistas/{s.ids['entrevista_c']}/aceitar")
    carla.fill("#motivo", "Detalhar o prazo do estorno provisório.\nSem ele não há como testar o fluxo.")
    a.foto(
        carla,
        "devolver",
        "Seção Devolver à área, com o motivo que vira pergunta para a área.",
        alvo="#t-devolver",
    )
    carla.goto(f"{rb}/entrevistas/{s.ids['entrevista_b']}/questionamento?aba=anteriores")
    a.foto(
        carla,
        "devolucao-pergunta",
        "Rodadas anteriores de uma entrevista devolvida, com a pergunta Devolução da engenharia.",
    )

    a.secao = "Quando o aceite bloqueia"
    carla.goto(f"{rb}/entrevistas/{s.ids['entrevista_d']}/aceitar")
    a.foto(
        carla,
        "desfecho-divergente",
        "Aceite bloqueado: O que mudou desde a confirmação, com o requisito alterado.",
        alvo="#t-divergencia",
    )

    a.secao = "Reenviar o aceite ao repositório remoto"
    est.configuracao.salvar_repositorio(
        U["admin"], provedor="generico", modelo_url=REMOTO_PORTA_FECHADA, push_no_aceite=False
    )
    carla.goto(f"{rb}/entrevistas/{s.ids['entrevista_b']}/aceitar")
    enviar(carla, "form[action$='/enviar'] button[type=submit]")
    terminar_tarefa(carla)
    carla.goto(f"{rb}/entrevistas/{s.ids['entrevista_b']}/aceitar")
    carla.get_by_role("button", name="Reenviar ao repositório remoto").wait_for(timeout=TEMPO_TAREFA_MS)
    a.foto(
        carla,
        "envio-falhou",
        "Pronto para desenvolvimento com o envio ao remoto que falhou, o erro e o botão de reenvio.",
        alvo="#t-pronto",
    )
    configurar_instalacao(est)

    a.secao = "Configurar o modelo de linguagem"
    admin.goto(f"{base}/configuracoes/llm")
    a.foto(
        admin,
        "config-llm",
        "Aba Modelo de linguagem com o provedor em uso, os provedores e a origem dos valores.",
    )
    admin.locator("form[action='/configuracoes/llm/fake/testar'] button[type=submit]").click()
    admin.wait_for_function(
        "() => /respondeu|não passou|Limite/.test(document.querySelector(\"form[action='/configuracoes/llm/fake/testar']\")"
        ".closest('section, article, .cartao').innerText)",
        timeout=TEMPO_TAREFA_MS,
    )
    a.foto(
        admin,
        "config-llm-teste",
        "Resultado do teste de conexão, com a latência, os tokens e o custo.",
        alvo="form[action='/configuracoes/llm/fake/testar']",
    )

    a.secao = "Configurar as fontes de fatos e o destino da publicação"
    admin.goto(f"{base}/configuracoes/conexoes")
    a.foto(
        admin, "config-fontes", "Aba Fontes e publicação com o fluxo das fontes ao Estúdio e à publicação."
    )
    a.foto(
        admin,
        "config-publicacao",
        "Seção Destino da publicação com o rastreador e a wiki.",
        alvo="#t-publicacao",
    )

    a.secao = "Configurar o repositório Git"
    admin.goto(f"{base}/configuracoes/repositorio")
    a.foto(
        admin,
        "config-repositorio",
        "Aba Repositório Git com o provedor, o modelo de URL, a credencial e o envio no aceite.",
    )

    a.secao = "Dar papéis pela tela de permissões"
    admin.goto(f"{base}/configuracoes/permissoes")
    a.foto(admin, "config-permissoes", "Aba Permissões com as concessões da instalação e as salvas na tela.")

    a.secao = "Ler o custo do modelo de linguagem"
    ana.goto(f"{ent}/custo")
    a.foto(ana, "custo-entrevista", "Custo da entrevista com o total, os tokens e o número de chamadas.")
    a.foto(ana, "custo-tarefas", "Custo da entrevista por tarefa.", alvo="#t-tarefas")
    ana.goto(f"{raiz}/custo")
    a.foto(ana, "custo-projeto", "Custo do projeto com a soma das entrevistas.")
    admin.goto(f"{base}/configuracoes/custos")
    a.foto(admin, "config-precos", "Aba Preços e câmbio com a taxa e a tabela de preços.")

    a.secao = "Ler a auditoria e o histórico"
    ana.goto(f"{raiz}/auditoria")
    a.foto(
        ana, "auditoria", "Auditoria do projeto com o selo de integridade, os indicadores e a linha do tempo."
    )
    ana.goto(f"{raiz}/auditoria?usuario=carla")
    a.foto(ana, "auditoria-filtro", "Auditoria filtrada pela pessoa carla: publicação e aceite.")
    ana.goto(f"{ent}/respostas")
    a.foto(ana, "perguntas-e-respostas", "Aba Perguntas e respostas: cada resposta como a auditoria guardou.")
    ana.goto(f"{raiz}/historico")
    a.foto(ana, "historico", "Histórico Git do projeto: commits por dia, com autor e operação.")
    ana.locator("main a[href*='/historico/']").first.click()
    ana.wait_for_load_state()
    a.foto(ana, "commit", "Um commit: arquivos criados, alterados e removidos.")
    admin.goto(f"{base}/configuracoes/auditoria")
    a.foto(admin, "auditoria-global", "Auditoria global com entradas, saídas e mudanças de configuração.")

    a.secao = "Usar o projeto com Claude Code e outros agentes"
    ana.goto(f"{raiz}/arquivo?caminho=AGENTS.md")
    a.foto(
        ana, "agents-md", "AGENTS.md do projeto: como ler o repositório, convenções para agentes e índice."
    )
    ana.goto(f"{raiz}/arquivo?caminho=entrevistas/ENT-0001/desfecho.md")
    a.foto(ana, "desfecho-md", "desfecho.md da entrevista: o que a área confirmou.")
    ana.goto(f"{raiz}/arquivo?caminho=entrevistas/ENT-0001/aceite.yaml")
    a.foto(
        ana,
        "aceite-yaml",
        "aceite.yaml da entrevista: quem aceitou, quando, os requisitos e os diagramas definitivos.",
    )

    a.secao = "Diagramas"
    ana.goto(f"{raiz}/diagramas")
    a.foto(
        ana, "diagramas", "Diagramas do projeto por tipo: processos, sequências, ciclos de vida e jornadas."
    )
    for prefixo, nome, descricao in (
        (
            "PRC-",
            "diagrama-bpmn",
            "Processo em BPMN no visor, com os passos numerados e os controles de zoom.",
        ),
        ("SEQ-", "diagrama-sequencia", "Diagrama de sequência no visor."),
    ):
        ana.goto(f"{raiz}/diagramas")
        ana.locator(f"a[href*='/diagramas/{prefixo}']").first.click()
        ana.wait_for_selector("#visor svg", timeout=30_000)
        a.foto(ana, nome, descricao)

    a.secao = "Decisões e glossário"
    ws = est.workspace(projeto)
    ana.goto(f"{raiz}/decisoes/{ws.listar_decisoes()[0].id}")
    a.foto(
        ana,
        "decisao",
        "Uma decisão no formato ADR, com o contexto, as alternativas e os requisitos alterados.",
    )

    a.secao = "Alterar uma resposta pela árvore de decisão"
    eb = f"{rb}/entrevistas/{s.ids['entrevista_b']}"
    wb = est.workspace(b)
    perguntas = wb.listar_perguntas(s.ids["entrevista_b"])
    respondidas = [p for p in perguntas if p.status is StatusPergunta.RESPONDIDA and p.afeta]
    dependentes = {p.id: sum(p.id in q.depende_de for q in perguntas) for p in respondidas}
    alvo = max(respondidas, key=lambda p: dependentes[p.id])
    bruno.goto(f"{eb}/arvore")
    a.foto(
        bruno,
        "arvore",
        "Árvore de decisão com as perguntas por rodada, cada uma abaixo da pergunta de que depende.",
    )
    bruno.goto(f"{eb}/arvore?no={alvo.id}#painel")
    a.foto(
        bruno,
        "arvore-no",
        f"Painel da pergunta {alvo.id}: resposta vigente, Alterar esta resposta, histórico e itens afetados.",
        alvo="#painel",
    )
    bruno.goto(f"{eb}/perguntas/{alvo.id}/alterar")
    marcar_pelo_dom(bruno.locator("form[action$='/alterar/avaliar'] input[type=radio][value=outra]"))
    bruno.fill(
        "form[action$='/alterar/avaliar'] textarea[data-escolha]",
        "Prazo de 30 dias corridos para contestar, com exceção aprovada pelo comitê.",
    )
    bruno.fill("#motivo", "A área revisou a política de contestação: vale a recomendação.")
    a.foto(bruno, "alterar", f"Tela Alterar a resposta de {alvo.id}, com a nova resposta e o motivo.")
    enviar(bruno, "form[action$='/alterar/avaliar'] button[type=submit]")
    terminar_tarefa(bruno)
    seguir_resultado(bruno)
    a.foto(
        bruno,
        "alterar-previa",
        "Prévia do impacto com os indicadores, entre eles Perdem a aprovação, e o selo Prévia: nada foi gravado.",
        alvo="#t-previa",
    )
    com_dialogo(
        a,
        bruno,
        "form[action$='/alterar/confirmar'] button[type=submit]",
        "alterar-dialogo",
        "Diálogo Aplicar a alteração, com as perguntas que voltam para a área e os requisitos que perdem a aprovação.",
    )
    terminar_tarefa(bruno)
    seguir_resultado(bruno)
    bruno.goto(f"{eb}/questionamento")
    a.foto(
        bruno,
        "pergunta-reaberta",
        "Pergunta reaberta pela alteração, com o selo Reaberta, a resposta anterior e o motivo.",
        alvo=".pergunta-cartao:has-text('Reaberta')",
    )
    bruno.goto(f"{eb}/questionamento?aba=anteriores")
    a.foto(
        bruno,
        "rodadas-anteriores",
        "Rodadas anteriores com a resposta vigente, quem respondeu, quando e o link alterar.",
    )

    a.secao = "Layout, tema e celular"
    escuro = a.entrar(nav, "carla", tema="dark")
    escuro.goto(f"{base}/projetos")
    a.foto(escuro, "painel-escuro", "Painel no tema escuro.")
    escuro.goto(conversa)
    a.foto(escuro, "conversa-escuro", "Conversa encerrada no tema escuro.")
    escuro.context.close()
    cel = a.entrar(nav, "ana", celular=True)
    cel.goto(f"{base}/projetos")
    a.foto(cel, "painel-celular", "Painel no celular, a 390 px.")
    cel.goto(raiz)
    cel.click("[data-gaveta]")
    cel.wait_for_timeout(400)
    a.foto(cel, "gaveta-celular", "Gaveta de navegação aberta no celular.")
    cel.goto(f"{raiz}/requisitos")
    a.foto(cel, "requisitos-celular", "Requisitos no celular: a tabela vira cartões.")
    cel.context.close()

    a.secao = "Definir as verdades do projeto"
    ana.goto(raiz)
    ana.locator("#nova-fundacao").evaluate("d => { d.open = true; }")
    ana.fill("#nova-fundacao [name='entrevistados-1-nome']", "Ana Souza")
    ana.fill("#nova-fundacao [name='entrevistados-1-cargo']", "Gerente de produto PJ")
    ana.fill("#nova-fundacao [name='entrevistados-1-area']", "Crédito PJ")
    a.foto(
        ana,
        "nova-fundacao",
        "Cartão Verdades do projeto com o formulário da entrevista de fundação aberto.",
        alvo="#verdades",
    )
    enviar(ana, "#nova-fundacao button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-\d{4}$"))
    fundacao = ana.url
    conversar_ate_a_proposta(
        s,
        a,
        ana,
        intencao="Quero registrar as regras que valem para o projeto inteiro de capital de giro.",
        rodadas=FUNDACAO_DO_PROJETO,
        nome="fundacao-conversa",
        descricao="Conversa de fundação na rodada 2, com a recomendação em cada pergunta e os 9 temas do roteiro.",
        proposta="#verdades",
    )
    a.foto(
        ana,
        "verdades-propostas",
        "Verdades propostas, cada uma com o trecho da transcrição que a sustenta.",
        alvo="#verdades",
    )
    carla.goto(fundacao)
    a.foto(
        carla,
        "verdades-aceitar",
        "Entrevista de fundação vista pela aprovadora, com o passo Aceitar as verdades.",
    )
    enviar(carla, "form[action$='/verdades/aceitar'] button[type=submit]")
    carla.get_by_role("heading", name="Verdades aceitas").wait_for()
    a.foto(
        carla,
        "verdades-aceitas",
        "Verdades aceitas, cada uma com o id VRD-NNNN, e o estado do envio ao remoto.",
        alvo="#verdades",
    )

    a.secao = "Criar uma skill do projeto"
    ana.goto(raiz)
    ana.locator("#nova-skill").evaluate("d => { d.open = true; }")
    ana.fill("#ns-nome", "Garantias")
    ana.fill("#ns-entrevistado", "Ana Souza")
    a.foto(
        ana,
        "nova-skill",
        "Cartão Skills do projeto com o formulário Criar uma skill por entrevista aberto.",
        alvo="#skills",
    )
    enviar(ana, "#nova-skill button[type=submit]")
    ana.wait_for_url(re.compile(r".*/entrevistas/ENT-\d{4}$"))
    skill = ana.url
    conversar_ate_a_proposta(
        s,
        a,
        ana,
        intencao="Quero ensinar como a garantia do capital de giro funciona.",
        rodadas=SKILL_DE_GARANTIAS,
        nome="skill-conversa",
        descricao="Conversa da skill na rodada 2, com a recomendação em cada pergunta e os 7 temas do roteiro.",
        proposta="#skill",
    )
    a.foto(
        ana,
        "skill-proposta",
        "Skill proposta, com os itens por seção e o trecho da transcrição de cada um.",
        alvo="#skill",
    )
    carla.goto(skill)
    a.foto(
        carla,
        "skill-aceitar",
        "Entrevista da skill vista pela aprovadora, com o passo Aceitar a skill.",
    )
    enviar(carla, "form[action$='/skill/aceitar'] button[type=submit]")
    carla.get_by_role("heading", name="Skill aceita").wait_for()
    a.foto(
        carla,
        "skill-aceita",
        "Skill aceita, na versão 1.0.0, com o estado do envio ao remoto.",
        alvo="#skill",
    )
    ana.goto(raiz)
    a.foto(
        ana,
        "projeto-verdades-e-skill",
        "Visão geral do projeto com as verdades vigentes e a skill aceita, com o botão Mudar.",
        alvo="#verdades",
    )

    a.secao = "Escolher as skills de uma entrevista"
    ana.locator("#nova-conversa").evaluate("d => { d.open = true; }")
    ana.fill("#nc-intencao", "Quero que a empresa troque a garantia do capital de giro pelo app.")
    ana.check("#nc-skill-garantias")
    a.foto(
        ana,
        "escolher-skills",
        "Skills do entrevistador com o perfil Bancário e a skill Garantias, do projeto, marcados.",
        alvo="#nova-conversa",
    )
    enviar(ana, "form[action$='/conversas'] button[type=submit]")
    ana.wait_for_selector("form[action$='/conversa/enquadramento']", timeout=TEMPO_TAREFA_MS)
    with entrevistador_em_rodadas(s, TROCA_DE_GARANTIA):
        enviar(ana, "form[action$='/conversa/enquadramento'] button[type=submit]")
        esperar_pergunta(ana, TROCA_DE_GARANTIA[0])
        falar(ana, TROCA_DE_GARANTIA[0].fala)
        esperar_pergunta(ana, TROCA_DE_GARANTIA[1])
    conversa_com_skill = ana.url.split("#")[0]

    a.secao = "Layout, tema e celular"
    ana.goto(raiz)
    ana.click("[data-exibir]")
    a.foto(ana, "menu-exibir", "Menu Exibir aberto, com a escolha do layout e do tema.")
    ana_tui = a.entrar(nav, "ana", layout="tui")
    ana_tui.goto(raiz)
    a.foto(ana_tui, "projeto-tui", "Visão geral do projeto no layout TUI, com as teclas F na barra de baixo.")
    ana_tui.goto(conversa_com_skill)
    a.foto(
        ana_tui,
        "conversa-tui",
        "Conversa no layout TUI, com a régua de etapas no topo e a rodada com recomendação.",
    )
    ana_tui.context.close()
    bruno_tui = a.entrar(nav, "bruno", layout="tui")
    bruno_tui.goto(f"{base}/projetos/{s.ids['projeto']}/entrevistas/{s.ids['entrevista']}/questionamento")
    a.foto(
        bruno_tui,
        "questionamento-tui",
        "Questionamento no layout TUI, com a régua de etapas e o andamento das perguntas.",
    )
    bruno_tui.context.close()

    a.secao = "Configurar o modelo de linguagem"
    est.llm_fixo = False
    admin.goto(f"{base}/projetos")
    exigir_tela(
        admin.locator("#setup-llm").count(), "o Painel não mostrou o cartão Conecte o modelo de linguagem"
    )
    a.foto(
        admin,
        "conectar-modelo",
        "Painel sem provedor escolhido, com o cartão Conecte o modelo de linguagem no topo.",
    )
    est.llm_fixo = True

    abertos = [r for r in ws.listar_requisitos() if r.status is StatusRequisito.RASCUNHO]
    print(f"  requisitos em rascunho no projeto do tutorial: {len(abertos)}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Captura as imagens do manual no app real, com o LLM fake e o Edge headless, e reescreve o INDICE.md "
            "da pasta de saída."
        )
    )
    ap.add_argument(
        "--saida",
        type=Path,
        default=RAIZ / "docs" / "manual" / "img",
        help="pasta das imagens (padrão: docs/manual/img); os PNG numerados dela são apagados antes da captura",
    )
    args = ap.parse_args()
    saida: Path = args.saida
    saida.mkdir(parents=True, exist_ok=True)
    for velho in saida.glob("[0-9][0-9]*-*.png"):
        velho.unlink()
    with servidor() as s, edge(args=EDGE_EM_PORTUGUES) as nav:
        album = Album(saida, s.base)
        percurso(s, nav, album)
    (saida / "INDICE.md").write_text(album.indice(), encoding="utf-8", newline="\n")
    print(f"{len(album.fotos)} imagens em {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
