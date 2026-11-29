from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from estudio.connectors._conteudo import (
    Bloco,
    adf_para_texto,
    para_adf,
    para_wiki_jira,
    requisito_para_blocos,
    titulo_item,
)
from estudio.connectors._http import ClienteHttp
from estudio.connectors._texto import palavras_originais, termos_normalizados, trecho
from estudio.connectors.base import ItemTrabalho, ResultadoBusca, rotulo_requisito
from estudio.domain.models import Requisito

Implantacao = Literal["cloud", "datacenter"]


@dataclass(frozen=True)
class _Perfil:
    busca: str
    issue: str
    descricao: Callable[[list[Bloco]], Any]
    texto: Callable[[Any], str]


_PERFIS: dict[str, _Perfil] = {
    "cloud": _Perfil("/rest/api/3/search/jql", "/rest/api/3/issue", para_adf, adf_para_texto),
    "datacenter": _Perfil("/rest/api/2/search", "/rest/api/2/issue", para_wiki_jira, lambda d: str(d or "")),
}

_CHAVE_PROJETO = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,49}")
_MAX_PALAVRAS = 8


def _validar_chave(chave: str) -> str:
    if not _CHAVE_PROJETO.fullmatch(chave):
        raise ValueError(f"chave de projeto Jira inválida: {chave!r}")
    return chave


class JiraConector:
    nome = "jira"

    def __init__(
        self,
        http: ClienteHttp,
        url_base: str,
        *,
        implantacao: Implantacao = "cloud",
        tipo_issue: str = "Story",
        projetos_busca: Sequence[str] = (),
    ) -> None:
        self._http = http
        self._url = url_base.rstrip("/")
        self._perfil = _PERFIS[implantacao]
        self._tipo_issue = tipo_issue
        self._projetos = [_validar_chave(p) for p in projetos_busca]

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        selecionadas = palavras_originais(consulta)[:_MAX_PALAVRAS]
        if not selecionadas:
            return []
        jql = "(" + " OR ".join(f'text ~ "{p}"' for p in selecionadas) + ")"
        if self._projetos:
            jql = f"project in ({', '.join(self._projetos)}) AND {jql}"
        termos_consulta = termos_normalizados(consulta)
        issues = self._pesquisar(f"{jql} ORDER BY updated DESC", limite, "summary,description")
        return [self._resultado(issue, termos_consulta) for issue in issues]

    def publicar_requisito(self, req: Requisito, projeto: str) -> ItemTrabalho:
        rotulo = rotulo_requisito(req)
        jql = f'project = "{_validar_chave(projeto)}" AND labels = "{rotulo}" ORDER BY created ASC'
        existentes = self._pesquisar(jql, 2, "summary")
        campos = {
            "summary": titulo_item(req),
            "description": self._perfil.descricao(requisito_para_blocos(req)),
        }
        if existentes:
            chave = str(self._http.exigir(existentes, 0, "key"))
            self._http.requisitar("PUT", f"{self._url}{self._perfil.issue}/{chave}", json={"fields": campos})
        else:
            novo = {
                **campos,
                "project": {"key": projeto},
                "issuetype": {"name": self._tipo_issue},
                "labels": [rotulo],
            }
            r = self._http.requisitar("POST", f"{self._url}{self._perfil.issue}", json={"fields": novo})
            chave = str(self._http.exigir(r.corpo, "key"))
        return ItemTrabalho(chave, self._link(chave))

    def _pesquisar(self, jql: str, limite: int, campos: str) -> list[Any]:
        r = self._http.requisitar(
            "GET",
            f"{self._url}{self._perfil.busca}",
            params={"jql": jql, "maxResults": limite, "fields": campos},
        )
        return list(self._http.exigir(r.corpo, "issues"))

    def _resultado(self, issue: Any, termos_consulta: list[str]) -> ResultadoBusca:
        chave = str(self._http.exigir(issue, "key"))
        resumo = str(self._http.opcional(issue, "fields", "summary", padrao=""))
        texto = self._perfil.texto(self._http.opcional(issue, "fields", "description")) or resumo
        return ResultadoBusca(
            fonte=self.nome,
            titulo=f"{chave} {resumo}".strip(),
            trecho=trecho(texto, termos_consulta),
            url=self._link(chave),
            ref=chave,
        )

    def _link(self, chave: str) -> str:
        return f"{self._url}/browse/{chave}"
