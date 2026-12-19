from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Sequence
from typing import Any

from estudio.connectors._conteudo import markdown_para_storage
from estudio.connectors._http import ClienteHttp
from estudio.connectors._texto import normalizar, palavras_originais, termos_normalizados, trecho
from estudio.connectors.base import CausaErro, ErroConector, PaginaWiki, ResultadoBusca

_MAX_PALAVRAS = 8
_DESTAQUE = re.compile(r"@@@(?:end)?hl@@@")
_TAG = re.compile(r"<[^>]+>")


def rotulo_pagina(caminho: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", normalizar(caminho.strip("/")).replace("/", "_")).strip("-")
    rotulo = f"estudio-{slug}"
    if len(rotulo) <= 200:
        return rotulo
    return f"{rotulo[:180]}-{hashlib.sha1(caminho.encode()).hexdigest()[:12]}"


def _aspas_cql(valor: str) -> str:
    return '"' + valor.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _limpar(texto: str) -> str:
    return html.unescape(_TAG.sub("", _DESTAQUE.sub("", texto))).strip()


class ConfluenceConector:
    nome = "confluence"

    def __init__(
        self,
        http: ClienteHttp,
        url_base: str,
        *,
        espaco: str | None = None,
        pagina_pai_id: str | None = None,
        espacos_busca: Sequence[str] = (),
    ) -> None:
        self._http = http
        self._wiki = url_base.rstrip("/") + "/wiki"
        self._espaco = espaco
        self._pai = pagina_pai_id
        self._espacos_busca = list(espacos_busca)
        self._espaco_id: str | None = None

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        selecionadas = palavras_originais(consulta)[:_MAX_PALAVRAS]
        if not selecionadas:
            return []
        cql = "type = page AND (" + " OR ".join(f'text ~ "{p}"' for p in selecionadas) + ")"
        if self._espacos_busca:
            cql = f"space in ({', '.join(_aspas_cql(e) for e in self._espacos_busca)}) AND {cql}"
        corpo = self._cql(cql, limite)
        base = str(self._http.opcional(corpo, "_links", "base", padrao=self._wiki))
        termos_consulta = termos_normalizados(consulta)
        saida = []
        for item in self._http.exigir(corpo, "results"):
            ref = str(self._http.exigir(item, "content", "id"))
            titulo = _limpar(str(self._http.opcional(item, "title", padrao="")))
            excerto = _limpar(str(self._http.opcional(item, "excerpt", padrao="")))
            caminho = str(self._http.opcional(item, "url", padrao=f"/pages/viewpage.action?pageId={ref}"))
            saida.append(
                ResultadoBusca(
                    self.nome, titulo, trecho(excerto or titulo, termos_consulta), base + caminho, ref
                )
            )
        return saida

    def publicar_pagina(self, caminho: str, titulo: str, markdown: str) -> PaginaWiki:
        espaco = self._exigir_espaco()
        rotulo = rotulo_pagina(caminho)
        achados = self._http.exigir(
            self._cql(f"type = page AND space = {_aspas_cql(espaco)} AND label = {_aspas_cql(rotulo)}", 1),
            "results",
        )
        corpo = {"representation": "storage", "value": markdown_para_storage(markdown)}
        if achados:
            ref = str(self._http.exigir(achados, 0, "content", "id"))
            atual = self._http.requisitar("GET", f"{self._wiki}/api/v2/pages/{ref}")
            versao = int(self._http.exigir(atual.corpo, "version", "number"))
            r = self._http.requisitar(
                "PUT",
                f"{self._wiki}/api/v2/pages/{ref}",
                json={
                    "id": ref,
                    "status": "current",
                    "title": titulo,
                    "body": corpo,
                    "version": {"number": versao + 1, "message": "Estúdio de Requisitos"},
                },
            )
        else:
            nova: dict[str, Any] = {
                "spaceId": self._id_espaco(espaco),
                "status": "current",
                "title": titulo,
                "body": corpo,
            }
            if self._pai:
                nova["parentId"] = self._pai
            r = self._http.requisitar("POST", f"{self._wiki}/api/v2/pages", json=nova)
            ref = str(self._http.exigir(r.corpo, "id"))
            self._http.requisitar(
                "POST",
                f"{self._wiki}/rest/api/content/{ref}/label",
                json=[{"prefix": "global", "name": rotulo}],
                idempotente=True,
            )
        return PaginaWiki(ref, self._link(r.corpo, ref))

    def _cql(self, cql: str, limite: int) -> Any:
        return self._http.requisitar(
            "GET", f"{self._wiki}/rest/api/search", params={"cql": cql, "limit": limite}
        ).corpo

    def _exigir_espaco(self) -> str:
        if not self._espaco:
            raise ValueError("Confluence sem espaço de publicação configurado")
        return self._espaco

    def _id_espaco(self, espaco: str) -> str:
        if self._espaco_id is None:
            r = self._http.requisitar("GET", f"{self._wiki}/api/v2/spaces", params={"keys": espaco})
            resultados = self._http.exigir(r.corpo, "results")
            if not resultados:
                raise ErroConector(self.nome, CausaErro.NAO_ENCONTRADO, f"espaço {espaco!r} não existe")
            self._espaco_id = str(self._http.exigir(resultados, 0, "id"))
        return self._espaco_id

    def _link(self, corpo: Any, ref: str) -> str:
        webui = self._http.opcional(corpo, "_links", "webui")
        if webui is None:
            return f"{self._wiki}/pages/viewpage.action?pageId={ref}"
        return str(self._http.opcional(corpo, "_links", "base", padrao=self._wiki)) + str(webui)
