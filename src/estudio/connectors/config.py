from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from estudio.connectors.databricks import ConsultaDatabricks


def _csv(valor: Any) -> Any:
    if isinstance(valor, str):
        return [p.strip() for p in valor.split(",") if p.strip()]
    return valor


ListaCsv = Annotated[list[str], NoDecode, BeforeValidator(_csv)]


class ConfigJira(BaseModel):
    url: HttpUrl | None = None
    implantacao: Literal["cloud", "datacenter"] = "cloud"
    email: str | None = None
    token: SecretStr | None = None
    tipo_issue: str = "Story"
    projetos_busca: ListaCsv = []


class ConfigConfluence(BaseModel):
    url: HttpUrl | None = None
    email: str | None = None
    token: SecretStr | None = None
    espaco: str | None = None
    pagina_pai_id: str | None = None
    espacos_busca: ListaCsv = []


class ConfigAzdo(BaseModel):
    organizacao: str | None = None
    projeto: str | None = None
    pat: SecretStr | None = None
    token_entra: SecretStr | None = None
    tipo_item: str = "User Story"
    wiki: str | None = None
    url: HttpUrl = HttpUrl("https://dev.azure.com")
    url_busca: HttpUrl = HttpUrl("https://almsearch.dev.azure.com")


class ConfigDatabricks(BaseModel):
    host: HttpUrl | None = None
    token: SecretStr | None = None
    client_id: str | None = None
    client_secret: SecretStr | None = None
    warehouse_id: str | None = None
    esquemas: ListaCsv = []
    consultas: dict[str, ConsultaDatabricks] = {}


class ConfiguracaoConectores(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ESTUDIO_",
        env_nested_delimiter="_",
        env_nested_max_split=1,
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    rastreador: str = "fake"
    wiki: str = "fake"
    fontes: ListaCsv = ["fake"]
    timeout_s: float = 30.0
    tentativas: int = 4

    jira: ConfigJira = ConfigJira()
    confluence: ConfigConfluence = ConfigConfluence()
    azdo: ConfigAzdo = ConfigAzdo()
    databricks: ConfigDatabricks = ConfigDatabricks()
