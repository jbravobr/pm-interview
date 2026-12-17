"""Remoção de PII antes do LLM e do Git. `RedatorRegexBR` no sandbox; no banco, Azure AI Language PII."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Protocol

from estudio.domain.models import SegmentoTranscricao


@dataclass(frozen=True)
class Redacao:
    texto: str
    remocoes: Counter[str] = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.remocoes.values())


class Redator(Protocol):
    def redigir(self, texto: str) -> Redacao: ...


def _digitos(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def cpf_valido(s: str) -> bool:
    d = _digitos(s)
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for tamanho in (9, 10):
        dv = sum(d[i] * (tamanho + 1 - i) for i in range(tamanho)) * 10 % 11 % 10
        if dv != d[tamanho]:
            return False
    return True


def cnpj_valido(s: str) -> bool:
    d = _digitos(s)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for tamanho in (12, 13):
        resto = sum(a * b for a, b in zip(d[:tamanho], pesos[13 - tamanho :], strict=True)) % 11
        if (0 if resto < 2 else 11 - resto) != d[tamanho]:
            return False
    return True


def luhn_valido(s: str) -> bool:
    d = _digitos(s)
    if not 13 <= len(d) <= 19 or not any(d):
        return False
    soma = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        soma += n
    return soma % 10 == 0


@dataclass(frozen=True)
class _Regra:
    rotulo: str
    padrao: re.Pattern[str]
    valida: Callable[[str], bool] | None = None
    grupo: int = 0  # 0 = troca o casamento inteiro; n = troca só o grupo n (mantém o rótulo "agência")


_NUM = r"(?:n[ºo°.]?\s*)?:?\s*"
# Separador entre blocos de dígitos: ponto, barra ou hífen, ou qualquer quantidade de espaço. Com um espaço só,
# "836  159  274  19" escapava, e a transcrição do chat, que junta os espaços, gravava o CPF legível.
_PT, _BR, _HF = r"(?:\.|\s+)?", r"(?:/|\s+)?", r"(?:-|\s+)?"
REGRAS: tuple[_Regra, ...] = (
    _Regra("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    _Regra(
        "CNPJ",
        re.compile(rf"(?<!\d)\d{{2}}{_PT}\d{{3}}{_PT}\d{{3}}{_BR}\d{{4}}{_HF}\d{{2}}(?!\d)"),
        cnpj_valido,
    ),
    _Regra("CPF", re.compile(rf"(?<!\d)\d{{3}}{_PT}\d{{3}}{_PT}\d{{3}}{_HF}\d{{2}}(?!\d)"), cpf_valido),
    _Regra("CARTAO", re.compile(r"(?<![\d-])(?:\d(?:-|\s+)?){12,18}\d(?![\d-])"), luhn_valido),
    _Regra(
        "TELEFONE",
        re.compile(
            r"(?<![\w(])(?:\+55\s?)?(?:\(\d{2}\)\s?\d{4,5}[\s-]?\d{4}|\d{2}\s\d{4,5}[\s-]\d{4}|\d{4,5}-\d{4}"
            r"|(?<=\+55)\d{10,11})(?!\d)"
        ),
    ),
    _Regra(
        "AGENCIA",
        re.compile(rf"\b(?:ag[eê]ncia|ag)\b\.?\s*{_NUM}(\d{{3,5}}(?:-\d)?)(?!\d)", re.IGNORECASE),
        grupo=1,
    ),
    _Regra(
        "CONTA",
        re.compile(
            rf"\b(?:conta(?:\s+corrente|\s+poupan[cç]a)?|c/c)\b\.?\s*{_NUM}(\d{{3,12}}(?:-[\dxX])?)(?!\d)",
            re.IGNORECASE,
        ),
        grupo=1,
    ),
)


class RedatorRegexBR:
    def redigir(self, texto: str) -> Redacao:
        remocoes: Counter[str] = Counter()
        for regra in REGRAS:
            texto = regra.padrao.sub(lambda m, r=regra: _trocar(m, r, remocoes), texto)
        return Redacao(texto, remocoes)


def _trocar(m: re.Match[str], regra: _Regra, remocoes: Counter[str]) -> str:
    alvo = m.group(regra.grupo)
    if regra.valida and not regra.valida(alvo):
        return m.group(0)
    remocoes[regra.rotulo] += 1
    inicio, fim = m.start(regra.grupo) - m.start(), m.end(regra.grupo) - m.start()
    return f"{m.group(0)[:inicio]}[{regra.rotulo}]{m.group(0)[fim:]}"


def redigir_segmentos(
    segmentos: Iterable[SegmentoTranscricao], redator: Redator
) -> tuple[list[SegmentoTranscricao], Counter[str]]:
    total: Counter[str] = Counter()
    saida = []
    for s in segmentos:
        texto = redator.redigir(s.texto)
        falante = redator.redigir(s.falante) if s.falante else None
        total.update(texto.remocoes)
        if falante:
            total.update(falante.remocoes)
        saida.append(
            s.model_copy(update={"texto": texto.texto, "falante": falante.texto if falante else None})
        )
    return saida, total
