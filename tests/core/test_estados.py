"""Papéis, máquinas de estado e a leitura dos valores gravados pelas versões anteriores."""

import pytest

from estudio.domain.models import Papel, Usuario


@pytest.mark.parametrize("antigo", ["analista", "area_negocio"])
def test_papel_antigo_vira_area(antigo):
    assert Papel(antigo) is Papel.AREA
    sessao = {"login": "ana", "nome": "Ana", "papeis": [antigo, "aprovador"]}
    assert Usuario.model_validate(sessao).papeis == {Papel.AREA, Papel.APROVADOR}


def test_papel_desconhecido_continua_recusado():
    with pytest.raises(ValueError):
        Papel("chefe")
