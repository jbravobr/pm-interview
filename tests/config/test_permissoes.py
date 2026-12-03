"""Permissões: quem recebe cada papel, validado na fronteira, sem deixar o Estúdio sem admin ou sem aprovador."""

import pytest

from estudio.config import ConfiguracaoNegada, ErroConfiguracao
from estudio.config.permissoes import Concessao
from estudio.domain.models import Papel

from .conftest import ADMIN, AREA

A, P, ADM = Papel.AREA, Papel.APROVADOR, Papel.ADMIN
GRUPO = "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0"
PESSOA = "11111111-2222-3333-4444-555555555555"
BASE_DEV = [
    Concessao(tipo="login", valor="ana", papeis=frozenset({A})),
    Concessao(tipo="login", valor="carla", papeis=frozenset({P})),
    Concessao(tipo="login", valor="admin", papeis=frozenset({ADM})),
]
BASE_ENTRA_SO_ADMIN = [Concessao(tipo="grupo", valor=GRUPO, papeis=frozenset({ADM}))]


def _c(tipo: str, valor: str, *papeis: Papel) -> Concessao:
    return Concessao(tipo=tipo, valor=valor, papeis=frozenset(papeis))


def test_concessoes_salvas_voltam_e_a_mudanca_vira_evento_com_antes_e_depois(store):
    store.salvar_permissoes(ADMIN, [_c("login", "diego", A, P)], modo="dev", base=BASE_DEV)
    store.salvar_permissoes(ADMIN, [_c("login", "diego", A)], modo="dev", base=BASE_DEV)

    assert store.permissoes() == [_c("login", "diego", A)]
    primeiro, segundo = [
        e for e in store.auditoria.consultar(acao="config.alterar") if e.alvo == "permissoes"
    ]
    assert (primeiro.usuario, primeiro.detalhes["antes"]) == ("admin", [])
    assert segundo.detalhes == {
        "antes": [{"tipo": "login", "valor": "diego", "papeis": ["aprovador", "area"]}],
        "depois": [{"tipo": "login", "valor": "diego", "papeis": ["area"]}],
    }


@pytest.mark.parametrize(
    ("novas", "papel"),
    [
        ([_c("usuario", PESSOA, A), _c("app_role", "Estudio.Aprovador", P)], "Administração"),
        ([_c("grupo", GRUPO.replace("0b", "aa"), A)], "Aprovador"),
    ],
)
def test_configuracao_sem_admin_ou_sem_aprovador_e_recusada(store, novas, papel):
    base = [] if papel == "Administração" else BASE_ENTRA_SO_ADMIN
    store.salvar_permissoes(
        ADMIN, [_c("app_role", "Estudio.Aprovador", P)], modo="entra", base=BASE_ENTRA_SO_ADMIN
    )
    antes = store.arquivo.read_bytes()

    with pytest.raises(ErroConfiguracao, match=f"Ninguém ficaria com o papel {papel}"):
        store.salvar_permissoes(ADMIN, novas, modo="entra", base=base)

    assert store.arquivo.read_bytes() == antes


def test_papeis_da_instalacao_contam_para_admin_e_aprovador(store):
    store.salvar_permissoes(ADMIN, [_c("login", "diego", A)], modo="dev", base=BASE_DEV)
    store.salvar_permissoes(ADMIN, [], modo="dev", base=BASE_DEV)
    assert store.permissoes() == []


@pytest.mark.parametrize(
    ("modo", "concessao", "trecho"),
    [
        ("dev", _c("login", "Maria Silva", A), "letras minúsculas"),
        ("dev", _c("grupo", GRUPO, A), "no login de desenvolvimento"),
        ("entra", _c("login", "diego", A), "no login pelo Entra ID"),
        ("entra", _c("grupo", "financeiro", A), "ID do objeto"),
        ("entra", _c("usuario", "maria@banco.com", A), "ID do objeto"),
        ("entra", _c("app_role", "Estudio Area", A), "sem espaços"),
        ("entra", _c("grupo", GRUPO), "marque pelo menos um papel"),
    ],
)
def test_linha_invalida_e_recusada_com_a_linha_destacada(store, modo, concessao, trecho):
    base = BASE_DEV if modo == "dev" else [*BASE_ENTRA_SO_ADMIN, _c("app_role", "Aprova", P)]
    primeira = _c("login", "ok-1", A) if modo == "dev" else _c("app_role", "ok-1", A)
    with pytest.raises(ErroConfiguracao, match=trecho) as recusa:
        store.salvar_permissoes(ADMIN, [primeira, concessao], modo=modo, base=base)
    assert recusa.value.campo == "linha-2"


def test_mesma_pessoa_em_duas_linhas_e_recusada(store):
    with pytest.raises(ErroConfiguracao, match="aparece em mais de uma linha") as recusa:
        store.salvar_permissoes(
            ADMIN,
            [_c("grupo", GRUPO, A), _c("grupo", GRUPO.upper(), P)],
            modo="entra",
            base=BASE_ENTRA_SO_ADMIN,
        )
    assert recusa.value.campo == "linha-2"


def test_guid_e_login_sao_normalizados(store):
    store.salvar_permissoes(
        ADMIN, [_c("grupo", f" {GRUPO.upper()} ", A, P)], modo="entra", base=BASE_ENTRA_SO_ADMIN
    )
    assert store.permissoes() == [_c("grupo", GRUPO, A, P)]


def test_linhas_do_outro_modo_de_login_ficam_guardadas(store):
    store.salvar_permissoes(ADMIN, [_c("grupo", GRUPO, A, P)], modo="entra", base=BASE_ENTRA_SO_ADMIN)
    store.salvar_permissoes(ADMIN, [_c("login", "diego", A)], modo="dev", base=BASE_DEV)

    assert store.permissoes() == [_c("grupo", GRUPO, A, P), _c("login", "diego", A)]
    assert store.permissoes(modo="dev") == [_c("login", "diego", A)]


def test_so_admin_muda_as_permissoes(store):
    with pytest.raises(ConfiguracaoNegada):
        store.salvar_permissoes(AREA, [], modo="dev", base=BASE_DEV)
