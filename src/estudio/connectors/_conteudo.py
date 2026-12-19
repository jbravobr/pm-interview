from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Any

from estudio.domain.models import Requisito


@dataclass(frozen=True, slots=True)
class Titulo:
    nivel: int
    texto: str


@dataclass(frozen=True, slots=True)
class Paragrafo:
    texto: str


@dataclass(frozen=True, slots=True)
class Lista:
    itens: tuple[str, ...]
    ordenada: bool = False


@dataclass(frozen=True, slots=True)
class Tabela:
    cabecalho: tuple[str, ...]
    linhas: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class Codigo:
    linguagem: str
    texto: str


Bloco = Titulo | Paragrafo | Lista | Tabela | Codigo

AVISO_PUBLICACAO = (
    "Publicado pelo Estúdio de Requisitos. Edite no Estúdio: a próxima publicação sobrescreve este texto."
)


_CERCA = re.compile(r"^\s*(```|~~~)\s*([\w+-]*)")
_TITULO = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$")
_SEPARADOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _celulas(linha: str) -> tuple[str, ...]:
    return tuple(c.strip() for c in linha.strip().strip("|").split("|"))


def _inicia_tabela(linhas: list[str], i: int) -> bool:
    return (
        linhas[i].lstrip().startswith("|") and i + 1 < len(linhas) and bool(_SEPARADOR.match(linhas[i + 1]))
    )


def _inicia_bloco(linhas: list[str], i: int) -> bool:
    linha = linhas[i]
    return bool(_CERCA.match(linha) or _TITULO.match(linha) or _ITEM.match(linha)) or _inicia_tabela(
        linhas, i
    )


def markdown_para_blocos(md: str) -> list[Bloco]:
    linhas = md.replace("\r\n", "\n").split("\n")
    blocos: list[Bloco] = []
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        if not linha.strip():
            i += 1
        elif m := _CERCA.match(linha):
            cerca, corpo = m.group(1), []
            i += 1
            while i < len(linhas) and not linhas[i].strip().startswith(cerca):
                corpo.append(linhas[i])
                i += 1
            blocos.append(Codigo(m.group(2).lower(), "\n".join(corpo)))
            i += 1
        elif m := _TITULO.match(linha):
            blocos.append(Titulo(len(m.group(1)), m.group(2)))
            i += 1
        elif _inicia_tabela(linhas, i):
            cabecalho, corpo_tabela = _celulas(linha), []
            i += 2
            while i < len(linhas) and linhas[i].lstrip().startswith("|"):
                corpo_tabela.append(_celulas(linhas[i]))
                i += 1
            blocos.append(Tabela(cabecalho, tuple(corpo_tabela)))
        elif m := _ITEM.match(linha):
            ordenada = m.group(1) is not None
            itens = []
            while (
                i < len(linhas) and (mi := _ITEM.match(linhas[i])) and (mi.group(1) is not None) == ordenada
            ):
                itens.append(mi.group(2).strip())
                i += 1
            blocos.append(Lista(tuple(itens), ordenada))
        else:
            texto = [linha.strip()]
            i += 1
            while i < len(linhas) and linhas[i].strip() and not _inicia_bloco(linhas, i):
                texto.append(linhas[i].strip())
                i += 1
            blocos.append(Paragrafo(" ".join(texto)))
    return blocos


def titulo_item(req: Requisito) -> str:
    return f"{req.id} {req.titulo}"


def requisito_para_blocos(req: Requisito, *, com_criterios: bool = True) -> list[Bloco]:
    ficha = [
        ("Tipo", req.tipo.value),
        ("Segmento", req.segmento.value),
        ("Produto", req.produto),
        ("Ator", req.ator),
        ("Prioridade", req.prioridade.value),
    ]
    if req.categoria_rnf is not None:
        ficha.append(("Categoria RNF", req.categoria_rnf.nome))
    if req.jornada:
        ficha.append(("Jornada", req.jornada))
    rastros = [f'{f.transcricao_id} §{f.segmento}: "{f.trecho}"' for f in req.fontes]
    rastros += [f"Decisão {d}" for d in req.decisoes]
    secoes = [
        ("Critérios de aceite", req.criterios_aceite if com_criterios else []),
        ("Dados", req.dados),
        ("Regulatório", req.regulatorio),
        ("Rastreabilidade", rastros),
    ]
    blocos: list[Bloco] = [Paragrafo(req.descricao), Tabela(("Campo", "Valor"), tuple(ficha))]
    for titulo, itens in secoes:
        if itens:
            blocos += [Titulo(3, titulo), Lista(tuple(itens))]
    blocos.append(Paragrafo(AVISO_PUBLICACAO))
    return blocos


def criterios_para_blocos(req: Requisito) -> list[Bloco]:
    return [Lista(tuple(req.criterios_aceite))] if req.criterios_aceite else []


_INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\((https?://[^\s)]+)\)")


def _inline(texto: str) -> str:
    saida, pos = [], 0
    for m in _INLINE.finditer(texto):
        saida.append(escape(texto[pos : m.start()], quote=False))
        codigo, negrito, rotulo, href = m.groups()
        if codigo is not None:
            saida.append(f"<code>{escape(codigo, quote=False)}</code>")
        elif negrito is not None:
            saida.append(f"<strong>{escape(negrito, quote=False)}</strong>")
        else:
            saida.append(f'<a href="{escape(href)}">{escape(rotulo, quote=False)}</a>')
        pos = m.end()
    saida.append(escape(texto[pos:], quote=False))
    return "".join(saida)


def _xhtml(blocos: list[Bloco], codigo: Callable[[Codigo], str]) -> str:
    partes = []
    for b in blocos:
        match b:
            case Titulo(nivel, texto):
                partes.append(f"<h{nivel}>{_inline(texto)}</h{nivel}>")
            case Paragrafo(texto):
                partes.append(f"<p>{_inline(texto)}</p>")
            case Lista(itens, ordenada):
                tag = "ol" if ordenada else "ul"
                partes.append(f"<{tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in itens) + f"</{tag}>")
            case Tabela(cabecalho, linhas):
                cab = "".join(f"<th>{_inline(c)}</th>" for c in cabecalho)
                corpo = "".join(
                    "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in ln) + "</tr>" for ln in linhas
                )
                partes.append(f"<table><tbody><tr>{cab}</tr>{corpo}</tbody></table>")
            case Codigo():
                partes.append(codigo(b))
    return "".join(partes)


def _codigo_storage(c: Codigo) -> str:
    """Mermaid não é linguagem do macro `code` do Confluence: vai como `none` com título."""
    linguagem = "none" if c.linguagem in ("", "mermaid") else c.linguagem
    titulo = '<ac:parameter ac:name="title">mermaid</ac:parameter>' if c.linguagem == "mermaid" else ""
    corpo = c.texto.replace("]]>", "]]]]><![CDATA[>")
    return (
        '<ac:structured-macro ac:name="code">'
        f'<ac:parameter ac:name="language">{escape(linguagem)}</ac:parameter>{titulo}'
        f"<ac:plain-text-body><![CDATA[{corpo}]]></ac:plain-text-body></ac:structured-macro>"
    )


def _codigo_html(c: Codigo) -> str:
    return f"<pre><code>{escape(c.texto, quote=False)}</code></pre>"


def para_storage(blocos: list[Bloco]) -> str:
    return _xhtml(blocos, _codigo_storage)


def para_html(blocos: list[Bloco]) -> str:
    return _xhtml(blocos, _codigo_html)


def markdown_para_storage(md: str) -> str:
    return para_storage(markdown_para_blocos(md))


def _texto_adf(texto: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": texto}] if texto else []


def _paragrafo_adf(texto: str) -> dict[str, Any]:
    return {"type": "paragraph", "content": _texto_adf(texto)}


def _linha_adf(tipo: str, celulas: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "tableRow", "content": [{"type": tipo, "content": [_paragrafo_adf(c)]} for c in celulas]}


def para_adf(blocos: list[Bloco]) -> dict[str, Any]:
    conteudo: list[dict[str, Any]] = []
    for b in blocos:
        match b:
            case Titulo(nivel, texto):
                conteudo.append({"type": "heading", "attrs": {"level": nivel}, "content": _texto_adf(texto)})
            case Paragrafo(texto):
                conteudo.append(_paragrafo_adf(texto))
            case Lista(itens, ordenada):
                itens_adf = [{"type": "listItem", "content": [_paragrafo_adf(i)]} for i in itens]
                conteudo.append({"type": "orderedList" if ordenada else "bulletList", "content": itens_adf})
            case Tabela(cabecalho, linhas):
                linhas_adf = [_linha_adf("tableHeader", cabecalho)] + [
                    _linha_adf("tableCell", ln) for ln in linhas
                ]
                conteudo.append({"type": "table", "content": linhas_adf})
            case Codigo(linguagem, texto):
                attrs = {"language": linguagem} if linguagem else {}
                conteudo.append({"type": "codeBlock", "attrs": attrs, "content": _texto_adf(texto)})
    return {"type": "doc", "version": 1, "content": conteudo}


def adf_para_texto(no: Any) -> str:
    if isinstance(no, dict):
        if no.get("type") == "text":
            return str(no.get("text", ""))
        return " ".join(t for t in (adf_para_texto(f) for f in no.get("content", [])) if t)
    if isinstance(no, list):
        return " ".join(t for t in (adf_para_texto(f) for f in no) if t)
    return ""


def para_wiki_jira(blocos: list[Bloco]) -> str:
    linhas: list[str] = []
    for b in blocos:
        match b:
            case Titulo(nivel, texto):
                linhas.append(f"h{nivel}. {texto}")
            case Paragrafo(texto):
                linhas.append(texto)
            case Lista(itens, ordenada):
                marcador = "#" if ordenada else "*"
                linhas.extend(f"{marcador} {i}" for i in itens)
            case Tabela(cabecalho, linhas_tabela):
                linhas.append("||" + "||".join(cabecalho) + "||")
                linhas.extend("|" + "|".join(c or " " for c in ln) + "|" for ln in linhas_tabela)
            case Codigo(linguagem, texto):
                abre = f"{{code:{linguagem}}}" if linguagem else "{code}"
                linhas.append(f"{abre}\n{texto}\n{{code}}")
        linhas.append("")
    return "\n".join(linhas).strip()
