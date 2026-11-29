from estudio.domain.models import Requisito, SegmentoTranscricao, Transcricao
from estudio.pipeline.fontes import normalizar, verificar_requisitos


def transcricao(id_, *textos):
    return Transcricao(
        id=id_,
        entrevista_id="ENT-0001",
        nome_arquivo="x.txt",
        formato="txt",
        segmentos=[
            SegmentoTranscricao(n=i, falante="Ana", inicio=f"00:00:{i:02d}", texto=t)
            for i, t in enumerate(textos, 1)
        ],
        pii_removidas=0,
        carregada_por="ana",
        carregada_em="2026-11-29T10:00:00Z",
    )


def requisito(id_, *fontes, decisoes=()):
    return Requisito(
        id=id_,
        tipo="funcional",
        titulo=f"Requisito {id_}",
        descricao="d",
        segmento="PJ",
        produto="Crédito",
        ator="Gerente",
        criterios_aceite=["Dado x Quando y Então z"],
        prioridade="must",
        fontes=[{"transcricao_id": t, "segmento": n, "trecho": trecho} for t, n, trecho in fontes],
        decisoes=list(decisoes),
    )


TRN = [
    transcricao("TRN-0001", "Bom dia a todos.", "O sistema   PRECISA mostrar o Rating anterior."),
    transcricao("TRN-0002", "A alçada é do comitê de crédito acima de 1 milhão."),
]


def test_normalizar_tira_acento_caixa_e_espacos():
    assert normalizar("  Alçada  do\nCOMITÊ ") == "alcada do comite"


def test_trecho_no_segmento_indicado_ganha_horario():
    v = verificar_requisitos(
        [requisito("RF-0001", ("TRN-0001", 2, "o sistema precisa mostrar o rating"))], TRN
    )
    (r,) = v.aceitos
    assert (r.fontes[0].segmento, r.fontes[0].inicio) == (2, "00:00:02")
    assert v.correcoes == [] and v.descartes == []


def test_trecho_em_outro_segmento_ou_transcricao_corrige_o_numero():
    v = verificar_requisitos([requisito("RF-0001", ("TRN-0001", 1, "alcada e do comite de credito"))], TRN)
    f = v.aceitos[0].fontes[0]
    assert (f.transcricao_id, f.segmento) == ("TRN-0002", 1)
    assert v.correcoes == ["RF-0001: fonte TRN-0001 #1 corrigida para TRN-0002 #1"]


def test_fonte_inexistente_e_removida_e_item_sem_fonte_e_descartado():
    reqs = [
        requisito(
            "RF-0001",
            ("TRN-0001", 2, "mostrar o rating anterior"),
            ("TRN-0001", 1, "frase que ninguém disse"),
        ),
        requisito("RF-0002", ("TRN-0001", 1, "frase que ninguém disse")),
    ]
    v = verificar_requisitos(reqs, TRN)
    assert [r.id for r in v.aceitos] == ["RF-0001"] and len(v.aceitos[0].fontes) == 1
    assert [(d.item_id, "não encontrado" in v.correcoes[1]) for d in v.descartes] == [("RF-0002", True)]
    assert "nenhum trecho" in v.descartes[0].motivo


def test_decisao_valida_sustenta_item_sem_fonte():
    reqs = [
        requisito("RF-0001", ("TRN-0001", 1, "frase que ninguém disse"), decisoes=["DEC-0001", "DEC-0009"])
    ]
    v = verificar_requisitos(reqs, TRN, decisoes_validas=frozenset({"DEC-0001"}))
    assert v.aceitos[0].decisoes == ["DEC-0001"] and v.aceitos[0].fontes == []
    assert verificar_requisitos(reqs, TRN).descartes[0].item_id == "RF-0001"


def test_trecho_que_normaliza_para_quase_nada_nao_verifica():
    from estudio.domain.models import Fonte
    from estudio.pipeline.fontes import IndiceTranscricoes

    indice = IndiceTranscricoes(TRN)
    for trecho in ["........", " " * 10, "  \t\n      ", "rating anterior."]:
        assert indice.localizar(Fonte(transcricao_id="TRN-0001", segmento=2, trecho=trecho)) is None, trecho


def test_trecho_so_casa_em_fronteira_de_palavra():
    from estudio.domain.models import Fonte
    from estudio.pipeline.fontes import IndiceTranscricoes

    indice = IndiceTranscricoes(TRN)
    assert (
        indice.localizar(Fonte(transcricao_id="TRN-0001", segmento=2, trecho="stema precisa mostr")) is None
    )
    assert (
        indice.localizar(Fonte(transcricao_id="TRN-0001", segmento=2, trecho="sistema precisa mostrar"))
        is not None
    )
