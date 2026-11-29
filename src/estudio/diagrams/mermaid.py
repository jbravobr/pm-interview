"""Notação Mermaid (sequência, workflow e jornada) com escape robusto e explicação de mesma numeração.

Escape: todo texto vindo do modelo passa por `texto`, que junta tudo numa linha, remove caracteres de controle e
troca por entidade Mermaid (`#59;` etc.) cada caractere que a gramática usa como separador ou marcador. O
Mermaid converte as entidades antes de interpretar o texto, então nenhuma palavra ou símbolo do LLM vira
sintaxe. Os ids viram aliases com prefixo (`p_`, `s_`), o que neutraliza palavras reservadas como `end`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from dataclasses import dataclass

from estudio.diagrams._texto import encurtar, limpar, md, quebrar
from estudio.domain.models import (
    Bloco,
    DiagramaSequencia,
    Jornada,
    Mensagem,
    Participante,
    Passo,
    Transicao,
    Workflow,
)

__all__ = [
    "explicar_jornada",
    "explicar_sequencia",
    "explicar_workflow",
    "jornada",
    "sequencia",
    "texto",
    "validar_jornada",
    "validar_sequencia",
    "validar_workflow",
    "workflow",
]

_RESERVADOS = "#;:<>\"'%{}[]|`&\\,"
_ENTIDADES = str.maketrans({c: f"#{ord(c)};" for c in _RESERVADOS})


def texto(valor: str, padrao: str = "—") -> str:
    """Texto do modelo pronto para qualquer posição de texto livre do Mermaid."""
    limpo = limpar(valor)
    return limpo.translate(_ENTIDADES) if limpo else padrao


def _linhas(linhas: list[str]) -> str:
    return "\n".join(linhas) + "\n"


def _requisitos(ids: list[str]) -> list[str]:
    return [
        "",
        "### Requisitos relacionados",
        "",
        *([f"- {r}" for r in ids] or ["Nenhum requisito vinculado."]),
    ]


# ---------------------------------------------------------------- sequência

_DECLARACAO = {
    "ator": "actor",
    "sistema": "participant",
    "externo": "participant",
    "banco_dados": "participant",
}
_TIPO_PARTICIPANTE = {
    "ator": "Pessoa",
    "sistema": "Sistema interno",
    "externo": "Sistema externo",
    "banco_dados": "Banco de dados",
}
_SETA = {"sincrona": "->>", "assincrona": "-)", "retorno": "-->>"}
_TIPO_MENSAGEM = {"sincrona": "Síncrona", "assincrona": "Assíncrona", "retorno": "Retorno"}
_BLOCO = {"alt": "se", "opt": "opcional", "loop": "repete", "par": "em paralelo"}


def _participante(pid: str) -> str:
    return f"p_{pid}"


# Toda mensagem leva `wrap:`. Sem ele, o Mermaid 12 só alarga o espaço entre participantes vizinhos: o texto de
# uma mensagem entre não vizinhos passa da seta, sai cortado na borda do SVG e alarga o título do bloco que a
# contém até ele cobrir o rótulo "alt"/"loop". Com ele, o texto quebra na largura da própria seta (no mínimo a
# de uma caixa de participante) e o diagrama fica com cerca de metade da largura.
_QUEBRA = "wrap:"


@dataclass(frozen=True)
class _Linha:
    """Uma linha do `sequenceDiagram`. Mensagens carregam o contexto de bloco para a explicação."""

    nivel: int
    codigo: str
    mensagem: Mensagem | None = None
    contexto: str = ""


def _percorrer(passos: list[Passo], nivel: int, contexto: str) -> Iterator[_Linha]:
    """Fonte única da ordem das mensagens: o `autonumber` e a explicação contam a mesma sequência."""
    for passo in passos:
        if isinstance(passo, Mensagem):
            seta = _SETA[passo.tipo]
            codigo = (
                f"{_participante(passo.de)}{seta}{_participante(passo.para)}: {_QUEBRA}{texto(passo.texto)}"
            )
            yield _Linha(nivel, codigo, passo, contexto)
        else:
            yield from _bloco(passo, nivel, contexto)


def _bloco(b: Bloco, nivel: int, contexto: str) -> Iterator[_Linha]:
    def ramo(rotulo: str) -> str:
        return f"{contexto} › {rotulo}" if contexto else rotulo

    condicao = limpar(b.condicao)
    if b.tipo == "par":
        for k, passo in enumerate(b.passos):
            yield _Linha(nivel, f"par {texto(b.condicao)}" if k == 0 else "and em paralelo")
            yield from _percorrer([passo], nivel + 1, ramo(f"em paralelo: {condicao}"))
        if not b.passos:
            yield _Linha(nivel, f"par {texto(b.condicao)}")
    else:
        yield _Linha(nivel, f"{b.tipo} {texto(b.condicao)}")
        yield from _percorrer(b.passos, nivel + 1, ramo(f"{_BLOCO[b.tipo]}: {condicao}"))
        if b.senao is not None:
            senao = limpar(b.condicao_senao or "")
            yield _Linha(nivel, f"else {texto(senao, 'senão')}")
            yield from _percorrer(b.senao, nivel + 1, ramo(f"senão: {senao}" if senao else "senão"))
    yield _Linha(nivel, "end")


def _blocos(passos: list[Passo]) -> Iterator[Bloco]:
    for passo in passos:
        if isinstance(passo, Bloco):
            yield passo
            yield from _blocos(passo.passos + (passo.senao or []))


def _mensagens(passos: list[Passo]) -> Iterator[Mensagem]:
    for passo in passos:
        if isinstance(passo, Mensagem):
            yield passo
        else:
            yield from _mensagens(passo.passos + (passo.senao or []))


def validar_sequencia(d: DiagramaSequencia) -> list[str]:
    ids = [p.id for p in d.participantes]
    erros = [f"participante duplicado: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for m in _mensagens(d.passos):
        erros += [
            f"mensagem '{limpar(m.texto)}': participante {p} não existe"
            for p in (m.de, m.para)
            if p not in ids
        ]
    for b in _blocos(d.passos):
        if b.tipo != "alt" and (b.senao is not None or b.condicao_senao):
            erros.append(f"bloco {b.tipo} '{limpar(b.condicao)}' tem senão, que só vale para alt")
        if b.condicao_senao and b.senao is None:
            erros.append(f"bloco alt '{limpar(b.condicao)}' tem condicao_senao sem passos de senão")
    return erros


# A linha de vida passa por cima dos rótulos que atravessam outros participantes. O halo branco em volta
# do texto (pintado antes do preenchimento) a esconde só ali, sem mover nada no layout. O tema do Mermaid
# zera o stroke também no `tspan` filho, por isso o seletor repete cada classe com `tspan`. O seletor `>`
# não serve: o Mermaid descarta a diretiva que contém `<` ou `>`.
_HALO = "paint-order: stroke; stroke: #fff; stroke-width: 4px; stroke-linejoin: round;"
_ROTULOS = ", ".join(f".{c}, .{c} tspan" for c in ("messageText", "labelText", "loopText", "noteText"))
_SEQUENCIA_INIT = '%%{init: {"themeCSS": "' + _ROTULOS + " { " + _HALO + ' }"}}%%'


def _ordem_participantes(d: DiagramaSequencia) -> list[Participante]:
    """Pessoas primeiro, depois cada participante na ordem em que aparece nas mensagens.

    Quem conversa em seguida fica lado a lado, o que encurta as setas e reduz cruzamentos de linha de vida.
    """
    aparicao: dict[str, int] = {}
    for m in _mensagens(d.passos):
        for pid in (m.de, m.para):
            aparicao.setdefault(pid, len(aparicao))
    return sorted(d.participantes, key=lambda p: (p.tipo != "ator", aparicao.get(p.id, len(aparicao))))


# Sequência grande vem em partes. Com 12 mensagens, uma parte mede de 1,3 a 1,9 mil px de altura no tamanho
# natural (77 a 139 px por mensagem com `wrap:`, medido na bateria visual): os nomes dos participantes, no topo e
# na base, nunca ficam a mais de uma tela. Cada parte declara só quem conversa nela, o que também a estreita.
# Bloco não se parte: um bloco de topo maior que o limite fica sozinho numa parte maior.
MENSAGENS_POR_PARTE = 12
# Cada parte é um diagrama completo, aberto por esta linha de comentário; o diagrama.js desenha uma por SVG.
_PARTE = "%% Parte {k} de {n}"


def _contar(passos: list[Passo]) -> int:
    return sum(1 for _ in _mensagens(passos))


def _encher(passos: list[Passo], alvo: int) -> list[list[Passo]]:
    partes: list[list[Passo]] = [[]]
    for passo in passos:
        if partes[-1] and _contar(partes[-1]) + _contar([passo]) > alvo:
            partes.append([])
        partes[-1].append(passo)
    return partes


def _partes(passos: list[Passo]) -> list[list[Passo]]:
    """Passos de topo em partes de tamanho parecido, no menor número de partes de até 12 mensagens."""
    total = _contar(passos)
    quantas = max(1, math.ceil(total / MENSAGENS_POR_PARTE))
    teto = max(MENSAGENS_POR_PARTE, *(_contar([p]) for p in passos))
    alvo = math.ceil(total / quantas)
    while len(partes := _encher(passos, alvo)) > quantas and alvo < teto:
        alvo += 1
    return partes


def sequencia(d: DiagramaSequencia) -> str:
    ordem = _ordem_participantes(d)
    partes = _partes(d.passos)
    nunca = {p.id for p in ordem} - {pid for m in _mensagens(d.passos) for pid in (m.de, m.para)}
    linhas: list[str] = []
    inicio = 1
    for k, passos in enumerate(partes, start=1):
        if len(partes) > 1:
            linhas.append(_PARTE.format(k=k, n=len(partes)))
        linhas += [
            _SEQUENCIA_INIT,
            "sequenceDiagram",
            "    autonumber" + (f" {inicio}" if inicio > 1 else ""),
        ]
        usados = {pid for m in _mensagens(passos) for pid in (m.de, m.para)} | (nunca if k == 1 else set())
        linhas += [
            f"    {_DECLARACAO[p.tipo]} {_participante(p.id)} as {texto(p.nome, p.id)}"
            for p in ordem
            if p.id in usados
        ]
        linhas += ["    " * linha.nivel + linha.codigo for linha in _percorrer(passos, 1, "")]
        inicio += _contar(passos)
    return _linhas(linhas)


def explicar_sequencia(d: DiagramaSequencia) -> str:
    nomes = {p.id: p.nome for p in d.participantes}
    linhas = [
        f"**Objetivo:** {md(d.objetivo)}",
        "",
        "### Participantes",
        "",
        "Da esquerda para a direita, na ordem do diagrama.",
        "",
        "| Participante | Tipo |",
        "|---|---|",
    ]
    linhas += [f"| {md(p.nome)} | {_TIPO_PARTICIPANTE[p.tipo]} |" for p in _ordem_participantes(d)]
    linhas += [
        "",
        "### Mensagens",
        "",
        "Os números são os mesmos do diagrama (`autonumber`).",
    ]
    partes = _partes(d.passos)
    if len(partes) > 1:
        linhas += [
            "",
            (
                f"O diagrama vem em {len(partes)} partes, uma abaixo da outra, cada uma com até "
                f"{MENSAGENS_POR_PARTE} mensagens (um bloco não se divide). A numeração continua de uma parte "
                "para a outra, e cada parte mostra só os participantes que conversam nela."
            ),
        ]
    numero = 0
    for k, passos in enumerate(partes, start=1):
        mensagens = [
            (linha.mensagem, linha.contexto) for linha in _percorrer(passos, 1, "") if linha.mensagem
        ]
        if len(partes) > 1:
            linhas += [
                "",
                f"#### Parte {k} de {len(partes)}: mensagens {numero + 1} a {numero + len(mensagens)}",
            ]
        linhas += [
            "",
            "| Nº | De | Para | Mensagem | Tipo | Quando | Detalhe |",
            "|---:|---|---|---|---|---|---|",
        ]
        for m, contexto in mensagens:
            numero += 1
            linhas.append(
                f"| {numero} | {md(nomes.get(m.de, m.de))} | {md(nomes.get(m.para, m.para))} | {md(m.texto)} | "
                f"{_TIPO_MENSAGEM[m.tipo]} | {md(contexto) or 'sempre'} | {md(m.descricao) or '—'} |"
            )
    return _linhas(linhas + _requisitos(d.requisitos))


# ---------------------------------------------------------------- workflow


def _estado(eid: str) -> str:
    return f"s_{eid}"


def _rotulo_transicao(numero: int, t: Transicao) -> str:
    rotulo = f"{numero}. {texto(t.evento)}"
    if t.guarda and limpar(t.guarda):
        rotulo += f" #91;{texto(t.guarda)}#93;"
    if t.ator and limpar(t.ator):
        rotulo += f" / {texto(t.ator)}"
    return rotulo


def validar_workflow(w: Workflow) -> list[str]:
    ids = [e.id for e in w.estados]
    erros = [f"estado duplicado: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if not any(e.inicial for e in w.estados):
        erros.append("workflow sem estado inicial")
    for k, t in enumerate(w.transicoes, start=1):
        erros += [f"transição {k}: estado {e} não existe" for e in (t.origem, t.destino) if e not in ids]
    return erros


def workflow(w: Workflow) -> str:
    linhas = ["stateDiagram-v2"]
    linhas += [f'    state "{texto(e.nome, e.id)}" as {_estado(e.id)}' for e in w.estados]
    linhas += [f"    [*] --> {_estado(e.id)}" for e in w.estados if e.inicial]
    linhas += [
        f"    {_estado(t.origem)} --> {_estado(t.destino)} : {_rotulo_transicao(k, t)}"
        for k, t in enumerate(w.transicoes, start=1)
    ]
    linhas += [f"    {_estado(e.id)} --> [*]" for e in w.estados if e.final]
    linhas += [
        f"    note right of {_estado(e.id)} : {texto(e.descricao)}" for e in w.estados if limpar(e.descricao)
    ]
    return _linhas(linhas)


def explicar_workflow(w: Workflow) -> str:
    nomes = {e.id: e.nome for e in w.estados}
    linhas = [
        f"**Entidade:** {md(w.entidade)}",
        "",
        f"**Objetivo:** {md(w.objetivo)}",
        "",
        "### Estados",
        "",
        "| Estado | Papel | Descrição |",
        "|---|---|---|",
    ]
    for e in w.estados:
        papel = (
            " e ".join(p for p, ativo in (("inicial", e.inicial), ("final", e.final)) if ativo)
            or "intermediário"
        )
        linhas.append(f"| {md(e.nome)} | {papel} | {md(e.descricao) or '—'} |")
    linhas += [
        "",
        "### Transições",
        "",
        "Os números são os mesmos das setas do diagrama.",
        "",
        "| Nº | De | Para | Evento | Condição | Quem dispara |",
        "|---:|---|---|---|---|---|",
    ]
    for k, t in enumerate(w.transicoes, start=1):
        linhas.append(
            f"| {k} | {md(nomes.get(t.origem, t.origem))} | {md(nomes.get(t.destino, t.destino))} | "
            f"{md(t.evento)} | {md(t.guarda or '') or '—'} | {md(t.ator or '') or '—'} |"
        )
    return _linhas(linhas + _requisitos(w.requisitos))


# ---------------------------------------------------------------- jornada


def validar_jornada(j: Jornada) -> list[str]:
    """O contrato já garante etapas e passos não vazios e notas de 1 a 5."""
    return []


# O journey do Mermaid usa caixas de tamanho fixo (padrão 150x50) e não quebra além delas. Medido no
# mermaid 12.4: o eixo fica em y = 4 x altura + 33 e as carinhas de satisfação ocupam y de 299 a 437, então a
# altura vai até 60. O rótulo HTML herda 16px do SVG (o `taskFontSize` não vale para ele): cabem 2 linhas, e 1
# em cada 4 rótulos da bateria visual saía cortado com reticências. Com 12px e altura de linha 1,25, o tamanho
# do nome da tarefa BPMN, 3 linhas ocupam 45px e nenhum rótulo é cortado.
_JORNADA_LARGURAS = (150, 180, 210, 240, 270, 300)
_JORNADA_ALTURA = 60
_JORNADA_LINHAS = 3
_JORNADA_FONTE = 14  # texto de 12px em Trebuchet ou Verdana (a mais larga), estimado como Arial de 14px
_JORNADA_RECUO = 12  # padding interno da caixa
# O rótulo da tarefa e da seção do journey não tem padding próprio: sem esta regra o texto quebra na largura
# inteira da caixa e encosta na borda. A regra aplica o recuo que a largura acima já reserva, mais 4px no topo:
# os círculos de ator (raio 7) ficam sobre a borda de cima, e o texto centrado começa 9,5px abaixo dela.
_JORNADA_CSS = (
    "foreignObject div.label { "
    f"padding: 4px {_JORNADA_RECUO // 2}px 0; font-size: 12px; line-height: 1.25; overflow-wrap: anywhere; }}"
)
_JORNADA_MARGEM_TAREFA = 50
_JORNADA_TITULO_FONTE = 30


def _largura_jornada(textos: list[str]) -> int:
    """Menor largura de caixa em que todo texto cabe em 2 linhas; o que não couber na maior é cortado."""
    for largura in _JORNADA_LARGURAS:
        if all(len(quebrar(t, largura - _JORNADA_RECUO, _JORNADA_FONTE)) <= _JORNADA_LINHAS for t in textos):
            return largura
    return _JORNADA_LARGURAS[-1]


def jornada(j: Jornada) -> str:
    passos = [(etapa, passo) for etapa in j.etapas for passo in etapa.passos]
    acoes = [f"{k}. {limpar(passo.acao) or '—'}" for k, (_, passo) in enumerate(passos, start=1)]
    largura = _largura_jornada(acoes + [limpar(etapa.nome) for etapa in j.etapas])

    def caixa(t: str) -> str:
        return texto(encurtar(t, largura - _JORNADA_RECUO, _JORNADA_FONTE, _JORNADA_LINHAS))

    largura_total = len(passos) * (largura + _JORNADA_MARGEM_TAREFA)
    configuracao = json.dumps(
        {"journey": {"width": largura, "height": _JORNADA_ALTURA}, "themeCSS": _JORNADA_CSS}
    )
    saida = [f"%%{{init: {configuracao}}}%%", "journey"]
    saida.append(f"    title {texto(encurtar(limpar(j.titulo), largura_total, _JORNADA_TITULO_FONTE, 1))}")
    numero = 0
    for etapa in j.etapas:
        saida.append(f"    section {caixa(limpar(etapa.nome))}")
        for passo in etapa.passos:
            saida.append(f"      {caixa(acoes[numero])}: {passo.satisfacao}: {texto(passo.ator)}")
            numero += 1
    return _linhas(saida)


def explicar_jornada(j: Jornada) -> str:
    linhas = [
        f"**Persona:** {md(j.persona)} · **Segmento:** {j.segmento.value}",
        "",
        f"**Objetivo:** {md(j.objetivo)}",
        "",
        "### Passo a passo",
        "",
        "Satisfação de 1 (muito ruim) a 5 (muito boa); os números são os mesmos do diagrama.",
        "",
        "| Nº | Etapa | Ação | Ator | Canal | Satisfação | Dor | Oportunidade |",
        "|---:|---|---|---|---|---:|---|---|",
    ]
    criticos: list[str] = []
    numero = 0
    for etapa in j.etapas:
        for passo in etapa.passos:
            numero += 1
            dor, oportunidade = md(passo.dor or ""), md(passo.oportunidade or "")
            linhas.append(
                f"| {numero} | {md(etapa.nome)} | {md(passo.acao)} | {md(passo.ator)} | {md(passo.canal)} | "
                f"{passo.satisfacao} | {dor or '—'} | {oportunidade or '—'} |"
            )
            if passo.satisfacao <= 2:
                criticos.append(
                    f"- Passo {numero} ({md(passo.acao)}): {dor or 'satisfação baixa sem dor registrada'}"
                )
    if criticos:
        linhas += ["", "### Pontos críticos (satisfação até 2)", "", *criticos]
    return _linhas(linhas + _requisitos(j.requisitos))
