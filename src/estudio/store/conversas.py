from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from estudio.domain.models import Turno
from estudio.store.auditoria import log_do_projeto
from estudio.store.workspace import Workspace

log = logging.getLogger(__name__)
ACAO_TURNO = "conversa.turno"
ACAO_APAGADA = "conversa.apagada"
_TURNO: TypeAdapter[Turno] = TypeAdapter(Turno)


class ConversaIlegivel(Exception):
    pass


class ConversaAdulterada(ConversaIlegivel):
    pass


def sha256_linha(linha: bytes) -> str:
    return hashlib.sha256(linha).hexdigest()


def _casam(linhas: list[bytes], registrados: list[str]) -> bool:
    return all(sha256_linha(linha) == h for linha, h in zip(linhas, registrados, strict=True))


def _agora() -> datetime:
    return datetime.now(UTC)


class Conversas:
    def __init__(self, raiz: Path, relogio: Callable[[], datetime] = _agora):
        self.raiz = raiz
        self._relogio = relogio

    def arquivo(self, projeto_id: str, entrevista_id: str) -> Path:
        return self.raiz / projeto_id / f"{entrevista_id}.jsonl"

    def _registrados(self, ws: Workspace, entrevista_id: str) -> list[str]:
        registrados: list[str] = []
        for e in log_do_projeto(ws, self._relogio).consultar(acao="conversa", entrevista_id=entrevista_id):
            if e.acao == ACAO_APAGADA:
                registrados = []
            elif e.acao == ACAO_TURNO:
                registrados.append(str(e.detalhes.get("sha256")))
        return registrados

    def _confirmadas(self, ws: Workspace, entrevista_id: str) -> list[bytes]:
        alvo = self.arquivo(ws.slug, entrevista_id)
        try:
            dados = alvo.read_bytes()
        except FileNotFoundError:
            dados = b""
        completas, quebra, rasgada = dados.rpartition(b"\n")
        linhas = completas.split(b"\n") if quebra else []
        registrados = self._registrados(ws, entrevista_id)
        sem_evento = len(linhas) == len(registrados) + 1 and _casam(linhas[:-1], registrados)
        if sem_evento:
            linhas.pop()
        if rasgada or sem_evento:
            log.warning(
                "conversa de %s: %s descartada do arquivo",
                entrevista_id,
                "gravação interrompida" if rasgada else f"turno {len(linhas) + 1} sem evento na auditoria",
            )
            with alvo.open("r+b") as f:
                f.truncate(sum(len(linha) + 1 for linha in linhas))
                os.fsync(f.fileno())
        if len(linhas) != len(registrados):
            raise ConversaAdulterada(
                f"a conversa de {entrevista_id} tem {len(linhas)} turno(s) no arquivo e {len(registrados)} "
                "na auditoria"
            )
        for n, (linha, auditoria) in enumerate(zip(linhas, registrados, strict=True), start=1):
            if sha256_linha(linha) != auditoria:
                raise ConversaAdulterada(
                    f"o turno {n} da conversa de {entrevista_id} não casa com a auditoria"
                )
        return linhas

    def ler(self, ws: Workspace, entrevista_id: str) -> list[Turno]:
        with ws.exclusivo():
            linhas = self._confirmadas(ws, entrevista_id)
        turnos = []
        for n, linha in enumerate(linhas, start=1):
            try:
                turnos.append(_TURNO.validate_json(linha))
            except ValidationError as e:
                raise ConversaIlegivel(
                    f"conversa de {entrevista_id}: a linha {n} não é um turno válido"
                ) from e
        return turnos

    def acrescentar(self, ws: Workspace, usuario: str, entrevista_id: str, turno: Turno) -> str:
        linha = _TURNO.dump_json(turno)
        alvo = self.arquivo(ws.slug, entrevista_id)
        with ws.exclusivo():
            n = len(self._confirmadas(ws, entrevista_id)) + 1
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

    def existe(self, ws: Workspace, entrevista_id: str) -> bool:
        with ws.exclusivo():
            return self.arquivo(ws.slug, entrevista_id).exists() or bool(self._registrados(ws, entrevista_id))

    def apagar(self, ws: Workspace, usuario: str, entrevista_id: str, *, motivo: str) -> None:
        with ws.exclusivo():
            if not self.existe(ws, entrevista_id):
                return
            turnos = len(self._registrados(ws, entrevista_id))
            self.arquivo(ws.slug, entrevista_id).unlink(missing_ok=True)
            log_do_projeto(ws, self._relogio).registrar(
                usuario,
                ACAO_APAGADA,
                projeto=ws.slug,
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={"turnos": turnos, "motivo": motivo},
            )
