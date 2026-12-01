"""Login pelo Entra ID contra um IdP falso: par RSA gerado aqui e `httpx.MockTransport` no discovery, JWKS e token."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re
import secrets
import time
from collections.abc import Callable
from urllib.parse import parse_qsl, urlsplit

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from estudio.config.permissoes import Concessao
from estudio.connectors import ConfiguracaoConectores
from estudio.domain.models import Papel, Usuario
from estudio.llm import ConfiguracaoLLM
from estudio.web.app import criar_app
from estudio.web.auth import AutenticacaoDev, LoginInvalido, abrir_sessao, usuario_da_sessao
from estudio.web.config import ConfiguracaoInvalida, ConfiguracaoWeb, ModoAuth
from estudio.web.oidc import (
    Identidade,
    Transacao,
    config_entra,
    guardar_transacao,
    login_de,
    regras_papel,
    retirar_transacao,
)

from .conftest import token

TENANT = "72f988bf-86f1-41af-91ab-2d7cd011db47"
CLIENTE = "0b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d"
SEGREDO = "segredo-do-cliente-xyz"
OID = "a1b2c3d4-e5f6-4789-8abc-def012345678"
GRUPO_AREA = "5a5a5a5a-1111-4222-8333-444444444444"
EMISSOR = f"https://login.microsoftonline.com/{TENANT}/v2.0"
BASE = f"https://login.microsoftonline.com/{TENANT}"
TOKEN_URL = f"{BASE}/oauth2/v2.0/token"
SAIDA_URL = f"{BASE}/oauth2/v2.0/logout"
RETORNO = "https://estudio.exemplo/auth/callback"
PAPEIS = f"area={GRUPO_AREA},aprovador=Estudio.Aprovador,admin=Estudio.Admin"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


def _rsa() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


class IdpFalso:
    """Faz o papel do Entra ID: discovery, JWKS, tela de login (`autorizar`) e token endpoint."""

    def __init__(self):
        self.chaves = {"k1": _rsa()}
        self.publicadas = {"k1"}
        self.kid = "k1"
        self.claims: dict = {"groups": [GRUPO_AREA], "roles": ["Estudio.Aprovador"]}
        self.forjar: Callable[[dict], str] | None = None
        self.certificado: x509.Certificate | None = None
        self.codigos: dict[str, dict[str, str]] = {}
        self.buscas_jwks = 0
        self.fora_do_ar = False

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._responder)

    def autorizar(self, url: str) -> tuple[str, str]:
        """A pessoa entra no Entra ID: guarda o pedido e devolve `code` e `state` para o retorno."""
        partes = urlsplit(url)
        assert f"{partes.scheme}://{partes.netloc}{partes.path}" == f"{BASE}/oauth2/v2.0/authorize"
        pedido = dict(parse_qsl(partes.query))
        codigo = secrets.token_urlsafe(16)
        self.codigos[codigo] = pedido
        return codigo, pedido["state"]

    def _responder(self, req: httpx.Request) -> httpx.Response:
        if self.fora_do_ar:
            raise httpx.ConnectError("sem rede", request=req)
        caminho = req.url.path
        if caminho == f"/{TENANT}/v2.0/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": EMISSOR,
                    "authorization_endpoint": f"{BASE}/oauth2/v2.0/authorize",
                    "token_endpoint": TOKEN_URL,
                    "jwks_uri": f"{BASE}/discovery/v2.0/keys",
                    "end_session_endpoint": SAIDA_URL,
                },
            )
        if caminho == f"/{TENANT}/discovery/v2.0/keys":
            self.buscas_jwks += 1
            return httpx.Response(200, json={"keys": [self._jwk(k) for k in sorted(self.publicadas)]})
        if caminho == f"/{TENANT}/oauth2/v2.0/token":
            return self._token(dict(parse_qsl(req.content.decode())))
        return httpx.Response(404)

    def _jwk(self, kid: str) -> dict:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.chaves[kid].public_key()))
        return {**jwk, "kid": kid, "use": "sig"}

    def _token(self, form: dict[str, str]) -> httpx.Response:
        pedido = self.codigos.pop(form.get("code", ""), None)
        if pedido is None or form["redirect_uri"] != pedido["redirect_uri"]:
            return httpx.Response(400, json={"error": "invalid_grant"})
        desafio = _b64url(hashlib.sha256(form["code_verifier"].encode()).digest())
        if pedido["code_challenge_method"] != "S256" or desafio != pedido["code_challenge"]:
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE"})
        if not self._cliente_autenticado(form):
            return httpx.Response(401, json={"error": "invalid_client"})
        agora = int(time.time())
        claims = {
            "iss": EMISSOR,
            "aud": CLIENTE,
            "tid": TENANT,
            "nonce": pedido["nonce"],
            "iat": agora,
            "nbf": agora,
            "exp": agora + 3600,
            "oid": OID,
            "preferred_username": "Maria.Silva@banco.exemplo",
            "name": "Maria Silva",
            **self.claims,
        }
        if self.forjar:
            id_token = self.forjar(claims)
        else:
            id_token = jwt.encode(claims, self.chaves[self.kid], algorithm="RS256", headers={"kid": self.kid})
        return httpx.Response(200, json={"id_token": id_token, "token_type": "Bearer"})

    def _cliente_autenticado(self, form: dict[str, str]) -> bool:
        if self.certificado is None:
            return form.get("client_secret") == SEGREDO
        assercao = form["client_assertion"]
        x5t = _b64url(self.certificado.fingerprint(hashes.SHA256()))
        claims = jwt.decode(
            assercao, self.certificado.public_key(), algorithms=["PS256"], audience=TOKEN_URL, issuer=CLIENTE
        )
        return (
            form["client_assertion_type"] == "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
            and jwt.get_unverified_header(assercao)["x5t#S256"] == x5t
            and claims["sub"] == CLIENTE
            and "client_secret" not in form
        )


def _cfg(tmp_path, **extra) -> ConfiguracaoWeb:
    valores = {
        "dados": tmp_path,
        "modo_dev": False,
        "secret_key": "k" * 40,
        "auth": "entra",
        "entra_tenant_id": TENANT,
        "entra_client_id": CLIENTE,
        "entra_client_secret": SEGREDO,
        "entra_redirect_uri": RETORNO,
        "entra_papeis": PAPEIS,
        **extra,
    }
    return ConfiguracaoWeb(_env_file=None, **valores)


def _app(cfg: ConfiguracaoWeb, idp: IdpFalso, eventos: list):
    return criar_app(
        cfg,
        llm=ConfiguracaoLLM(provedor="fake"),
        conectores=ConfiguracaoConectores(_env_file=None, fontes=["fake"], rastreador="fake", wiki="fake"),
        cliente_idp=httpx.Client(transport=idp.transporte()),
        registrar_evento=lambda acao, usuario, detalhes: eventos.append((acao, usuario, dict(detalhes))),
    )


@pytest.fixture
def idp() -> IdpFalso:
    return IdpFalso()


@pytest.fixture
def eventos() -> list:
    return []


@pytest.fixture
def cliente(tmp_path, idp, eventos) -> TestClient:
    return TestClient(_app(_cfg(tmp_path), idp, eventos), base_url="https://testserver")


def _entrar(cliente: TestClient, idp: IdpFalso, **retorno) -> httpx.Response:
    r = cliente.get("/entrar", follow_redirects=False)
    assert r.status_code == 303, r.text
    codigo, state = idp.autorizar(r.headers["location"])
    return cliente.get(
        "/auth/callback", params={"code": codigo, "state": state, **retorno}, follow_redirects=False
    )


def _sessao(cliente: TestClient) -> dict:
    """O cookie do Starlette é assinado, não cifrado: o primeiro trecho é o JSON da sessão em base64."""
    return json.loads(base64.b64decode(cliente.cookies["estudio_sessao"].split(".")[0]))


def _papeis(cliente: TestClient) -> list[str]:
    """A sessão guarda a identidade; os papéis saem das regras de agora."""
    identidade = _sessao(cliente)["identidade"]
    return sorted(p.value for p in cliente.app.state.autenticacao.usuario(identidade).papeis)


def _logado(cliente: TestClient) -> bool:
    return cliente.get("/projetos", follow_redirects=False).status_code == 200


def test_fluxo_feliz_pkce_sessao_e_evento(cliente: TestClient, idp: IdpFalso, eventos: list):
    r = cliente.get("/entrar", follow_redirects=False)
    pedido = dict(parse_qsl(urlsplit(r.headers["location"]).query))
    assert pedido["client_id"] == CLIENTE and pedido["redirect_uri"] == RETORNO
    assert (pedido["response_type"], pedido["response_mode"], pedido["scope"]) == (
        "code",
        "query",
        "openid profile",
    )
    assert pedido["code_challenge_method"] == "S256"
    assert pedido["state"] in _sessao(cliente)["oidc"]

    codigo, state = idp.autorizar(r.headers["location"])
    r = cliente.get("/auth/callback", params={"code": codigo, "state": state}, follow_redirects=False)

    assert (r.status_code, r.headers["location"]) == (303, "/projetos")
    sessao = _sessao(cliente)
    assert "oidc" not in sessao and "usuario" not in sessao, "a sessão não guarda papéis"
    assert sessao["identidade"]["oid"] == OID and _papeis(cliente) == ["aprovador", "area"]
    assert abs(sessao["expira"] - (time.time() + 8 * 3600)) < 60
    assert eventos == [
        ("auth.login", "maria-silva-a1b2c3d4", {"papeis": ["aprovador", "area"], "sessao": sessao["sid"]})
    ]
    pagina = cliente.get("/projetos")
    assert pagina.status_code == 200 and "Maria Silva" in pagina.text


def test_modo_entra_usa_cookie_lax_e_libera_o_idp_no_form_action(cliente: TestClient, idp: IdpFalso):
    r = _entrar(cliente, idp)
    assert "samesite=lax" in r.headers["set-cookie"].lower() and "secure" in r.headers["set-cookie"].lower()
    form_action = next(
        d for d in r.headers["content-security-policy"].split("; ") if d.startswith("form-action")
    )
    assert form_action == "form-action 'self' https://login.microsoftonline.com"


def test_login_regenera_sessao_e_token_csrf(cliente: TestClient, idp: IdpFalso):
    cliente.get("/nao-existe")
    csrf_antes = _sessao(cliente)["csrf"]
    _entrar(cliente, idp)
    primeira = _sessao(cliente)
    assert primeira["csrf"] != csrf_antes and primeira["sid"]
    cliente.post("/sair", data={"csrf": token(cliente.get("/projetos").text)}, follow_redirects=False)
    _entrar(cliente, idp)
    assert _sessao(cliente)["sid"] != primeira["sid"]


AGORA = int(time.time())


@pytest.mark.parametrize(
    ("ajuste", "motivo"),
    [
        ({"nonce": "outro-nonce"}, "(nonce)"),
        ({"aud": "00000000-0000-4000-8000-000000000000"}, "(aud)"),
        ({"iss": "https://login.microsoftonline.com/outro/v2.0"}, "(iss)"),
        ({"tid": "11111111-2222-4333-8444-555555555555"}, "(tid)"),
        ({"exp": AGORA - 3600, "iat": AGORA - 7200, "nbf": AGORA - 7200}, "(exp)"),
        ({"nbf": AGORA + 3600}, "(nbf ou iat no futuro)"),
        ({"iat": None}, 'missing the "iat" claim'),
        ({"oid": None}, "oid"),
    ],
    ids=["nonce", "aud", "iss", "tid", "expirado", "nbf-futuro", "sem-iat", "sem-oid"],
)
def test_id_token_com_claim_errado_e_recusado(cliente, idp, eventos, ajuste, motivo):
    idp.claims.update(ajuste)
    r = _entrar(cliente, idp)
    assert r.status_code == 400 and "Login inválido" in r.text and "Entrar de novo" in r.text
    assert not _logado(cliente)
    assert [(a, u) for a, u, _ in eventos] == [("auth.login_falhou", "anonimo")]
    assert motivo in eventos[0][2]["motivo"]


@pytest.mark.parametrize(
    "forjar",
    [
        lambda c: jwt.encode(c, None, algorithm="none"),
        lambda c: jwt.encode(
            c, "segredo-compartilhado-hmac-32-bytes!", algorithm="HS256", headers={"kid": "k1"}
        ),
    ],
    ids=["none", "HS256"],
)
def test_algoritmo_diferente_de_rs256_e_recusado(cliente, idp, eventos, forjar):
    idp.forjar = forjar
    r = _entrar(cliente, idp)
    assert r.status_code == 400 and "só RS256 é aceito" in r.text
    assert not _logado(cliente)


def test_state_errado_ou_reusado_e_recusado(cliente: TestClient, idp: IdpFalso, eventos: list):
    r = cliente.get("/entrar", follow_redirects=False)
    codigo, state = idp.autorizar(r.headers["location"])
    forjado = cliente.get("/auth/callback", params={"code": codigo, "state": "forjado"})
    assert forjado.status_code == 400 and "state" in forjado.text
    assert cliente.get("/auth/callback", params={"code": codigo, "state": state}).status_code == 200
    reuso = cliente.get("/auth/callback", params={"code": codigo, "state": state})
    assert reuso.status_code == 400 and "state" in reuso.text
    assert [a for a, _, _ in eventos] == ["auth.login_falhou", "auth.login", "auth.login_falhou"]


def test_erro_devolvido_pelo_entra_vira_pagina_amigavel(cliente: TestClient, idp: IdpFalso):
    r = cliente.get("/entrar", follow_redirects=False)
    _, state = idp.autorizar(r.headers["location"])
    r = cliente.get("/auth/callback", params={"state": state, "error": "access_denied"})
    assert r.status_code == 400 and "access_denied" in r.text and "Traceback" not in r.text


def test_kid_desconhecido_recarrega_o_jwks_uma_vez(cliente: TestClient, idp: IdpFalso):
    assert _entrar(cliente, idp).status_code == 303 and idp.buscas_jwks == 1

    idp.chaves["k2"] = _rsa()
    idp.publicadas.add("k2")
    idp.kid = "k2"
    cliente.cookies.clear()
    assert _entrar(cliente, idp).status_code == 303 and idp.buscas_jwks == 2

    idp.chaves["k3"] = _rsa()
    idp.kid = "k3"
    cliente.cookies.clear()
    r = _entrar(cliente, idp)
    assert r.status_code == 400 and "chave que o Entra ID não publica" in r.text
    assert idp.buscas_jwks == 3


@pytest.mark.parametrize(
    ("claims", "papeis"),
    [
        ({"groups": [GRUPO_AREA.upper()], "roles": []}, ["area"]),
        ({"groups": [], "roles": ["Estudio.Aprovador", "Estudio.Admin"]}, ["admin", "aprovador"]),
        ({"groups": [GRUPO_AREA], "roles": ["Outro.Role"]}, ["area"]),
    ],
    ids=["grupo", "app-roles", "role-sem-mapa-ignorado"],
)
def test_grupos_e_app_roles_viram_papeis(cliente, idp, claims, papeis):
    idp.claims = claims
    assert _entrar(cliente, idp).status_code == 303
    assert _papeis(cliente) == papeis


@pytest.mark.parametrize(
    "claims",
    [
        {},
        {"groups": ["Estudio.Admin"]},
        {"roles": [GRUPO_AREA]},
    ],
    ids=["sem-claims", "grupo-com-nome-de-role", "role-com-guid-de-grupo"],
)
def test_usuario_sem_papel_recebe_403_amigavel(cliente, idp, eventos, claims):
    idp.claims = claims
    r = _entrar(cliente, idp)
    assert r.status_code == 403 and "Sem acesso ao Estúdio" in r.text and "Entrar de novo" in r.text
    assert not _logado(cliente)
    assert eventos[-1][:2] == ("auth.login_falhou", "maria-silva-a1b2c3d4")


@pytest.mark.parametrize(
    "overage",
    [
        {
            "_claim_names": {"groups": "src1"},
            "_claim_sources": {"src1": {"endpoint": "https://graph.exemplo"}},
        },
        {"hasgroups": True},
    ],
    ids=["claim-names", "hasgroups"],
)
def test_overage_de_grupos_sem_papel_por_outra_regra_recusa_e_recomenda_app_roles(cliente, idp, overage):
    idp.claims = {"roles": ["Outro.Role"], **overage}
    r = _entrar(cliente, idp)
    assert r.status_code == 403 and "overage de grupos" in r.text and "app role" in r.text


def test_overage_de_grupos_nao_tranca_quem_tem_papel_por_app_role_ou_pessoa(tmp_path, idp, eventos):
    app = _app(_cfg(tmp_path, entra_papeis="aprovador=Estudio.Aprovador,admin=Estudio.Admin"), idp, eventos)
    cliente = TestClient(app, base_url="https://testserver")
    admin = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
    app.state.estudio.configuracao.salvar_permissoes(
        admin,
        [
            Concessao(tipo="grupo", valor=GRUPO_AREA, papeis=frozenset({Papel.AREA})),
            Concessao(tipo="usuario", valor=OID, papeis=frozenset({Papel.APROVADOR})),
        ],
        modo="entra",
        base=app.state.permissoes_base,
    )
    idp.claims = {"roles": ["Estudio.Admin"], "hasgroups": True}

    assert _entrar(cliente, idp).status_code == 303
    assert _papeis(cliente) == ["admin", "aprovador"]
    assert cliente.get("/configuracoes/llm").status_code == 200


def test_overage_nao_importa_quando_os_papeis_vem_so_de_app_roles(tmp_path, idp, eventos):
    cliente = TestClient(
        _app(_cfg(tmp_path, entra_papeis="aprovador=Estudio.Aprovador"), idp, eventos),
        base_url="https://testserver",
    )
    idp.claims = {"roles": ["Estudio.Aprovador"], "_claim_names": {"groups": "src1"}}
    assert _entrar(cliente, idp).status_code == 303
    assert _papeis(cliente) == ["aprovador"]


def test_logout_limpa_sessao_e_vai_ao_end_session_endpoint(cliente: TestClient, idp: IdpFalso, eventos: list):
    _entrar(cliente, idp)
    sid = _sessao(cliente)["sid"]
    r = cliente.post("/sair", data={"csrf": token(cliente.get("/projetos").text)}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, SAIDA_URL)
    assert "estudio_sessao" not in cliente.cookies
    assert cliente.get("/projetos", follow_redirects=False).headers["location"] == "/entrar"
    assert eventos[-1] == ("auth.logout", "maria-silva-a1b2c3d4", {"sessao": sid})


def test_certificado_assina_client_assertion_ps256(tmp_path, idp, eventos):
    chave = _rsa()
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "estudio")])
    agora = dt.datetime.now(dt.UTC)
    certificado = (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora)
        .not_valid_after(agora + dt.timedelta(days=1))
        .sign(chave, hashes.SHA256())
    )
    pem = tmp_path / "estudio.pem"
    pem.write_bytes(
        chave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        + certificado.public_bytes(serialization.Encoding.PEM)
    )
    idp.certificado = certificado
    cfg = _cfg(tmp_path, entra_client_secret=None, entra_certificado=pem)
    cliente = TestClient(_app(cfg, idp, eventos), base_url="https://testserver")
    assert _entrar(cliente, idp).status_code == 303 and _logado(cliente)


def test_toggle_dev_recusado_fora_do_modo_dev(tmp_path):
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path, modo_dev=False, secret_key="k" * 40, auth="dev")
    with pytest.raises(ConfiguracaoInvalida, match="ESTUDIO_AUTH=dev só roda com ESTUDIO_MODO_DEV=true"):
        _app(cfg, IdpFalso(), [])


def test_toggle_vem_do_ambiente_com_padrao_por_modo(tmp_path, monkeypatch):
    monkeypatch.delenv("ESTUDIO_AUTH", raising=False)
    assert ConfiguracaoWeb(_env_file=None, modo_dev=True).modo_auth is ModoAuth.DEV
    assert ConfiguracaoWeb(_env_file=None, modo_dev=False, secret_key="k" * 40).modo_auth is ModoAuth.ENTRA
    monkeypatch.setenv("ESTUDIO_AUTH", "entra")
    assert ConfiguracaoWeb(_env_file=None, modo_dev=True).modo_auth is ModoAuth.ENTRA


def test_retorno_do_provedor_nao_existe_no_login_dev(nav):
    assert nav.get("/auth/callback", params={"login": "admin"}).status_code == 404
    assert nav.get("/projetos", follow_redirects=False).status_code == 303


def test_papeis_antigos_no_mapa_do_entra_viram_area():
    regras = regras_papel(f"analista={GRUPO_AREA},area_negocio=Estudio.Negocio,aprovador=Estudio.Aprovador")
    assert [(r.claim, r.papel) for r in regras] == [
        ("groups", Papel.AREA),
        ("roles", Papel.AREA),
        ("roles", Papel.APROVADOR),
    ]


@pytest.mark.parametrize(
    ("extra", "trecho"),
    [
        ({"entra_tenant_id": None, "entra_papeis": ""}, "ESTUDIO_ENTRA_TENANT_ID, ESTUDIO_ENTRA_PAPEIS"),
        ({"entra_client_secret": None}, "ESTUDIO_ENTRA_CLIENT_SECRET (ou ESTUDIO_ENTRA_CERTIFICADO)"),
        ({"entra_certificado": "estudio.pem"}, "não os dois"),
        ({"entra_tenant_id": "contoso.onmicrosoft.com"}, "TENANT_ID precisa ser o GUID"),
        ({"entra_redirect_uri": "http://estudio.exemplo/auth/callback"}, "http só em localhost"),
        ({"entra_redirect_uri": "https://estudio.exemplo/entrar"}, "/auth/callback"),
        ({"entra_papeis": "chefe=Estudio.Chefe"}, "papel 'chefe' não existe"),
        ({"entra_papeis": "area="}, "sem grupo nem app role"),
    ],
)
def test_configuracao_entra_invalida_nao_sobe_e_nao_ecoa_segredo(tmp_path, extra, trecho):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        config_entra(_cfg(tmp_path, **extra))
    assert trecho in str(erro.value) and SEGREDO not in str(erro.value)


def test_login_e_slug_deterministico_sem_colisao_entre_homonimos():
    def ident(upn: str, oid: str = OID) -> Identidade:
        return Identidade.model_validate({"oid": oid, "preferred_username": upn})

    assert login_de(ident("Maria.Silva@banco.exemplo")) == login_de(ident("maria.silva@banco.exemplo"))
    homonima = ident("maria.silva@outro.exemplo", "b1b2c3d4-e5f6-4789-8abc-def012345678")
    assert login_de(homonima) != login_de(ident("maria.silva@banco.exemplo"))
    assert login_de(ident("joão.ção@banco.exemplo")) == "joao-cao-a1b2c3d4"
    assert login_de(ident("иван@banco.exemplo")) == OID
    assert login_de(ident("")) == OID
    longo = login_de(ident("a" * 200 + "@banco.exemplo"))
    for login in (longo, login_de(ident("--x--@b")), OID):
        assert SLUG.match(login), login
    assert len(longo) == 63


def test_sessao_expira_no_tempo_maximo_mesmo_com_cookie_renovado():
    sessao: dict = {}
    usuario = Usuario(login="ana", nome="Ana", papeis=frozenset({Papel.AREA}))
    autenticacao = AutenticacaoDev({"ana": usuario})
    abrir_sessao(sessao, {"login": "ana"}, dt.timedelta(hours=1))
    assert usuario_da_sessao(sessao, autenticacao) == usuario
    sessao["expira"] = int(time.time()) - 1
    assert usuario_da_sessao(sessao, autenticacao) is None and sessao == {}


def test_login_aberto_ha_mais_de_dez_minutos_e_recusado():
    sessao: dict = {}
    transacao = Transacao.nova()
    guardar_transacao(sessao, transacao)
    with pytest.raises(LoginInvalido, match="10 minutos"):
        retirar_transacao(sessao, transacao.state, transacao.criada + 601)
    assert sessao["oidc"] == {}


def test_duas_abas_abrindo_o_login_nao_se_anulam(cliente: TestClient, idp: IdpFalso):
    primeira = cliente.get("/entrar", follow_redirects=False).headers["location"]
    cliente.get("/entrar", follow_redirects=False)
    codigo, state = idp.autorizar(primeira)
    assert cliente.get("/auth/callback", params={"code": codigo, "state": state}).status_code == 200


def test_tenant_desconhecido_e_rede_fora_viram_502_com_causa_distinta(tmp_path, idp, eventos):
    outro_tenant = _cfg(tmp_path, entra_tenant_id="99999999-8888-4777-8666-555555555555")
    r = TestClient(_app(outro_tenant, idp, eventos), base_url="https://testserver").get("/entrar")
    assert r.status_code == 502 and "confira ESTUDIO_ENTRA_TENANT_ID" in r.text

    idp.fora_do_ar = True
    r = TestClient(_app(_cfg(tmp_path), idp, eventos), base_url="https://testserver").get("/entrar")
    assert r.status_code == 502 and "não respondeu" in r.text


def test_permissoes_salvas_dao_e_tiram_papel_na_sessao_aberta(tmp_path, idp, eventos):
    app = _app(_cfg(tmp_path), idp, eventos)
    cliente = TestClient(app, base_url="https://testserver")
    idp.claims = {"groups": [GRUPO_AREA], "roles": ["Estudio.Analista"]}
    assert _entrar(cliente, idp).status_code == 303
    assert _papeis(cliente) == ["area"]

    admin = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
    app.state.estudio.configuracao.salvar_permissoes(
        admin,
        [
            Concessao(tipo="usuario", valor=OID.upper(), papeis=frozenset({Papel.APROVADOR})),
            Concessao(tipo="grupo", valor=GRUPO_AREA, papeis=frozenset({Papel.ADMIN})),
            Concessao(tipo="app_role", valor="Estudio.Analista", papeis=frozenset({Papel.AREA})),
        ],
        modo="entra",
        base=app.state.permissoes_base,
    )
    assert cliente.get("/configuracoes/llm").status_code == 200, "a sessão aberta já tem o papel novo"
    assert _papeis(cliente) == ["admin", "aprovador", "area"]

    app.state.estudio.configuracao.salvar_permissoes(admin, [], modo="entra", base=app.state.permissoes_base)

    assert cliente.get("/configuracoes/llm").status_code == 403, "revogar vale na próxima requisição"
    assert _papeis(cliente) == ["area"]


def test_sessao_guarda_so_os_grupos_com_regra_para_o_cookie_nao_estourar(cliente, idp):
    outros = [f"{n:08x}-0000-4000-8000-000000000000" for n in range(200)]
    idp.claims = {"groups": [*outros, GRUPO_AREA.upper()], "roles": ["Estudio.Aprovador", "Outro.Role"]}

    assert _entrar(cliente, idp).status_code == 303

    identidade = _sessao(cliente)["identidade"]
    assert identidade["groups"] == [GRUPO_AREA.upper()]
    assert sorted(identidade["roles"]) == ["Estudio.Aprovador", "Outro.Role"]
    assert len(cliente.cookies["estudio_sessao"]) < 2000


def test_papeis_da_instalacao_viram_a_base_das_permissoes(tmp_path, idp, eventos):
    app = _app(_cfg(tmp_path), idp, eventos)

    assert {(c.tipo, c.valor) for c in app.state.permissoes_base} == {
        ("grupo", GRUPO_AREA),
        ("app_role", "Estudio.Aprovador"),
        ("app_role", "Estudio.Admin"),
    }
