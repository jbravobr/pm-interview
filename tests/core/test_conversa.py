"""Entrevista por chat: o arquivo da conversa fora do Git, o hash de cada turno na auditoria e a conferência."""

import threading

import pytest

from estudio.domain.models import TurnoAbertura
from estudio.store.auditoria import log_do_projeto
from estudio.store.conversas import ACAO_APAGADA, ACAO_TURNO, ConversaAdulterada, sha256_linha

from .conftest import AGORA, fala


def test_turno_vira_uma_linha_fora_do_git_e_so_o_hash_vai_a_auditoria(ws, conversas):
    abertura = TurnoAbertura(
        ts=AGORA, por="ana", nome="Ana Souza", texto="Quero renovar capital de giro no app."
    )
    h = conversas.acrescentar(ws, "ana", "ENT-0001", abertura)

    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    assert not arquivo.is_relative_to(ws.dir)
    (linha,) = arquivo.read_bytes().splitlines()
    assert h == sha256_linha(linha)
    assert conversas.ler(ws.slug, "ENT-0001") == [abertura]

    (evento,) = log_do_projeto(ws).consultar(acao=ACAO_TURNO)
    assert (evento.usuario, evento.entrevista_id, evento.alvo) == ("ana", "ENT-0001", "ENT-0001")
    assert evento.detalhes == {"n": 1, "tipo": "abertura", "sha256": h}
    assert "capital de giro" not in ws.arquivo_auditoria.read_text(encoding="utf-8")


def test_conferir_passa_com_o_arquivo_intacto_e_recusa_o_alterado(ws, conversas):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    conversas.conferir(ws, "ENT-0001")

    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    original = arquivo.read_bytes()
    arquivo.write_bytes(original.replace(b"Segunda", b"Terceira"))
    with pytest.raises(ConversaAdulterada, match="turno 2"):
        conversas.conferir(ws, "ENT-0001")

    arquivo.write_bytes(original.splitlines(keepends=True)[0])
    with pytest.raises(ConversaAdulterada, match="1 turno"):
        conversas.conferir(ws, "ENT-0001")


def test_conversa_recomeca_so_depois_do_apagar_auditado(ws, conversas):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa que expirou."))
    conversas.apagar(ws, "sistema", "ENT-0001", motivo="expirou")
    (apagada,) = log_do_projeto(ws).consultar(acao=ACAO_APAGADA)
    assert (apagada.usuario, apagada.detalhes) == ("sistema", {"turnos": 1, "motivo": "expirou"})
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa nova, do zero."))
    conversas.conferir(ws, "ENT-0001")
    assert [e.detalhes["n"] for e in log_do_projeto(ws).consultar(acao=ACAO_TURNO)] == [1, 1]


@pytest.mark.parametrize("estrago", ["apagado", "truncado"])
def test_arquivo_apagado_ou_truncado_fora_do_estudio_nao_recomeca_a_conversa(ws, conversas, estrago):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    if estrago == "apagado":
        arquivo.unlink()
    else:
        arquivo.write_bytes(arquivo.read_bytes().splitlines(keepends=True)[0])
    with pytest.raises(ConversaAdulterada, match="auditoria"):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala("Fala depois do estrago."))
    with pytest.raises(ConversaAdulterada):
        conversas.conferir(ws, "ENT-0001")


def test_duas_abas_ao_mesmo_tempo_nao_se_sobrescrevem(ws, conversas):
    falas = [f"Fala número {i} da área." for i in range(12)]
    threads = [
        threading.Thread(target=conversas.acrescentar, args=(ws, "ana", "ENT-0001", fala(t))) for t in falas
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lidas = conversas.ler(ws.slug, "ENT-0001")
    assert sorted(t.texto for t in lidas) == sorted(falas)
    conversas.conferir(ws, "ENT-0001")
    eventos = log_do_projeto(ws).consultar(acao=ACAO_TURNO)
    assert [e.detalhes["n"] for e in eventos] == list(range(1, 13))


def test_linha_que_nao_e_turno_falha_na_leitura(ws, conversas):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Fala válida da área."))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    arquivo.write_bytes(arquivo.read_bytes() + b'{"tipo": "outro"}\n')
    with pytest.raises(ValueError, match="linha 2"):
        conversas.ler(ws.slug, "ENT-0001")


def test_sem_arquivo_a_conversa_esta_vazia(conversas):
    assert conversas.ler("credito-pj", "ENT-0009") == []
