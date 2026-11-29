import os

import pytest

from estudio.config import ConfiguracaoStore
from estudio.domain.models import Papel, Usuario

ADMIN = Usuario(login="admin", nome="Administração", papeis=frozenset({Papel.ADMIN}))
ANALISTA = Usuario(login="ana", nome="Ana Analista", papeis=frozenset({Papel.ANALISTA}))


@pytest.fixture(autouse=True)
def _sem_variaveis_estudio(monkeypatch: pytest.MonkeyPatch) -> None:
    for nome in list(os.environ):
        if nome.upper().startswith("ESTUDIO_"):
            monkeypatch.delenv(nome)


@pytest.fixture
def store(tmp_path) -> ConfiguracaoStore:
    return ConfiguracaoStore(tmp_path, env_file=None)
