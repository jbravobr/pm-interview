from __future__ import annotations

import xml.etree.ElementTree as ET

from pydantic import SecretStr

from estudio.connectors._conteudo import markdown_para_storage
from estudio.connectors._http import Basica
from estudio.connectors.base import PaginaWiki, ResultadoBusca
from estudio.connectors.confluence import ConfluenceConector

from .apoio import Servidor, basic, cliente, ok

URL = "https://banco.atlassian.net"
ROTULO = "estudio-credito-pj_requisitos_rf-0001"


def confluence(s: Servidor, **kw: str) -> ConfluenceConector:
    return ConfluenceConector(cliente(s, Basica("ana@banco.com", SecretStr("tok"))), URL, espaco="REQ", **kw)


def test_busca_cql_restrita_aos_espacos_e_sem_marcas_de_destaque() -> None:
    s = Servidor(
        ok(
            {
                "results": [
                    {
                        "content": {"id": "123", "type": "page"},
                        "title": "Alçadas de @@@hl@@@crédito@@@endhl@@@ PJ",
                        "excerpt": "até R$ 500 mil, @@@hl@@@gerente@@@endhl@@@ &amp; superintendente",
                        "url": "/spaces/CRED/pages/123/Alcadas",
                    }
                ],
                "_links": {"base": "https://banco.atlassian.net/wiki"},
            }
        )
    )
    fonte = ConfluenceConector(
        cliente(s, Basica("ana@banco.com", SecretStr("tok"))), URL, espacos_busca=["CRED", "PLD"]
    )

    resultados = fonte.buscar("Qual a alçada de crédito?", 3)

    pedido = s.requisicoes[0]
    assert pedido.method == "GET"
    assert pedido.url.path == "/wiki/rest/api/search"
    assert pedido.headers["authorization"] == basic("ana@banco.com", "tok")
    assert pedido.url.params["cql"] == (
        'space in ("CRED", "PLD") AND type = page AND (text ~ "alçada" OR text ~ "crédito")'
    )
    assert pedido.url.params["limit"] == "3"
    assert resultados == [
        ResultadoBusca(
            "confluence",
            "Alçadas de crédito PJ",
            "até R$ 500 mil, gerente & superintendente",
            "https://banco.atlassian.net/wiki/spaces/CRED/pages/123/Alcadas",
            "123",
        )
    ]


def test_publicar_cria_pagina_em_storage_e_aplica_rotulo() -> None:
    s = Servidor(
        ok({"results": []}),
        ok({"results": [{"id": "98765", "key": "REQ"}]}),
        ok({"id": "555", "version": {"number": 1}, "_links": {"webui": "/spaces/REQ/pages/555/RF-0001"}}),
        ok([{"prefix": "global", "name": ROTULO}]),
    )

    pagina = confluence(s, pagina_pai_id="42").publicar_pagina(
        "credito-pj/requisitos/RF-0001", "RF-0001 Limite PJ", "# Limite\n\n- a\n- b\n"
    )

    busca, espaco, criacao, rotulo = s.requisicoes
    assert busca.url.params["cql"] == f'type = page AND space = "REQ" AND label = "{ROTULO}"'
    assert (espaco.url.path, espaco.url.params["keys"]) == ("/wiki/api/v2/spaces", "REQ")
    assert (criacao.method, criacao.url.path) == ("POST", "/wiki/api/v2/pages")
    assert s.corpo(2) == {
        "spaceId": "98765",
        "status": "current",
        "title": "RF-0001 Limite PJ",
        "parentId": "42",
        "body": {"representation": "storage", "value": "<h1>Limite</h1><ul><li>a</li><li>b</li></ul>"},
    }
    assert (rotulo.method, rotulo.url.path) == ("POST", "/wiki/rest/api/content/555/label")
    assert s.corpo(3) == [{"prefix": "global", "name": ROTULO}]
    assert pagina == PaginaWiki("555", "https://banco.atlassian.net/wiki/spaces/REQ/pages/555/RF-0001")


def test_publicar_atualiza_pagina_achada_pelo_rotulo_com_versao_seguinte() -> None:
    s = Servidor(
        ok({"results": [{"content": {"id": "555"}}]}),
        ok({"id": "555", "version": {"number": 4}}),
        ok({"id": "555", "version": {"number": 5}, "_links": {"webui": "/x", "base": "https://b/wiki"}}),
    )

    pagina = confluence(s).publicar_pagina("credito-pj/requisitos/RF-0001", "RF-0001 Título novo", "texto")

    _, leitura, escrita = s.requisicoes
    assert (leitura.method, leitura.url.path) == ("GET", "/wiki/api/v2/pages/555")
    assert (escrita.method, escrita.url.path) == ("PUT", "/wiki/api/v2/pages/555")
    corpo = s.corpo(2)
    assert corpo["version"]["number"] == 5
    assert (corpo["id"], corpo["status"], corpo["title"]) == ("555", "current", "RF-0001 Título novo")
    assert corpo["body"] == {"representation": "storage", "value": "<p>texto</p>"}
    assert pagina == PaginaWiki("555", "https://b/wiki/x")


MARKDOWN = """# Política

Texto com **negrito**, `código` e [link](https://x.y/a?b=1&c=2) & <tag>.
Continua no mesmo parágrafo.

## Itens
- um
- dois

1. primeiro
2. segundo

| Alçada | Limite |
| --- | ---: |
| Gerente | R$ 500 mil |

```python
print('a < b')
```
"""


def test_storage_cobre_cabecalho_listas_tabela_e_codigo() -> None:
    assert markdown_para_storage(MARKDOWN) == (
        "<h1>Política</h1>"
        "<p>Texto com <strong>negrito</strong>, <code>código</code> e "
        '<a href="https://x.y/a?b=1&amp;c=2">link</a> &amp; &lt;tag&gt;. Continua no mesmo parágrafo.</p>'
        "<h2>Itens</h2><ul><li>um</li><li>dois</li></ul><ol><li>primeiro</li><li>segundo</li></ol>"
        "<table><tbody><tr><th>Alçada</th><th>Limite</th></tr><tr><td>Gerente</td><td>R$ 500 mil</td></tr>"
        "</tbody></table>"
        '<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">python</ac:parameter>'
        "<ac:plain-text-body><![CDATA[print('a < b')]]></ac:plain-text-body></ac:structured-macro>"
    )


def _xml(storage: str) -> ET.Element:
    return ET.fromstring(f'<raiz xmlns:ac="urn:ac">{storage}</raiz>')


def test_storage_e_xml_bem_formado() -> None:
    raiz = _xml(markdown_para_storage(MARKDOWN))

    assert [e.tag for e in raiz] == ["h1", "p", "h2", "ul", "ol", "table", "{urn:ac}structured-macro"]


def test_mermaid_vira_macro_de_codigo_e_cdata_resiste_a_terminador() -> None:
    storage = markdown_para_storage("```mermaid\nsequenceDiagram\n  A->>B: x]]>y\n```")

    assert (
        '<ac:parameter ac:name="language">none</ac:parameter><ac:parameter ac:name="title">mermaid</ac:parameter>'
        in storage
    )
    corpo = _xml(storage).find(".//{urn:ac}plain-text-body")
    assert corpo is not None and corpo.text == "sequenceDiagram\n  A->>B: x]]>y"
