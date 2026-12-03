from __future__ import annotations

from .telas import servidor


def test_servidor_apaga_a_pasta_de_dados_e_a_chave_ao_sair():
    with servidor(cenario=False) as s:
        assert any(s.dados.rglob("*")), "a instalação grava a configuração na pasta de dados"

    assert not s.dados.exists()
