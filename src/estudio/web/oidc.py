"""Login pelo Microsoft Entra ID com OpenID Connect.

O fluxo é authorization code com PKCE (S256):

1. `iniciar` guarda `state`, `nonce` e o verificador PKCE na sessão assinada e redireciona ao
   `authorization_endpoint` do tenant.
2. O Entra ID volta em `GET /auth/callback`. `concluir` confere o `state`, troca o `code` no `token_endpoint` e
   valida o `id_token`: assinatura RS256 pelo JWKS, `iss` do tenant, `aud` igual ao client_id, `exp`, `nbf` e
   `iat` com folga de relógio, `nonce` e `tid`.
3. Os claims `groups` e `roles` viram `Papel` pelas regras de `ESTUDIO_ENTRA_PAPEIS`.

O discovery e o JWKS ficam em cache por `VALIDADE_CACHE` segundos. Um `kid` fora do cache recarrega o JWKS uma
vez. O Estúdio não chama o Microsoft Graph. O guia de configuração está em `docs/entra-id.md`.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import threading
import time
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from estudio.config.permissoes import Concessao
from estudio.domain.models import Papel, Usuario
from estudio.web.auth import (
    Entrada,
    LoginInvalido,
    Permissoes,
    ProvedorIndisponivel,
    Redirecionar,
    SemAcesso,
    Sessao,
    sem_permissoes,
)
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb

log = logging.getLogger("estudio.web")

AUTORIDADE = "https://login.microsoftonline.com"
CAMINHO_RETORNO = "/auth/callback"
ALGORITMO = "RS256"
ESCOPOS = "openid profile"
FOLGA_RELOGIO = 60
VALIDADE_TRANSACAO = 600
MAX_TRANSACOES = 3
VALIDADE_CACHE = 24 * 3600
_GUID = r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"
_CHAVE_TRANSACOES = "oidc"
_TIPO_ASSERCAO = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
_MOTIVOS_JWT: tuple[tuple[type[jwt.InvalidTokenError], str], ...] = (
    (jwt.ExpiredSignatureError, "expirou (exp)"),
    (jwt.ImmatureSignatureError, "ainda não vale (nbf ou iat no futuro)"),
    (jwt.InvalidAudienceError, "foi emitido para outro aplicativo (aud)"),
    (jwt.InvalidIssuerError, "veio de outro emissor (iss)"),
    (jwt.InvalidSignatureError, "tem assinatura inválida"),
)


def _guid(texto: str) -> bool:
    return re.match(_GUID, texto) is not None


@dataclass(frozen=True)
class RegraPapel:
    claim: Literal["groups", "roles", "oid"]
    valor: str
    papel: Papel


_CLAIM_DA_CONCESSAO: dict[str, Literal["groups", "roles", "oid"]] = {
    "grupo": "groups",
    "app_role": "roles",
    "usuario": "oid",
}
_CONCESSAO_DO_CLAIM = {claim: tipo for tipo, claim in _CLAIM_DA_CONCESSAO.items()}


def regras_das_permissoes(concessoes: Sequence[Concessao]) -> tuple[RegraPapel, ...]:
    return tuple(
        RegraPapel(_CLAIM_DA_CONCESSAO[c.tipo], c.valor, papel)
        for c in concessoes
        if c.tipo in _CLAIM_DA_CONCESSAO
        for papel in c.papeis
    )


def concessoes_das_regras(regras: Sequence[RegraPapel]) -> list[Concessao]:
    """As regras de `ESTUDIO_ENTRA_PAPEIS` como concessões, para a tela de permissões e a contagem de papéis."""
    return [
        Concessao(tipo=_CONCESSAO_DO_CLAIM[r.claim], valor=r.valor, papeis=frozenset({r.papel}))
        for r in regras
    ]


@dataclass(frozen=True)
class SegredoCliente:
    valor: SecretStr

    def parametros(self, client_id: str, token_endpoint: str) -> dict[str, str]:
        return {"client_secret": self.valor.get_secret_value()}


@dataclass(frozen=True)
class CertificadoCliente:
    """`private_key_jwt`: cada troca de código leva uma assertion PS256 com o thumbprint SHA-256 em `x5t#S256`."""

    chave: RSAPrivateKey
    x5t_s256: str

    @classmethod
    def do_arquivo(cls, caminho: Path) -> CertificadoCliente:
        """PEM sem senha com a chave privada RSA e o certificado que foi carregado no registro do app."""
        try:
            dados = caminho.read_bytes()
            chave = serialization.load_pem_private_key(dados, password=None)
            certificado = x509.load_pem_x509_certificate(dados)
        except (OSError, ValueError, TypeError) as e:
            raise ConfiguracaoInvalida(
                f"ESTUDIO_ENTRA_CERTIFICADO: não li chave privada e certificado PEM em {caminho} ({type(e).__name__})"
            ) from None
        if not isinstance(chave, RSAPrivateKey):
            raise ConfiguracaoInvalida("ESTUDIO_ENTRA_CERTIFICADO: a chave privada precisa ser RSA")
        if certificado.public_key().public_numbers() != chave.public_key().public_numbers():
            raise ConfiguracaoInvalida("ESTUDIO_ENTRA_CERTIFICADO: a chave privada não é a do certificado")
        return cls(chave, _b64url(certificado.fingerprint(hashes.SHA256())))

    def parametros(self, client_id: str, token_endpoint: str) -> dict[str, str]:
        agora = int(time.time())
        claims = {
            "aud": token_endpoint,
            "iss": client_id,
            "sub": client_id,
            "jti": str(uuid.uuid4()),
            "nbf": agora,
            "iat": agora,
            "exp": agora + 300,
        }
        assercao = jwt.encode(claims, self.chave, algorithm="PS256", headers={"x5t#S256": self.x5t_s256})
        return {"client_assertion_type": _TIPO_ASSERCAO, "client_assertion": assercao}


@dataclass(frozen=True)
class ConfigEntra:
    tenant: str
    client_id: str
    credencial: SegredoCliente | CertificadoCliente
    redirect_uri: str
    regras: tuple[RegraPapel, ...]

    @property
    def emissor(self) -> str:
        return f"{AUTORIDADE}/{self.tenant}/v2.0"


def config_entra(cfg: ConfiguracaoWeb) -> ConfigEntra:
    """Valida `ESTUDIO_ENTRA_*` na inicialização. Nenhuma mensagem ecoa o segredo."""
    exigidas = {
        "ESTUDIO_ENTRA_TENANT_ID": cfg.entra_tenant_id,
        "ESTUDIO_ENTRA_CLIENT_ID": cfg.entra_client_id,
        "ESTUDIO_ENTRA_REDIRECT_URI": cfg.entra_redirect_uri,
        "ESTUDIO_ENTRA_PAPEIS": cfg.entra_papeis.strip(),
        "ESTUDIO_ENTRA_CLIENT_SECRET (ou ESTUDIO_ENTRA_CERTIFICADO)": cfg.entra_client_secret
        or cfg.entra_certificado,
    }
    if faltam := [nome for nome, valor in exigidas.items() if not valor]:
        raise ConfiguracaoInvalida(
            f"o login pelo Entra ID (ESTUDIO_AUTH=entra) precisa de {', '.join(faltam)}"
        )
    if cfg.entra_client_secret and cfg.entra_certificado:
        raise ConfiguracaoInvalida(
            "defina ESTUDIO_ENTRA_CLIENT_SECRET ou ESTUDIO_ENTRA_CERTIFICADO, não os dois"
        )
    tenant, client_id = cfg.entra_tenant_id.strip().lower(), cfg.entra_client_id.strip().lower()
    for nome, valor in (("TENANT_ID", tenant), ("CLIENT_ID", client_id)):
        if not _guid(valor):
            raise ConfiguracaoInvalida(f"ESTUDIO_ENTRA_{nome} precisa ser o GUID mostrado no registro do app")
    credencial = (
        SegredoCliente(cfg.entra_client_secret)
        if cfg.entra_client_secret
        else CertificadoCliente.do_arquivo(cfg.entra_certificado)
    )
    return ConfigEntra(
        tenant, client_id, credencial, _redirect_uri(cfg.entra_redirect_uri), regras_papel(cfg.entra_papeis)
    )


def _redirect_uri(texto: str) -> str:
    uri = texto.strip()
    partes = urlsplit(uri)
    esquema_ok = partes.scheme == "https" or (
        partes.scheme == "http" and partes.hostname in {"localhost", "127.0.0.1"}
    )
    if not esquema_ok or partes.path != CAMINHO_RETORNO or partes.query or partes.fragment:
        raise ConfiguracaoInvalida(
            f"ESTUDIO_ENTRA_REDIRECT_URI precisa ser https://<host>{CAMINHO_RETORNO} (http só em localhost)"
        )
    return uri


def regras_papel(texto: str) -> tuple[RegraPapel, ...]:
    """`papel=valor,...`. Um GUID casa com o claim `groups`, outro valor casa com `roles`. Um papel pode repetir.

    Separar os dois claims impede que um grupo com nome igual ao valor de um app role conceda o papel.
    """
    regras: list[RegraPapel] = []
    for item in filter(None, (p.strip() for p in texto.split(","))):
        nome, _, valor = (parte.strip() for parte in item.partition("="))
        try:
            papel = Papel(nome)
        except ValueError:
            validos = ", ".join(p.value for p in Papel)
            raise ConfiguracaoInvalida(
                f"ESTUDIO_ENTRA_PAPEIS: papel {nome!r} não existe; use {validos}"
            ) from None
        if not valor:
            raise ConfiguracaoInvalida(f"ESTUDIO_ENTRA_PAPEIS: {nome!r} sem grupo nem app role")
        regra = (
            RegraPapel("groups", valor.lower(), papel) if _guid(valor) else RegraPapel("roles", valor, papel)
        )
        regras.append(regra)
    if not regras:
        raise ConfiguracaoInvalida("ESTUDIO_ENTRA_PAPEIS não mapeia nenhum papel")
    return tuple(regras)


class Metadados(BaseModel):
    """Campos do discovery que o fluxo usa."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    end_session_endpoint: str


class Identidade(BaseModel):
    """Claims do `id_token` já validado que viram `Usuario`."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    oid: Annotated[str, Field(pattern=_GUID)]
    name: str = ""
    preferred_username: str = ""
    groups: frozenset[str] = frozenset()
    roles: frozenset[str] = frozenset()
    hasgroups: bool = False
    claim_names: dict[str, Any] = Field(default_factory=dict, alias="_claim_names")

    @property
    def overage(self) -> bool:
        """Mais grupos do que cabem no token: o Entra ID omite `groups` e aponta para o Graph."""
        return self.hasgroups or "groups" in self.claim_names

    def para_sessao(self, grupos_com_regra: set[str]) -> dict[str, Any]:
        """O que a sessão guarda. O cookie tem uns 4 KB e o token traz até 200 grupos: ficam só os grupos que têm
        regra de papel no login. Um grupo que ganhe regra depois vale no próximo login de quem já está dentro."""
        return {
            "oid": self.oid,
            "name": self.name,
            "preferred_username": self.preferred_username,
            "groups": sorted(g for g in self.groups if g.lower() in grupos_com_regra),
            "roles": sorted(self.roles),
            "hasgroups": self.overage,
        }


def login_de(identidade: Identidade) -> str:
    """Slug determinístico: parte local do `preferred_username` mais os 8 primeiros dígitos hex do `oid`.

    O sufixo separa homônimos, como maria.silva@a.com e maria.silva@b.com. Sem nome aproveitável, o login é o oid.
    """
    oid = identidade.oid.lower()
    local = unicodedata.normalize("NFKD", identidade.preferred_username.split("@")[0])
    base = re.sub(r"[^a-z0-9]+", "-", local.encode("ascii", "ignore").decode().lower()).strip("-")
    base = base[:54].rstrip("-")
    return f"{base}-{oid.replace('-', '')[:8]}" if base else oid


def usuario_de(identidade: Identidade, regras: tuple[RegraPapel, ...]) -> Usuario:
    """No overage o token vem sem `groups`: valem só as regras de app role e de pessoa, e a recusa por overage
    vem apenas quando elas não dão papel nenhum."""
    login = login_de(identidade)
    presentes = {
        "groups": {g.lower() for g in identidade.groups},
        "roles": identidade.roles,
        "oid": {identidade.oid.lower()},
    }
    papeis = frozenset(r.papel for r in regras if r.valor in presentes[r.claim])
    if not papeis and identidade.overage and any(r.claim == "groups" for r in regras):
        raise SemAcesso(
            "Sua conta está em grupos demais para caber no token do Entra ID (overage de grupos), e o Estúdio "
            "não consulta o Microsoft Graph. Peça ao administrador para dar o papel por app role "
            "(claim roles) em vez de grupo.",
            login=login,
        )
    if not papeis:
        raise SemAcesso(
            "Você entrou com a conta corporativa, mas ela não tem papel no Estúdio de Requisitos. Peça ao "
            "administrador o app role ou o grupo do papel de que precisa e tente de novo.",
            login=login,
        )
    nome = identidade.name or identidade.preferred_username or login
    return Usuario(login=login, nome=nome, papeis=papeis)


@dataclass(frozen=True)
class Transacao:
    """Um login em andamento. Vive na sessão até o retorno, por no máximo `VALIDADE_TRANSACAO` segundos."""

    state: str
    nonce: str
    verificador: str
    criada: float

    @classmethod
    def nova(cls) -> Transacao:
        return cls(
            secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64), time.time()
        )

    @property
    def desafio(self) -> str:
        return _b64url(hashlib.sha256(self.verificador.encode()).digest())


def guardar_transacao(sessao: Sessao, transacao: Transacao) -> None:
    """Guarda até `MAX_TRANSACOES`: duas abas abrindo o login não invalidam uma à outra."""
    pendentes = dict(sessao.get(_CHAVE_TRANSACOES, {}))
    pendentes[transacao.state] = [transacao.nonce, transacao.verificador, transacao.criada]
    sessao[_CHAVE_TRANSACOES] = dict(list(pendentes.items())[-MAX_TRANSACOES:])


def retirar_transacao(sessao: Sessao, state: str, agora: float) -> Transacao:
    """Cada `state` vale uma vez: sai da sessão mesmo quando o login falha depois."""
    pendentes = dict(sessao.get(_CHAVE_TRANSACOES, {}))
    dado = pendentes.pop(state, None)
    sessao[_CHAVE_TRANSACOES] = pendentes
    if dado is None:
        raise LoginInvalido("o retorno do Entra ID não corresponde a um login aberto nesta sessão (state)")
    transacao = Transacao(state, *dado)
    if agora - transacao.criada > VALIDADE_TRANSACAO:
        raise LoginInvalido("o login ficou aberto por mais de 10 minutos; entre de novo")
    return transacao


class ProvedorEntra:
    """Discovery e JWKS do tenant em cache, troca do código por tokens e validação do `id_token`."""

    def __init__(self, cfg: ConfigEntra, http: httpx.Client):
        self._cfg = cfg
        self._http = http
        self._trava = threading.Lock()
        self._metadados: tuple[float, Metadados] | None = None
        self._chaves: tuple[float, dict[str, jwt.PyJWK]] | None = None

    def metadados(self) -> Metadados:
        with self._trava:
            if self._metadados is None or _vencido(self._metadados[0]):
                url = f"{self._cfg.emissor}/.well-known/openid-configuration"
                try:
                    metadados = Metadados.model_validate(self._obter(url))
                except ValidationError:
                    raise ProvedorIndisponivel("o discovery do Entra ID veio incompleto") from None
                if metadados.issuer != self._cfg.emissor:
                    raise ProvedorIndisponivel("o discovery do Entra ID é de outro emissor")
                self._metadados = (time.time(), metadados)
            return self._metadados[1]

    def chave(self, kid: str) -> jwt.PyJWK:
        chaves = self._jwks(recarregar=False)
        if kid not in chaves:
            log.info("Entra ID: kid %s fora do JWKS em cache; recarregando", kid)
            chaves = self._jwks(recarregar=True)
        if kid not in chaves:
            raise LoginInvalido("o id_token foi assinado com uma chave que o Entra ID não publica")
        return chaves[kid]

    def _jwks(self, *, recarregar: bool) -> dict[str, jwt.PyJWK]:
        jwks_uri = self.metadados().jwks_uri
        with self._trava:
            if recarregar or self._chaves is None or _vencido(self._chaves[0]):
                try:
                    conjunto = jwt.PyJWKSet.from_dict(self._obter(jwks_uri))
                except jwt.PyJWKSetError:
                    raise ProvedorIndisponivel("o JWKS do Entra ID não trouxe chave utilizável") from None
                self._chaves = (time.time(), {k.key_id: k for k in conjunto.keys if k.key_id})
            return self._chaves[1]

    def trocar_codigo(self, codigo: str, verificador: str) -> str:
        token_endpoint = self.metadados().token_endpoint
        dados = {
            "grant_type": "authorization_code",
            "code": codigo,
            "redirect_uri": self._cfg.redirect_uri,
            "client_id": self._cfg.client_id,
            "code_verifier": verificador,
            "scope": ESCOPOS,
            **self._cfg.credencial.parametros(self._cfg.client_id, token_endpoint),
        }
        try:
            resposta = self._http.post(token_endpoint, data=dados)
            corpo = resposta.json()
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Entra ID: POST %s falhou: %s", token_endpoint, type(e).__name__)
            raise ProvedorIndisponivel("o Entra ID não respondeu; tente de novo em instantes") from None
        if resposta.is_error:
            campos = ("error", "error_codes", "trace_id", "correlation_id")
            detalhe = {c: corpo.get(c) for c in campos} if isinstance(corpo, dict) else {}
            log.warning("Entra ID recusou a troca do código (%d): %s", resposta.status_code, detalhe)
            if resposta.status_code == 400:
                raise LoginInvalido("o Entra ID recusou o código de autorização; entre de novo")
            raise ProvedorIndisponivel("o Entra ID recusou a credencial do Estúdio; avise o administrador")
        id_token = corpo.get("id_token") if isinstance(corpo, dict) else None
        if not isinstance(id_token, str):
            raise LoginInvalido("o Entra ID não devolveu id_token")
        return id_token

    def validar(self, id_token: str, nonce: str) -> Identidade:
        try:
            cabecalho = jwt.get_unverified_header(id_token)
        except jwt.InvalidTokenError:
            raise LoginInvalido("o id_token do Entra ID está malformado") from None
        if cabecalho.get("alg") != ALGORITMO:
            raise LoginInvalido(f"id_token com algoritmo {cabecalho.get('alg')!r}; só {ALGORITMO} é aceito")
        chave = self.chave(str(cabecalho.get("kid", "")))
        try:
            claims = jwt.decode(
                id_token,
                chave.key,
                algorithms=[ALGORITMO],
                audience=self._cfg.client_id,
                issuer=self._cfg.emissor,
                leeway=FOLGA_RELOGIO,
                options={"require": ["exp", "nbf", "iat", "iss", "aud", "nonce", "tid"]},
            )
        except jwt.InvalidTokenError as e:
            motivo = next((m for tipo, m in _MOTIVOS_JWT if isinstance(e, tipo)), str(e))
            raise LoginInvalido(f"o id_token do Entra ID {motivo}") from None
        if not secrets.compare_digest(str(claims["nonce"]), nonce):
            raise LoginInvalido("o id_token do Entra ID não é deste login (nonce)")
        if str(claims["tid"]).lower() != self._cfg.tenant:
            raise LoginInvalido("o id_token do Entra ID é de outro tenant (tid)")
        try:
            return Identidade.model_validate(claims)
        except ValidationError:
            raise LoginInvalido(
                "o id_token do Entra ID veio sem oid válido ou com groups e roles malformados"
            ) from None

    def _obter(self, url: str) -> dict[str, Any]:
        try:
            resposta = self._http.get(url)
            if resposta.is_client_error:
                log.warning(
                    "Entra ID: GET %s respondeu %d: %s", url, resposta.status_code, resposta.text[:300]
                )
                raise ProvedorIndisponivel(
                    f"o Entra ID recusou o pedido de configuração (HTTP {resposta.status_code}); "
                    "confira ESTUDIO_ENTRA_TENANT_ID"
                )
            resposta.raise_for_status()
            corpo = resposta.json()
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Entra ID: GET %s falhou: %s", url, type(e).__name__)
            raise ProvedorIndisponivel("o Entra ID não respondeu; tente de novo em instantes") from None
        if not isinstance(corpo, dict):
            raise ProvedorIndisponivel("o Entra ID respondeu num formato inesperado")
        return corpo


class AutenticacaoEntra:
    origem_externa = AUTORIDADE

    def __init__(self, cfg: ConfigEntra, http: httpx.Client, permissoes: Permissoes = sem_permissoes):
        self._cfg = cfg
        self._provedor = ProvedorEntra(cfg, http)
        self._permissoes = permissoes

    def iniciar(self, sessao: Sessao) -> Redirecionar:
        autorizacao = self._provedor.metadados().authorization_endpoint
        transacao = Transacao.nova()
        guardar_transacao(sessao, transacao)
        consulta = {
            "client_id": self._cfg.client_id,
            "response_type": "code",
            "redirect_uri": self._cfg.redirect_uri,
            # query, não form_post: o retorno é GET de outro site, e só um GET leva o cookie SameSite=Lax.
            "response_mode": "query",
            "scope": ESCOPOS,
            "state": transacao.state,
            "nonce": transacao.nonce,
            "code_challenge": transacao.desafio,
            "code_challenge_method": "S256",
        }
        return Redirecionar(f"{autorizacao}?{urlencode(consulta)}")

    def _regras(self) -> tuple[RegraPapel, ...]:
        return self._cfg.regras + regras_das_permissoes(self._permissoes())

    def usuario(self, identidade: Mapping[str, Any]) -> Usuario:
        return usuario_de(Identidade.model_validate(identidade), self._regras())

    def concluir(self, sessao: Sessao, parametros: Mapping[str, str]) -> Entrada:
        transacao = retirar_transacao(sessao, parametros.get("state", ""), time.time())
        if erro := parametros.get("error"):
            log.warning("Entra ID devolveu %s: %s", erro[:64], parametros.get("error_description", "")[:300])
            raise LoginInvalido(f"o Entra ID não concluiu o login ({erro[:64]})")
        codigo = parametros.get("code")
        if not codigo:
            raise LoginInvalido("o retorno do Entra ID veio sem código de autorização")
        id_token = self._provedor.trocar_codigo(codigo, transacao.verificador)
        identidade = self._provedor.validar(id_token, transacao.nonce)
        regras = self._regras()
        grupos = {r.valor for r in regras if r.claim == "groups"}
        return Entrada(usuario_de(identidade, regras), identidade.para_sessao(grupos))

    def url_saida(self) -> str:
        """Sem `post_logout_redirect_uri`: ele exigiria registrar mais um redirect URI no app."""
        return self._provedor.metadados().end_session_endpoint


def _vencido(desde: float) -> bool:
    return time.time() - desde > VALIDADE_CACHE


def _b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()
