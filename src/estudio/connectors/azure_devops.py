from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote, unquote

from estudio.connectors._conteudo import (
    criterios_para_blocos,
    para_html,
    requisito_para_blocos,
    titulo_item,
)
from estudio.connectors._http import ClienteHttp
from estudio.connectors._texto import palavras_originais, termos_normalizados, trecho
from estudio.connectors.base import (
    CausaErro,
    ErroConector,
    ItemTrabalho,
    PaginaWiki,
    ResultadoBusca,
    rotulo_requisito,
)
from estudio.domain.models import Requisito

API = "7.1"
URL_PADRAO = "https://dev.azure.com"
URL_BUSCA_PADRAO = "https://almsearch.dev.azure.com"
CAMPO_CRITERIOS = "Microsoft.VSTS.Common.AcceptanceCriteria"
_JSON_PATCH = {"Content-Type": "application/json-patch+json"}
_MAX_PALAVRAS = 8
_TAG = re.compile(r"<[^>]+>")


def _sem_html(texto: str) -> str:
    return html.unescape(_TAG.sub(" ", texto))


def _aspas_wiql(valor: str) -> str:
    return "'" + valor.replace("'", "''") + "'"


def _op(campo: str, valor: str) -> dict[str, str]:
    return {"op": "add", "path": f"/fields/{campo}", "value": valor}


class _Projeto:
    def __init__(self, url_base: str, organizacao: str) -> None:
        self.raiz = f"{url_base.rstrip('/')}/{quote(organizacao, safe='')}"

    def api(self, projeto: str, recurso: str) -> str:
        return f"{self.raiz}/{quote(projeto, safe='')}/_apis/{recurso}"

    def web(self, projeto: str, recurso: str) -> str:
        return f"{self.raiz}/{quote(projeto, safe='')}/{recurso}"


class AzureBoardsConector:
    nome = "azure_boards"

    def __init__(
        self,
        http: ClienteHttp,
        organizacao: str,
        projeto: str,
        *,
        tipo_item: str = "User Story",
        url_base: str = URL_PADRAO,
    ) -> None:
        self._http = http
        self._org = _Projeto(url_base, organizacao)
        self._projeto = projeto
        self._tipo = tipo_item

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        selecionadas = palavras_originais(consulta)[:_MAX_PALAVRAS]
        if not selecionadas:
            return []
        condicoes = " OR ".join(
            f"[System.Title] CONTAINS WORDS {_aspas_wiql(p)} OR [System.Description] CONTAINS WORDS {_aspas_wiql(p)}"
            for p in selecionadas
        )
        wiql = (
            "SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = @project "
            f"AND ({condicoes}) ORDER BY [System.ChangedDate] DESC"
        )
        ids = self._wiql(self._projeto, wiql, limite)
        if not ids:
            return []
        r = self._http.requisitar(
            "GET",
            self._org.api(self._projeto, "wit/workitems"),
            params={
                "ids": ",".join(map(str, ids)),
                "fields": "System.Id,System.Title,System.Description,System.WorkItemType",
                "api-version": API,
            },
        )
        por_id = {self._http.exigir(i, "id"): i for i in self._http.exigir(r.corpo, "value")}
        termos_consulta = termos_normalizados(consulta)
        return [self._resultado(por_id[i], termos_consulta) for i in ids if i in por_id]

    def publicar_requisito(self, req: Requisito, projeto: str) -> ItemTrabalho:
        rotulo = rotulo_requisito(req)
        wiql = (
            f"SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = {_aspas_wiql(projeto)} "
            f"AND [System.Tags] CONTAINS {_aspas_wiql(rotulo)} ORDER BY [System.Id] ASC"
        )
        existentes = self._wiql(projeto, wiql, 2)
        operacoes = [
            _op("System.Title", titulo_item(req)),
            _op("System.Description", para_html(requisito_para_blocos(req, com_criterios=False))),
            _op(CAMPO_CRITERIOS, para_html(criterios_para_blocos(req))),
        ]
        if existentes:
            r = self._http.requisitar(
                "PATCH",
                self._org.api(projeto, f"wit/workitems/{existentes[0]}"),
                params={"api-version": API},
                json=operacoes,
                cabecalhos=_JSON_PATCH,
                idempotente=True,
            )
        else:
            r = self._http.requisitar(
                "POST",
                self._org.api(projeto, f"wit/workitems/${quote(self._tipo, safe='')}"),
                params={"api-version": API},
                json=[*operacoes, _op("System.Tags", rotulo)],
                cabecalhos=_JSON_PATCH,
            )
        ident = self._http.exigir(r.corpo, "id")
        return ItemTrabalho(str(ident), self._org.web(projeto, f"_workitems/edit/{ident}"))

    def _wiql(self, projeto: str, wiql: str, limite: int) -> list[int]:
        r = self._http.requisitar(
            "POST",
            self._org.api(projeto, "wit/wiql"),
            params={"api-version": API, "$top": limite},
            json={"query": wiql},
            idempotente=True,
        )
        return [int(self._http.exigir(w, "id")) for w in self._http.exigir(r.corpo, "workItems")][:limite]

    def _resultado(self, item: Any, termos_consulta: list[str]) -> ResultadoBusca:
        ident = self._http.exigir(item, "id")
        titulo = str(self._http.opcional(item, "fields", "System.Title", padrao=""))
        descricao = _sem_html(str(self._http.opcional(item, "fields", "System.Description", padrao="")))
        return ResultadoBusca(
            fonte=self.nome,
            titulo=f"#{ident} {titulo}".strip(),
            trecho=trecho(descricao or titulo, termos_consulta),
            url=self._org.web(self._projeto, f"_workitems/edit/{ident}"),
            ref=str(ident),
        )


class AzureWikiConector:
    nome = "azure_wiki"

    def __init__(
        self,
        http: ClienteHttp,
        organizacao: str,
        projeto: str,
        wiki: str,
        *,
        url_base: str = URL_PADRAO,
        url_busca: str = URL_BUSCA_PADRAO,
    ) -> None:
        self._http = http
        self._org = _Projeto(url_base, organizacao)
        self._busca = _Projeto(url_busca, organizacao)
        self._projeto = projeto
        self._wiki = wiki

    def publicar_pagina(self, caminho: str, titulo: str, markdown: str) -> PaginaWiki:
        """Cria sem If-Match; atualiza com o ETag lido antes (a API exige If-Match para editar)."""
        url = self._org.api(self._projeto, f"wiki/wikis/{quote(self._wiki, safe='')}/pages")
        caminho_wiki = "/" + caminho.strip("/")
        etag = self._etag_atual(url, caminho_wiki)
        r = self._http.requisitar(
            "PUT",
            url,
            params={"path": caminho_wiki, "comment": f"Estúdio de Requisitos: {titulo}", "api-version": API},
            json={"content": markdown},
            cabecalhos={"If-Match": etag} if etag else {},
        )
        ref = str(self._http.opcional(r.corpo, "id", padrao=caminho_wiki))
        link = self._http.opcional(r.corpo, "remoteUrl") or self._link_pagina(self._wiki, caminho_wiki)
        return PaginaWiki(ref, str(link))

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        selecionadas = palavras_originais(consulta)[:_MAX_PALAVRAS]
        if not selecionadas:
            return []
        r = self._http.requisitar(
            "POST",
            self._busca.api(self._projeto, "search/wikisearchresults"),
            params={"api-version": API},
            json={
                "searchText": " OR ".join(selecionadas),
                "$skip": 0,
                "$top": limite,
                "includeFacets": False,
            },
            idempotente=True,
        )
        termos_consulta = termos_normalizados(consulta)
        saida = []
        for item in self._http.exigir(r.corpo, "results"):
            caminho = _caminho_pagina(str(self._http.exigir(item, "path")))
            wiki = str(self._http.opcional(item, "wiki", "name", padrao=self._wiki))
            destaques = [
                _sem_html(h)
                for hit in self._http.opcional(item, "hits", padrao=[])
                for h in self._http.opcional(hit, "highlights", padrao=[])
            ]
            titulo = caminho.rsplit("/", 1)[-1]
            saida.append(
                ResultadoBusca(
                    fonte=self.nome,
                    titulo=titulo,
                    trecho=trecho(" … ".join(destaques) or titulo, termos_consulta),
                    url=self._link_pagina(wiki, caminho),
                    ref=caminho,
                )
            )
        return saida

    def _etag_atual(self, url: str, caminho_wiki: str) -> str | None:
        try:
            atual = self._http.requisitar(
                "GET", url, params={"path": caminho_wiki, "includeContent": "false", "api-version": API}
            )
        except ErroConector as erro:
            if erro.causa is CausaErro.NAO_ENCONTRADO:
                return None
            raise
        etag = atual.cabecalhos.get("etag")
        if not etag:
            raise ErroConector(self.nome, CausaErro.RESPOSTA_INVALIDA, "página existente sem ETag")
        return etag

    def _link_pagina(self, wiki: str, caminho: str) -> str:
        return self._org.web(self._projeto, f"_wiki/wikis/{quote(wiki, safe='')}?pagePath={quote(caminho)}")


def _caminho_pagina(caminho_arquivo: str) -> str:
    """`/Politica-de-Credito%2DPJ.md` (nome de arquivo no Git da wiki) vira `/Politica de Credito-PJ`."""
    sem_extensao = caminho_arquivo.removesuffix(".md")
    return unquote(sem_extensao.replace("-", " "))
