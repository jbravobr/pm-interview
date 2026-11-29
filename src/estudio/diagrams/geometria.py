"""Layout posicionado de um diagrama e o verificador de sobreposição.

Coordenadas inteiras, eixo y para baixo, como no BPMN DI. Toda aresta é uma polilinha ortogonal.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

Ponto = tuple[int, int]


@dataclass(frozen=True)
class Caixa:
    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def cx(self) -> int:
        return self.x + self.w // 2

    @property
    def cy(self) -> int:
        return self.y + self.h // 2

    def intersecta(self, outra: Caixa) -> bool:
        """Interseção fechada: encostar a borda já conta."""
        return self.x <= outra.x2 and outra.x <= self.x2 and self.y <= outra.y2 and outra.y <= self.y2

    def contem(self, outra: Caixa) -> bool:
        return self.x <= outra.x and outra.x2 <= self.x2 and self.y <= outra.y and outra.y2 <= self.y2


@dataclass(frozen=True)
class NoPosicionado:
    id: str
    lane: str
    caixa: Caixa
    rotulo: Caixa | None = None  # rótulo externo (eventos e gateways)


@dataclass(frozen=True)
class LanePosicionada:
    id: str
    caixa: Caixa
    banda_titulo: int
    rotulo: Caixa | None = None  # título vertical, na faixa de `banda_titulo` à esquerda

    @property
    def area_util(self) -> Caixa:
        c = self.caixa
        return Caixa(c.x + self.banda_titulo, c.y, c.w - self.banda_titulo, c.h)


@dataclass(frozen=True)
class ArestaPosicionada:
    id: str
    origem: str
    destino: str
    pontos: tuple[Ponto, ...]
    rotulo: Caixa | None = None
    retorno: bool = False


@dataclass(frozen=True)
class Layout:
    participante: Caixa
    lanes: tuple[LanePosicionada, ...]
    nos: tuple[NoPosicionado, ...]
    arestas: tuple[ArestaPosicionada, ...]
    rotulo: Caixa | None = None  # título vertical do participante, na faixa à esquerda das lanes

    def no(self, no_id: str) -> NoPosicionado:
        return next(n for n in self.nos if n.id == no_id)

    def aresta(self, aresta_id: str) -> ArestaPosicionada:
        return next(a for a in self.arestas if a.id == aresta_id)


@dataclass(frozen=True)
class _Segmento:
    aresta: str
    indice: int
    a: Ponto
    b: Ponto

    @property
    def caixa(self) -> Caixa:
        x1, x2 = sorted((self.a[0], self.b[0]))
        y1, y2 = sorted((self.a[1], self.b[1]))
        return Caixa(x1, y1, x2 - x1, y2 - y1)

    @property
    def horizontal(self) -> bool:
        return self.a[1] == self.b[1]

    def contem(self, p: Ponto) -> bool:
        c = self.caixa
        return c.x <= p[0] <= c.x2 and c.y <= p[1] <= c.y2


def _segmentos(a: ArestaPosicionada) -> list[_Segmento]:
    return [_Segmento(a.id, k, p, q) for k, (p, q) in enumerate(zip(a.pontos, a.pontos[1:]))]


DISTANCIA_PARALELA_MINIMA = 6  # linhas mais próximas que isso parecem uma só
FOLGA_TITULO = 1  # texto mais perto que isso da borda da faixa encosta na linha
PONTA_COMPRIMENTO = 10  # a seta do bpmn-js tem 7,5px; a folga separa pontas vizinhas
PONTA_MEIA_LARGURA = 4


def _distancia_paralela(s: _Segmento, t: _Segmento) -> int | None:
    """Distância entre dois segmentos paralelos cujas projeções se cruzam; None se não se aplica."""
    if s.horizontal != t.horizontal:
        return None
    eixo, outro = (1, 0) if s.horizontal else (0, 1)
    a1, a2 = sorted((s.a[outro], s.b[outro]))
    b1, b2 = sorted((t.a[outro], t.b[outro]))
    if a1 > b2 or b1 > a2:
        return None
    return abs(s.a[eixo] - t.a[eixo])


def ponta_de_seta(a: ArestaPosicionada) -> Caixa:
    """Área da ponta de seta no fim da aresta, alinhada ao último segmento."""
    (x0, y0), (x1, y1) = a.pontos[-2], a.pontos[-1]
    c, m = PONTA_COMPRIMENTO, PONTA_MEIA_LARGURA
    if y0 == y1:
        return Caixa(x1 - c if x1 > x0 else x1, y1 - m, c, 2 * m)
    return Caixa(x1 - m, y1 - c if y1 > y0 else y1, 2 * m, c)


def verificar_layout(layout: Layout) -> list[str]:
    """Lista toda sobreposição de figura, texto ou seta. Vazio significa leitura limpa."""
    erros: list[str] = []
    nos = layout.nos
    lanes = {ln.id: ln for ln in layout.lanes}

    for n, m in combinations(nos, 2):
        if n.caixa.intersecta(m.caixa):
            erros.append(f"nós {n.id} e {m.id} se sobrepõem")
    for n in nos:
        lane = lanes.get(n.lane)
        if lane is None or not lane.area_util.contem(n.caixa):
            erros.append(f"nó {n.id} fora da lane {n.lane}")

    segmentos: list[_Segmento] = []
    for a in layout.arestas:
        proprios = _segmentos(a)
        if not proprios:
            erros.append(f"aresta {a.id} sem segmentos")
        ultimo = len(proprios) - 1
        for s in proprios:
            if s.a == s.b:
                erros.append(f"aresta {a.id}: segmento {s.indice} degenerado")
            elif s.a[0] != s.b[0] and s.a[1] != s.b[1]:
                erros.append(f"aresta {a.id}: segmento {s.indice} não ortogonal")
            for n in nos:
                extremo = (s.indice == 0 and n.id == a.origem) or (s.indice == ultimo and n.id == a.destino)
                if not extremo and s.caixa.intersecta(n.caixa):
                    erros.append(f"aresta {a.id} atravessa o nó {n.id}")
        segmentos += proprios

    for s, t in combinations(segmentos, 2):
        if s.aresta == t.aresta:
            continue
        distancia = _distancia_paralela(s, t)
        if distancia == 0:
            erros.append(f"arestas {s.aresta} e {t.aresta} têm segmentos colineares sobrepostos")
        elif distancia is not None and distancia < DISTANCIA_PARALELA_MINIMA:
            erros.append(f"arestas {s.aresta} e {t.aresta} correm paralelas a {distancia}px")
        elif any(t.contem(p) for p in (s.a, s.b)) or any(s.contem(p) for p in (t.a, t.b)):
            erros.append(f"arestas {s.aresta} e {t.aresta} se encostam em T")

    pontas = [(a.id, ponta_de_seta(a)) for a in layout.arestas if len(a.pontos) >= 2]
    for (id1, p1), (id2, p2) in combinations(pontas, 2):
        if p1.intersecta(p2):
            erros.append(f"pontas de seta de {id1} e {id2} se sobrepõem")
    for aresta_id, ponta in pontas:
        erros += [
            f"ponta de seta de {aresta_id} toca a aresta {s.aresta}"
            for s in segmentos
            if s.aresta != aresta_id and ponta.intersecta(s.caixa)
        ]

    faixas = [
        (f"título da lane {ln.id}", Caixa(ln.caixa.x, ln.caixa.y, ln.banda_titulo, ln.caixa.h), ln.rotulo)
        for ln in layout.lanes
    ]
    if layout.lanes:
        p = layout.participante
        faixas.append(
            ("título do participante", Caixa(p.x, p.y, layout.lanes[0].caixa.x - p.x, p.h), layout.rotulo)
        )
    for nome, faixa, r in faixas:
        f = FOLGA_TITULO
        if r is not None and not Caixa(faixa.x + f, faixa.y + f, faixa.w - 2 * f, faixa.h - 2 * f).contem(r):
            erros.append(f"{nome} encosta na borda da faixa de {faixa.w}px: precisa caber em uma linha")

    rotulos = [(nome, r) for nome, _, r in faixas if r]
    rotulos += [(f"rótulo da aresta {a.id}", a.rotulo) for a in layout.arestas if a.rotulo]
    rotulos += [(f"rótulo do nó {n.id}", n.rotulo) for n in nos if n.rotulo]
    for nome, r in rotulos:
        erros += [f"{nome} sobrepõe o nó {n.id}" for n in nos if r.intersecta(n.caixa)]
        erros += [f"{nome} sobrepõe a aresta {s.aresta}" for s in segmentos if r.intersecta(s.caixa)]
        erros += [f"{nome} sobrepõe a ponta de seta de {a}" for a, p in pontas if r.intersecta(p)]
    for (nome1, r1), (nome2, r2) in combinations(rotulos, 2):
        if r1.intersecta(r2):
            erros.append(f"{nome1} sobrepõe {nome2}")
    return erros
