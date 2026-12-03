from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from estudio.domain.models import Turno
from estudio.store.auditoria import ErroAuditoria, log_do_projeto
from estudio.store.workspace import Workspace

log = logging.getLogger(__name__)
ACAO_TURNO = "conversa.turno"
ACAO_APAGADA = "conversa.apagada"
ACAO_DESCARTADO = "conversa.turno_descartado"
_TURNO: TypeAdapter[Turno] = TypeAdapter(Turno)


class ConversaIlegivel(Exception):
    pass


class ConversaAdulterada(ConversaIlegivel):
    pass


def sha256_linha(linha: bytes) -> str:
    return hashlib.sha256(linha).hexdigest()


@dataclass(frozen=True)
class _Visao:
    linhas: list[bytes]
    sobra: bytes = b""
    sem_quebra: bool = False


def _conferir(dados: bytes, registrados: list[str], entrevista_id: str) -> _Visao:
    linhas = dados.split(b"\n")
    sem_quebra = linhas[-1] != b""
    if not sem_quebra:
        linhas.pop()
    if len(linhas) < len(registrados):
        raise ConversaAdulterada(
            f"a conversa de {entrevista_id} tem {len(linhas)} turno(s) no arquivo e {len(registrados)} "
            "na auditoria"
        )
    confirmadas, resto = linhas[: len(registrados)], linhas[len(registrados) :]
    for n, (linha, auditoria) in enumerate(zip(confirmadas, registrados, strict=True), start=1):
        if sha256_linha(linha) != auditoria:
            raise ConversaAdulterada(f"o turno {n} da conversa de {entrevista_id} não casa com a auditoria")
    if len(resto) > 1:
        raise ConversaAdulterada(
            f"a conversa de {entrevista_id} tem {len(resto)} linhas sem evento na auditoria depois do turno "
            f"{len(confirmadas)}"
        )
    if not resto:
        return _Visao(confirmadas, sem_quebra=sem_quebra)
    return _Visao(confirmadas, sobra=resto[0] if sem_quebra else resto[0] + b"\n")


def _agora() -> datetime:
    return datetime.now(UTC)


class Conversas:
    def __init__(self, raiz: Path, relogio: Callable[[], datetime] = _agora):
        self.raiz = raiz
        self._relogio = relogio

    def arquivo(self, projeto_id: str, entrevista_id: str) -> Path:
        return self.raiz / projeto_id / f"{entrevista_id}.jsonl"

    def _apagando(self, projeto_id: str, entrevista_id: str) -> Path:
        return self.arquivo(projeto_id, entrevista_id).with_suffix(".apagando")

    def _registrados(self, ws: Workspace, entrevista_id: str) -> list[str]:
        try:
            eventos = log_do_projeto(ws, self._relogio).consultar(
                acao="conversa", entrevista_id=entrevista_id
            )
        except ErroAuditoria as e:
            raise ConversaIlegivel(f"a auditoria do projeto não pôde ser lida: {e}") from e
        registrados: list[str] = []
        for e in eventos:
            if e.acao == ACAO_APAGADA:
                registrados = []
            elif e.acao == ACAO_TURNO:
                registrados.append(str(e.detalhes.get("sha256")))
        return registrados

    def _visao(self, ws: Workspace, entrevista_id: str) -> _Visao:
        if self._apagando(ws.slug, entrevista_id).exists():
            return _Visao([])
        try:
            dados = self.arquivo(ws.slug, entrevista_id).read_bytes()
        except FileNotFoundError:
            dados = b""
        return _conferir(dados, self._registrados(ws, entrevista_id), entrevista_id)

    def ler(self, ws: Workspace, entrevista_id: str) -> list[Turno]:
        with ws.exclusivo():
            linhas = self._visao(ws, entrevista_id).linhas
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
            if self._apagando(ws.slug, entrevista_id).exists():
                self.apagar(
                    ws,
                    usuario,
                    entrevista_id,
                    motivo="apagamento interrompido, concluído antes do turno novo",
                )
            visao = self._visao(ws, entrevista_id)
            n = len(visao.linhas) + 1
            if visao.sobra:
                self._descartar_sobra(ws, usuario, entrevista_id, n, visao.sobra)
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with alvo.open("ab") as f:
                f.write((b"\n" if visao.sem_quebra else b"") + linha + b"\n")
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

    def _descartar_sobra(self, ws: Workspace, usuario: str, entrevista_id: str, n: int, sobra: bytes) -> None:
        log.warning(
            "conversa de %s: linha %d sem evento na auditoria descartada antes do turno novo",
            entrevista_id,
            n,
        )
        log_do_projeto(ws, self._relogio).registrar(
            usuario,
            ACAO_DESCARTADO,
            projeto=ws.slug,
            entrevista_id=entrevista_id,
            alvo=entrevista_id,
            detalhes={"n": n, "sha256": sha256_linha(sobra.removesuffix(b"\n"))},
        )
        with self.arquivo(ws.slug, entrevista_id).open("r+b") as f:
            f.truncate(f.seek(0, os.SEEK_END) - len(sobra))
            os.fsync(f.fileno())

    def versao(self, ws: Workspace, entrevista_id: str) -> str:
        with ws.exclusivo():
            registrados = self._registrados(ws, entrevista_id)
        return f"{len(registrados)}-{registrados[0][:16]}" if registrados else "0"

    def existe(self, ws: Workspace, entrevista_id: str) -> bool:
        with ws.exclusivo():
            return (
                self.arquivo(ws.slug, entrevista_id).exists()
                or self._apagando(ws.slug, entrevista_id).exists()
                or bool(self._registrados(ws, entrevista_id))
            )

    def apagar(self, ws: Workspace, usuario: str, entrevista_id: str, *, motivo: str) -> None:
        with ws.exclusivo():
            alvo, apagando = self.arquivo(ws.slug, entrevista_id), self._apagando(ws.slug, entrevista_id)
            registrados = self._registrados(ws, entrevista_id)
            havia = alvo.exists()
            if havia:
                alvo.replace(apagando)
            if havia or registrados:
                log_do_projeto(ws, self._relogio).registrar(
                    usuario,
                    ACAO_APAGADA,
                    projeto=ws.slug,
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={"turnos": len(registrados), "motivo": motivo},
                )
            apagando.unlink(missing_ok=True)
