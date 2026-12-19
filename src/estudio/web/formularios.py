"""Formulários HTML convertidos em tipos na fronteira. Campo fora do formato vira 400 com a lista de erros."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from starlette.datastructures import FormData

from estudio.domain.models import Entrevistado, Segmento


def _lista(valor: Any) -> Any:
    if isinstance(valor, str):
        return [p.strip() for p in valor.replace(";", ",").split(",") if p.strip()]
    return valor


Lista = Annotated[list[Annotated[str, Field(max_length=120)]], BeforeValidator(_lista), Field(max_length=30)]
Texto = Annotated[str, Field(min_length=2, max_length=140)]


class Formulario(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class NovoProjeto(Formulario):
    nome: Annotated[str, Field(min_length=3, max_length=80)]
    descricao: Annotated[str, Field(max_length=2000)] = ""
    segmento: Segmento
    produtos: Lista = []


class NovaEntrevista(Formulario):
    titulo: Texto
    area: Texto
    entrevistados: Lista = []
    produto: Texto
    segmento: Segmento
    data: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class Evento(Formulario):
    evento: Annotated[str, Field(pattern=r"^[a-z_]{3,40}$")]


class NovaVerdade(Formulario):
    texto: Annotated[str, Field(min_length=5, max_length=500)]
    substitui: Annotated[str, Field(pattern=r"^(VRD-\d{4})?$")] = ""


class NovoTermo(Formulario):
    termo: Annotated[str, Field(min_length=2, max_length=80)]
    definicao: Annotated[str, Field(min_length=3, max_length=600)]
    evitar: Lista = []


class RemoverTermo(Formulario):
    termo: Annotated[str, Field(min_length=1, max_length=200)]


class Publicar(Formulario):
    chave_rastreador: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")]


# ---------- frente projeto: entrevistados estruturados (entrevistados-{n}-nome|cargo|area|contato) ----------

_CAMPO_ENTREVISTADO = re.compile(r"^entrevistados-(\d{1,2})-(nome|cargo|area|contato)$")
# E-mail ou login corporativo: uma palavra só, sem espaço. Telefone com espaço ou parênteses fica de fora.
_CONTATO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._%+-]*(@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+)?$")
_LIMITE_ENTREVISTADO = 120


class EntrevistadoInvalido(ValueError):
    pass


def skills(form: FormData) -> list[str]:
    """As skills marcadas: o perfil (radio) e as de conhecimento (checkbox), todas no campo `skills`. Quem
    valida se existem é o serviço."""
    return [v for v in form.getlist("skills") if isinstance(v, str) and v]


def entrevistados(form: Mapping[str, Any]) -> list[Entrevistado]:
    """Linhas do formulário de entrevistados, na ordem de `n`. Linha toda vazia é ignorada; linha com algum
    campo exige o nome."""
    linhas: dict[int, dict[str, str]] = {}
    for chave, valor in form.items():
        if isinstance(valor, str) and (m := _CAMPO_ENTREVISTADO.match(chave)):
            linhas.setdefault(int(m[1]), {})[m[2]] = valor.strip()
    saida = []
    for n, campos in sorted(linhas.items()):
        if not any(campos.values()):
            continue
        if not campos.get("nome"):
            raise EntrevistadoInvalido(
                f"Entrevistado {n}: informe o nome. Cargo, área e contato sozinhos não dizem quem foi ouvido."
            )
        if any(len(v) > _LIMITE_ENTREVISTADO for v in campos.values()):
            raise EntrevistadoInvalido(
                f"Entrevistado {n}: cada campo aceita até {_LIMITE_ENTREVISTADO} caracteres."
            )
        contato = campos.get("contato", "")
        if contato and not _CONTATO.match(contato):
            raise EntrevistadoInvalido(
                f"Entrevistado {n}: o contato aceita só e-mail ou login corporativo, sem espaços."
            )
        saida.append(Entrevistado(**campos))
    return saida


class NovaSkill(Formulario):
    nome: Annotated[str, Field(min_length=3, max_length=80)]
    entrevistado: Annotated[str, Field(max_length=120)] = ""


class NovaConversa(Formulario):
    intencao: Annotated[str, Field(min_length=10, max_length=2000)]


class Versao(Formulario):
    versao: Annotated[str, Field(max_length=80)]


class Descarte(Versao):
    motivo: Annotated[str, Field(min_length=5, max_length=500)]


class Fala(Versao):
    texto: Annotated[str, Field(min_length=1, max_length=4000)]


def _linhas(valor: Any) -> Any:
    return [p.strip() for p in valor.splitlines() if p.strip()] if isinstance(valor, str) else valor


class Enquadrar(Versao):
    titulo: Annotated[str, Field(min_length=5, max_length=140)]
    area: Texto
    produto: Texto
    segmento: Segmento
    temas: Annotated[list[str], BeforeValidator(_linhas)] = []
