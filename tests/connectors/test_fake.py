from __future__ import annotations

from estudio.connectors.base import ItemTrabalho, PaginaWiki
from estudio.connectors.fake import (
    PAGINAS_CONFLUENCE,
    FonteFake,
    PaginaFake,
    RastreadorFake,
    WikiFake,
    fonte_fake,
)
from estudio.domain.models import Requisito


def test_busca_ignora_acento_e_caixa() -> None:
    resultados = fonte_fake().buscar("ALCADA credito PJ", 3)

    assert resultados[0].titulo == "Alçadas de aprovação de crédito PJ"
    assert resultados[0].fonte == "confluence"


def test_busca_acha_tabela_databricks_pelo_comentario_de_coluna() -> None:
    resultados = fonte_fake().buscar("onde fica o rating interno?", 5)

    assert "sandbox.crm.clientes_pj" in [r.ref for r in resultados]


def test_busca_traz_trecho_em_volta_do_termo() -> None:
    resultado = fonte_fake().buscar("beneficiário final", 1)[0]

    assert resultado.titulo == "PLD/KYC: conhecimento do cliente pessoa jurídica"
    assert "beneficiário final" in resultado.trecho


def test_busca_mistura_fontes_semente() -> None:
    fontes = {r.fonte for r in fonte_fake().buscar("contestação de cartão", 5)}

    assert fontes == {"confluence", "jira", "databricks"}


def test_busca_so_com_palavras_vazias_nao_devolve_nada() -> None:
    assert fonte_fake().buscar("qual é o de que", 5) == []


def test_busca_respeita_limite() -> None:
    assert len(fonte_fake().buscar("PJ", 2)) == 2


def test_fonte_fake_vazia() -> None:
    assert FonteFake([]).buscar("crédito", 3) == []


def test_rastreador_fake_e_idempotente_por_requisito_e_projeto(requisito: Requisito) -> None:
    rastreador = RastreadorFake()

    primeiro = rastreador.publicar_requisito(requisito, "CRED")
    segundo = rastreador.publicar_requisito(
        requisito.model_copy(update={"titulo": "Título revisado"}), "CRED"
    )
    outro_projeto = rastreador.publicar_requisito(requisito, "CART")

    assert primeiro == segundo == ItemTrabalho("CRED-1", "memoria://rastreador/CRED/CRED-1")
    assert outro_projeto.ref_externa == "CART-2"
    item = rastreador.itens[("CRED", "req-RF-0001")]
    assert (item.versao, item.titulo) == (2, "RF-0001 Título revisado")


def test_wiki_fake_cria_e_atualiza_pelo_caminho() -> None:
    wiki = WikiFake()

    primeira = wiki.publicar_pagina("/credito-pj/RF-0001/", "RF-0001", "v1")
    segunda = wiki.publicar_pagina("credito-pj/RF-0001", "RF-0001 novo", "v2")

    assert primeira == segunda == PaginaWiki("credito-pj/RF-0001", "memoria://wiki/credito-pj/RF-0001")
    assert wiki.paginas == {"credito-pj/RF-0001": PaginaFake("RF-0001 novo", "v2", 2)}


def test_busca_entrega_o_documento_de_alcadas_inteiro_sem_corte() -> None:
    resultado = FonteFake(PAGINAS_CONFLUENCE).buscar("como o rating muda a alçada de crédito", 1)[0]

    assert "Rating E ou pior sobe uma alçada" in resultado.trecho
    assert "quórum mínimo de três membros." in resultado.trecho
    assert "…" not in resultado.trecho
