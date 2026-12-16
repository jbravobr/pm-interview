"""Log de auditoria: cadeia de hash, adulteração, consulta, CSV, concorrência e desfazer da transação."""

import hashlib
import json
import threading
from datetime import UTC, datetime, timedelta
from itertools import count, pairwise

import pytest
from core.apoio_auditoria import criar_auditado

from estudio.domain.models import Papel, Projeto, UsoLLM, Usuario
from estudio.store import Workspace
from estudio.store.auditoria import (
    GENESE,
    ErroAuditoria,
    LogAuditoria,
    canonico,
    log_do_projeto,
    log_global,
)

T0 = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ANA = Usuario(login="ana", nome="Ana Souza", papeis=frozenset({Papel.AREA}))


def relogio():
    passos = count()
    return lambda: T0 + timedelta(minutes=next(passos))


@pytest.fixture
def log(tmp_path) -> LogAuditoria:
    return LogAuditoria(tmp_path / "eventos.jsonl", threading.RLock(), relogio())


def _uso(**campos) -> UsoLLM:
    base = {
        "provedor": "claude_code",
        "modelo": "claude-opus-5-5",
        "tarefa": "requisitos",
        "prompt_versao": "v1",
    }
    return UsoLLM(**{**base, **campos})


def _tres(log: LogAuditoria) -> None:
    log.registrar("ana", "entrevista.criar", projeto="p", entrevista_id="ENT-0001", alvo="ENT-0001")
    log.registrar("sistema", "llm.chamada", entrevista_id="ENT-0001", uso_llm=_uso(tokens_entrada=10))
    log.registrar(
        "bruno", "pergunta.responder", entrevista_id="ENT-0001", alvo="PRG-0001", detalhes={"resposta": "sim"}
    )


def test_cadeia_de_hash(log):
    _tres(log)
    linhas = [json.loads(linha) for linha in log.arquivo.read_text(encoding="utf-8").splitlines()]
    assert linhas[0]["hash_anterior"] == GENESE
    for anterior, atual in pairwise(linhas):
        assert atual["hash_anterior"] == anterior["hash"]
    for dados in linhas:
        esperado = hashlib.sha256(
            canonico({k: v for k, v in dados.items() if k != "hash"}).encode()
        ).hexdigest()
        assert dados["hash"] == esperado
    assert log.verificar_integridade().model_dump() == {
        "ok": True,
        "linhas": 3,
        "primeira_quebrada": None,
        "motivo": None,
    }


def _reescrever(log: LogAuditoria, mudar) -> None:
    linhas = log.arquivo.read_text(encoding="utf-8").splitlines()
    log.arquivo.write_text("\n".join(mudar(linhas)) + "\n", encoding="utf-8")


def _alterar_resposta(linhas):
    dados = json.loads(linhas[2])
    dados["detalhes"]["resposta"] = "não"
    return [*linhas[:2], canonico(dados)]


@pytest.mark.parametrize(
    ("mudar", "linha", "motivo"),
    [
        (_alterar_resposta, 3, "conteúdo"),
        (lambda ls: [ls[0], ls[2]], 2, "hash_anterior"),  # linha removida
        (lambda ls: [ls[1], ls[0], ls[2]], 1, "hash_anterior"),  # reordenada
        (lambda ls: [ls[0], ls[1][:40], ls[2]], 2, "não é JSON"),  # truncada
    ],
)
def test_adulteracao_e_detectada_na_primeira_linha_quebrada(log, mudar, linha, motivo):
    _tres(log)
    _reescrever(log, mudar)
    r = log.verificar_integridade()
    assert not r.ok and r.primeira_quebrada == linha and motivo in r.motivo


def test_rehash_de_uma_linha_quebra_a_seguinte(log):
    _tres(log)

    def forjar(linhas):
        dados = json.loads(linhas[1])
        dados["uso_llm"]["tokens_entrada"] = 1
        dados.pop("hash")
        dados["hash"] = hashlib.sha256(canonico(dados).encode()).hexdigest()
        return [linhas[0], canonico(dados), linhas[2]]

    _reescrever(log, forjar)
    r = log.verificar_integridade()
    assert r.primeira_quebrada == 3 and "hash_anterior" in r.motivo


def test_ultima_linha_corrompida_bloqueia_novos_registros(log):
    _tres(log)
    with log.arquivo.open("a", encoding="utf-8") as f:
        f.write('{"parcial": \n')
    with pytest.raises(ErroAuditoria, match="última linha"):
        log.registrar("ana", "x")


def test_linha_maior_que_o_bloco_de_leitura(log):
    log.registrar("ana", "grande", detalhes={"texto": "x" * 200_000})
    segundo = log.registrar("ana", "depois")
    primeiro = json.loads(log.arquivo.read_text(encoding="utf-8").splitlines()[0])
    assert segundo.hash_anterior == primeiro["hash"] and log.verificar_integridade().ok


def test_consulta_por_usuario_acao_entrevista_e_periodo(log):
    _tres(log)
    log.registrar("ana", "pergunta.alterar", entrevista_id="ENT-0002", alvo="PRG-0009")
    assert [e.acao for e in log.consultar(usuario="ana")] == ["entrevista.criar", "pergunta.alterar"]
    assert [e.alvo for e in log.consultar(acao="pergunta")] == ["PRG-0001", "PRG-0009"]
    assert [e.acao for e in log.consultar(acao="llm.chamada")] == ["llm.chamada"]
    assert log.consultar(acao="pergunta.resp") == []
    assert [e.alvo for e in log.consultar(entrevista_id="ENT-0002")] == ["PRG-0009"]
    meio = log.consultar(desde=T0 + timedelta(minutes=1), ate=T0 + timedelta(minutes=2))
    assert [e.acao for e in meio] == ["llm.chamada", "pergunta.responder"]


def test_csv_traz_o_uso_e_neutraliza_formula(log):
    log.registrar("ana", "pergunta.responder", alvo="PRG-0001", detalhes={"resposta": '=HYPERLINK("x")'})
    log.registrar(
        "sistema", "llm.chamada", uso_llm=_uso(tokens_entrada=7, custo_usd=0.5, custo_origem="provedor")
    )
    linhas = log.exportar_csv().splitlines()
    assert linhas[0].startswith("ts,usuario,acao,projeto,entrevista_id,alvo,detalhes,provedor,modelo,tarefa")
    assert ",'{" not in linhas[1] and "HYPERLINK" in linhas[1]
    assert ",claude_code,claude-opus-5-5,requisitos,v1,7,0,0,0,0.5,provedor,0,True," in linhas[2]
    import csv

    (_, primeira, _) = list(csv.reader(log.exportar_csv().splitlines()))
    assert json.loads(primeira[6]) == {"resposta": '=HYPERLINK("x")'}
    celula = log.exportar_csv([log.registrar("=cmd", "x")]).splitlines()[1]
    assert celula.split(",")[1] == "'=cmd"


def test_escrita_concorrente_mantem_a_cadeia(log):
    def escrever(i):
        for j in range(25):
            log.registrar(f"u{i}", "teste.concorrencia", detalhes={"j": j})

    threads = [threading.Thread(target=escrever, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    r = log.verificar_integridade()
    assert r.ok and r.linhas == 200


def test_log_global_fica_em_dados_auditoria(tmp_path):
    g = log_global(tmp_path)
    g.registrar("ana", "sessao.login")
    assert (tmp_path / "auditoria" / "app.jsonl").is_file() and g.verificar_integridade().ok


@pytest.fixture
def ws(tmp_path):
    projeto = Projeto(
        id="credito-pj",
        nome="Crédito PJ",
        descricao="d",
        segmento="PJ",
        produtos=[],
        criado_por="ana",
        criado_em=T0,
    )
    w = Workspace(tmp_path, projeto.id)
    criar_auditado(w, projeto, ANA)
    return w


def test_log_do_projeto_entra_no_commit_seguinte(ws):
    aud = log_do_projeto(ws)
    aud.registrar("sistema", "llm.chamada", uso_llm=_uso())
    with ws.transacao(ANA, "teste: commit") as w:
        aud.registrar("ana", "teste.operacao")
        w.salvar_glossario([])
    assert "auditoria/eventos.jsonl" in ws.arquivos()
    assert len(ws.ler_em("auditoria/eventos.jsonl", "HEAD").splitlines()) == 3, "criação, LLM e operação"


def test_transacao_desfeita_preserva_as_linhas_de_antes_e_tira_as_de_dentro(ws):
    aud = log_do_projeto(ws)
    aud.registrar("sistema", "llm.chamada", uso_llm=_uso(tarefa="requisitos"))
    with pytest.raises(RuntimeError), ws.transacao(ANA, "teste: falha") as w:
        w.salvar_glossario([])
        aud.registrar("ana", "operacao.que.falhou")
        raise RuntimeError("falhou")
    assert [e.acao for e in aud.eventos()] == ["projeto.criar", "llm.chamada"]
    aud.registrar("sistema", "llm.chamada", uso_llm=_uso(tarefa="glossario"))
    assert aud.verificar_integridade().ok and len(aud.eventos()) == 3


@pytest.mark.parametrize("separador", [" ", " ", "\x85", "\r\n", "\x0b\x0c\x1c\x1d\x1e"])
def test_resposta_com_separador_de_linha_unicode_nao_parte_o_jsonl(log, separador):
    resposta = f"Sim, com alçada{separador}e comitê{separador}"
    log.registrar("ana", "entrevista.criar", entrevista_id="ENT-0001")
    log.registrar(
        "bruno",
        "pergunta.responder",
        entrevista_id="ENT-0001",
        alvo="PRG-0001",
        detalhes={"resposta": resposta},
    )
    log.registrar("ana", "entrevista.confirmar", entrevista_id="ENT-0001")
    assert log.arquivo.read_bytes().count(b"\n") == 3
    assert log.verificar_integridade().ok
    (evento,) = log.consultar(acao="pergunta.responder")
    assert evento.detalhes["resposta"] == resposta
    assert log.registrar("ana", "depois").hash_anterior == log.eventos()[2].hash
