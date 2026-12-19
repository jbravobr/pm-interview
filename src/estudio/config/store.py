"""Configuração plug'n'play do LLM e das conexões, persistida em `<dados>/config/conexoes.json`.

O arquivo fica fora do Git dos workspaces. Os segredos ficam cifrados com o `Cofre`. A API pública
nunca devolve segredo em claro: a visão traz só `definido` e a máscara.

**Precedência.** Uma variável de ambiente `ESTUDIO_*` vence o arquivo, campo a campo, e a visão marca o
campo com origem `ambiente`. Assim a produção recebe os segredos do Key Vault por variável de ambiente e
a tela mostra "definido por ambiente". As variáveis são as mesmas de antes: `ESTUDIO_LLM_*` valem para o
perfil ativo, `ESTUDIO_<SECAO>_*` para as conexões, e `ESTUDIO_FONTES`, `ESTUDIO_RASTREADOR` e
`ESTUDIO_WIKI` para a escolha das conexões em uso.

**Montagem.** `montar_llm` e `montar_conectores` convertem o resolvido em `ConfiguracaoLLM` e
`ConfiguracaoConectores` e chamam `llm.criar_llm` e `connectors.registry`. Não há fábrica duplicada.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from estudio.config import repositorio as repo
from estudio.config.cofre import Cofre, ErroConfiguracao
from estudio.config.metadados import (
    DESCRITORES_CONEXAO,
    DESCRITORES_LLM,
    TAREFAS_LLM,
    Descritor,
    Metadados,
    Papel,
    TipoConexao,
    TipoLLM,
    metadados,
)
from estudio.connectors import Conectores, ConfiguracaoConectores, ConfiguracaoInvalida, ErroConector
from estudio.connectors.registry import FONTES, RASTREADORES, WIKIS, FabricaHttp, montar_conector
from estudio.domain.models import UsoLLM, Usuario
from estudio.llm import (
    LLM,
    PRECOS_PADRAO,
    TAREFA_TESTE,
    ConfiguracaoLLM,
    ErroLLM,
    ErroProvedor,
    Preco,
    RespostaMalformada,
    criar_llm,
    provedor_padrao,
)
from estudio.llm._http import sem_token
from estudio.store.auditoria import LogAuditoria, log_global
from estudio.store.workspace import CausaRemota, FalhaRemota, listar_remoto, trava_de

ARQUIVO = Path("config") / "conexoes.json"
MASCARA = "••••••••"
Origem = Literal["ambiente", "arquivo", "padrao", "vazio"]

TIPOS_LLM: tuple[str, ...] = get_args(TipoLLM)
TIPOS_CONEXAO: tuple[str, ...] = get_args(TipoConexao)
# Tipo do perfil -> provedor do registro de `estudio.llm` e autenticação padrão.
_PROVEDOR: dict[str, str] = {
    "claude_code": "claude_code",
    "anthropic": "anthropic",
    "foundry_claude": "anthropic",
    "foundry_openai": "openai_compat",
    "azure_openai": "openai_compat",
    "openai_compat": "openai_compat",
    "fake": "fake",
}
# Cada teste chama o provedor com as credenciais salvas e pode custar. O limite vale por arquivo de
# configuração e por usuário, no processo.
LIMITE_TESTES_POR_MINUTO = 10
_TESTES: dict[tuple[Path, str], deque[float]] = {}
_TESTES_TRAVA = threading.Lock()
_REGISTRO_POR_PAPEL: dict[Papel, dict[str, Callable[..., Any]]] = {
    "fonte": FONTES,
    "rastreador": RASTREADORES,
    "wiki": WIKIS,
}
_URL = TypeAdapter(HttpUrl)


# ---------- documento persistido (fronteira: o arquivo) ----------


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PerfilLLM(_Base):
    campos: dict[str, str] = {}
    segredos: dict[str, str] = {}  # cifrados
    modelos_por_tarefa: dict[str, str] = {}


class Conexao(_Base):
    habilitada: bool = False
    campos: dict[str, str] = {}
    segredos: dict[str, str] = {}  # cifrados


class ConfigCustos(_Base):
    usd_brl: float | None = Field(default=None, gt=0)
    precos: dict[str, Preco] = {}


class ConfigRepositorio(_Base):
    provedor: repo.ProvedorGit = "nenhum"
    modelo_url: str = ""
    usuario: str = ""
    credencial: str | None = None
    push_no_aceite: bool = True

    def resumo(self) -> dict[str, object]:
        return {**self.model_dump(exclude={"credencial"}), "credencial": self.credencial is not None}


class Documento(_Base):
    versao: Literal[1] = 1
    llm_ativo: TipoLLM | None = None  # None: ninguém escolheu o provedor, e o setup ainda não terminou
    perfis: dict[TipoLLM, PerfilLLM] = {}
    conexoes: dict[TipoConexao, Conexao] = {}
    rastreador: str = "fake"
    wiki: str = "fake"
    custos: ConfigCustos = ConfigCustos()
    repositorio: ConfigRepositorio = ConfigRepositorio()

    @model_validator(mode="before")
    @classmethod
    def _sem_permissoes(cls, v: object) -> object:
        """O arquivo gravado quando o Estúdio tinha papéis traz `permissoes`, que não valem mais."""
        return {k: x for k, x in v.items() if k != "permissoes"} if isinstance(v, dict) else v

    def perfil(self, tipo: str) -> PerfilLLM:
        return self.perfis.get(tipo) or PerfilLLM()  # type: ignore[call-overload]

    def conexao(self, tipo: str) -> Conexao:
        return self.conexoes.get(tipo) or Conexao(habilitada=tipo == "fake")  # type: ignore[call-overload]


# ---------- visão pública (sem segredo em claro) ----------


class _Visao(BaseModel):
    model_config = ConfigDict(frozen=True)


class CampoVisao(_Visao):
    nome: str
    rotulo: str
    definido: bool
    valor: str | None = None  # nunca preenchido para segredo
    mascara: str | None = None  # só para segredo definido
    origem: Origem
    variavel: str  # variável de ambiente que vence o arquivo


class PerfilVisao(_Visao):
    tipo: str
    rotulo: str
    ativo: bool
    campos: list[CampoVisao]
    modelos_por_tarefa: dict[str, str]
    faltando: list[str]  # rótulos dos campos obrigatórios vazios


class ConexaoVisao(_Visao):
    tipo: str
    rotulo: str
    papeis: list[Papel]
    habilitada: bool
    campos: list[CampoVisao]
    faltando: list[str]


class RepositorioVisao(_Visao):
    provedor: str
    modelo_url: str
    usuario: str
    credencial_definida: bool
    push_no_aceite: bool
    faltando: list[str]


class PrecoVisao(_Visao):
    modelo: str
    preco: Preco
    origem: Literal["padrao", "arquivo"]


class VisaoConfiguracao(_Visao):
    llm_ativo: str
    llm_ativo_origem: Origem
    perfis: list[PerfilVisao]
    conexoes: list[ConexaoVisao]
    fontes: list[str]
    fontes_origem: Origem
    rastreador: str
    rastreador_origem: Origem
    wiki: str
    wiki_origem: Origem
    usd_brl: float | None
    usd_brl_origem: Origem
    precos: list[PrecoVisao]


Causa = Literal[
    "configuracao", "autenticacao", "nao_encontrado", "limite_taxa", "indisponivel", "rede", "resposta_invalida",
    "provedor", "redirecionado", "recusado",
]  # fmt: skip


class ResultadoTeste(_Visao):
    ok: bool
    latencia_ms: int
    mensagem: str  # amigável, em pt-BR
    causa: Causa | None = None
    detalhe: str | None = None  # texto técnico do provedor, sem segredo
    uso: UsoLLM | None = None


_MENSAGENS: dict[str, str] = {
    "autenticacao": "O serviço recusou a credencial. Confira a chave, o token ou as permissões da conta.",
    "nao_encontrado": "Endereço, modelo ou deployment não encontrado. Confira a URL e os nomes.",
    "limite_taxa": "O serviço limitou as requisições. Tente de novo em instantes.",
    "indisponivel": "O serviço respondeu com erro ou não respondeu a tempo.",
    "rede": "Sem conexão com o endereço. Confira a URL, o proxy e a rede.",
    "resposta_invalida": "O serviço respondeu, mas fora do formato esperado.",
    "provedor": "O provedor não completou a chamada.",
}

_MENSAGENS_GIT: dict[CausaRemota, str] = {
    "autenticacao": "O servidor recusou a credencial. Confira se o token está certo, se não venceu e se pode ler e "
    "gravar no repositório.",
    "nao_encontrado": "O servidor não achou o repositório {url}. Crie um repositório com o nome do projeto ou "
    "confira o endereço.",
    "rede": "Sem conexão com o servidor. Confira o endereço, o proxy e a rede.",
    "indisponivel": "O servidor não respondeu a tempo. Tente de novo em instantes.",
    "redirecionado": "O servidor respondeu com um redirecionamento para outro endereço. O Estúdio não segue "
    "redirecionamento, para não levar a credencial a outro servidor: use no modelo o endereço final do repositório.",
    "recusado": "O servidor recusou a operação no repositório {url}.",
    "provedor": "O git não conseguiu ler o repositório {url}. O detalhe técnico ficou no log do Estúdio.",
}


# ---------- ambiente ----------


class _Geral(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ESTUDIO_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    modo_dev: bool = True
    usd_brl: float | None = Field(default=None, gt=0)


class _LLMSoArgumentos(ConfiguracaoLLM):
    """`ConfiguracaoLLM` montada só com o que o store resolveu, sem ler o ambiente de novo."""

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, *_, **__):  # type: ignore[override]
        return (init_settings,)


class _ConectoresSoArgumentos(ConfiguracaoConectores):
    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, *_, **__):  # type: ignore[override]
        return (init_settings,)


@dataclass(frozen=True)
class _Ambiente:
    llm: dict[str, Any] = field(default_factory=dict)
    secoes: dict[str, dict[str, Any]] = field(default_factory=dict)
    topo: dict[str, Any] = field(default_factory=dict)
    usd_brl: float | None = None
    modo_dev: bool = True

    def geral_conectores(self) -> dict[str, Any]:
        return {k: v for k, v in self.topo.items() if k in ("timeout_s", "tentativas")}


def _campos_invalidos(e: ValidationError) -> str:
    return ", ".join(sorted({"_".join(str(p) for p in err["loc"]).upper() for err in e.errors()}))


def _ler_ambiente(env_file: str | None) -> _Ambiente:
    try:
        llm = ConfiguracaoLLM(_env_file=env_file)  # type: ignore[call-arg]
        con = ConfiguracaoConectores(_env_file=env_file)  # type: ignore[call-arg]
        geral = _Geral(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as e:
        raise ErroConfiguracao(f"variável de ambiente inválida: {_campos_invalidos(e)}") from None
    secoes = {
        s: {c: getattr(getattr(con, s), c) for c in getattr(con, s).model_fields_set}
        for s in ("jira", "confluence", "azdo", "databricks")
        if s in con.model_fields_set
    }
    topo = {
        c: getattr(con, c)
        for c in ("fontes", "rastreador", "wiki", "timeout_s", "tentativas")
        if c in con.model_fields_set
    }
    return _Ambiente(
        llm={c: getattr(llm, c) for c in llm.model_fields_set},
        secoes=secoes,
        topo=topo,
        usd_brl=geral.usd_brl,
        modo_dev=geral.modo_dev,
    )


# ---------- resolução campo a campo ----------


@dataclass(frozen=True)
class _Resolvido:
    valores: dict[str, Any]  # segredos como SecretStr; só com decifrar=True
    origens: dict[str, Origem]


def _texto(valor: Any) -> str:
    if isinstance(valor, list | tuple):
        return ",".join(str(v) for v in valor)
    return "" if valor is None else str(valor)


def _vazio(valor: Any) -> bool:
    return valor is None or valor == "" or valor == [] or valor == {}


def _limpar(texto: str, segredos: Iterable[str]) -> str:
    for s in segredos:
        if len(s) >= 4:
            texto = texto.replace(s, "[redigido]")
    return sem_token(" ".join(texto.split()))[:300]


def _causa_llm(e: ErroLLM) -> str:
    if isinstance(e, RespostaMalformada):
        return "resposta_invalida"
    status = e.status if isinstance(e, ErroProvedor) else None
    if status in (401, 403):
        return "autenticacao"
    if status == 404:
        return "nao_encontrado"
    if status == 429:
        return "limite_taxa"
    if status is not None and status >= 500:
        return "indisponivel"
    if "falha de rede" in str(e):
        return "rede"
    if "sem resposta" in str(e):
        return "indisponivel"
    return "provedor"


class ConfiguracaoStore:
    def __init__(
        self,
        raiz_dados: Path,
        *,
        env_file: str | None = ".env",
        fabrica_http: FabricaHttp | None = None,
        fabrica_llm: Callable[[ConfiguracaoLLM, Mapping[str, Preco]], LLM] = criar_llm,
        relogio_testes: Callable[[], float] = time.monotonic,
    ):
        self.arquivo = (Path(raiz_dados) / ARQUIVO).resolve()
        self.auditoria: LogAuditoria = log_global(raiz_dados)
        self._env_file = env_file
        self._http = fabrica_http
        self._fabrica_llm = fabrica_llm
        self._trava: threading.RLock = trava_de(self.arquivo.parent)
        self._cofre: Cofre | None = None
        self._relogio_testes = relogio_testes

    def __repr__(self) -> str:
        return f"ConfiguracaoStore({self.arquivo})"

    # ---------- arquivo e cofre ----------

    def _cofre_aberto(self) -> Cofre:
        if self._cofre is None:
            self._cofre = Cofre.abrir(self.arquivo.parent, modo_dev=_ler_ambiente(self._env_file).modo_dev)
        return self._cofre

    def _ler(self) -> Documento:
        with self._trava:
            if not self.arquivo.is_file():
                return Documento()
            try:
                return Documento.model_validate_json(self.arquivo.read_bytes())
            except ValidationError as e:
                raise ErroConfiguracao(f"{self.arquivo.name} inválido: {_campos_invalidos(e)}") from None

    def _gravar(self, doc: Documento) -> None:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.arquivo.with_suffix(".tmp")
        temporario.write_text(doc.model_dump_json(indent=2), encoding="utf-8", newline="\n")
        try:
            os.chmod(temporario, 0o600)
        except OSError:
            pass
        os.replace(temporario, self.arquivo)

    def _alterar(self, usuario: Usuario, alvo: str, mudar: Callable[[Documento], dict[str, object]]) -> None:
        with self._trava:
            doc = self._ler()
            detalhes = mudar(doc)
            self._gravar(doc)
            self.auditoria.registrar(usuario.login, "config.alterar", alvo=alvo, detalhes=detalhes)

    # ---------- resolução ----------

    def _resolver(
        self,
        desc: Descritor,
        campos: Mapping[str, str],
        segredos: Mapping[str, str],
        ambiente: Mapping[str, Any],
        *,
        decifrar: bool,
    ) -> _Resolvido:
        valores: dict[str, Any] = {}
        origens: dict[str, Origem] = {}
        for c in desc.campos:
            if c.nome in ambiente and not _vazio(ambiente[c.nome]):
                valores[c.nome], origens[c.nome] = ambiente[c.nome], "ambiente"
            elif c.tipo == "segredo" and c.nome in segredos:
                valores[c.nome] = self._cofre_aberto().decifrar(segredos[c.nome]) if decifrar else MASCARA
                origens[c.nome] = "arquivo"
            elif c.tipo != "segredo" and campos.get(c.nome):
                valores[c.nome], origens[c.nome] = campos[c.nome], "arquivo"
            elif c.padrao:
                valores[c.nome], origens[c.nome] = c.padrao, "padrao"
            else:
                origens[c.nome] = "vazio"
        extras = {k: v for k, v in ambiente.items() if k not in valores and not _vazio(v)}
        return _Resolvido({**extras, **valores}, origens)

    def _ativo(self, doc: Documento, amb: _Ambiente) -> tuple[str, Origem]:
        do_ambiente = amb.llm.get("provedor")
        if do_ambiente:
            if do_ambiente not in DESCRITORES_LLM:
                raise ErroConfiguracao(
                    f"ESTUDIO_LLM_PROVEDOR={do_ambiente!r} desconhecido; opções: {', '.join(TIPOS_LLM)}"
                )
            return do_ambiente, "ambiente"
        if doc.llm_ativo is None:
            return provedor_padrao(), "padrao"
        return doc.llm_ativo, "arquivo"

    def _perfil(self, doc: Documento, amb: _Ambiente, tipo: str, *, decifrar: bool) -> _Resolvido:
        ativo, _ = self._ativo(doc, amb)
        perfil = doc.perfil(tipo)
        ambiente = {k: v for k, v in amb.llm.items() if k != "provedor"} if tipo == ativo else {}
        r = self._resolver(DESCRITORES_LLM[tipo], perfil.campos, perfil.segredos, ambiente, decifrar=decifrar)
        if "modelos_por_tarefa" not in r.valores and perfil.modelos_por_tarefa:
            r.valores["modelos_por_tarefa"] = dict(perfil.modelos_por_tarefa)
        return r

    def _conexao(self, doc: Documento, amb: _Ambiente, tipo: str, *, decifrar: bool) -> _Resolvido:
        desc = DESCRITORES_CONEXAO[tipo]
        conexao = doc.conexao(tipo)
        return self._resolver(
            desc, conexao.campos, conexao.segredos, amb.secoes.get(desc.secao, {}), decifrar=decifrar
        )

    @staticmethod
    def _faltando(desc: Descritor, valores: Mapping[str, Any]) -> list[str]:
        nomes = [c.nome for c in desc.campos if c.obrigatorio and _vazio(valores.get(c.nome))]
        tem = lambda n: not _vazio(valores.get(n))
        if desc.tipo == "jira" and valores.get("implantacao", "cloud") == "cloud" and not tem("email"):
            nomes.append("email")
        if desc.tipo in ("azure_boards", "azure_wiki") and not (tem("pat") or tem("token_entra")):
            nomes.append("pat")
        if desc.tipo == "databricks" and not (tem("token") or (tem("client_id") and tem("client_secret"))):
            nomes.append("token")
        return [desc.campo(n).rotulo for n in dict.fromkeys(nomes)]  # type: ignore[union-attr]

    def _em_uso(self, doc: Documento, amb: _Ambiente) -> dict[str, tuple[Any, Origem]]:
        habilitadas = [t for t in TIPOS_CONEXAO if doc.conexao(t).habilitada]
        arquivo: Origem = "arquivo" if self.arquivo.is_file() else "padrao"
        return {
            "fontes": (list(amb.topo["fontes"]), "ambiente")
            if "fontes" in amb.topo
            else (habilitadas, arquivo),
            "rastreador": (amb.topo["rastreador"], "ambiente")
            if "rastreador" in amb.topo
            else (doc.rastreador, arquivo),
            "wiki": (amb.topo["wiki"], "ambiente") if "wiki" in amb.topo else (doc.wiki, arquivo),
        }

    # ---------- leitura pública ----------

    def metadados(self) -> Metadados:
        return metadados()

    def llm_escolhido(self) -> bool:
        """O setup terminou: alguém escolheu o provedor na tela ou pela variável `ESTUDIO_LLM_PROVEDOR`."""
        return self._ativo(self._ler(), _ler_ambiente(self._env_file))[1] != "padrao"

    def visao(self) -> VisaoConfiguracao:
        doc, amb = self._ler(), _ler_ambiente(self._env_file)
        ativo, ativo_origem = self._ativo(doc, amb)
        perfis = []
        for tipo, desc in DESCRITORES_LLM.items():
            r = self._perfil(doc, amb, tipo, decifrar=False)
            variavel = (lambda n: f"ESTUDIO_LLM_{n.upper()}") if tipo == ativo else (lambda n: "")
            perfis.append(
                PerfilVisao(
                    tipo=tipo,
                    rotulo=desc.rotulo,
                    ativo=tipo == ativo,
                    campos=self._campos_visao(desc, r, variavel),
                    modelos_por_tarefa=r.valores.get("modelos_por_tarefa", {}),
                    faltando=self._faltando(desc, r.valores),
                )
            )
        conexoes = []
        for tipo, desc in DESCRITORES_CONEXAO.items():
            r = self._conexao(doc, amb, tipo, decifrar=False)
            conexoes.append(
                ConexaoVisao(
                    tipo=tipo,
                    rotulo=desc.rotulo,
                    papeis=desc.papeis,
                    habilitada=doc.conexao(tipo).habilitada,
                    campos=self._campos_visao(
                        desc, r, lambda n, s=desc.secao: f"ESTUDIO_{s.upper()}_{n.upper()}"
                    ),
                    faltando=self._faltando(desc, r.valores),
                )
            )
        uso = self._em_uso(doc, amb)
        arquivo: Origem = "arquivo" if doc.custos.usd_brl is not None else "vazio"
        return VisaoConfiguracao(
            llm_ativo=ativo,
            llm_ativo_origem=ativo_origem,
            perfis=perfis,
            conexoes=conexoes,
            fontes=uso["fontes"][0],
            fontes_origem=uso["fontes"][1],
            rastreador=uso["rastreador"][0],
            rastreador_origem=uso["rastreador"][1],
            wiki=uso["wiki"][0],
            wiki_origem=uso["wiki"][1],
            usd_brl=amb.usd_brl if amb.usd_brl is not None else doc.custos.usd_brl,
            usd_brl_origem="ambiente" if amb.usd_brl is not None else arquivo,
            precos=self._precos_visao(doc),
        )

    @staticmethod
    def _campos_visao(desc: Descritor, r: _Resolvido, variavel: Callable[[str], str]) -> list[CampoVisao]:
        saida = []
        for c in desc.campos:
            definido = r.origens[c.nome] != "vazio"
            segredo = c.tipo == "segredo"
            saida.append(
                CampoVisao(
                    nome=c.nome,
                    rotulo=c.rotulo,
                    definido=definido,
                    valor=None if segredo or not definido else _texto(r.valores[c.nome]),
                    mascara=MASCARA if segredo and definido else None,
                    origem=r.origens[c.nome],
                    variavel=variavel(c.nome),
                )
            )
        return saida

    @staticmethod
    def _precos_visao(doc: Documento) -> list[PrecoVisao]:
        modelos_em_perfis = {
            m
            for p in doc.perfis.values()
            for m in [p.campos.get("modelo", ""), *p.modelos_por_tarefa.values()]
            if m
        }
        linhas = {m: PrecoVisao(modelo=m, preco=p, origem="padrao") for m, p in PRECOS_PADRAO.items()}
        linhas |= {
            m: PrecoVisao(modelo=m, preco=Preco(), origem="padrao") for m in modelos_em_perfis - set(linhas)
        }
        linhas |= {m: PrecoVisao(modelo=m, preco=p, origem="arquivo") for m, p in doc.custos.precos.items()}
        return sorted(linhas.values(), key=lambda linha: linha.modelo)

    def visao_repositorio(self) -> RepositorioVisao:
        r = self._ler().repositorio
        faltando = ["a credencial"] if r.provedor != "nenhum" and r.credencial is None else []
        return RepositorioVisao(
            provedor=r.provedor,
            modelo_url=r.modelo_url,
            usuario=r.usuario,
            credencial_definida=r.credencial is not None,
            push_no_aceite=r.push_no_aceite,
            faltando=faltando,
        )

    def repositorio(self, *, com_credencial: bool = True) -> repo.Repositorio:
        r = self._ler().repositorio
        if r.provedor == "nenhum":
            return repo.Repositorio(push_no_aceite=r.push_no_aceite)
        token = (
            self._cofre_aberto().decifrar(r.credencial).get_secret_value()
            if r.credencial and com_credencial
            else None
        )
        return repo.Repositorio(
            r.provedor,
            r.modelo_url,
            repo.credencial(r.provedor, token, r.usuario) if token else None,
            r.push_no_aceite,
        )

    def tabela_precos(self) -> dict[str, Preco]:
        return {**PRECOS_PADRAO, **self._ler().custos.precos}

    def taxa_usd_brl(self) -> float | None:
        amb = _ler_ambiente(self._env_file)
        return amb.usd_brl if amb.usd_brl is not None else self._ler().custos.usd_brl

    # ---------- montagem ----------

    def _config_llm(self, doc: Documento, amb: _Ambiente, tipo: str) -> ConfiguracaoLLM:
        r = self._perfil(doc, amb, tipo, decifrar=True)
        faltando = self._faltando(DESCRITORES_LLM[tipo], r.valores)
        if faltando:
            raise ErroConfiguracao(f"{DESCRITORES_LLM[tipo].rotulo}: preencha {', '.join(faltando)}")
        dados = {k: v for k, v in r.valores.items() if not _vazio(v)}
        try:
            return _LLMSoArgumentos(**{**dados, "provedor": _PROVEDOR[tipo]})
        except ValidationError as e:
            raise ErroConfiguracao(
                f"{DESCRITORES_LLM[tipo].rotulo}: campo inválido: {_campos_invalidos(e)}"
            ) from None

    def montar_llm(self) -> LLM:
        doc, amb = self._ler(), _ler_ambiente(self._env_file)
        ativo, _ = self._ativo(doc, amb)
        return self._fabrica_llm(self._config_llm(doc, amb, ativo), self.tabela_precos())

    def _config_conexao(
        self, doc: Documento, amb: _Ambiente, tipo: str, *, publicar: bool = False
    ) -> ConfiguracaoConectores:
        desc = DESCRITORES_CONEXAO[tipo]
        r = self._conexao(doc, amb, tipo, decifrar=True)
        faltando = self._faltando(desc, r.valores)
        if publicar and tipo == "confluence" and _vazio(r.valores.get("espaco")):
            faltando.append(desc.campo("espaco").rotulo)  # type: ignore[union-attr]
        if faltando:
            raise ErroConfiguracao(f"{desc.rotulo}: preencha {', '.join(faltando)}")
        dados = {k: v for k, v in r.valores.items() if not _vazio(v)}
        try:
            return _ConectoresSoArgumentos(
                **({desc.secao: dados} if desc.secao else {}), **amb.geral_conectores()
            )
        except ValidationError as e:
            raise ErroConfiguracao(f"{desc.rotulo}: campo inválido: {_campos_invalidos(e)}") from None

    def _montar(self, papel: Papel, tipo: str, doc: Documento, amb: _Ambiente) -> Any:
        if tipo not in DESCRITORES_CONEXAO or papel not in DESCRITORES_CONEXAO[tipo].papeis:
            raise ErroConfiguracao(f"{tipo!r} não serve como {papel}")
        cfg = self._config_conexao(doc, amb, tipo, publicar=papel != "fonte")
        try:
            return montar_conector(_REGISTRO_POR_PAPEL[papel], tipo, cfg, fabrica_http=self._http)
        except ConfiguracaoInvalida as e:
            raise ErroConfiguracao(f"{DESCRITORES_CONEXAO[tipo].rotulo}: {e}") from None

    def montar_conectores(self) -> Conectores:
        doc, amb = self._ler(), _ler_ambiente(self._env_file)
        uso = self._em_uso(doc, amb)
        return Conectores(
            fontes=[self._montar("fonte", t, doc, amb) for t in dict.fromkeys(uso["fontes"][0])],
            rastreador=self._montar("rastreador", uso["rastreador"][0], doc, amb),
            wiki=self._montar("wiki", uso["wiki"][0], doc, amb),
        )

    # ---------- testes de conexão ----------

    def _segredos_em_claro(self, r: _Resolvido) -> list[str]:
        return [v.get_secret_value() for v in r.valores.values() if isinstance(v, SecretStr)]

    def _sem_cota(self, usuario: Usuario) -> ResultadoTeste | None:
        agora = self._relogio_testes()
        with _TESTES_TRAVA:
            feitos = _TESTES.setdefault((self.arquivo, usuario.login), deque())
            while feitos and agora - feitos[0] >= 60:
                feitos.popleft()
            if len(feitos) >= LIMITE_TESTES_POR_MINUTO:
                return ResultadoTeste(
                    ok=False,
                    latencia_ms=0,
                    mensagem=f"Limite de {LIMITE_TESTES_POR_MINUTO} testes por minuto atingido. Aguarde um pouco.",
                    causa="limite_taxa",
                )
            feitos.append(agora)
        return None

    def testar_llm(self, usuario: Usuario, tipo: str | None = None) -> ResultadoTeste:
        """Uma chamada mínima ao perfil (o ativo, sem `tipo`). Custa poucos tokens no provedor real.

        Com limite de testes por minuto; cada teste vira um evento `config.testar_llm`.
        """
        doc, amb = self._ler(), _ler_ambiente(self._env_file)
        tipo = tipo or self._ativo(doc, amb)[0]
        if tipo not in DESCRITORES_LLM:
            raise ErroConfiguracao(f"perfil de LLM desconhecido: {tipo!r}")
        resultado = self._sem_cota(usuario) or self._testar_llm(doc, amb, tipo)
        self._registrar_teste(usuario, "config.testar_llm", f"llm:{tipo}", resultado)
        return resultado

    def _testar_llm(self, doc: Documento, amb: _Ambiente, tipo: str) -> ResultadoTeste:
        inicio = time.monotonic()
        segredos: list[str] = []
        try:
            segredos = self._segredos_em_claro(self._perfil(doc, amb, tipo, decifrar=True))
            llm = self._fabrica_llm(self._config_llm(doc, amb, tipo), self.tabela_precos())
            resposta = llm.gerar_json(
                TAREFA_TESTE,
                "Teste de conexão do Estúdio de Requisitos. Responda só com o objeto pedido.",
                'Responda {"ok": true}.',
                {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
            )
        except (ErroConfiguracao, ValueError) as e:
            resultado = ResultadoTeste(
                ok=False, latencia_ms=_ms(inicio), mensagem=_limpar(str(e), segredos), causa="configuracao"
            )
        except ErroLLM as e:
            causa = _causa_llm(e)
            resultado = ResultadoTeste(
                ok=False,
                latencia_ms=_ms(inicio),
                mensagem=_MENSAGENS[causa],
                causa=causa,  # type: ignore[arg-type]
                detalhe=_limpar(str(e), segredos),
                uso=e.uso,
            )
        else:
            ok = resposta.dados.get("ok") is True
            uso = resposta.uso
            resultado = ResultadoTeste(
                ok=ok,
                latencia_ms=_ms(inicio),
                mensagem=(
                    f"{DESCRITORES_LLM[tipo].rotulo} respondeu com {uso.modelo} em {_ms(inicio)} ms."
                    if ok
                    else _MENSAGENS["resposta_invalida"]
                ),
                causa=None if ok else "resposta_invalida",
                uso=uso,
            )
        return resultado

    def testar_conexao(self, usuario: Usuario, tipo: str) -> ResultadoTeste:
        """Uma busca de uma palavra, que só lê. Serve para os cinco conectores.

        Com limite de testes por minuto; cada teste vira um evento `config.testar_conexao`.
        """
        if tipo not in DESCRITORES_CONEXAO:
            raise ErroConfiguracao(f"conexão desconhecida: {tipo!r}")
        doc, amb = self._ler(), _ler_ambiente(self._env_file)
        resultado = self._sem_cota(usuario) or self._testar_conexao(doc, amb, tipo)
        self._registrar_teste(usuario, "config.testar_conexao", f"conexao:{tipo}", resultado)
        return resultado

    def _testar_conexao(self, doc: Documento, amb: _Ambiente, tipo: str) -> ResultadoTeste:
        inicio = time.monotonic()
        segredos: list[str] = []
        try:
            segredos = self._segredos_em_claro(self._conexao(doc, amb, tipo, decifrar=True))
            fonte = self._montar("fonte", tipo, doc, amb)
            achados = fonte.buscar("requisitos", 1)
        except ErroConfiguracao as e:
            resultado = ResultadoTeste(
                ok=False, latencia_ms=_ms(inicio), mensagem=_limpar(str(e), segredos), causa="configuracao"
            )
        except ErroConector as e:
            causa = e.causa.value
            resultado = ResultadoTeste(
                ok=False,
                latencia_ms=_ms(inicio),
                mensagem=_MENSAGENS.get(causa, _MENSAGENS["provedor"]),
                causa=causa,  # type: ignore[arg-type]
                detalhe=_limpar(e.mensagem, segredos),
            )
        else:
            resultado = ResultadoTeste(
                ok=True,
                latencia_ms=_ms(inicio),
                mensagem=f"{DESCRITORES_CONEXAO[tipo].rotulo} respondeu em {_ms(inicio)} ms "
                f"({len(achados)} resultado(s) na busca de teste).",
            )
        return resultado

    def testar_repositorio(self, usuario: Usuario, projeto: str) -> ResultadoTeste:
        resultado = self._sem_cota(usuario) or self._testar_repositorio(projeto)
        self._registrar_teste(usuario, "config.testar_repositorio", f"repositorio:{projeto}", resultado)
        return resultado

    def _testar_repositorio(self, projeto: str) -> ResultadoTeste:
        inicio = time.monotonic()
        try:
            r = self.repositorio()
            url = r.url(projeto)
            if url is None:
                raise ErroConfiguracao("escolha o provedor e salve o endereço do repositório antes de testar")
            refs = listar_remoto(url, r.credencial)
        except ErroConfiguracao as e:
            return ResultadoTeste(
                ok=False, latencia_ms=_ms(inicio), mensagem=_frase(str(e)), causa="configuracao"
            )
        except FalhaRemota as e:
            return ResultadoTeste(
                ok=False,
                latencia_ms=_ms(inicio),
                mensagem=_MENSAGENS_GIT[e.causa].format(url=url),
                causa=e.causa,
            )
        n = len([ref for ref in refs if ref != "HEAD"])
        conteudo = (
            (f"{n} ramo ou tag." if n == 1 else f"{n} ramos e tags.")
            if n
            else "o repositório está vazio e recebe o primeiro envio no próximo aceite."
        )
        return ResultadoTeste(
            ok=True,
            latencia_ms=_ms(inicio),
            mensagem=f"O Estúdio acessou {url} em {_ms(inicio)} ms: {conteudo}",
        )

    def _registrar_teste(self, usuario: Usuario, acao: str, alvo: str, r: ResultadoTeste) -> None:
        self.auditoria.registrar(
            usuario.login,
            acao,
            alvo=alvo,
            detalhes={"ok": r.ok, "causa": r.causa, "latencia_ms": r.latencia_ms},
            uso_llm=r.uso,
        )

    # ---------- alterações (cada uma vira um evento config.alterar) ----------

    def ativar_llm(self, usuario: Usuario, tipo: str) -> None:
        if tipo not in DESCRITORES_LLM:
            raise ErroConfiguracao(f"perfil de LLM desconhecido: {tipo!r}")

        def mudar(doc: Documento) -> dict[str, object]:
            anterior, doc.llm_ativo = doc.llm_ativo, tipo  # type: ignore[assignment]
            return {"de": anterior, "para": tipo}

        self._alterar(usuario, "llm:ativo", mudar)

    def salvar_perfil_llm(
        self,
        usuario: Usuario,
        tipo: str,
        *,
        campos: Mapping[str, str] | None = None,
        segredos: Mapping[str, str | None] | None = None,
        modelos_por_tarefa: Mapping[str, str] | None = None,
    ) -> None:
        """Campo vazio volta ao padrão. Segredo: texto troca, `None` ou vazio remove, ausente mantém."""
        desc = _descritor(DESCRITORES_LLM, tipo, "perfil de LLM")
        if modelos_por_tarefa and (fora := sorted(set(modelos_por_tarefa) - set(TAREFAS_LLM))):
            raise ErroConfiguracao(f"tarefas desconhecidas: {', '.join(fora)}", campo="modelos_por_tarefa")
        amb = _ler_ambiente(self._env_file)
        ambiente = amb.llm if amb.llm.get("provedor") in (None, "", tipo) else {}

        def mudar(doc: Documento) -> dict[str, object]:
            perfil = doc.perfil(tipo)
            detalhes = self._aplicar(desc, perfil, campos or {}, segredos or {}, ambiente)
            if modelos_por_tarefa is not None:
                novos = {t: m.strip() for t, m in modelos_por_tarefa.items() if m.strip()}
                perfil.modelos_por_tarefa = novos
                detalhes["modelos_por_tarefa"] = novos
            doc.perfis[tipo] = perfil  # type: ignore[index]
            return detalhes

        self._alterar(usuario, f"llm:{tipo}", mudar)

    def salvar_conexao(
        self,
        usuario: Usuario,
        tipo: str,
        *,
        habilitada: bool | None = None,
        campos: Mapping[str, str] | None = None,
        segredos: Mapping[str, str | None] | None = None,
    ) -> None:
        desc = _descritor(DESCRITORES_CONEXAO, tipo, "conexão")
        ambiente = _ler_ambiente(self._env_file).secoes.get(desc.secao, {})

        def mudar(doc: Documento) -> dict[str, object]:
            conexao = doc.conexao(tipo)
            detalhes = self._aplicar(desc, conexao, campos or {}, segredos or {}, ambiente)
            if habilitada is not None:
                destinos = [p for p, d in (("rastreador", doc.rastreador), ("wiki", doc.wiki)) if d == tipo]
                if not habilitada and destinos:
                    raise ErroConfiguracao(
                        f"{desc.rotulo} é o destino de publicação ({', '.join(destinos)}); troque o destino antes",
                        campo="habilitada",
                    )
                conexao.habilitada = habilitada
                detalhes["habilitada"] = habilitada
            doc.conexoes[tipo] = conexao  # type: ignore[index]
            return detalhes

        self._alterar(usuario, f"conexao:{tipo}", mudar)

    def definir_publicacao(
        self, usuario: Usuario, *, rastreador: str | None = None, wiki: str | None = None
    ) -> None:
        def mudar(doc: Documento) -> dict[str, object]:
            detalhes: dict[str, object] = {}
            for papel, tipo in (("rastreador", rastreador), ("wiki", wiki)):
                if tipo is None:
                    continue
                desc = DESCRITORES_CONEXAO.get(tipo)
                if desc is None or papel not in desc.papeis:
                    raise ErroConfiguracao(f"{tipo!r} não serve como {papel}", campo=papel)
                if not doc.conexao(tipo).habilitada:
                    raise ErroConfiguracao(
                        f"habilite {desc.rotulo} antes de usá-la como {papel}", campo=papel
                    )
                setattr(doc, papel, tipo)
                detalhes[papel] = tipo
            return detalhes

        self._alterar(usuario, "publicacao", mudar)

    def definir_taxa_usd_brl(self, usuario: Usuario, taxa: float | None) -> None:
        if taxa is not None and not taxa > 0:
            raise ErroConfiguracao("a taxa USD→BRL precisa ser maior que zero", campo="usd_brl")

        def mudar(doc: Documento) -> dict[str, object]:
            doc.custos.usd_brl = taxa
            return {"usd_brl": taxa}

        self._alterar(usuario, "custos:usd_brl", mudar)

    def definir_preco(self, usuario: Usuario, modelo: str, preco: Preco | None) -> None:
        """`None` tira a edição: o modelo volta ao preço padrão ou fica sem preço."""
        modelo = modelo.strip()
        if not modelo:
            raise ErroConfiguracao("informe o modelo", campo="modelo")

        def mudar(doc: Documento) -> dict[str, object]:
            if preco is None:
                doc.custos.precos.pop(modelo, None)
            else:
                doc.custos.precos[modelo] = preco
            return {"modelo": modelo, "preco": preco.model_dump() if preco else None}

        self._alterar(usuario, f"custos:preco:{modelo}", mudar)

    def salvar_repositorio(
        self,
        usuario: Usuario,
        *,
        provedor: str,
        modelo_url: str,
        push_no_aceite: bool,
        usuario_git: str = "",
        credencial: repo.AcaoCredencial = "manter",
    ) -> repo.MudancaCredencial:
        """Trocar o provedor ou o servidor do modelo descarta a credencial salva: ela não vai a outro servidor."""
        if provedor != "nenhum" and provedor not in repo.PROVEDORES_GIT:
            raise ErroConfiguracao(f"provedor de repositório desconhecido: {provedor!r}", campo="provedor")
        modelo = repo.validar_modelo(modelo_url) if provedor != "nenhum" or modelo_url.strip() else ""
        pedido = repo.PROVEDORES_GIT[provedor].usuario if provedor != "nenhum" else ""
        usuario_git = repo.sem_controle(
            usuario_git.strip() if isinstance(pedido, repo.UsuarioPedido) else "", "usuario_git", "o usuário"
        )
        if ":" in usuario_git or any(c.isspace() for c in usuario_git):
            raise ErroConfiguracao("o usuário não pode ter dois-pontos nem espaços", campo="usuario_git")
        if isinstance(pedido, repo.UsuarioPedido) and pedido.obrigatorio and not usuario_git:
            raise ErroConfiguracao(
                f"informe o usuário do {repo.PROVEDORES_GIT[provedor].rotulo} dono do token",
                campo="usuario_git",
            )
        token = ""
        if isinstance(credencial, repo.TrocarCredencial):
            token = repo.sem_controle(
                credencial.token.get_secret_value().strip(), "credencial", "a credencial"
            )
            if not token:
                raise ErroConfiguracao("cole o token da credencial", campo="credencial")
        mudanca: list[repo.MudancaCredencial] = []

        def mudar(doc: Documento) -> dict[str, object]:
            antes = doc.repositorio
            depois = antes.model_copy(
                update={
                    "provedor": provedor,
                    "modelo_url": modelo,
                    "usuario": usuario_git,
                    "push_no_aceite": push_no_aceite,
                }
            )
            outro_servidor = (antes.provedor, repo.servidor(antes.modelo_url)) != (
                provedor,
                repo.servidor(modelo),
            )
            mudou: repo.MudancaCredencial = "mantida"
            if token:
                depois.credencial, mudou = self._cofre_aberto().cifrar(token), "trocada"
            elif antes.credencial is not None and credencial == "remover":
                depois.credencial, mudou = None, "removida"
            elif antes.credencial is not None and outro_servidor:
                depois.credencial, mudou = None, "descartada"
            doc.repositorio = depois
            mudanca.append(mudou)
            return {"antes": antes.resumo(), "depois": depois.resumo(), "credencial": mudou}

        self._alterar(usuario, "repositorio", mudar)
        return mudanca[0]

    def _aplicar(
        self,
        desc: Descritor,
        alvo: PerfilLLM | Conexao,
        campos: Mapping[str, str],
        segredos: Mapping[str, str | None],
        ambiente: Mapping[str, Any],
    ) -> dict[str, object]:
        """Valida e aplica campos e segredos. Os detalhes de auditoria levam só os nomes dos segredos.

        O segredo fica preso ao servidor para o qual foi dado: quem troca a URL informa o segredo de novo. O que vem
        do ambiente só aceita URL do ambiente, porque a tela não tem como descartá-lo."""
        antes = _servidores(desc, alvo.campos, ambiente)
        for nome, bruto in campos.items():
            c = desc.campo(nome)
            if c is None or c.tipo == "segredo":
                raise ErroConfiguracao(f"{desc.rotulo}: campo desconhecido: {nome!r}", campo=nome)
            valor = bruto.strip()
            if valor:
                _validar_campo(desc, c.nome, c.tipo, c.opcoes, valor)
                alvo.campos[nome] = valor
            else:
                alvo.campos.pop(nome, None)
        trocados, removidos, descartados = [], [], []
        if _servidores(desc, alvo.campos, ambiente) != antes:
            do_ambiente = [c for c in desc.campos if c.tipo == "segredo" and not _vazio(ambiente.get(c.nome))]
            if do_ambiente:
                url = next(c for c in desc.campos if c.tipo == "url")
                raise ErroConfiguracao(
                    f"{desc.rotulo}: {do_ambiente[0].rotulo} vem do ambiente, então o endereço também precisa vir: "
                    f"defina ESTUDIO_{(desc.secao or 'llm').upper()}_{url.nome.upper()}",
                    campo=url.nome,
                )
            descartados = sorted(set(alvo.segredos) - {n for n, v in segredos.items() if v})
            for nome in descartados:
                del alvo.segredos[nome]
        for nome, valor in segredos.items():
            c = desc.campo(nome)
            if c is None or c.tipo != "segredo":
                raise ErroConfiguracao(f"{desc.rotulo}: segredo desconhecido: {nome!r}", campo=nome)
            if valor:
                alvo.segredos[nome] = self._cofre_aberto().cifrar(valor.strip())
                trocados.append(nome)
            elif alvo.segredos.pop(nome, None) is not None:
                removidos.append(nome)
        return {
            "campos": sorted(campos),
            "segredos_trocados": trocados,
            "segredos_removidos": removidos,
            "segredos_descartados": descartados,
        }


def _servidores(
    desc: Descritor, campos: Mapping[str, str], ambiente: Mapping[str, Any]
) -> list[tuple[str, str, int] | None]:
    """A origem de cada URL que a tela decide; a que vem do ambiente vence a tela e não muda por aqui."""
    return [
        repo.servidor(campos.get(c.nome) or c.padrao or "")
        for c in desc.campos
        if c.tipo == "url" and _vazio(ambiente.get(c.nome))
    ]


def _descritor(registro: Mapping[str, Descritor], tipo: str, nome: str) -> Descritor:
    if tipo not in registro:
        raise ErroConfiguracao(f"{nome} desconhecido: {tipo!r}; opções: {', '.join(registro)}")
    return registro[tipo]


def _validar_campo(desc: Descritor, nome: str, tipo: str, opcoes: list[str], valor: str) -> None:
    rotulo = desc.campo(nome).rotulo  # type: ignore[union-attr]
    if tipo == "url":
        try:
            url = _URL.validate_python(valor)
        except ValidationError:
            raise ErroConfiguracao(f"{desc.rotulo}: {rotulo} não é uma URL válida", campo=nome) from None
        if url.scheme not in ("http", "https"):
            raise ErroConfiguracao(
                f"{desc.rotulo}: {rotulo} precisa começar com http:// ou https://", campo=nome
            )
    elif tipo == "numero":
        try:
            if float(valor) <= 0:
                raise ValueError
        except ValueError:
            raise ErroConfiguracao(
                f"{desc.rotulo}: {rotulo} precisa ser um número maior que zero", campo=nome
            ) from None
    elif tipo == "selecao" and valor not in opcoes:
        raise ErroConfiguracao(f"{desc.rotulo}: {rotulo} aceita {', '.join(opcoes)}", campo=nome)


def _frase(texto: str) -> str:
    texto = texto.strip().rstrip(".")
    return f"{texto[:1].upper()}{texto[1:]}."


def _ms(inicio: float) -> int:
    return int((time.monotonic() - inicio) * 1000)
