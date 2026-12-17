import io
import zipfile
from pathlib import Path

import docx
import pytest

from estudio.domain.models import SegmentoTranscricao
from estudio.pipeline.ingest import ArquivoInvalido, ler
from estudio.pipeline.redact import RedatorRegexBR, cnpj_valido, cpf_valido, luhn_valido, redigir_segmentos

SAMPLES = Path(__file__).parents[2] / "samples" / "transcricoes"


def seg(n, falante, inicio, texto):
    return SegmentoTranscricao(n=n, falante=falante, inicio=inicio, texto=texto)


def test_txt_com_tempo_e_falante():
    bruto = (
        "[00:01:02] Ana Lima (Gerente PJ): Bom   dia.\n\n[01:05] Rui: Tudo certo.\nlinha solta sem falante\n"
    )
    lido = ler("e.txt", bruto.encode())
    assert lido.formato == "txt"
    assert lido.segmentos == [
        seg(1, "Ana Lima (Gerente PJ)", "00:01:02", "Bom dia."),
        seg(2, "Rui", "00:01:05", "Tudo certo."),
        seg(3, None, None, "linha solta sem falante"),
    ]


def test_md_ignora_titulo_e_aceita_negrito():
    lido = ler("e.md", "# Entrevista\n**Ana:** Olá, tudo bem?\nRui: Sim.".encode())
    assert lido.segmentos == [seg(1, "Ana", None, "Olá, tudo bem?"), seg(2, "Rui", None, "Sim.")]


def test_vtt_com_voz_e_sem_voz():
    bruto = (
        "﻿WEBVTT\n\nNOTE comentário\n\n1\n00:00:01.000 --> 00:00:04.000\n<v Ana Lima (Cartões)>Primeira\nlinha.</v>\n\n"
        "00:01:05.500 --> 00:01:09.000\nRui: Segunda <b>fala</b>.\n"
    )
    lido = ler("e.vtt", bruto.encode())
    assert lido.segmentos == [
        seg(1, "Ana Lima (Cartões)", "00:00:01", "Primeira linha."),
        seg(2, "Rui", "00:01:05", "Segunda fala."),
    ]


def test_docx():
    documento = docx.Document()
    documento.add_paragraph("[00:00:03] Ana: O sistema precisa avisar o cliente.")
    documento.add_paragraph("")
    documento.add_paragraph("Rui: Concordo.")
    buffer = io.BytesIO()
    documento.save(buffer)
    lido = ler("e.docx", buffer.getvalue())
    assert lido.segmentos == [
        seg(1, "Ana", "00:00:03", "O sistema precisa avisar o cliente."),
        seg(2, "Rui", None, "Concordo."),
    ]


@pytest.mark.parametrize(
    ("nome", "conteudo", "erro"),
    [
        ("e.pdf", b"x", "extensão"),
        ("e.txt", b"x" * 11, "limite"),
        ("e.txt", b"\n\n", "falas"),
        ("e.vtt", b"VTT", "WEBVTT"),
        ("e.docx", b"nao e zip", "docx"),
    ],
)
def test_fronteira_rejeita(nome, conteudo, erro):
    with pytest.raises(ArquivoInvalido, match=erro):
        ler(nome, conteudo, limite=10)


@pytest.mark.parametrize(
    ("arquivo", "formato", "minimo"),
    [
        ("a-capital-giro-pj.txt", "txt", 40),
        ("b-contestacao-cartao-pf.vtt", "vtt", 40),
        ("c-suitability-crm-pf.txt", "txt", 40),
    ],
)
def test_samples_viram_segmentos_com_falante(arquivo, formato, minimo):
    lido = ler(arquivo, (SAMPLES / arquivo).read_bytes())
    assert lido.formato == formato
    assert minimo <= len(lido.segmentos) <= 80
    assert all(s.falante for s in lido.segmentos)


def test_digitos_verificadores():
    assert cpf_valido("529.982.247-25") and cpf_valido("52998224725")
    assert not cpf_valido("529.982.247-24") and not cpf_valido("111.111.111-11")
    assert cnpj_valido("11.222.333/0001-81") and not cnpj_valido("11.222.333/0001-82")
    assert luhn_valido("4111 1111 1111 1111") and not luhn_valido("4111 1111 1111 1112")


def test_redacao_troca_validos_e_conta_por_tipo():
    texto = (
        "CPF 529.982.247-25 ou 52998224725, inválido 529.982.247-24. CNPJ 11.222.333/0001-81. "
        "Mande para ana.lima@exemplo.com.br ou ligue (11) 98765-4321. Cartão 4111 1111 1111 1111, "
        "não 4111 1111 1111 1112. Agência 1234 conta 56789-0. Prazo de 120 dias e R$ 500.000,00."
    )
    r = RedatorRegexBR().redigir(texto)
    assert r.texto == (
        "CPF [CPF] ou [CPF], inválido 529.982.247-24. CNPJ [CNPJ]. "
        "Mande para [EMAIL] ou ligue [TELEFONE]. Cartão [CARTAO], "
        "não 4111 1111 1111 1112. Agência [AGENCIA] conta [CONTA]. Prazo de 120 dias e R$ 500.000,00."
    )
    assert dict(r.remocoes) == {
        "CPF": 2,
        "CNPJ": 1,
        "EMAIL": 1,
        "TELEFONE": 1,
        "CARTAO": 1,
        "AGENCIA": 1,
        "CONTA": 1,
    }
    assert r.total == 8


def test_redigir_segmentos_preserva_numeracao():
    segmentos, total = redigir_segmentos([seg(4, "Ana", None, "Meu e-mail é a@b.com.br.")], RedatorRegexBR())
    assert segmentos == [seg(4, "Ana", None, "Meu e-mail é [EMAIL].")] and total["EMAIL"] == 1


def _zip(entradas: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dado in entradas.items():
            z.writestr(nome, dado)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("entradas", "erro"),
    [
        ({"word/document.xml": b"\0" * (21 * 1024 * 1024)}, "descomprimido"),
        ({"word/document.xml": b"\0" * (2 * 1024 * 1024)}, "compressão"),
        ({f"x/{i}.xml": b"a" for i in range(501)}, "entradas"),
        ({"[Content_Types].xml": b"<quebrado"}, "docx inválido"),
    ],
)
def test_docx_bomba_e_pacote_quebrado_sao_rejeitados(entradas, erro):
    with pytest.raises(ArquivoInvalido, match=erro):
        ler("e.docx", _zip(entradas))


def test_redigir_segmentos_tambem_redige_o_falante():
    segmentos, total = redigir_segmentos(
        [seg(1, "Ana ana.lima@exemplo.com.br CPF 529.982.247-25", None, "Sem PII aqui.")], RedatorRegexBR()
    )
    assert segmentos[0].falante == "Ana [EMAIL] CPF [CPF]"
    assert total == {"EMAIL": 1, "CPF": 1}


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("CPF:529.982.247-25.", "CPF:[CPF]."),
        ("CPF/529.982.247-25", "CPF/[CPF]"),
        ("x-529.982.247-25-y", "x-[CPF]-y"),
        ("CPF 529 982 247 25, ok", "CPF [CPF], ok"),
        ("(52998224725)", "([CPF])"),
        ("CNPJ/11.222.333/0001-81/", "CNPJ/[CNPJ]/"),
        ("CNPJ 11 222 333 0001 81.", "CNPJ [CNPJ]."),
        ("529 982 247 24 tem DV inválido", "529 982 247 24 tem DV inválido"),
        ("R$ 1.500.000,00 em 2026-11-29", "R$ 1.500.000,00 em 2026-11-29"),
    ],
)
def test_cpf_e_cnpj_com_pontuacao_adjacente_e_espaco(texto, esperado):
    assert RedatorRegexBR().redigir(texto).texto == esperado


@pytest.mark.parametrize(
    ("texto", "rotulo"),
    [
        ("CPF 836  159  274  19 do sócio", "[CPF]"),
        ("CPF 836 \n 159 \t 274  19", "[CPF]"),
        ("CNPJ 11  222  333  0001  81", "[CNPJ]"),
        ("cartão 4111  1111  1111  1111", "[CARTAO]"),
    ],
)
def test_espaco_repetido_entre_os_digitos_nao_escapa_da_redacao(texto, rotulo):
    """Revisão de segurança da F2: a transcrição do chat junta os espaços depois da redação. Um número com espaço
    duplo escapava do redator e voltava a ser um CPF legível no repositório."""
    r = RedatorRegexBR()

    redigido = r.redigir(texto).texto

    assert rotulo in redigido
    assert rotulo in r.redigir(" ".join(texto.split())).texto
    assert not any(ch.isdigit() for ch in redigido.replace(rotulo, ""))
