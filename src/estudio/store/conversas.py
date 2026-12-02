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
ACAO_APAGADA = "conversa.apagada"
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

    def _registrados(self, ws: Workspace, entrevista_id: str) -> list[str]:
        registrados: list[str] = []
        for e in log_do_projeto(ws, self._relogio).consultar(acao="conversa", entrevista_id=entrevista_id):
            if e.acao == ACAO_APAGADA:
                registrados = []
            elif e.acao == ACAO_TURNO:
                registrados.append(str(e.detalhes.get("sha256")))
        return registrados

    def _exigir_contagem(self, linhas: list[bytes], registrados: list[str], entrevista_id: str) -> None:
        if len(linhas) != len(registrados):
            raise ConversaAdulterada(
                f"a conversa de {entrevista_id} tem {len(linhas)} turno(s) no arquivo e {len(registrados)} "
                "na auditoria"
            )

    def acrescentar(self, ws: Workspace, usuario: str, entrevista_id: str, turno: Turno) -> str:
        linha = _TURNO.dump_json(turno)
        alvo = self.arquivo(ws.slug, entrevista_id)
        with ws.exclusivo():
            registrados = self._registrados(ws, entrevista_id)
            self._exigir_contagem(self._linhas(ws.slug, entrevista_id), registrados, entrevista_id)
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
                detalhes={"n": len(registrados) + 1, "tipo": turno.tipo, "sha256": h},
            )
        return h

    def conferir(self, ws: Workspace, entrevista_id: str) -> None:
        with ws.exclusivo():
            registrados = self._registrados(ws, entrevista_id)
            linhas = self._linhas(ws.slug, entrevista_id)
        self._exigir_contagem(linhas, registrados, entrevista_id)
        for n, (linha, auditoria) in enumerate(zip(linhas, registrados, strict=True), start=1):
            if sha256_linha(linha) != auditoria:
                raise ConversaAdulterada(
                    f"o turno {n} da conversa de {entrevista_id} não casa com a auditoria"
                )

    def apagar(self, ws: Workspace, usuario: str, entrevista_id: str, *, motivo: str) -> None:
        with ws.exclusivo():
            turnos = len(self._linhas(ws.slug, entrevista_id))
            log_do_projeto(ws, self._relogio).registrar(
                usuario,
                ACAO_APAGADA,
                projeto=ws.slug,
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={"turnos": turnos, "motivo": motivo},
            )
            self.arquivo(ws.slug, entrevista_id).unlink(missing_ok=True)
