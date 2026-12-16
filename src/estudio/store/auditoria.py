"""Log de auditoria só de acréscimo, em JSONL encadeado por hash.

Cada linha é um `EventoAuditoria`. `hash` é o sha256 do JSON canônico do evento sem o campo `hash`
(chaves ordenadas, sem espaços, UTF-8), e `hash_anterior` é o `hash` da linha anterior, ou 64 zeros
na primeira. Alterar, remover ou reordenar uma linha quebra a cadeia dali em diante.

Há dois logs. O do projeto fica em `<workspace>/auditoria/eventos.jsonl` e entra no Git do workspace
no próximo commit. O global fica em `<dados>/auditoria/app.jsonl`, fora do Git, para login, logout,
mudança de configuração e teste de conexão.

Os detalhes de um evento levam contagens, ids e textos curtos. Nunca levam segredo nem a transcrição.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import threading
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from estudio.domain.models import EventoAuditoria, UsoLLM
from estudio.store.workspace import ACAO_LLM, Workspace, trava_de  # noqa: F401 (ACAO_LLM: reexportada; a fonte é o workspace)

GENESE = "0" * 64
ACAO_RESPONDER = "pergunta.responder"
ACAO_RESOLVER_FONTE = "pergunta.resolver_fonte"
ACAO_ALTERAR = "pergunta.alterar"
ACAO_REABERTA = "pergunta.reaberta"
ACAO_IMPACTO = "pergunta.impacto_avaliado"
ACAO_RASCUNHO = "pergunta.rascunho"
ACAO_RASCUNHO_GRAVADO = "pergunta.rascunho_gravado"  # o commit do mesmo autor: não conta como participação
ARQUIVO_GLOBAL = Path("auditoria") / "app.jsonl"
_BLOCO = 64 * 1024
LIMITE_TEXTO = 4000  # caracteres por campo de texto nos detalhes
_FORMULA = ("=", "+", "-", "@", "\t", "\r")
# `json.dumps` com `ensure_ascii=False` deixa estes caracteres crus, e leitores de texto quebram linha
# neles. No arquivo eles saem como escape JSON; o hash continua sobre o JSON canônico.
_QUEBRAS_UNICODE = str.maketrans({"\x85": "\\u0085", " ": "\\u2028", " ": "\\u2029"})


class ErroAuditoria(Exception):
    pass


class CadeiaQuebrada(Exception):
    pass


class ResultadoIntegridade(BaseModel):
    model_config = ConfigDict(frozen=True)

    ok: bool
    linhas: int
    primeira_quebrada: int | None = None  # número da linha, a partir de 1
    motivo: str | None = None


def canonico(dados: dict) -> str:
    return json.dumps(dados, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def calcular_hash(dados_sem_hash: dict) -> str:
    return hashlib.sha256(canonico(dados_sem_hash).encode("utf-8")).hexdigest()


def _agora() -> datetime:
    return datetime.now(UTC)


class LogAuditoria:
    def __init__(self, arquivo: Path, trava: threading.RLock, relogio: Callable[[], datetime] = _agora):
        self.arquivo = arquivo
        self._trava = trava
        self._relogio = relogio

    def registrar(
        self,
        usuario: str,
        acao: str,
        *,
        projeto: str | None = None,
        entrevista_id: str | None = None,
        alvo: str | None = None,
        detalhes: dict[str, object] | None = None,
        uso_llm: UsoLLM | None = None,
    ) -> EventoAuditoria:
        with self._trava:
            rascunho = EventoAuditoria(
                ts=self._relogio(),
                usuario=usuario,
                acao=acao,
                projeto=projeto,
                entrevista_id=entrevista_id,
                alvo=alvo,
                detalhes=_limitar(detalhes or {}),
                uso_llm=uso_llm,
                hash_anterior=self._ultimo_hash(),
                hash="",
            )
            dados = rascunho.model_dump(mode="json", exclude={"hash"})
            evento = rascunho.model_copy(update={"hash": calcular_hash(dados)})
            linha = canonico({**dados, "hash": evento.hash}).translate(_QUEBRAS_UNICODE) + "\n"
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            with self.arquivo.open("a", encoding="utf-8", newline="\n") as f:
                f.write(linha)
                f.flush()
                os.fsync(f.fileno())
            return evento

    def _ultimo_hash(self) -> str:
        ultima = self._ultima_linha()
        if ultima is None:
            return GENESE
        try:
            valor = json.loads(ultima)["hash"]
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            raise ErroAuditoria(f"{self.arquivo.name}: a última linha não é um evento válido") from e
        if not isinstance(valor, str):
            raise ErroAuditoria(f"{self.arquivo.name}: a última linha não traz hash")
        return valor

    def _ultima_linha(self) -> bytes | None:
        """Lê o arquivo de trás para a frente, em blocos, até achar a última linha inteira."""
        if not self.arquivo.is_file():
            return None
        with self.arquivo.open("rb") as f:
            fim = f.seek(0, os.SEEK_END)
            lido = b""
            posicao = fim
            while posicao > 0:
                passo = min(_BLOCO, posicao)
                posicao -= passo
                f.seek(posicao)
                lido = f.read(passo) + lido
                conteudo = lido.rstrip(b"\n")
                if b"\n" in conteudo:
                    return conteudo.rsplit(b"\n", 1)[1]
            conteudo = lido.rstrip(b"\n")
            return conteudo or None

    def _linhas(self) -> list[str]:
        """Separa só em `\\n`: `str.splitlines` também quebraria em U+2028, U+2029, `\\x85` e outros."""
        with self._trava:
            if not self.arquivo.is_file():
                return []
            brutas = self.arquivo.read_bytes().split(b"\n")
        if brutas[-1] == b"":
            brutas.pop()
        return [b.decode("utf-8", errors="replace") for b in brutas]

    def eventos(self) -> list[EventoAuditoria]:
        eventos = []
        for n, linha in enumerate(self._linhas(), start=1):
            try:
                eventos.append(EventoAuditoria.model_validate_json(linha))
            except ValidationError as e:
                raise ErroAuditoria(f"{self.arquivo.name}: linha {n} não é um evento válido") from e
        return eventos

    def verificar_integridade(self) -> ResultadoIntegridade:
        anterior = GENESE
        linhas = self._linhas()
        for n, linha in enumerate(linhas, start=1):
            motivo = _problema(linha, anterior)
            if motivo:
                return ResultadoIntegridade(ok=False, linhas=len(linhas), primeira_quebrada=n, motivo=motivo)
            anterior = json.loads(linha)["hash"]
        return ResultadoIntegridade(ok=True, linhas=len(linhas))

    def consultar(
        self,
        *,
        usuario: str | None = None,
        acao: str | None = None,
        entrevista_id: str | None = None,
        desde: datetime | None = None,
        ate: datetime | None = None,
    ) -> list[EventoAuditoria]:
        """Filtros combinados por E. `acao` casa a ação exata ou o prefixo: `pergunta` casa `pergunta.responder`."""
        return [
            e
            for e in self.eventos()
            if (usuario is None or e.usuario == usuario)
            and (acao is None or e.acao == acao or e.acao.startswith(acao + "."))
            and (entrevista_id is None or e.entrevista_id == entrevista_id)
            and (desde is None or e.ts >= desde)
            and (ate is None or e.ts <= ate)
        ]

    def exportar_csv(self, eventos: Iterable[EventoAuditoria] | None = None) -> str:
        return exportar_csv(self.eventos() if eventos is None else eventos)


def _limitar(valor: object) -> object:
    """Corta cada texto dos detalhes em `LIMITE_TEXTO` caracteres, com a marca de truncado."""
    if isinstance(valor, str) and len(valor) > LIMITE_TEXTO:
        return f"{valor[:LIMITE_TEXTO]}…[truncado: {len(valor)} caracteres]"
    if isinstance(valor, dict):
        return {k: _limitar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [_limitar(v) for v in valor]
    return valor


def _problema(linha: str, anterior: str) -> str | None:
    try:
        dados = json.loads(linha)
    except json.JSONDecodeError:
        return "a linha não é JSON"
    if not isinstance(dados, dict) or not isinstance(dados.get("hash"), str):
        return "a linha não traz hash"
    try:
        EventoAuditoria.model_validate(dados)
    except ValidationError:
        return "a linha não segue o contrato EventoAuditoria"
    if dados["hash_anterior"] != anterior:
        return "hash_anterior não casa com o hash da linha anterior"
    hash_ = dados.pop("hash")
    if calcular_hash(dados) != hash_:
        return "o conteúdo não casa com o hash da linha"
    return None


_COLUNAS = (
    "ts", "usuario", "acao", "projeto", "entrevista_id", "alvo", "detalhes",
    "provedor", "modelo", "tarefa", "prompt_versao", "tokens_entrada", "tokens_saida",
    "tokens_cache_leitura", "tokens_cache_escrita", "custo_usd", "custo_origem", "duracao_ms", "sucesso",
    "hash_anterior", "hash",
)  # fmt: skip


def exportar_csv(eventos: Iterable[EventoAuditoria], delimitador: str = ",") -> str:
    """CSV com uma linha por evento. Célula que começaria com `=`, `+`, `-` ou `@` ganha `'` na frente,
    para a planilha não executar fórmula vinda de texto do usuário. `delimitador=";"` é o que o Excel em
    pt-BR abre direto em colunas, porque lá a vírgula é o separador decimal."""
    saida = io.StringIO()
    escritor = csv.writer(saida, lineterminator="\n", delimiter=delimitador)
    escritor.writerow(_COLUNAS)
    for e in eventos:
        uso = e.uso_llm.model_dump(mode="json") if e.uso_llm else {}
        base = e.model_dump(mode="json")
        base["detalhes"] = canonico(e.detalhes) if e.detalhes else ""
        escritor.writerow([_celula(base.get(c, uso.get(c))) for c in _COLUNAS])
    return saida.getvalue()


def _celula(valor: object) -> str:
    texto = "" if valor is None else str(valor)
    return f"'{texto}" if texto.startswith(_FORMULA) else texto


class RespostaAuditada(BaseModel):
    """Uma pergunta e a resposta dela, reconstruídas só pelo log de auditoria.

    Uma alteração traz a resposta `anterior` e o `motivo`. Uma reabertura traz em `resposta` a resposta
    que deixou de valer, e o `motivo`; a pergunta fica sem resposta até o próximo registro dela.
    """

    model_config = ConfigDict(frozen=True)

    pergunta_id: str
    rodada: int | None
    titulo: str
    corpo: str
    resposta: str
    respondida_por: str
    respondida_em: datetime
    origem: Literal["area", "fonte", "alteracao", "reabertura"]
    decisao_id: str | None = None
    evidencia: str | None = None
    anterior: str | None = None
    motivo: str | None = None


def perguntas_e_respostas(eventos: Iterable[EventoAuditoria], entrevista_id: str) -> list[RespostaAuditada]:
    """Respostas da área, fatos resolvidos por fonte, alterações e reaberturas, na ordem em que aconteceram."""
    origens = {
        ACAO_RESPONDER: "area",
        ACAO_RESOLVER_FONTE: "fonte",
        ACAO_ALTERAR: "alteracao",
        ACAO_REABERTA: "reabertura",
    }
    saida = []
    for e in eventos:
        if e.entrevista_id != entrevista_id or e.acao not in origens or e.alvo is None:
            continue
        d = e.detalhes
        reabertura = e.acao == ACAO_REABERTA
        saida.append(
            RespostaAuditada(
                pergunta_id=e.alvo,
                rodada=d.get("rodada"),  # type: ignore[arg-type]
                titulo=str(d.get("titulo", "")),
                corpo=str(d.get("corpo", "")),
                resposta=str(d.get("resposta_anterior" if reabertura else "resposta", "")),
                respondida_por=e.usuario if reabertura else str(d.get("respondida_por", e.usuario)),
                respondida_em=datetime.fromisoformat(str(d["respondida_em"]))
                if d.get("respondida_em") and not reabertura
                else e.ts,
                origem=origens[e.acao],  # type: ignore[arg-type]
                decisao_id=d.get("decisao_revogada" if reabertura else "decisao_id"),  # type: ignore[arg-type]
                evidencia=d.get("evidencia"),  # type: ignore[arg-type]
                anterior=d.get("antes"),  # type: ignore[arg-type]
                motivo=d.get("motivo"),  # type: ignore[arg-type]
            )
        )
    return saida


def log_do_projeto(ws: Workspace, relogio: Callable[[], datetime] = _agora) -> LogAuditoria:
    return LogAuditoria(ws.arquivo_auditoria, ws.exclusivo(), relogio)


def log_global(raiz_dados: Path, relogio: Callable[[], datetime] = _agora) -> LogAuditoria:
    arquivo = (Path(raiz_dados) / ARQUIVO_GLOBAL).resolve()
    return LogAuditoria(arquivo, trava_de(arquivo.parent), relogio)
