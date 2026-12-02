"""Conversa do chat, fora do Git até a análise: `<dados>/conversas/<projeto>/<ENT>.jsonl`, uma linha por turno.

O arquivo só cresce. A cada linha gravada, o log de auditoria do projeto recebe um evento `conversa.turno` com o
sha256 da linha, sem o texto. Na análise, `conferir` refaz os hashes do arquivo e recusa a conversa que não casa
com a auditoria. Linha e evento são gravados sob a trava do workspace: duas abas não se sobrescrevem.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from estudio.domain.models import Turno
from estudio.store.auditoria import log_do_projeto
from estudio.store.workspace import Workspace

ACAO_TURNO = "conversa.turno"
_TURNO: TypeAdapter[Turno] = TypeAdapter(Turno)


class ConversaAdulterada(Exception):
    pass


def sha256_linha(linha: bytes) -> str:
    return hashlib.sha256(linha).hexdigest()


def _agora() -> datetime:
    return datetime.now(UTC)


class Conversas:
    def __init__(self, raiz: Path, relogio: Callable[[], datetime] = _agora):
        self.raiz = raiz
        self._relogio = relogio

    def arquivo(self, projeto_id: str, entrevista_id: str) -> Path:
        return self.raiz / projeto_id / f"{entrevista_id}.jsonl"

    def _linhas(self, projeto_id: str, entrevista_id: str) -> list[bytes]:
        try:
            return self.arquivo(projeto_id, entrevista_id).read_bytes().splitlines()
        except FileNotFoundError:
            return []

    def ler(self, projeto_id: str, entrevista_id: str) -> list[Turno]:
        turnos = []
        for n, linha in enumerate(self._linhas(projeto_id, entrevista_id), start=1):
            try:
                turnos.append(_TURNO.validate_json(linha))
            except ValidationError as e:
                raise ValueError(f"conversa de {entrevista_id}: a linha {n} não é um turno válido") from e
        return turnos

    def acrescentar(self, ws: Workspace, usuario: str, entrevista_id: str, turno: Turno) -> str:
        """Grava o turno e registra o hash da linha na auditoria do projeto. Devolve o hash."""
        linha = _TURNO.dump_json(turno)
        alvo = self.arquivo(ws.slug, entrevista_id)
        with ws.exclusivo():
            n = len(self._linhas(ws.slug, entrevista_id)) + 1
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with alvo.open("ab") as f:
                f.write(linha + b"\n")
                f.flush()
                os.fsync(f.fileno())
            h = sha256_linha(linha)
            log_do_projeto(ws, self._relogio).registrar(
                usuario,
                ACAO_TURNO,
                projeto=ws.slug,
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={"n": n, "tipo": turno.tipo, "sha256": h},
            )
        return h

    def conferir(self, ws: Workspace, entrevista_id: str) -> None:
        """Os hashes do arquivo, na ordem, são os da auditoria desde o último turno 1 desta entrevista."""
        registrados: list[str] = []
        for e in log_do_projeto(ws, self._relogio).consultar(acao=ACAO_TURNO, entrevista_id=entrevista_id):
            registrados = [] if e.detalhes.get("n") == 1 else registrados
            registrados.append(str(e.detalhes.get("sha256")))
        with ws.exclusivo():
            no_arquivo = [sha256_linha(linha) for linha in self._linhas(ws.slug, entrevista_id)]
        if len(no_arquivo) != len(registrados):
            raise ConversaAdulterada(
                f"a conversa de {entrevista_id} tem {len(no_arquivo)} turno(s) no arquivo e {len(registrados)} "
                "na auditoria"
            )
        for n, (arquivo, auditoria) in enumerate(zip(no_arquivo, registrados, strict=True), start=1):
            if arquivo != auditoria:
                raise ConversaAdulterada(
                    f"o turno {n} da conversa de {entrevista_id} não casa com a auditoria"
                )

    def apagar(self, projeto_id: str, entrevista_id: str) -> None:
        self.arquivo(projeto_id, entrevista_id).unlink(missing_ok=True)
