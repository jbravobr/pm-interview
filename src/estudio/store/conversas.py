"""Conversa do chat, fora do Git até a análise: `<dados>/conversas/<projeto>/<ENT>.jsonl`, uma linha por turno.

O arquivo só cresce. A cada linha gravada, o log de auditoria do projeto recebe um evento `conversa.turno` com o
sha256 da linha, sem o texto. A auditoria é a referência: o número do turno sai dela, e a conversa só recomeça
depois de um `conversa.apagada`. Na análise, `conferir` refaz os hashes do arquivo e recusa a conversa que não casa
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
        """Os hashes da conversa atual na auditoria: os turnos desde o último `apagar` desta entrevista."""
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
        """Grava o turno e registra o hash da linha na auditoria do projeto. Devolve o hash.

        Recusa com `ConversaAdulterada` quando o arquivo não tem os turnos que a auditoria registrou: apagado ou
        truncado fora do Estúdio, a conversa não recomeça calada."""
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
        """Os hashes do arquivo, na ordem, são os da auditoria desde o último `apagar` desta entrevista."""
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
        """Apaga o arquivo e registra o recomeço na auditoria: só assim a próxima conversa começa do turno 1."""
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
