"""Ajuste de estado feito pelo teste direto no repositório do projeto, com o evento de auditoria que a R0 exige."""

from collections.abc import Iterator
from contextlib import contextmanager

from estudio.domain.models import Projeto, Usuario
from estudio.store import Workspace
from estudio.store.auditoria import log_do_projeto

ACAO_AJUSTE = "teste.ajuste"


@contextmanager
def ajuste(ws: Workspace, usuario: Usuario, mensagem: str, **kw) -> Iterator[Workspace]:
    """`ws.transacao` com um evento `teste.ajuste` na trilha: o teste monta estado sem passar por um caso de uso."""
    with ws.transacao(usuario, mensagem, **kw) as w:
        yield w
        log_do_projeto(ws).registrar(
            usuario.login, ACAO_AJUSTE, projeto=ws.slug, detalhes={"mensagem": mensagem}
        )


def criar_auditado(ws: Workspace, projeto: Projeto, usuario: Usuario) -> str:
    """`ws.criar` com o evento `projeto.criar`, como `Estudio.criar_projeto` grava."""
    return ws.criar(
        projeto,
        usuario,
        lambda w: log_do_projeto(w).registrar(
            usuario.login, "projeto.criar", projeto=w.slug, alvo=projeto.id
        ),
    )
