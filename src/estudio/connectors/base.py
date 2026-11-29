from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from estudio.domain.models import Requisito


@dataclass(frozen=True, slots=True)
class ResultadoBusca:
    fonte: str
    titulo: str
    trecho: str
    url: str
    ref: str


@dataclass(frozen=True, slots=True)
class ItemTrabalho:
    ref_externa: str
    url: str


@dataclass(frozen=True, slots=True)
class PaginaWiki:
    ref: str
    url: str


class CausaErro(StrEnum):
    AUTENTICACAO = "autenticacao"
    NAO_ENCONTRADO = "nao_encontrado"
    LIMITE_TAXA = "limite_taxa"
    INDISPONIVEL = "indisponivel"
    RESPOSTA_INVALIDA = "resposta_invalida"


class ErroConector(Exception):
    def __init__(self, conector: str, causa: CausaErro, mensagem: str, status: int | None = None):
        super().__init__(f"[{conector}] {causa.value}: {mensagem}")
        self.conector = conector
        self.causa = causa
        self.mensagem = mensagem
        self.status = status


class FonteConhecimento(Protocol):
    @property
    def nome(self) -> str: ...

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]: ...


class RastreadorTrabalho(Protocol):
    """Publica requisitos aprovados (passo 7).

    Idempotente: o item leva o rótulo `req-<ID>`; se já existe no projeto, é atualizado.
    `projeto` é a chave do projeto no rastreador (chave Jira ou nome do projeto no Azure DevOps).
    """

    def publicar_requisito(self, req: Requisito, projeto: str) -> ItemTrabalho: ...


class Wiki(Protocol):
    """Publica páginas (passo 7). Cria ou atualiza.

    `caminho` é a identidade estável da página (ex.: `credito-pj/requisitos/RF-0001`); `titulo` é o
    nome exibido. Uma mesma chamada repetida atualiza a mesma página.
    """

    def publicar_pagina(self, caminho: str, titulo: str, markdown: str) -> PaginaWiki: ...


def rotulo_requisito(req: Requisito) -> str:
    return f"req-{req.id}"
