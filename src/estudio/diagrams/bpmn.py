"""Motor BPMN: validação, numeração, layout sem sobreposição, BPMN 2.0 XML com DI e explicação.

Layout em grade
---------------
Cada lane tem uma ou mais **bandas** (sub-linhas). Cada camada do caminho mais longo vira uma **coluna**.
Entre duas colunas há um **vão** com duas zonas de trilhas verticais:

- zona de saída (à esquerda): cada nó da coluna anterior sai pela direita, anda até a sua trilha e sobe ou
  desce só até o corredor da própria banda. Os rótulos de condição ficam aqui, cada um na fenda entre a
  trilha anterior e a trilha da sua aresta, logo acima (ou abaixo) do primeiro segmento;
- zona de entrada (à direita): a aresta sai do corredor e sobe ou desce até a porta do nó de destino.

Acima e abaixo de cada banda há um **corredor** horizontal, e cada aresta tem a sua trilha nele. Uma aresta
entre bandas iguais com as células do meio vazias vira uma reta. Arestas de retorno (detectadas por DFS) saem
por baixo, descem pela zona de entrada do vão seguinte e voltam pelo **corredor do fundo**, uma trilha por
aresta. Cada região tem um único dono e cada aresta uma trilha própria, então nada se sobrepõe por
construção. `verificar_layout` confere a afirmação.
"""

from __future__ import annotations

import math
import re
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from xml.sax.saxutils import escape, quoteattr

from estudio.diagrams._texto import encurtar, largura_texto, limpar, md, medir_rotulo, quebrar
from estudio.diagrams.geometria import (
    ArestaPosicionada,
    Caixa,
    LanePosicionada,
    Layout,
    NoPosicionado,
    Ponto,
    verificar_layout,
)
from estudio.domain.models import NoBPMN, ProcessoBPMN, TipoNoBPMN

__all__ = ["Layout", "explicar", "layout", "numerar", "para_xml", "validar", "verificar_layout"]

BANDA_TITULO = 30  # faixa do nome do participante e de cada lane
FOLGA_VAO = 20  # distância da coluna até a primeira trilha do vão
VAO_MINIMO = 50
TRILHA = 10  # distância entre trilhas paralelas
MARGEM_ROTULO = 6  # folga horizontal do rótulo dentro da sua fenda
AFASTAMENTO_ROTULO = 4  # distância entre o rótulo e o seu segmento ou nó
FOLGA_BANDA = 15
FOLGA_ROTULO = 6
FOLGA_CORREDOR = 10
CORREDOR_VAZIO = 10
MEIA_BANDA_VAZIA = 40
PASSO_PORTA = 12
PASSO_MINIMO = 10  # portas mais próximas que isso juntam linhas e pontas de seta
LANE_ALTURA_MINIMA = 80
MARGEM_TITULO = 20  # entre o título vertical e o topo ou a base da lane
TAREFA_TEXTO_LARGURA = 106  # 120 menos o padding interno do bpmn-js
TAREFA_TEXTO_LINHAS = 3  # mais a linha do número: 4 x 14,4px cabem em 80px sem tocar o ícone
FONTE_TAREFA = 12


@dataclass(frozen=True)
class _Forma:
    largura: int
    altura: int
    limite_lateral: int  # maior deslocamento de porta a partir do centro, nas laterais
    limite_lateral_com_base: (
        int  # idem quando há portas na base: no losango e no círculo o contorno é dividido
    )
    limite_base: int
    recuo: Callable[[int, int], int]  # (meio, deslocamento) -> distância do contorno até a borda da caixa
    rotulo_externo: bool


_TAREFA = _Forma(120, 80, 30, 30, 50, lambda meio, d: 0, False)
_GATEWAY = _Forma(50, 50, 20, 10, 5, lambda meio, d: min(abs(d), meio), True)
_EVENTO = _Forma(
    36, 36, 15, 10, 5, lambda meio, d: meio - round(math.sqrt(max(0, meio * meio - d * d))), True
)


@dataclass(frozen=True)
class _Tipo:
    forma: _Forma
    tag: str
    definicao: str | None
    numerado: bool
    aceita_condicao: bool  # BPMN: só atividades e gateway exclusivo têm conditionExpression na saída
    rotulo: str


_TIPOS: dict[TipoNoBPMN, _Tipo] = {
    TipoNoBPMN.INICIO: _Tipo(_EVENTO, "startEvent", None, False, False, "Evento de início"),
    TipoNoBPMN.FIM: _Tipo(_EVENTO, "endEvent", None, False, False, "Evento de fim"),
    TipoNoBPMN.TAREFA_USUARIO: _Tipo(_TAREFA, "userTask", None, True, True, "Tarefa de usuário"),
    TipoNoBPMN.TAREFA_SERVICO: _Tipo(_TAREFA, "serviceTask", None, True, True, "Tarefa de sistema"),
    TipoNoBPMN.TAREFA_MANUAL: _Tipo(_TAREFA, "manualTask", None, True, True, "Tarefa manual"),
    TipoNoBPMN.GATEWAY_EXCLUSIVO: _Tipo(_GATEWAY, "exclusiveGateway", None, True, True, "Gateway exclusivo"),
    TipoNoBPMN.GATEWAY_PARALELO: _Tipo(_GATEWAY, "parallelGateway", None, True, False, "Gateway paralelo"),
    TipoNoBPMN.EVENTO_TEMPO: _Tipo(
        _EVENTO, "intermediateCatchEvent", "timerEventDefinition", True, False, "Espera por tempo"
    ),
    TipoNoBPMN.EVENTO_MENSAGEM: _Tipo(
        _EVENTO, "intermediateCatchEvent", "messageEventDefinition", True, False, "Espera por mensagem"
    ),
}


# ---------------------------------------------------------------- análise do grafo


@dataclass(frozen=True)
class _Grafo:
    nos: dict[str, NoBPMN]
    saidas: dict[str, list[int]]  # índices em p.fluxos
    entradas: dict[str, list[int]]
    retorno: frozenset[int]
    ordem: tuple[str, ...]  # BFS topológica a partir dos inícios
    camada: dict[str, int]  # caminho mais longo ignorando retornos


def _analisar(p: ProcessoBPMN) -> _Grafo:
    nos = {n.id: n for n in p.nos}
    saidas: dict[str, list[int]] = {n: [] for n in nos}
    entradas: dict[str, list[int]] = {n: [] for n in nos}
    for i, f in enumerate(p.fluxos):
        if f.origem in nos and f.destino in nos:
            saidas[f.origem].append(i)
            entradas[f.destino].append(i)
    inicios = [n for n, no in nos.items() if no.tipo is TipoNoBPMN.INICIO]
    retorno = _arestas_de_retorno(p, [*inicios, *nos], saidas)
    ordem, camada = _ordem_topologica(p, nos, inicios, saidas, entradas, retorno)
    return _Grafo(nos, saidas, entradas, retorno, ordem, camada)


def _arestas_de_retorno(p: ProcessoBPMN, raizes: list[str], saidas: dict[str, list[int]]) -> frozenset[int]:
    """DFS iterativa: um fluxo para um nó ainda na pilha fecha um ciclo."""
    na_pilha, concluido = 1, 2
    estado = dict.fromkeys(saidas, 0)
    retorno: set[int] = set()
    for raiz in raizes:
        if estado[raiz]:
            continue
        estado[raiz] = na_pilha
        pilha = [(raiz, iter(saidas[raiz]))]
        while pilha:
            no, pendentes = pilha[-1]
            i = next(pendentes, None)
            if i is None:
                estado[no] = concluido
                pilha.pop()
                continue
            destino = p.fluxos[i].destino
            if estado[destino] == na_pilha:
                retorno.add(i)
            elif not estado[destino]:
                estado[destino] = na_pilha
                pilha.append((destino, iter(saidas[destino])))
    return frozenset(retorno)


def _ordem_topologica(
    p: ProcessoBPMN,
    nos: dict[str, NoBPMN],
    inicios: list[str],
    saidas: dict[str, list[int]],
    entradas: dict[str, list[int]],
    retorno: frozenset[int],
) -> tuple[tuple[str, ...], dict[str, int]]:
    """BFS a partir dos inícios em que um nó só entra na fila depois de todos os seus predecessores.

    Assim uma junção recebe número depois de todos os ramos. Desempate pela ordem em `p.nos`.
    """
    posicao = {n: k for k, n in enumerate(nos)}
    grau = {n: sum(1 for i in entradas[n] if i not in retorno) for n in nos}
    camada = dict.fromkeys(nos, 0)
    ordem: list[str] = []
    enfileirados = {n for n in inicios if grau[n] == 0}
    fila = deque(n for n in nos if n in enfileirados)
    while True:
        while fila:
            no = fila.popleft()
            ordem.append(no)
            seguintes = sorted(
                (i for i in saidas[no] if i not in retorno), key=lambda i: (posicao[p.fluxos[i].destino], i)
            )
            for i in seguintes:
                destino = p.fluxos[i].destino
                camada[destino] = max(camada[destino], camada[no] + 1)
                grau[destino] -= 1
                if grau[destino] == 0:
                    enfileirados.add(destino)
                    fila.append(destino)
        orfao = next((n for n in nos if n not in enfileirados and grau[n] == 0), None)
        if orfao is None:
            return tuple(ordem), camada
        enfileirados.add(orfao)
        fila.append(orfao)


def _alcance(origens: list[str], vizinhos: dict[str, list[str]]) -> set[str]:
    vistos = set(origens)
    fila = deque(origens)
    while fila:
        for v in vizinhos[fila.popleft()]:
            if v not in vistos:
                vistos.add(v)
                fila.append(v)
    return vistos


# ---------------------------------------------------------------- validação e numeração


def validar(p: ProcessoBPMN) -> list[str]:
    erros: list[str] = []
    for nome, ids in (
        ("lane", [lane.id for lane in p.lanes]),
        ("nó ou fluxo", [n.id for n in p.nos] + [f.id for f in p.fluxos]),
    ):
        erros += [f"id de {nome} duplicado: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    lanes = {lane.id for lane in p.lanes}
    erros += [f"nó {n.id} aponta para a lane inexistente {n.lane}" for n in p.nos if n.lane not in lanes]
    ids = {n.id for n in p.nos}
    for f in p.fluxos:
        erros += [
            f"fluxo {f.id}: {papel} {ref} não existe"
            for papel, ref in (("origem", f.origem), ("destino", f.destino))
            if ref not in ids
        ]

    g = _analisar(p)
    inicios = [n.id for n in p.nos if n.tipo is TipoNoBPMN.INICIO]
    fins = [n.id for n in p.nos if n.tipo is TipoNoBPMN.FIM]
    if not inicios:
        erros.append("processo sem evento de início")
    if not fins:
        erros.append("processo sem evento de fim")
    erros += [f"início {n} tem fluxo de entrada" for n in inicios if g.entradas[n]]
    erros += [f"fim {n} tem fluxo de saída" for n in fins if g.saidas[n]]
    alcancaveis = _alcance(inicios, {n: [p.fluxos[i].destino for i in s] for n, s in g.saidas.items()})
    chegam_ao_fim = _alcance(fins, {n: [p.fluxos[i].origem for i in s] for n, s in g.entradas.items()})
    for n in p.nos:
        if n.id not in alcancaveis:
            erros.append(f"nó {n.id} não é alcançável a partir de um início")
        if n.id not in chegam_ao_fim:
            erros.append(f"nó {n.id} não alcança nenhum fim")
        gateway = _TIPOS[n.tipo].forma is _GATEWAY
        if gateway and len(g.saidas[n.id]) < 2 and len(g.entradas[n.id]) < 2:
            erros.append(f"gateway {n.id} precisa de ≥2 saídas (divisão) ou ≥2 entradas (junção)")
    return erros


def _numeros(g: _Grafo) -> dict[str, int]:
    numerados = (n for n in g.ordem if _TIPOS[g.nos[n].tipo].numerado)
    return {n: k for k, n in enumerate(numerados, start=1)}


def numerar(p: ProcessoBPMN) -> dict[str, int]:
    """Número de cada tarefa, gateway e evento intermediário, na ordem de leitura do processo."""
    return _numeros(_analisar(p))


def _nome_exibido(no: NoBPMN, numero: int | None) -> str:
    nome = limpar(no.nome)
    if _TIPOS[no.tipo].forma is _TAREFA:
        # O bpmn-js centraliza o texto na vertical e desenha o ícone do tipo no canto superior esquerdo
        # (até y=24). Com o número sozinho na 1ª linha e o nome em até 3 linhas, o bloco de 4 linhas começa
        # em y=11 e só o número, estreito e centralizado, passa na altura do ícone.
        # O nome completo segue na documentação e na explicação.
        nome = encurtar(nome, TAREFA_TEXTO_LARGURA, FONTE_TAREFA, TAREFA_TEXTO_LINHAS)
        return f"{numero}.\n{nome}" if numero is not None else nome
    return f"{numero}. {nome}" if numero is not None else nome


# ---------------------------------------------------------------- layout


class _Rota(Enum):
    RETA = "reta"
    SOBE = "sobe"  # pelo corredor acima da banda de origem
    DESCE = "desce"  # pelo corredor abaixo da banda de origem
    RETORNO = "retorno"  # sai por baixo e volta pelo corredor do fundo


class _Lado(Enum):
    DIREITA = "direita"
    ESQUERDA = "esquerda"
    BAIXO = "baixo"


_DESCIDA, _CHEGADA = "descida", "chegada"  # papéis de uma aresta na zona de entrada de um vão


def _deslocamentos(antes: int, centro: bool, depois: int, limite: int) -> list[int]:
    """Deslocamentos distintos de porta, de cima para baixo (ou da esquerda para a direita)."""
    if centro:
        maior = max(antes, depois)
        passo = max(2, min(PASSO_PORTA, limite // maior)) if maior else 0
        return [-passo * (antes - k) for k in range(antes)] + [0] + [passo * (k + 1) for k in range(depois)]
    total = antes + depois
    if total <= 1:
        return [0] * total
    passo = max(2, min(PASSO_PORTA, 2 * limite // (total - 1)))
    passo -= passo % 2
    meio = passo * (total - 1) // 2
    return [k * passo - meio for k in range(total)]


def _ponto_borda(forma: _Forma, c: Caixa, lado: _Lado, d: int) -> Ponto:
    if lado is _Lado.BAIXO:
        return (c.cx + d, c.y2 - forma.recuo(c.h // 2, d))
    recuo = forma.recuo(c.w // 2, d)
    return (c.x2 - recuo, c.cy + d) if lado is _Lado.DIREITA else (c.x + recuo, c.cy + d)


def _altura_corredor(trilhas: int) -> int:
    return 2 * FOLGA_CORREDOR + (trilhas - 1) * TRILHA if trilhas else CORREDOR_VAZIO


def _altura_para_titulo(nome: str) -> int:
    """Altura em que o título vertical cabe em uma linha na faixa de 30px.

    O bpmn-js quebra o título na altura da lane e o centra numa faixa fixa de 30px: duas linhas de 12px
    ocupam 28,8px e encostam nas duas bordas.
    """
    return max(LANE_ALTURA_MINIMA, math.ceil(largura_texto(limpar(nome), FONTE_TAREFA)) + 2 * MARGEM_TITULO)


def _rotulo_titulo(nome: str, faixa: Caixa) -> Caixa | None:
    """Caixa do título vertical como o bpmn-js o desenha: quebrado na altura da faixa e centrado nela."""
    linhas = quebrar(limpar(nome), faixa.h, FONTE_TAREFA)
    if not linhas:
        return None
    espessura = math.ceil(len(linhas) * FONTE_TAREFA * 1.2)
    comprimento = math.ceil(max(largura_texto(linha, FONTE_TAREFA) for linha in linhas))
    return Caixa(faixa.x + (faixa.w - espessura) // 2, faixa.cy - comprimento // 2, espessura, comprimento)


class _Montador:
    """Calcula o layout em passos: grade, rotas, portas, eixo x, eixo y e geometria final."""

    def __init__(self, p: ProcessoBPMN) -> None:
        self.p = p
        self.g = _analisar(p)
        numeros = _numeros(self.g)
        self.nome = {n: _nome_exibido(no, numeros.get(n)) for n, no in self.g.nos.items()}
        self.forma = {n: _TIPOS[no.tipo].forma for n, no in self.g.nos.items()}
        self.rotulo: dict[int, tuple[int, int]] = {}
        for i, f in enumerate(p.fluxos):
            medida = medir_rotulo(limpar(f.condicao or ""))
            if medida:
                self.rotulo[i] = medida
        self.rotulo_no = {n: medir_rotulo(self.nome[n]) for n in self.g.nos if self.forma[n].rotulo_externo}
        self._grade()
        self._rotas()
        self._portas()
        self._eixo_x()
        self._eixo_y()

    def _origem(self, i: int) -> str:
        return self.p.fluxos[i].origem

    def _destino(self, i: int) -> str:
        return self.p.fluxos[i].destino

    def _grade(self) -> None:
        g = self.g
        celulas: dict[tuple[str, int], list[str]] = {}
        for n in g.ordem:
            celulas.setdefault((g.nos[n].lane, g.camada[n]), []).append(n)
        sub = {n: k for lista in celulas.values() for k, n in enumerate(lista)}
        self.lane_da_banda: list[str] = []
        indice: dict[tuple[str, int], int] = {}
        for lane in self.p.lanes:
            sublinhas = max((len(v) for (dona, _), v in celulas.items() if dona == lane.id), default=1)
            for k in range(sublinhas):
                indice[(lane.id, k)] = len(self.lane_da_banda)
                self.lane_da_banda.append(lane.id)
        self.banda = {n: indice[(no.lane, sub[n])] for n, no in g.nos.items()}
        self.col = g.camada
        self.ncols = max(self.col.values()) + 1
        self.ocupadas = {(self.banda[n], self.col[n]) for n in g.nos}

    def _rotas(self) -> None:
        banda, col = self.banda, self.col
        self.rota: dict[int, _Rota] = {}
        self.saida_reta: dict[str, int] = {}
        self.entrada_reta: dict[str, int] = {}
        mais_curtas = sorted(
            range(len(self.p.fluxos)), key=lambda i: (col[self._destino(i)] - col[self._origem(i)], i)
        )
        for i in mais_curtas:
            u, v = self._origem(i), self._destino(i)
            caminho_livre = all((banda[u], c) not in self.ocupadas for c in range(col[u] + 1, col[v]))
            if i in self.g.retorno:
                self.rota[i] = _Rota.RETORNO
            elif (
                banda[u] == banda[v]
                and caminho_livre
                and u not in self.saida_reta
                and v not in self.entrada_reta
            ):
                self.rota[i] = _Rota.RETA
                self.saida_reta[u] = i
                self.entrada_reta[v] = i
            else:
                self.rota[i] = _Rota.DESCE if banda[v] > banda[u] else _Rota.SOBE
        # A reta reserva o centro das duas pontas. Se isso aperta as portas de um dos lados abaixo de
        # PASSO_MINIMO, ela vira desvio pelo corredor e as portas se espalham por igual. Desfazer uma reta só
        # muda a lateral direita da origem e a esquerda do destino, que não têm outra reta: não há cascata.
        for i in sorted(self.saida_reta.values()):
            u, v = self._origem(i), self._destino(i)
            if not (
                self._centro_cabe(self._lados_saida(u), u) and self._centro_cabe(self._lados_entrada(v), v)
            ):
                self.rota[i] = _Rota.SOBE
                del self.saida_reta[u], self.entrada_reta[v]

    def _lados_saida(self, n: str) -> tuple[int, int]:
        rotas = [self.rota[i] for i in self.g.saidas[n]]
        return rotas.count(_Rota.SOBE), rotas.count(_Rota.DESCE)

    def _lados_entrada(self, n: str) -> tuple[int, int]:
        """(chegadas por cima, chegadas por baixo) na lateral esquerda de `n`."""
        cima = baixo = 0
        for i in self.g.entradas[n]:
            rota, origem = self.rota[i], self.banda[self._origem(i)]
            if rota is _Rota.RETORNO or (rota is _Rota.SOBE and origem > self.banda[n]):
                baixo += 1
            elif rota is not _Rota.RETA:
                cima += 1
        return cima, baixo

    def _centro_cabe(self, lados: tuple[int, int], n: str) -> bool:
        maior = max(lados)
        return not maior or self._limite_lateral(n) // maior >= PASSO_MINIMO

    def _limite_lateral(self, n: str) -> int:
        forma = self.forma[n]
        tem_base = any(self.rota[i] is _Rota.RETORNO for i in self.g.saidas[n])
        return forma.limite_lateral_com_base if tem_base else forma.limite_lateral

    def _portas(self) -> None:
        nos = self.g.nos
        rota, banda, col = self.rota, self.banda, self.col

        def por_destino(i: int) -> tuple[int, int, int]:
            return (col[self._destino(i)], banda[self._destino(i)], i)

        def saidas(n: str, r: _Rota) -> list[int]:
            return sorted((i for i in self.g.saidas[n] if rota[i] is r), key=por_destino)

        self.sobe = {n: saidas(n, _Rota.SOBE) for n in nos}
        self.desce = {n: saidas(n, _Rota.DESCE) for n in nos}
        self.retornos: dict[str, list[int]] = {}
        for n in nos:
            proprios = [i for i in self.g.saidas[n] if rota[i] is _Rota.RETORNO]
            com = [i for i in proprios if i in self.rotulo]
            # o primeiro rótulo vai à esquerda da porta mais à esquerda; os demais, à direita da última
            self.retornos[n] = com[:1] + [i for i in proprios if i not in self.rotulo] + com[1:]

        retornos = [i for i, r in rota.items() if r is _Rota.RETORNO]
        posicao_na_base = {i: k for lista in self.retornos.values() for k, i in enumerate(lista)}
        descidas = sorted(retornos, key=lambda i: (-banda[self._origem(i)], posicao_na_base[i]))
        de_cima = sorted(
            (
                i
                for i, r in rota.items()
                if r is _Rota.DESCE or (r is _Rota.SOBE and banda[self._origem(i)] == banda[self._destino(i)])
            ),
            key=lambda i: (-banda[self._destino(i)], i),
        )
        de_baixo = sorted(
            (
                i
                for i, r in rota.items()
                if r is _Rota.RETORNO
                or (r is _Rota.SOBE and banda[self._origem(i)] > banda[self._destino(i)])
            ),
            key=lambda i: (banda[self._destino(i)], rota[i] is not _Rota.RETORNO, i),
        )
        self.zona_entrada: list[list[tuple[int, str]]] = [[] for _ in range(self.ncols + 1)]
        for i in descidas:
            self.zona_entrada[col[self._origem(i)] + 1].append((i, _DESCIDA))
        for i in de_cima + de_baixo:
            self.zona_entrada[col[self._destino(i)]].append((i, _CHEGADA))
        self.trilha_entrada = {chave: k for zona in self.zona_entrada for k, chave in enumerate(zona)}

        self.dy_esquerda: dict[int, int] = {}
        self.dy_direita: dict[int, int] = {}
        self.dx_base: dict[int, int] = {}
        for n in nos:
            forma = self.forma[n]
            # na zona de entrada, a trilha mais à esquerda chega à porta mais distante do centro
            cima = [i for i in de_cima if self._destino(i) == n][::-1]
            baixo = [i for i in de_baixo if self._destino(i) == n]
            reta = [self.entrada_reta[n]] if n in self.entrada_reta else []
            desl = _deslocamentos(len(cima), bool(reta), len(baixo), self._limite_lateral(n))
            self.dy_esquerda.update(zip(cima + reta + baixo, desl))

            reta = [self.saida_reta[n]] if n in self.saida_reta else []
            desl = _deslocamentos(len(self.sobe[n]), bool(reta), len(self.desce[n]), self._limite_lateral(n))
            self.dy_direita.update(zip(self.sobe[n] + reta + self.desce[n][::-1], desl))

            self.dx_base.update(
                zip(self.retornos[n], _deslocamentos(0, False, len(self.retornos[n]), forma.limite_base))
            )

    def _eixo_x(self) -> None:
        self.trilha_saida: dict[int, int] = {}
        self.fenda_rotulo: dict[int, int] = {}
        largura_saida = [0] * (self.ncols + 1)
        for n in self.g.nos:
            reta = self.saida_reta.get(n)
            com_fenda = [reta] if reta is not None and reta in self.rotulo else []
            cursor = 0
            for i in self.sobe[n] + com_fenda + self.desce[n]:
                if i in self.rotulo:
                    self.fenda_rotulo[i] = cursor + MARGEM_ROTULO
                    cursor += 2 * MARGEM_ROTULO + self.rotulo[i][0]
                if self.rota[i] is not _Rota.RETA:
                    self.trilha_saida[i] = cursor
                    cursor += TRILHA
            vao = self.col[n] + 1
            largura_saida[vao] = max(largura_saida[vao], cursor)

        self.largura_col = [0] * self.ncols
        for n in self.g.nos:
            forma = self.forma[n]
            precisa = forma.largura
            medida = self.rotulo_no.get(n)
            if medida:
                precisa = max(precisa, medida[0] + 2 * MARGEM_ROTULO)
            ret = self.retornos[n]
            if ret and ret[0] in self.rotulo:
                lado = -self.dx_base[ret[0]] + AFASTAMENTO_ROTULO + self.rotulo[ret[0]][0] + MARGEM_ROTULO
                precisa = max(precisa, 2 * lado)
            direita = [self.rotulo[i][0] for i in ret[1:] if i in self.rotulo]
            if direita:
                lado = self.dx_base[ret[-1]] + AFASTAMENTO_ROTULO + max(direita) + MARGEM_ROTULO
                precisa = max(precisa, 2 * lado)
            c = self.col[n]
            self.largura_col[c] = max(self.largura_col[c], precisa + precisa % 2)

        self.inicio_saida: list[int] = []
        self.inicio_entrada: list[int] = []
        self.col_x: list[int] = []
        x = 2 * BANDA_TITULO
        for vao in range(self.ncols + 1):
            self.inicio_saida.append(x + FOLGA_VAO)
            self.inicio_entrada.append(x + FOLGA_VAO + largura_saida[vao])
            x += max(VAO_MINIMO, 2 * FOLGA_VAO + largura_saida[vao] + len(self.zona_entrada[vao]) * TRILHA)
            if vao < self.ncols:
                self.col_x.append(x)
                x += self.largura_col[vao]
        self.largura = x

    def _cx(self, n: str) -> int:
        c = self.col[n]
        return self.col_x[c] + self.largura_col[c] // 2

    def _x_trilha_entrada(self, i: int, papel: str) -> int:
        no = self._origem(i) if papel == _DESCIDA else self._destino(i)
        vao = self.col[no] + 1 if papel == _DESCIDA else self.col[no]
        return self.inicio_entrada[vao] + self.trilha_entrada[(i, papel)] * TRILHA

    def _eixo_y(self) -> None:
        nbandas = len(self.lane_da_banda)
        acima, abaixo = [0] * nbandas, [0] * nbandas
        for n in self.g.nos:
            meio = self.forma[n].altura // 2
            sobe = desce = meio + FOLGA_BANDA
            medida = self.rotulo_no.get(n)
            if medida:
                sobe = max(sobe, meio + AFASTAMENTO_ROTULO + medida[1] + FOLGA_ROTULO)
            reta = [self.saida_reta[n]] if n in self.saida_reta else []
            for i in self.sobe[n] + reta:
                if i in self.rotulo:
                    sobe = max(
                        sobe, -self.dy_direita[i] + AFASTAMENTO_ROTULO + self.rotulo[i][1] + FOLGA_ROTULO
                    )
            for i in self.desce[n]:
                if i in self.rotulo:
                    desce = max(
                        desce, self.dy_direita[i] + AFASTAMENTO_ROTULO + self.rotulo[i][1] + FOLGA_ROTULO
                    )
            ret = self.retornos[n]
            esquerda = self.rotulo[ret[0]][1] if ret and ret[0] in self.rotulo else 0
            direita = sum(self.rotulo[i][1] + AFASTAMENTO_ROTULO for i in ret[1:] if i in self.rotulo)
            if esquerda or direita:
                desce = max(desce, meio + AFASTAMENTO_ROTULO + max(esquerda, direita) + FOLGA_ROTULO)
            b = self.banda[n]
            acima[b], abaixo[b] = max(acima[b], sobe), max(abaixo[b], desce)
        for b in range(nbandas):
            if not acima[b]:
                acima[b] = abaixo[b] = MEIA_BANDA_VAZIA

        def x_inicio(i: int) -> int:
            u = self._origem(i)
            if self.rota[i] is _Rota.RETORNO:
                return self._cx(u) + self.dx_base[i]
            return self.inicio_saida[self.col[u] + 1] + self.trilha_saida[i]

        corredor_acima: list[list[int]] = [[] for _ in range(nbandas)]
        corredor_abaixo: list[list[int]] = [[] for _ in range(nbandas)]
        for i, r in self.rota.items():
            if r is not _Rota.RETA:
                alvo = corredor_acima if r is _Rota.SOBE else corredor_abaixo
                alvo[self.banda[self._origem(i)]].append(i)
        # quem começa antes fica na trilha mais distante da banda: menos cruzamentos na saída
        for lista in corredor_acima + corredor_abaixo:
            lista.sort(key=lambda i: (x_inicio(i), i))
        retornos = sorted(
            (i for i, r in self.rota.items() if r is _Rota.RETORNO),
            key=lambda i: (self._x_trilha_entrada(i, _DESCIDA) - self._x_trilha_entrada(i, _CHEGADA), i),
        )

        self.y_corredor: dict[int, int] = {}
        self.y_fundo: dict[int, int] = {}
        self.centro = [0] * nbandas
        self.lanes: list[tuple[str, int, int]] = []
        y = 0
        for k, lane in enumerate(self.p.lanes):
            topo = y
            for b in (b for b in range(nbandas) if self.lane_da_banda[b] == lane.id):
                for t, i in enumerate(corredor_acima[b]):
                    self.y_corredor[i] = y + FOLGA_CORREDOR + t * TRILHA
                y += _altura_corredor(len(corredor_acima[b]))
                self.centro[b] = y + acima[b]
                y += acima[b] + abaixo[b]
                ultima = len(corredor_abaixo[b]) - 1
                for t, i in enumerate(corredor_abaixo[b]):
                    self.y_corredor[i] = y + FOLGA_CORREDOR + (ultima - t) * TRILHA
                y += _altura_corredor(len(corredor_abaixo[b]))
            if k == len(self.p.lanes) - 1 and retornos:
                for t, i in enumerate(retornos):
                    self.y_fundo[i] = y + FOLGA_CORREDOR + t * TRILHA
                y += _altura_corredor(len(retornos))
            y = topo + max(y - topo, _altura_para_titulo(lane.nome))
            self.lanes.append((lane.id, topo, y - topo))
        falta = _altura_para_titulo(self.p.titulo) - y
        if falta > 0:
            lane_id, topo, altura = self.lanes[-1]
            self.lanes[-1] = (lane_id, topo, altura + falta)
            y += falta
        self.altura = y

    def montar(self) -> Layout:
        caixas: dict[str, Caixa] = {}
        nos: list[NoPosicionado] = []
        for n, no in self.g.nos.items():
            forma, c = self.forma[n], self.col[n]
            x = self.col_x[c] + (self.largura_col[c] - forma.largura) // 2
            caixa = Caixa(x, self.centro[self.banda[n]] - forma.altura // 2, forma.largura, forma.altura)
            caixas[n] = caixa
            medida = self.rotulo_no.get(n)
            rotulo = None
            if medida:
                w, h = medida
                rotulo = Caixa(caixa.cx - w // 2, caixa.y - AFASTAMENTO_ROTULO - h, w, h)
            nos.append(NoPosicionado(n, no.lane, caixa, rotulo))

        rotulos_retorno = dict(self._rotulos_de_retorno(caixas))
        arestas = []
        for i, f in enumerate(self.p.fluxos):
            pontos, rotulo = self._rotear(i, caixas)
            if self.rota[i] is _Rota.RETORNO:
                rotulo = rotulos_retorno.get(i)
            arestas.append(
                ArestaPosicionada(
                    f.id, f.origem, f.destino, tuple(pontos), rotulo, self.rota[i] is _Rota.RETORNO
                )
            )
        largura = self.largura
        nomes = {lane.id: lane.nome for lane in self.p.lanes}
        lanes = tuple(
            LanePosicionada(
                lane_id,
                Caixa(BANDA_TITULO, topo, largura - BANDA_TITULO, altura),
                BANDA_TITULO,
                _rotulo_titulo(nomes[lane_id], Caixa(BANDA_TITULO, topo, BANDA_TITULO, altura)),
            )
            for lane_id, topo, altura in self.lanes
        )
        titulo = _rotulo_titulo(self.p.titulo, Caixa(0, 0, BANDA_TITULO, self.altura))
        return Layout(Caixa(0, 0, largura, self.altura), lanes, tuple(nos), tuple(arestas), titulo)

    def _rotear(self, i: int, caixas: dict[str, Caixa]) -> tuple[list[Ponto], Caixa | None]:
        u, v = self._origem(i), self._destino(i)
        rota = self.rota[i]
        chegada = _ponto_borda(self.forma[v], caixas[v], _Lado.ESQUERDA, self.dy_esquerda[i])
        if rota is _Rota.RETORNO:
            saida = _ponto_borda(self.forma[u], caixas[u], _Lado.BAIXO, self.dx_base[i])
            y_corredor, y_fundo = self.y_corredor[i], self.y_fundo[i]
            x_descida = self._x_trilha_entrada(i, _DESCIDA)
            x_subida = self._x_trilha_entrada(i, _CHEGADA)
            pontos = [
                saida,
                (saida[0], y_corredor),
                (x_descida, y_corredor),
                (x_descida, y_fundo),
                (x_subida, y_fundo),
                (x_subida, chegada[1]),
                chegada,
            ]
            return pontos, None

        saida = _ponto_borda(self.forma[u], caixas[u], _Lado.DIREITA, self.dy_direita[i])
        if rota is _Rota.RETA:
            pontos = [saida, chegada]
        else:
            x_saida = self.inicio_saida[self.col[u] + 1] + self.trilha_saida[i]
            x_chegada = self._x_trilha_entrada(i, _CHEGADA)
            y = self.y_corredor[i]
            pontos = [
                saida,
                (x_saida, saida[1]),
                (x_saida, y),
                (x_chegada, y),
                (x_chegada, chegada[1]),
                chegada,
            ]
        medida = self.rotulo.get(i)
        if medida is None:
            return pontos, None
        w, h = medida
        x = self.inicio_saida[self.col[u] + 1] + self.fenda_rotulo[i]
        y = saida[1] + AFASTAMENTO_ROTULO if rota is _Rota.DESCE else saida[1] - AFASTAMENTO_ROTULO - h
        return pontos, Caixa(x, y, w, h)

    def _rotulos_de_retorno(self, caixas: dict[str, Caixa]) -> Iterator[tuple[int, Caixa]]:
        for n, ret in self.retornos.items():
            caixa = caixas[n]
            topo = caixa.y2 + AFASTAMENTO_ROTULO
            if ret and ret[0] in self.rotulo:
                w, h = self.rotulo[ret[0]]
                x = caixa.cx + self.dx_base[ret[0]] - AFASTAMENTO_ROTULO - w
                yield ret[0], Caixa(x, topo, w, h)
            y = topo
            for i in reversed(ret[1:]):
                if i in self.rotulo:
                    w, h = self.rotulo[i]
                    yield i, Caixa(caixa.cx + self.dx_base[ret[-1]] + AFASTAMENTO_ROTULO, y, w, h)
                    y += h + AFASTAMENTO_ROTULO


def layout(p: ProcessoBPMN) -> Layout:
    """Layout em grade sem sobreposição. Exige processo válido (ver `validar`)."""
    erros = validar(p)
    if erros:
        raise ValueError("processo inválido: " + "; ".join(erros))
    return _Montador(p).montar()


# ---------------------------------------------------------------- BPMN 2.0 XML

_NAMESPACES = {
    "xmlns:bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "xmlns:bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
    "xmlns:dc": "http://www.omg.org/spec/DD/20100524/DC",
    "xmlns:di": "http://www.omg.org/spec/DD/20100524/DI",
    "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
}
_INVALIDO_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_FORA_DE_NCNAME = re.compile(r"[^A-Za-z0-9_.-]")


def _xml_texto(texto: str) -> str:
    return escape(_INVALIDO_XML.sub("", texto))


def _xml_atributos(atributos: dict[str, str | int]) -> str:
    entidades = {"\n": "&#10;", "\r": "&#13;", "\t": "&#9;"}
    return "".join(
        f" {k}={quoteattr(_INVALIDO_XML.sub('', str(v)), entidades)}" for k, v in atributos.items()
    )


class _Escritor:
    def __init__(self) -> None:
        self.linhas = ['<?xml version="1.0" encoding="UTF-8"?>']
        self.nivel = 0

    def _linha(self, conteudo: str) -> None:
        self.linhas.append("  " * self.nivel + conteudo)

    @contextmanager
    def elemento(self, tag: str, **atributos: str | int) -> Iterator[None]:
        self._linha(f"<{tag}{_xml_atributos(atributos)}>")
        self.nivel += 1
        yield
        self.nivel -= 1
        self._linha(f"</{tag}>")

    def vazio(self, tag: str, **atributos: str | int) -> None:
        self._linha(f"<{tag}{_xml_atributos(atributos)}/>")

    def texto(self, tag: str, texto: str, **atributos: str | int) -> None:
        self._linha(f"<{tag}{_xml_atributos(atributos)}>{_xml_texto(texto)}</{tag}>")

    def bounds(self, c: Caixa) -> None:
        self.vazio("dc:Bounds", x=c.x, y=c.y, width=c.w, height=c.h)

    def rotulo(self, c: Caixa | None) -> None:
        if c is not None:
            with self.elemento("bpmndi:BPMNLabel"):
                self.bounds(c)


def _ids_xml(p: ProcessoBPMN) -> dict[tuple[str, str], str]:
    """Ids do modelo viram NCName únicos com prefixo por tipo (o LLM pode mandar qualquer string)."""
    usados: set[str] = set()
    ids: dict[tuple[str, str], str] = {}
    itens = [("Lane_", lane.id) for lane in p.lanes] + [("No_", n.id) for n in p.nos]
    for prefixo, bruto in itens + [("Fluxo_", f.id) for f in p.fluxos]:
        base = prefixo + _FORA_DE_NCNAME.sub("_", bruto)
        candidato, k = base, 2
        while candidato in usados:
            candidato, k = f"{base}_{k}", k + 1
        usados.add(candidato)
        ids[(prefixo, bruto)] = candidato
    return ids


def para_xml(p: ProcessoBPMN) -> str:
    """BPMN 2.0 com colaboração, lanes e DI completo (abre no bpmn-js sem relayout)."""
    lay = layout(p)
    g = _analisar(p)
    numeros = _numeros(g)
    ids = _ids_xml(p)
    base = _FORA_DE_NCNAME.sub("_", p.id)
    processo, colaboracao, participante = f"Processo_{base}", f"Colaboracao_{base}", f"Participante_{base}"
    titulo = limpar(p.titulo)
    x = _Escritor()
    with x.elemento(
        "bpmn:definitions",
        **_NAMESPACES,
        id=f"Definicoes_{base}",
        targetNamespace="http://bpmn.io/schema/bpmn",
        exporter="estudio",
        exporterVersion="0.1.0",
    ):
        with x.elemento("bpmn:collaboration", id=colaboracao):
            x.vazio("bpmn:participant", id=participante, name=titulo, processRef=processo)
        with x.elemento("bpmn:process", id=processo, name=titulo, isExecutable="false"):
            x.texto("bpmn:documentation", p.objetivo)
            with x.elemento("bpmn:laneSet", id=f"LaneSet_{base}"):
                for lane in p.lanes:
                    with x.elemento("bpmn:lane", id=ids[("Lane_", lane.id)], name=limpar(lane.nome)):
                        for n in p.nos:
                            if n.lane == lane.id:
                                x.texto("bpmn:flowNodeRef", ids[("No_", n.id)])
            for n in p.nos:
                tipo = _TIPOS[n.tipo]
                no_id = ids[("No_", n.id)]
                with x.elemento(f"bpmn:{tipo.tag}", id=no_id, name=_nome_exibido(n, numeros.get(n.id))):
                    if n.descricao.strip():
                        x.texto("bpmn:documentation", n.descricao)
                    for i in g.entradas[n.id]:
                        x.texto("bpmn:incoming", ids[("Fluxo_", p.fluxos[i].id)])
                    for i in g.saidas[n.id]:
                        x.texto("bpmn:outgoing", ids[("Fluxo_", p.fluxos[i].id)])
                    if tipo.definicao:
                        x.vazio(f"bpmn:{tipo.definicao}", id=f"Def_{no_id}")
            for f in p.fluxos:
                nome = {"name": limpar(f.condicao)} if f.condicao and limpar(f.condicao) else {}
                atributos = {
                    "id": ids[("Fluxo_", f.id)],
                    **nome,
                    "sourceRef": ids[("No_", f.origem)],
                    "targetRef": ids[("No_", f.destino)],
                }
                if nome and _TIPOS[g.nos[f.origem].tipo].aceita_condicao:
                    with x.elemento("bpmn:sequenceFlow", **atributos):
                        x.texto(
                            "bpmn:conditionExpression",
                            limpar(f.condicao or ""),
                            **{"xsi:type": "bpmn:tFormalExpression"},
                        )
                else:
                    x.vazio("bpmn:sequenceFlow", **atributos)
        with (
            x.elemento("bpmndi:BPMNDiagram", id=f"Diagrama_{base}"),
            x.elemento("bpmndi:BPMNPlane", id=f"Plano_{base}", bpmnElement=colaboracao),
        ):
            with x.elemento(
                "bpmndi:BPMNShape", id=f"DI_{participante}", bpmnElement=participante, isHorizontal="true"
            ):
                x.bounds(lay.participante)
            for lane in lay.lanes:
                lane_id = ids[("Lane_", lane.id)]
                with x.elemento(
                    "bpmndi:BPMNShape", id=f"DI_{lane_id}", bpmnElement=lane_id, isHorizontal="true"
                ):
                    x.bounds(lane.caixa)
            for no in lay.nos:
                no_id = ids[("No_", no.id)]
                exclusivo = g.nos[no.id].tipo is TipoNoBPMN.GATEWAY_EXCLUSIVO
                marcador = {"isMarkerVisible": "true"} if exclusivo else {}
                with x.elemento("bpmndi:BPMNShape", id=f"DI_{no_id}", bpmnElement=no_id, **marcador):
                    x.bounds(no.caixa)
                    x.rotulo(no.rotulo)
            for aresta in lay.arestas:
                fluxo_id = ids[("Fluxo_", aresta.id)]
                with x.elemento("bpmndi:BPMNEdge", id=f"DI_{fluxo_id}", bpmnElement=fluxo_id):
                    for px, py in aresta.pontos:
                        x.vazio("di:waypoint", x=px, y=py)
                    x.rotulo(aresta.rotulo)
    return "\n".join(x.linhas) + "\n"


# ---------------------------------------------------------------- explicação


def _tipo_legivel(no: NoBPMN, g: _Grafo) -> str:
    tipo = _TIPOS[no.tipo]
    if tipo.forma is not _GATEWAY:
        return tipo.rotulo
    papeis = [
        nome
        for nome, fluxos in (("junção", g.entradas[no.id]), ("divisão", g.saidas[no.id]))
        if len(fluxos) > 1
    ]
    return f"{tipo.rotulo} ({' e '.join(papeis)})" if papeis else tipo.rotulo


_O_QUE_PADRAO = {
    TipoNoBPMN.GATEWAY_EXCLUSIVO: "Segue por um único caminho, conforme a condição.",
    TipoNoBPMN.GATEWAY_PARALELO: "Abre ou sincroniza caminhos executados em paralelo.",
    TipoNoBPMN.EVENTO_TEMPO: "Aguarda o prazo antes de seguir.",
    TipoNoBPMN.EVENTO_MENSAGEM: "Aguarda a mensagem antes de seguir.",
}


def explicar(p: ProcessoBPMN) -> str:
    """Markdown: objetivo, responsáveis e passo a passo com a mesma numeração do diagrama."""
    g = _analisar(p)
    numeros = _numeros(g)
    lanes = {lane.id: lane.nome for lane in p.lanes}

    def referencia(n: str) -> str:
        no = g.nos[n]
        if n in numeros:
            return f"{numeros[n]}. {md(no.nome)}"
        return f"{'fim' if no.tipo is TipoNoBPMN.FIM else 'início'}: {md(no.nome)}"

    def proximo(i: int) -> str:
        f = p.fluxos[i]
        texto = referencia(f.destino)
        if f.condicao and limpar(f.condicao):
            texto = f"se {md(f.condicao)} → {texto}"
        return texto + (" (retorno)" if i in g.retorno else "")

    linhas = [
        f"**Objetivo:** {md(p.objetivo)}",
        "",
        f"**Segmento:** {p.segmento.value} · **Produto:** {md(p.produto)}",
        "",
        "### Responsáveis",
        "",
    ]
    for lane in p.lanes:
        etapas = sorted(numeros[n] for n in g.ordem if g.nos[n].lane == lane.id and n in numeros)
        resumo = f"etapas {', '.join(map(str, etapas))}" if etapas else "sem etapas numeradas"
        linhas.append(f"- **{md(lane.nome)}**: {resumo}")
    for rotulo, tipo in (("Começa em", TipoNoBPMN.INICIO), ("Termina em", TipoNoBPMN.FIM)):
        eventos = [n for n in g.ordem if g.nos[n].tipo is tipo]
        if eventos:
            itens = "; ".join(f"{md(g.nos[n].nome)} ({md(lanes.get(g.nos[n].lane, ''))})" for n in eventos)
            linhas += ["", f"**{rotulo}:** {itens}"]
    linhas += [
        "",
        "### Passo a passo",
        "",
        "| Nº | Etapa | Responsável | Tipo | O que acontece | Próximo passo |",
        "|---:|---|---|---|---|---|",
    ]
    for n in sorted(numeros, key=numeros.__getitem__):
        no = g.nos[n]
        o_que = md(no.descricao) or _O_QUE_PADRAO.get(no.tipo, "—")
        seguintes = "<br>".join(proximo(i) for i in g.saidas[n]) or "—"
        responsavel = md(lanes.get(no.lane, no.lane))
        linhas.append(
            f"| {numeros[n]} | {md(no.nome)} | {responsavel} | {_tipo_legivel(no, g)} | {o_que} | {seguintes} |"
        )
    linhas += ["", "### Requisitos relacionados", ""]
    linhas += [f"- {r}" for r in p.requisitos] or ["Nenhum requisito vinculado."]
    return "\n".join(linhas) + "\n"
