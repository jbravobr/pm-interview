import re
from dataclasses import replace

import pytest

from estudio.connectors import ConfiguracaoConectores
from estudio.llm import ConfiguracaoLLM
from estudio.llm.fake import LLMFake
from estudio.prompts import (
    TAREFAS,
    DominioInvalido,
    carregar,
    compor,
    dominios,
    ler_perfil,
    montar_usuario,
)
from estudio.web.app import criar_app
from estudio.web.config import ConfiguracaoWeb


def test_bancario_esta_entre_os_dominios():
    assert "bancario" in dominios()


def test_dominio_sem_perfil_falha():
    with pytest.raises(DominioInvalido, match="inexistente"):
        carregar("requisitos", "inexistente")


def test_marcador_sem_trecho_no_perfil_falha():
    bancario = ler_perfil("bancario")
    falta = replace(bancario, trechos={c: t for c, t in bancario.trechos.items() if c != "persona"})
    with pytest.raises(DominioInvalido, match="persona"):
        compor("requisitos", falta)


def test_trecho_com_marcador_falha():
    bancario = ler_perfil("bancario")
    aninhado = replace(bancario, trechos={**bancario.trechos, "persona": "{{persona}}"})
    with pytest.raises(DominioInvalido, match="requisitos"):
        compor("requisitos", aninhado)


def test_trecho_que_nenhum_prompt_usa_falha():
    bancario = ler_perfil("bancario")
    sobra = replace(bancario, trechos={**bancario.trechos, "sobra": "texto"})
    with pytest.raises(DominioInvalido, match="sobra"):
        compor("requisitos", sobra)


def test_perfil_em_outro_diretorio_compoe_todas_as_tarefas(tmp_path):
    secoes = "".join(f"## {chave}\nTrecho de {chave}.\n\n" for chave in ler_perfil("bancario").trechos)
    (tmp_path / "teste.md").write_text(f"---\nversao: 0.1.0\nnome: Teste\n---\n{secoes}", encoding="utf-8")
    assert dominios(tmp_path) == ["teste"]
    perfil = ler_perfil("teste", tmp_path)
    for tarefa in TAREFAS:
        p = compor(tarefa, perfil)
        assert "{{" not in p.texto
        assert p.versao.endswith("+dominio:teste@0.1.0")
    assert compor("requisitos", perfil).texto.startswith("Trecho de persona. Você lê transcrições")


def test_secao_repetida_falha(tmp_path):
    (tmp_path / "teste.md").write_text("---\nversao: 1\nnome: T\n---\n## a\nx\n## a\ny\n", encoding="utf-8")
    with pytest.raises(DominioInvalido, match="repetida"):
        ler_perfil("teste", tmp_path)


def test_estudio_dominio_desconhecido_falha_na_montagem(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTUDIO_DOMINIO", "inexistente")
    cfg = ConfiguracaoWeb(_env_file=None, dados=tmp_path)
    with pytest.raises(DominioInvalido, match="inexistente"):
        criar_app(
            cfg,
            llm=ConfiguracaoLLM(_env_file=None, provedor="fake"),
            conectores=ConfiguracaoConectores(_env_file=None),
        )


@pytest.mark.parametrize("tipo", ["processos", "sequencias", "workflows", "jornadas"])
def test_variante_do_aceite_e_a_tarefa_do_diagrama_mais_a_base_do_desfecho(tipo):
    base = carregar(tipo, "bancario")
    variante = carregar(f"aceite_{tipo}", "bancario")
    assert variante.texto.startswith(base.texto)
    assert "Variante do aceite" in variante.texto and "Variante do aceite" not in base.texto
    assert re.fullmatch(
        rf"aceite_{tipo}@[\d.]+\+{tipo}@[\d.]+\+comum@[\d.]+\+dominio:bancario@[\d.]+", variante.versao
    )
    llm = LLMFake()
    saida = llm.gerar_json(f"aceite_{tipo}", variante.texto, montar_usuario({"requisitos": []}), {})
    assert set(saida.dados) == {tipo}


def test_so_a_tarefa_de_sugerir_rnf_usa_a_lista_base_de_rnf():
    base = ler_perfil("bancario").trechos["rnf_base"]
    assert [t for t in TAREFAS if base in carregar(t, "bancario").texto] == ["sugerir_rnf"]
