import threading

import pytest

from estudio.domain.models import TurnoAbertura
from estudio.store.auditoria import LogAuditoria, log_do_projeto
from estudio.store.conversas import (
    _TURNO,
    ACAO_APAGADA,
    ACAO_DESCARTADO,
    ACAO_TURNO,
    ConversaAdulterada,
    ConversaIlegivel,
    sha256_linha,
)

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
    assert conversas.ler(ws, "ENT-0001") == [abertura]

    (evento,) = log_do_projeto(ws).consultar(acao=ACAO_TURNO)
    assert (evento.usuario, evento.entrevista_id, evento.alvo) == ("ana", "ENT-0001", "ENT-0001")
    assert evento.detalhes == {"n": 1, "tipo": "abertura", "sha256": h}
    assert "capital de giro" not in ws.arquivo_auditoria.read_text(encoding="utf-8")


def test_conferir_passa_com_o_arquivo_intacto_e_recusa_o_alterado(ws, conversas):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    conversas.ler(ws, "ENT-0001")

    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    original = arquivo.read_bytes()
    arquivo.write_bytes(original.replace(b"Segunda", b"Terceira"))
    with pytest.raises(ConversaAdulterada, match="turno 2"):
        conversas.ler(ws, "ENT-0001")

    arquivo.write_bytes(original.splitlines(keepends=True)[0])
    with pytest.raises(ConversaAdulterada, match="1 turno"):
        conversas.ler(ws, "ENT-0001")


def test_conversa_recomeca_so_depois_do_apagar_auditado(ws, conversas):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa que expirou."))
    conversas.apagar(ws, "sistema", "ENT-0001", motivo="expirou")
    (apagada,) = log_do_projeto(ws).consultar(acao=ACAO_APAGADA)
    assert (apagada.usuario, apagada.detalhes) == ("sistema", {"turnos": 1, "motivo": "expirou"})
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa nova, do zero."))
    conversas.ler(ws, "ENT-0001")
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
        conversas.ler(ws, "ENT-0001")


def test_apagar_interrompido_fica_pendente_na_leitura_e_a_escrita_conclui(ws, conversas, monkeypatch):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa que vai embora."))
    original = LogAuditoria.registrar

    def cai(self, usuario, acao, **kw):
        if acao == ACAO_APAGADA:
            raise OSError("queda depois de renomear")
        return original(self, usuario, acao, **kw)

    monkeypatch.setattr(LogAuditoria, "registrar", cai)
    with pytest.raises(OSError):
        conversas.apagar(ws, "sistema", "ENT-0001", motivo="expirou")
    monkeypatch.undo()

    pasta = conversas.arquivo(ws.slug, "ENT-0001").parent
    no_disco = {p.name: p.read_bytes() for p in pasta.iterdir()}
    assert list(no_disco) == ["ENT-0001.apagando"]
    assert conversas.ler(ws, "ENT-0001") == [] and conversas.existe(ws, "ENT-0001")
    assert {p.name: p.read_bytes() for p in pasta.iterdir()} == no_disco

    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Conversa nova, do zero."))
    (apagada,) = log_do_projeto(ws).consultar(acao=ACAO_APAGADA)
    assert apagada.detalhes["turnos"] == 1
    assert [p.name for p in pasta.iterdir()] == ["ENT-0001.jsonl"]
    assert [t.texto for t in conversas.ler(ws, "ENT-0001")] == ["Conversa nova, do zero."]


def test_duas_abas_ao_mesmo_tempo_nao_se_sobrescrevem(ws, conversas):
    falas = [f"Fala número {i} da área." for i in range(12)]
    threads = [
        threading.Thread(target=conversas.acrescentar, args=(ws, "ana", "ENT-0001", fala(t))) for t in falas
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lidas = conversas.ler(ws, "ENT-0001")
    assert sorted(t.texto for t in lidas) == sorted(falas)
    conversas.ler(ws, "ENT-0001")
    eventos = log_do_projeto(ws).consultar(acao=ACAO_TURNO)
    assert [e.detalhes["n"] for e in eventos] == list(range(1, 13))


def test_linha_confirmada_que_nao_e_turno_falha_na_leitura(ws, conversas):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Fala válida da área."))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    estranha = b'{"tipo": "outro"}'
    arquivo.write_bytes(arquivo.read_bytes() + estranha + b"\n")
    log_do_projeto(ws).registrar(
        "ana", ACAO_TURNO, entrevista_id="ENT-0001", detalhes={"n": 2, "sha256": sha256_linha(estranha)}
    )
    with pytest.raises(ConversaIlegivel, match="linha 2"):
        conversas.ler(ws, "ENT-0001")


def test_sem_arquivo_a_conversa_esta_vazia(ws, conversas):
    assert conversas.ler(ws, "ENT-0009") == []


def _descartados(ws) -> list[dict]:
    return [e.detalhes for e in log_do_projeto(ws).consultar(acao=ACAO_DESCARTADO)]


@pytest.mark.parametrize(
    "sobra",
    [
        _TURNO.dump_json(fala("Fala gravada sem evento.")) + b"\n",
        b'{"tipo":"fala","ts":"2026-12-01T10:00:00Z","por":"ana"',
        b'{"tipo":"fa',
    ],
    ids=["linha sem evento", "cauda rasgada", "cauda curta"],
)
def test_sobra_nao_confirmada_fica_fora_da_leitura_e_so_a_escrita_a_descarta_com_evento(ws, conversas, sobra):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    confirmado = arquivo.read_bytes()
    arquivo.write_bytes(confirmado + sobra)

    assert [t.texto for t in conversas.ler(ws, "ENT-0001")] == [
        "Primeira fala da área.",
        "Segunda fala da área.",
    ]
    assert arquivo.read_bytes() == confirmado + sobra
    assert _descartados(ws) == []

    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Terceira fala da área."))
    assert _descartados(ws) == [{"n": 3, "sha256": sha256_linha(sobra.removesuffix(b"\n"))}]
    assert [e.acao for e in log_do_projeto(ws).consultar(acao="conversa")][-2:] == [
        ACAO_DESCARTADO,
        ACAO_TURNO,
    ]
    assert arquivo.read_bytes() == confirmado + _TURNO.dump_json(fala("Terceira fala da área.")) + b"\n"
    assert [t.texto for t in conversas.ler(ws, "ENT-0001")][-1] == "Terceira fala da área."


def test_ultima_linha_confirmada_sem_a_quebra_final_e_turno_inteiro(ws, conversas):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    integro = arquivo.read_bytes()
    arquivo.write_bytes(integro[:-1])

    assert [t.texto for t in conversas.ler(ws, "ENT-0001")] == [
        "Primeira fala da área.",
        "Segunda fala da área.",
    ]
    assert arquivo.read_bytes() == integro[:-1]

    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Terceira fala da área."))
    assert arquivo.read_bytes() == integro + _TURNO.dump_json(fala("Terceira fala da área.")) + b"\n"
    assert _descartados(ws) == []
    assert len(conversas.ler(ws, "ENT-0001")) == 3


def test_prefixo_que_nao_confere_e_recusado_sem_tocar_no_arquivo(ws, conversas):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    adulterado = arquivo.read_bytes().replace(b"Primeira", b"Primeiro") + b'{"tipo":"fala","resto'
    arquivo.write_bytes(adulterado)

    with pytest.raises(ConversaAdulterada, match="turno 1"):
        conversas.ler(ws, "ENT-0001")
    with pytest.raises(ConversaAdulterada, match="turno 1"):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala("Fala sobre o arquivo adulterado."))
    assert arquivo.read_bytes() == adulterado
    assert _descartados(ws) == []


def test_acrescentar_confere_o_conteudo_do_que_ja_foi_gravado(ws, conversas):
    for texto in ("Primeira fala da área.", "Segunda fala da área."):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala(texto))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    arquivo.write_bytes(arquivo.read_bytes().replace(b"Primeira", b"Primeiro"))
    with pytest.raises(ConversaAdulterada, match="turno 1"):
        conversas.acrescentar(ws, "ana", "ENT-0001", fala("Fala sobre texto adulterado."))
    assert len(arquivo.read_bytes().splitlines()) == 2


def test_linha_a_mais_cujo_prefixo_nao_confere_nao_e_descartada(ws, conversas):
    conversas.acrescentar(ws, "ana", "ENT-0001", fala("Primeira fala da área."))
    arquivo = conversas.arquivo(ws.slug, "ENT-0001")
    adulterado = arquivo.read_bytes().replace(b"Primeira", b"Primeiro")
    arquivo.write_bytes(adulterado + _TURNO.dump_json(fala("Fala sem evento.")) + b"\n")
    with pytest.raises(ConversaAdulterada):
        conversas.ler(ws, "ENT-0001")
    assert len(arquivo.read_bytes().splitlines()) == 2
