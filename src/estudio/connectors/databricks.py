from __future__ import annotations

import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PlainValidator

from estudio.connectors._http import ClienteHttp
from estudio.connectors._texto import pontuar, termos_normalizados, trecho
from estudio.connectors.base import CausaErro, ErroConector, ResultadoBusca


class SqlBloqueado(ValueError):
    pass


_INICIOS_PERMITIDOS = frozenset({"SELECT", "WITH", "DESCRIBE"})
_PALAVRAS_PROIBIDAS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "MERGE",
        "UPSERT",
        "DROP",
        "CREATE",
        "ALTER",
        "TRUNCATE",
        "RENAME",
        "GRANT",
        "REVOKE",
        "COPY",
        "OPTIMIZE",
        "VACUUM",
        "ANALYZE",
        "REFRESH",
        "REPAIR",
        "MSCK",
        "CACHE",
        "UNCACHE",
        "CLEAR",
        "RESTORE",
        "CLONE",
        "CALL",
        "EXECUTE",
        "EXEC",
        "LOAD",
        "SET",
        "RESET",
        "USE",
        "INTO",
        "OVERWRITE",
    }
)
_PALAVRA = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _codigo_sem_literais(sql: str) -> str:
    """O Spark trata barra invertida como escape dentro de literais e este parser não: recusar evita
    que os dois discordem sobre onde o literal termina."""
    partes, i = [], 0
    while i < len(sql):
        c = sql[i]
        if c in "'\"`":
            fim = sql.find(c, i + 1)
            if fim < 0:
                raise SqlBloqueado("literal ou identificador entre aspas sem fechamento")
            if "\\" in sql[i + 1 : fim]:
                raise SqlBloqueado("barra invertida dentro de literal não é aceita")
            partes.append(" ? ")
            i = fim + 1
        else:
            partes.append(c)
            i += 1
    return "".join(partes)


def validar_sql_somente_leitura(sql: str) -> str:
    codigo = _codigo_sem_literais(sql)
    if "--" in codigo or "/*" in codigo or "*/" in codigo:
        raise SqlBloqueado("comentários não são aceitos")
    codigo = codigo.strip()
    codigo = codigo.removesuffix(";")
    if ";" in codigo:
        raise SqlBloqueado("mais de um comando")
    primeira = _PALAVRA.match(codigo)
    if primeira is None or primeira.group().upper() not in _INICIOS_PERMITIDOS:
        raise SqlBloqueado("só SELECT, WITH ... SELECT ou DESCRIBE")
    proibidas = sorted({p.upper() for p in _PALAVRA.findall(codigo)} & _PALAVRAS_PROIBIDAS)
    if proibidas:
        raise SqlBloqueado(f"palavras proibidas: {', '.join(proibidas)}")
    return sql


@dataclass(frozen=True, slots=True)
class SqlSomenteLeitura:
    texto: str

    def __post_init__(self) -> None:
        validar_sql_somente_leitura(self.texto)


def _como_sql(valor: Any) -> SqlSomenteLeitura:
    return valor if isinstance(valor, SqlSomenteLeitura) else SqlSomenteLeitura(str(valor))


class ConsultaDatabricks(BaseModel):
    model_config = ConfigDict(frozen=True)

    descricao: str = ""
    sql: Annotated[SqlSomenteLeitura, PlainValidator(_como_sql)]


@dataclass(frozen=True, slots=True)
class ColunaCatalogo:
    nome: str
    tipo: str
    comentario: str = ""


@dataclass(frozen=True, slots=True)
class TabelaCatalogo:
    nome_completo: str
    comentario: str
    colunas: tuple[ColunaCatalogo, ...]


def descrever_tabela(t: TabelaCatalogo) -> str:
    colunas = "; ".join(
        f"{c.nome} ({c.tipo})" + (f": {c.comentario}" if c.comentario else "") for c in t.colunas
    )
    return f"{t.comentario} Colunas: {colunas}".strip()


@dataclass(frozen=True, slots=True)
class TabelaSql:
    colunas: tuple[str, ...]
    linhas: tuple[tuple[str | None, ...], ...]
    truncada: bool


def formatar_tabela_sql(t: TabelaSql, max_linhas: int = 10) -> str:
    linhas = [" | ".join(t.colunas)]
    linhas += [" | ".join("" if v is None else str(v) for v in ln) for ln in t.linhas[:max_linhas]]
    if t.truncada or len(t.linhas) > max_linhas:
        linhas.append("…")
    return "\n".join(linhas)


def _catalogo_esquema(valor: str) -> tuple[str, str]:
    catalogo, _, esquema = valor.partition(".")
    if not catalogo or not esquema or "." in esquema:
        raise ValueError(f"esquema Databricks deve ser 'catalogo.esquema': {valor!r}")
    return catalogo, esquema


def espera_sql(timeout_http_s: float) -> int:
    """`wait_timeout` aceita 0 ou de 5 a 50 s e precisa vencer antes do timeout HTTP do cliente."""
    segundos = int(timeout_http_s) - 5
    return 0 if segundos < 5 else min(50, segundos)


_EM_ANDAMENTO = frozenset({"PENDING", "RUNNING"})
_MAX_PAGINAS = 20
_MAX_CONSULTAS_POR_BUSCA = 2


class DatabricksConector:
    nome = "databricks"

    def __init__(
        self,
        http: ClienteHttp,
        host: str,
        *,
        esquemas: Sequence[str] = (),
        warehouse_id: str | None = None,
        consultas: Mapping[str, ConsultaDatabricks] | None = None,
        timeout_http_s: float = 30.0,
        intervalo_s: float = 2.0,
        tempo_max_s: float = 120.0,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http
        self._host = host.rstrip("/")
        self._esquemas = [_catalogo_esquema(e) for e in esquemas]
        self._warehouse = warehouse_id
        self._consultas = dict(consultas or {})
        self._espera_s = espera_sql(timeout_http_s)
        self._intervalo_s = intervalo_s
        self._max_consultas_status = max(1, math.ceil(tempo_max_s / intervalo_s))
        self._dormir = dormir

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        termos_consulta = termos_normalizados(consulta)
        if not termos_consulta:
            return []
        candidatos: list[tuple[int, int, ResultadoBusca]] = []
        for tabela in self.listar_tabelas():
            texto = f"{tabela.nome_completo.replace('.', ' ')} {descrever_tabela(tabela)}"
            pontos = pontuar(termos_consulta, texto)
            if pontos:
                candidatos.append((pontos, 1, self._resultado_tabela(tabela, termos_consulta)))
        for pontos, resultado in self._consultas_que_casam(termos_consulta):
            candidatos.append((pontos, 0, resultado))
        candidatos.sort(key=lambda c: (-c[0], c[1], c[2].ref))
        return [c[2] for c in candidatos[:limite]]

    def _consultas_que_casam(self, termos_consulta: list[str]) -> list[tuple[int, ResultadoBusca]]:
        minimo = math.ceil(len(termos_consulta) / 2)
        pontuadas = sorted(
            (
                (pontuar(termos_consulta, f"{nome} {c.descricao}"), nome, c)
                for nome, c in self._consultas.items()
            ),
            key=lambda p: (-p[0], p[1]),
        )
        escolhidas = [p for p in pontuadas if p[0] >= minimo][:_MAX_CONSULTAS_POR_BUSCA]
        saida = []
        for pontos, nome, c in escolhidas:
            tabela = self.executar(c.sql)
            saida.append(
                (
                    pontos,
                    ResultadoBusca(
                        fonte=self.nome,
                        titulo=f"Consulta {nome}: {c.descricao}".strip(": "),
                        trecho=formatar_tabela_sql(tabela),
                        url=f"{self._host}/sql/warehouses/{self._warehouse}",
                        ref=f"consulta:{nome}",
                    ),
                )
            )
        return saida

    def _resultado_tabela(self, t: TabelaCatalogo, termos_consulta: list[str]) -> ResultadoBusca:
        return ResultadoBusca(
            fonte=self.nome,
            titulo=t.nome_completo,
            trecho=trecho(descrever_tabela(t), termos_consulta),
            url=f"{self._host}/explore/data/{t.nome_completo.replace('.', '/')}",
            ref=t.nome_completo,
        )

    def listar_tabelas(self) -> list[TabelaCatalogo]:
        tabelas = []
        for catalogo, esquema in self._esquemas:
            params: dict[str, Any] = {"catalog_name": catalogo, "schema_name": esquema, "max_results": 100}
            for _ in range(_MAX_PAGINAS):
                r = self._http.requisitar("GET", f"{self._host}/api/2.1/unity-catalog/tables", params=params)
                tabelas += [self._tabela(t) for t in self._http.opcional(r.corpo, "tables", padrao=[])]
                proxima = self._http.opcional(r.corpo, "next_page_token")
                if not proxima:
                    break
                params = {**params, "page_token": proxima}
        return tabelas

    def _tabela(self, t: Any) -> TabelaCatalogo:
        colunas = tuple(
            ColunaCatalogo(
                nome=str(self._http.exigir(c, "name")),
                tipo=str(self._http.opcional(c, "type_text", padrao="")),
                comentario=str(self._http.opcional(c, "comment", padrao="")),
            )
            for c in self._http.opcional(t, "columns", padrao=[])
        )
        return TabelaCatalogo(
            nome_completo=str(self._http.exigir(t, "full_name")),
            comentario=str(self._http.opcional(t, "comment", padrao="")),
            colunas=colunas,
        )

    def executar(self, sql: SqlSomenteLeitura, limite_linhas: int = 100) -> TabelaSql:
        if not self._warehouse:
            raise ValueError("Databricks sem warehouse_id configurado")
        r = self._http.requisitar(
            "POST",
            f"{self._host}/api/2.0/sql/statements",
            json={
                "warehouse_id": self._warehouse,
                "statement": sql.texto,
                "wait_timeout": f"{self._espera_s}s",
                "on_wait_timeout": "CONTINUE",
                "disposition": "INLINE",
                "format": "JSON_ARRAY",
                "row_limit": limite_linhas,
            },
            idempotente=True,
        )
        estado = r.corpo
        ident = str(self._http.exigir(estado, "statement_id"))
        for _ in range(self._max_consultas_status):
            if self._http.exigir(estado, "status", "state") not in _EM_ANDAMENTO:
                break
            self._dormir(self._intervalo_s)
            estado = self._http.requisitar("GET", f"{self._host}/api/2.0/sql/statements/{ident}").corpo
        situacao = self._http.exigir(estado, "status", "state")
        if situacao in _EM_ANDAMENTO:
            self._http.requisitar(
                "POST", f"{self._host}/api/2.0/sql/statements/{ident}/cancel", idempotente=True
            )
            raise ErroConector(self.nome, CausaErro.INDISPONIVEL, f"consulta {ident} excedeu o tempo máximo")
        if situacao != "SUCCEEDED":
            motivo = self._http.opcional(estado, "status", "error", "message", padrao="sem detalhe")
            raise ErroConector(
                self.nome, CausaErro.RESPOSTA_INVALIDA, f"consulta {ident} {situacao}: {motivo}"
            )
        colunas = tuple(
            str(self._http.exigir(c, "name"))
            for c in self._http.opcional(estado, "manifest", "schema", "columns", padrao=[])
        )
        linhas = tuple(tuple(ln) for ln in self._http.opcional(estado, "result", "data_array", padrao=[]))
        truncada = bool(self._http.opcional(estado, "manifest", "truncated", padrao=False))
        return TabelaSql(colunas, linhas, truncada)
