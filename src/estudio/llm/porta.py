"""Porta LLM e fronteira de validação da saída."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from estudio.domain.models import UsoLLM

log = logging.getLogger(__name__)

M = TypeVar("M", bound=BaseModel)
_MAX_ERROS = 30


@dataclass(frozen=True)
class LLMInfo:
    provedor: str
    modelo: str


@dataclass(frozen=True)
class RespostaLLM:
    """O objeto JSON devolvido pelo modelo e o uso medido da chamada."""

    dados: dict
    uso: UsoLLM


class LLM(Protocol):
    info: LLMInfo

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM: ...


class ErroLLM(Exception):
    """`uso` vem preenchido quando o provedor respondeu e cobrou antes da falha (truncamento, recusa)."""

    uso: UsoLLM | None = None


class ErroProvedor(ErroLLM):
    """Falha de rede, HTTP, recusa ou resposta truncada. Não é corrigível reenviando erros ao modelo."""

    def __init__(self, mensagem: str, status: int | None = None):
        super().__init__(mensagem)
        self.status = status


class RespostaMalformada(ErroLLM):
    """O modelo respondeu, mas sem o JSON pedido. Conta como erro de validação."""


class SaidaInvalida(ErroLLM):
    def __init__(self, tarefa: str, erros: list[str], saida: BaseModel | None = None):
        super().__init__(f"tarefa '{tarefa}': saída inválida após nova tentativa: {erros[:3]}")
        self.tarefa = tarefa
        self.erros = erros
        self.saida = saida


def gerar_validado(
    llm: LLM,
    tarefa: str,
    sistema: str,
    usuario: str,
    modelo: type[M],
    verificar: Callable[[M], list[str]] = lambda _: [],
) -> M:
    """Chama o LLM e valida com o modelo da tarefa e com `verificar`. Uma nova tentativa com os erros, depois
    `SaidaInvalida`."""
    schema = modelo.model_json_schema()
    try:
        saida = modelo.model_validate(llm.gerar_json(tarefa, sistema, usuario, schema).dados)
        if not (erros := verificar(saida)):
            return saida
    except (ValidationError, RespostaMalformada) as e:
        erros = _erros(e)
    log.warning("tarefa %s: saída inválida (%d erros), nova tentativa", tarefa, len(erros))
    correcao = "\n".join(
        [
            usuario,
            "",
            "# Erros de validação da sua resposta anterior",
            *(f"- {e}" for e in erros),
            "Corrija todos e responda de novo com o JSON completo.",
        ]
    )
    try:
        saida = modelo.model_validate(llm.gerar_json(tarefa, sistema, correcao, schema).dados)
    except (ValidationError, RespostaMalformada) as e:
        raise SaidaInvalida(tarefa, _erros(e)) from e
    if erros := verificar(saida):
        raise SaidaInvalida(tarefa, erros, saida)
    return saida


def _erros(e: ValidationError | RespostaMalformada) -> list[str]:
    if isinstance(e, RespostaMalformada):
        return [str(e)]
    return [
        f"{'.'.join(str(p) for p in err['loc']) or '(raiz)'}: {err['msg']}" for err in e.errors()[:_MAX_ERROS]
    ]
