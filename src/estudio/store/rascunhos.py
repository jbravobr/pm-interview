"""Rascunho ainda sem commit, fora do Git: `<dados>/rascunhos/<projeto>/<PRG>.json`.

O autosave forçado que passa do limite de commits grava aqui, e não na cópia de trabalho do projeto:
assim o texto não entra no commit de outra pessoa nem some no `reset --hard` de uma transação que
falhou. O texto entra na `Pergunta`, numa transação com o autor certo, no próximo commit de rascunho
ou no envio da resposta. Então o arquivo é apagado.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from estudio.domain.models import Pergunta, StatusPergunta


class RascunhoPendente(BaseModel):
    model_config = ConfigDict(frozen=True)

    texto: str  # vazio: o rascunho foi apagado
    autor: str
    ts: datetime


class Pendentes:
    """Quem grava segura a trava do workspace do projeto. A leitura não trava: a troca é atômica."""

    def __init__(self, raiz: Path):
        self.raiz = raiz

    def _caminho(self, projeto_id: str, pergunta_id: str) -> Path:
        return self.raiz / projeto_id / f"{pergunta_id}.json"

    def ler(self, projeto_id: str, pergunta_id: str) -> RascunhoPendente | None:
        try:
            return RascunhoPendente.model_validate_json(self._caminho(projeto_id, pergunta_id).read_bytes())
        except FileNotFoundError:
            return None

    def gravar(self, projeto_id: str, pergunta_id: str, rascunho: RascunhoPendente) -> None:
        alvo = self._caminho(projeto_id, pergunta_id)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("wb", dir=alvo.parent, suffix=".tmp", delete=False) as tmp:
            tmp.write(rascunho.model_dump_json().encode("utf-8"))
        os.replace(tmp.name, alvo)

    def apagar(self, projeto_id: str, pergunta_id: str) -> None:
        self._caminho(projeto_id, pergunta_id).unlink(missing_ok=True)

    def aplicar(self, projeto_id: str, p: Pergunta) -> Pergunta:
        """A pergunta como a tela e a retomada a veem: numa pergunta aberta, o pendente vence o gravado."""
        r = self.ler(projeto_id, p.id) if p.status is StatusPergunta.ABERTA else None
        if r is None:
            return p
        return p.model_copy(
            update={
                "rascunho": r.texto or None,
                "rascunho_por": r.autor if r.texto else None,
                "rascunho_em": r.ts if r.texto else None,
            }
        )
