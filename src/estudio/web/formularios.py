"""Formulários HTML convertidos em tipos na fronteira. Campo fora do formato vira 400 com a lista de erros."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from estudio.domain.models import Segmento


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


class Publicar(Formulario):
    chave_rastreador: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")]
