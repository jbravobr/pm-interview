"""Geradores determinísticos (por semente) de diagramas válidos para os testes de propriedade e visuais.

BPMN: monta um DAG em ordem (inícios, nós do meio, fins) em que todo nó do meio tem predecessor anterior e sucessor
posterior, então tudo é alcançável a partir de um início e tudo chega a um fim. Depois acrescenta arestas de
retorno (ciclos, inclusive laço no próprio nó), fluxos paralelos repetidos, condições longas e textos hostis.

Sequência, workflow e jornada: no tamanho que o LLM produz em entrevista real (15 a 40 mensagens com blocos
aninhados, 10 a 20 estados, 5 a 8 etapas), com textos longos e hostis à sintaxe do Mermaid.
"""

from __future__ import annotations

import random

from estudio.domain.models import (
    Bloco,
    DiagramaSequencia,
    Estado,
    EtapaJornada,
    FluxoBPMN,
    Jornada,
    Lane,
    Mensagem,
    NoBPMN,
    Participante,
    Passo,
    PassoJornada,
    ProcessoBPMN,
    Segmento,
    TipoNoBPMN,
    Transicao,
    Workflow,
)

T = TipoNoBPMN
# Um losango de 50px comporta 3 portas por lateral a 10px quando também tem saída de retorno pela base;
# o caso acima da capacidade tem teste próprio, que exige o aviso do verificador.
GRAU_MAXIMO = 3
RETORNOS_MAXIMOS = 2
NOMES_LANE = [
    "Cliente PF",
    "Gerente PJ",
    "Sistema de crédito",
    "Prevenção à lavagem de dinheiro e financiamento do terrorismo (PLD/FT)",
    "Backoffice",
    "Comitê",
]
NOMES = [
    "Analisar",
    "Validar documentos",
    "Consultar SCR do Bacen e bureaus de crédito",
    "Registrar a contestação da compra no aplicativo com anexos e comprovantes de pagamento do cliente",
    "Aprovar <limite> & \"taxa\" 'especial'",
    "Enviar",
    "Calcular rating, limite pré-aprovado e prazo máximo da operação",
]
CONDICOES = [
    "Sim",
    "Não",
    "Valor acima de R$ 500 mil e cliente com restrição no SCR nos últimos 12 meses",
    "Documentação incompleta",
    '<ok> & "aprovado"',
    "Aprovado pelo comitê",
    "x",
]
TAREFAS = [T.TAREFA_USUARIO, T.TAREFA_SERVICO, T.TAREFA_MANUAL]
EVENTOS = [T.EVENTO_TEMPO, T.EVENTO_MENSAGEM]


def gerar_processo(semente: int) -> ProcessoBPMN:
    r = random.Random(semente)
    lanes = [Lane(id=f"l{k}", nome=r.choice(NOMES_LANE)) for k in range(r.randint(1, 5))]
    total = r.randint(4, 25)
    n_inicios = 1 if r.random() < 0.85 else 2
    n_fins = min(r.randint(1, 3), total - n_inicios - 1)
    n_meio = total - n_inicios - n_fins
    inicios = [f"s{k}" for k in range(n_inicios)]
    meio = [f"n{k}" for k in range(n_meio)]
    fins = [f"e{k}" for k in range(n_fins)]

    ordem = inicios + meio + fins
    entrada = dict.fromkeys(ordem, 0)
    saida = dict.fromkeys(ordem, 0)
    saida_retorno = dict.fromkeys(ordem, 0)
    arestas: list[tuple[str, str]] = []
    retornos: list[tuple[str, str]] = []

    def livre(o: str, d: str) -> bool:
        return saida[o] < GRAU_MAXIMO and entrada[d] < GRAU_MAXIMO

    def ligar(o: str, d: str, lista: list[tuple[str, str]]) -> None:
        lista.append((o, d))
        entrada[d] += 1
        if lista is retornos:
            saida_retorno[o] += 1
        else:
            saida[o] += 1

    def obrigatoria(origens: list[str], destinos: list[str]) -> None:
        pares = [(o, d) for o in origens for d in destinos if livre(o, d)] or [
            (o, d) for o in origens for d in destinos
        ]
        ligar(*r.choice(pares), arestas)

    for k, m in enumerate(meio):
        anteriores = [a for a in inicios + meio[:k] if saida[a] < GRAU_MAXIMO] or inicios + meio[:k]
        for origem in r.sample(anteriores, k=min(len(anteriores), 1 if r.random() < 0.75 else 2)):
            if entrada[m] < GRAU_MAXIMO:
                ligar(origem, m, arestas)
    for s in inicios:
        if not saida[s]:
            obrigatoria([s], meio)
    for k, m in enumerate(meio):
        if not saida[m]:
            obrigatoria([m], meio[k + 1 :] + fins)
    for e in fins:
        if not entrada[e]:
            obrigatoria(meio, [e])
    for _ in range(r.randint(0, total // 3)):
        a, b = sorted(r.sample(range(len(ordem)), 2))
        if ordem[a] not in fins and ordem[b] not in inicios and livre(ordem[a], ordem[b]):
            ligar(ordem[a], ordem[b], arestas)
    if r.random() < 0.1:
        o, d = r.choice(arestas)  # fluxo paralelo repetido entre o mesmo par
        if livre(o, d):
            ligar(o, d, arestas)
    if r.random() < 0.45:
        for _ in range(r.randint(1, 3)):
            i, j = sorted(r.choices(range(n_meio), k=2))
            if saida_retorno[meio[j]] < RETORNOS_MAXIMOS and entrada[meio[i]] < GRAU_MAXIMO:
                ligar(meio[j], meio[i], retornos)
    saida = {n: saida[n] + saida_retorno[n] for n in ordem}

    def tipo(n: str) -> TipoNoBPMN:
        if n in inicios:
            return T.INICIO
        if n in fins:
            return T.FIM
        if (entrada[n] > 1 or saida[n] > 1) and r.random() < 0.6:
            return r.choice([T.GATEWAY_EXCLUSIVO, T.GATEWAY_PARALELO])
        return r.choice(EVENTOS) if r.random() < 0.15 else r.choice(TAREFAS)

    nos = [
        NoBPMN(
            id=n,
            tipo=tipo(n),
            nome=r.choice(NOMES),
            lane=r.choice(lanes).id,
            descricao=r.choice(["", "Descrição <com> & marcação"]),
        )
        for n in ordem
    ]
    tipos = {n.id: n.tipo for n in nos}

    def condicao(origem: str, retorno: bool) -> str | None:
        chance = 0.5 if retorno else {T.GATEWAY_EXCLUSIVO: 0.85}.get(tipos[origem], 0.12)
        return r.choice(CONDICOES) if r.random() < chance else None

    fluxos = [
        FluxoBPMN(id=f"f{k}", origem=o, destino=d, condicao=condicao(o, (o, d) in retornos))
        for k, (o, d) in enumerate(arestas + retornos)
    ]
    return ProcessoBPMN(
        id=f"PRC-{semente % 10000:04d}",
        titulo=f"Processo aleatório {semente}",
        objetivo="Gerado para teste de propriedade.",
        segmento=Segmento.AMBOS,
        produto="Teste",
        lanes=lanes,
        nos=nos,
        fluxos=fluxos,
    )


# ---------------------------------------------------------------- Mermaid

# Texto que um LLM escreve em português bancário, misturado a palavras e símbolos da gramática do Mermaid.
FRASES = [
    "Valida CPF",
    "ok",
    "end",
    "alt",
    "else",
    "loop",
    "participant",
    "note right of x",
    "state [*] --> fim",
    "section title",
    "%% comentário",
    "Consulta #SCR; devolve \"score\" e 'rating'",
    "Débito às 23h59 — ação crítica: confirmação obrigatória",
    "{chave}: valor, outro: [colchete] `crase` & a < b > c | d",
    "Consulta o SCR do Bacen, bureaus de crédito, listas restritivas e PEP antes de liberar a proposta",
    "Envia notificação push, e-mail e SMS ao cliente com o protocolo e o prazo de resposta da contestação",
    "Registra a contestação da compra com anexos, comprovantes de pagamento e boletim de ocorrência",
    "Reprocessa",
    "Aprovação automática até R$ 50 mil para cliente com rating A ou B e sem restrição nos últimos 12 meses",
    "Solicitação de documentos societários (contrato social, ata de eleição, procuração)",
]
NOMES_PARTICIPANTE = [
    "Cliente PJ",
    "Gerente de relacionamento",
    "App Empresas",
    "Onboarding PJ",
    'Motor de crédito; regras "v2"',
    "Prevenção à lavagem de dinheiro (PLD/FT)",
    "Bureau externo",
    "Core bancário",
    "Base de clientes",
    "end",
]
TIPOS_PARTICIPANTE = ["ator", "sistema", "externo", "banco_dados"]
NOMES_ESTADO = [
    "Rascunho",
    "Em análise de crédito",
    "Aguardando documentos do cliente",
    "Pendente de aprovação do comitê de crédito regional",
    "Aprovada",
    "Reprovada; arquivada",
    "end",
    "Formalização #contrato",
    'Liberada "crédito em conta"',
    "Cancelada pelo cliente",
    "Suspensa por suspeita de fraude (PLD)",
    "Em reanálise",
]
ATORES = ["Cliente", "Gerente", "Sistema", "Comitê, PJ", "end", "Analista de crédito sênior"]
CANAIS = ["app", "agência", "internet banking", "gerente", "central"]


def _frase(r: random.Random) -> str:
    return r.choice(FRASES)


def gerar_sequencia(semente: int) -> DiagramaSequencia:
    """15 a 40 mensagens entre 3 e 8 participantes, com alt (e senão), opt, loop e par aninhados até 3 níveis."""
    r = random.Random(semente)
    participantes = [
        Participante(
            id=f"P{k}",
            nome=r.choice(NOMES_PARTICIPANTE),
            tipo="ator" if k == 0 else r.choice(TIPOS_PARTICIPANTE),  # type: ignore[arg-type]
        )
        for k in range(r.randint(3, 8))
    ]
    ids = [p.id for p in participantes]
    restantes = r.randint(15, 40)

    def mensagem() -> Mensagem:
        nonlocal restantes
        restantes -= 1
        de = r.choice(ids)
        para = de if r.random() < 0.05 else r.choice([i for i in ids if i != de])
        tipo = r.choice(["sincrona", "sincrona", "assincrona", "retorno"])
        descricao = r.choice(["", _frase(r)])
        return Mensagem(de=de, para=para, texto=_frase(r), tipo=tipo, descricao=descricao)  # type: ignore[arg-type]

    def passos(nivel: int, maximo: int) -> list[Passo]:
        lista: list[Passo] = []
        while restantes > 0 and len(lista) < maximo:
            if nivel < 3 and restantes > 2 and r.random() < 0.25:
                tipo = r.choice(["alt", "opt", "loop", "par"])
                corpo = passos(nivel + 1, r.randint(1, 4)) or [mensagem()]
                senao = None
                condicao_senao = None
                if tipo == "alt" and r.random() < 0.6:
                    senao = passos(nivel + 1, r.randint(1, 3)) or [mensagem()]
                    condicao_senao = r.choice([None, _frase(r)])
                if tipo == "par" and len(corpo) < 2:
                    corpo.append(mensagem())
                bloco = Bloco(
                    tipo=tipo,  # type: ignore[arg-type]
                    condicao=_frase(r),
                    passos=corpo,
                    senao=senao,
                    condicao_senao=condicao_senao,
                )
                lista.append(bloco)
            else:
                lista.append(mensagem())
        return lista

    return DiagramaSequencia(
        id=f"SEQ-{semente % 10000:04d}",
        titulo=f"Sequência aleatória {semente}",
        objetivo="Gerada para teste visual.",
        participantes=participantes,
        passos=passos(0, 1000),
    )


def gerar_workflow(semente: int) -> Workflow:
    """10 a 20 estados alcançáveis do inicial, com transições de avanço, retorno, laço e paralelas."""
    r = random.Random(semente)
    n = r.randint(10, 20)
    finais = r.randint(1, 3)
    estados = [
        Estado(
            id=f"E{k}",
            nome=r.choice(NOMES_ESTADO),
            descricao=_frase(r) if r.random() < 0.6 else "",
            inicial=k == 0,
            final=k >= n - finais,
        )
        for k in range(n)
    ]

    def transicao(origem: int, destino: int) -> Transicao:
        return Transicao(
            origem=f"E{origem}",
            destino=f"E{destino}",
            evento=_frase(r),
            guarda=_frase(r) if r.random() < 0.4 else None,
            ator=r.choice(ATORES) if r.random() < 0.5 else None,
        )

    transicoes = [transicao(r.randrange(k), k) for k in range(1, n)]
    for _ in range(r.randint(n // 3, n)):
        a, b = sorted(r.sample(range(n - finais), 2))
        transicoes.append(transicao(a, b) if r.random() < 0.7 else transicao(b, a))
    if r.random() < 0.5:
        k = r.randrange(1, n - finais)
        transicoes.append(transicao(k, k))
    if r.random() < 0.3:
        transicoes.append(r.choice(transicoes).model_copy(update={"evento": _frase(r)}))
    return Workflow(
        id=f"WFL-{semente % 10000:04d}",
        titulo=f"Workflow aleatório {semente}",
        entidade="Proposta de crédito",
        objetivo="Gerado para teste visual.",
        estados=estados,
        transicoes=transicoes,
    )


def gerar_jornada(semente: int) -> Jornada:
    """5 a 8 etapas de 1 a 4 passos, com ações longas e hostis e notas de 1 a 5."""
    r = random.Random(semente)
    etapas = [
        EtapaJornada(
            nome=_frase(r),
            passos=[
                PassoJornada(
                    acao=_frase(r),
                    ator=r.choice(ATORES),
                    canal=r.choice(CANAIS),
                    satisfacao=r.randint(1, 5),
                    dor=r.choice([None, _frase(r)]),
                    oportunidade=r.choice([None, _frase(r)]),
                )
                for _ in range(r.randint(1, 4))
            ],
        )
        for _ in range(r.randint(5, 8))
    ]
    return Jornada(
        id=f"JOR-{semente % 10000:04d}",
        titulo=_frase(r),
        persona="Cliente PJ de varejo",
        segmento=Segmento.PJ,
        objetivo="Gerada para teste visual.",
        etapas=etapas,
    )
