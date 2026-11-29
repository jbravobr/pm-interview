"""Gerador determinístico de processos BPMN válidos para os testes de propriedade.

Monta um DAG em ordem (inícios, nós do meio, fins) em que todo nó do meio tem predecessor anterior e sucessor
posterior, então tudo é alcançável a partir de um início e tudo chega a um fim. Depois acrescenta arestas de
retorno (ciclos, inclusive laço no próprio nó), fluxos paralelos repetidos, condições longas e textos hostis.
"""

from __future__ import annotations

import random

from estudio.domain.models import FluxoBPMN, Lane, NoBPMN, ProcessoBPMN, Segmento, TipoNoBPMN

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
