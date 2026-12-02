"""Tarefas em segundo plano no processo: análise, incorporação e publicação fora da requisição HTTP.

O estado de uma tarefa só muda pelo reducer `aplicar`, que recebe um evento e devolve a tarefa nova.
`Executor` roda cada trabalho numa thread, traduz as notificações de `estudio.progresso` em eventos e grava
cada estado em `ArmazemTarefas`, um JSON por tarefa. No máximo uma tarefa ativa por projeto, como a trava do
workspace: a fase do LLM fica fora da trava, e duas análises do mesmo projeto disputariam os mesmos ids.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import secrets
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from estudio import progresso

log = logging.getLogger(__name__)

_ID = re.compile(r"^[0-9a-f]{32}$")


class EstadoTarefa(StrEnum):
    NA_FILA = "na_fila"
    RODANDO = "rodando"
    CONCLUIDA = "concluida"
    FALHOU = "falhou"
    CANCELADA = "cancelada"


TERMINAIS = frozenset({EstadoTarefa.CONCLUIDA, EstadoTarefa.FALHOU, EstadoTarefa.CANCELADA})


class EstadoEtapa(StrEnum):
    PENDENTE = "pendente"
    RODANDO = "rodando"
    FEITA = "feita"
    FALHOU = "falhou"
    PULADA = "pulada"


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Etapa(_Modelo):
    chave: str
    rotulo: str
    estado: EstadoEtapa = EstadoEtapa.PENDENTE
    chamadas: int = 0  # notificações recebidas: uma por chamada ao LLM, contando a nova tentativa
    inicio: datetime | None = None
    fim: datetime | None = None


class FalhaTarefa(_Modelo):
    """O que a tela mostra de uma falha. O detalhe técnico vai só para o log."""

    status: int
    titulo: str
    detalhe: str


class Tarefa(_Modelo):
    id: str = Field(pattern=_ID.pattern)
    tipo: str
    titulo: str
    usuario: str  # login de quem submeteu
    projeto_id: str | None = None
    entrevista_id: str | None = None
    estado: EstadoTarefa = EstadoTarefa.NA_FILA
    etapas: list[Etapa] = []
    criada_em: datetime
    iniciada_em: datetime | None = None
    terminada_em: datetime | None = None
    cancelamento_pedido: bool = False
    cancelavel: bool = True
    mensagem: str | None = None
    link: str | None = None
    falha: FalhaTarefa | None = None
    resultado: dict[str, object] = {}

    @field_validator("etapas")
    @classmethod
    def _chaves_unicas(cls, etapas: list[Etapa]) -> list[Etapa]:
        chaves = [e.chave for e in etapas]
        if len(set(chaves)) != len(chaves):
            raise ValueError(f"etapas com chave repetida: {chaves}")
        return etapas

    @property
    def ativa(self) -> bool:
        return self.estado not in TERMINAIS

    @property
    def fracao(self) -> float:
        """Fração das etapas feitas ou puladas, de 0 a 1."""
        if not self.etapas:
            return 1.0 if self.estado is EstadoTarefa.CONCLUIDA else 0.0
        prontas = sum(e.estado in (EstadoEtapa.FEITA, EstadoEtapa.PULADA) for e in self.etapas)
        return prontas / len(self.etapas)

    @property
    def etapa_atual(self) -> Etapa | None:
        return next((e for e in self.etapas if e.estado is EstadoEtapa.RODANDO), None)


# ---------- eventos e reducer ----------


@dataclass(frozen=True)
class Iniciou:
    pass


@dataclass(frozen=True)
class EtapaIniciou:
    chave: str


@dataclass(frozen=True)
class PediuCancelamento:
    pass


@dataclass(frozen=True)
class Concluiu:
    mensagem: str
    link: str | None = None
    resultado: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Falhou:
    falha: FalhaTarefa


@dataclass(frozen=True)
class Cancelou:
    pass


Evento = Iniciou | EtapaIniciou | PediuCancelamento | Concluiu | Falhou | Cancelou


def _exigir(t: Tarefa, evento: Evento, *estados: EstadoTarefa) -> None:
    if t.estado not in estados:
        raise ValueError(f"tarefa {t.id}: {type(evento).__name__} não vale no estado {t.estado.value}")


def _exigir_cancelavel(t: Tarefa) -> None:
    if not t.ativa:
        raise ValueError("A tarefa já terminou: não há o que cancelar.")
    if not t.cancelavel:
        raise ValueError(
            "Esta tarefa não pode ser cancelada. Aguarde terminar; a página avisa quando acabar."
        )


def _etapas(t: Tarefa, agora: datetime, de_para: Mapping[EstadoEtapa, EstadoEtapa]) -> list[Etapa]:
    """Passa cada etapa pelo mapa de estados; a que sai de `rodando` ganha o fim."""
    return [
        e.model_copy(
            update={"estado": de_para[e.estado], "fim": agora if e.estado is EstadoEtapa.RODANDO else e.fim}
        )
        if e.estado in de_para
        else e
        for e in t.etapas
    ]


def _iniciar_etapa(t: Tarefa, chave: str, agora: datetime, rotulos: Mapping[str, str]) -> list[Etapa]:
    """Fecha a etapa que rodava, se for outra, e põe a da chave para rodar, criando-a no fim se for nova."""
    etapas = [
        e.model_copy(update={"estado": EstadoEtapa.FEITA, "fim": agora})
        if e.estado is EstadoEtapa.RODANDO and e.chave != chave
        else e
        for e in t.etapas
    ]
    if all(e.chave != chave for e in etapas):
        etapas.append(Etapa(chave=chave, rotulo=rotulos.get(chave, chave)))
    return [
        e.model_copy(
            update={
                "estado": EstadoEtapa.RODANDO,
                "chamadas": e.chamadas + 1,
                "inicio": e.inicio or agora,
                "fim": None,
            }
        )
        if e.chave == chave
        else e
        for e in etapas
    ]


def aplicar(t: Tarefa, evento: Evento, agora: datetime, rotulos: Mapping[str, str]) -> Tarefa:
    """Única forma de mudar o estado de uma tarefa. Transição inválida levanta `ValueError`."""
    match evento:
        case Iniciou():
            _exigir(t, evento, EstadoTarefa.NA_FILA)
            return t.model_copy(update={"estado": EstadoTarefa.RODANDO, "iniciada_em": agora})
        case EtapaIniciou(chave):
            _exigir(t, evento, EstadoTarefa.RODANDO)
            return t.model_copy(update={"etapas": _iniciar_etapa(t, chave, agora, rotulos)})
        case PediuCancelamento():
            _exigir_cancelavel(t)
            _exigir(t, evento, EstadoTarefa.RODANDO)
            return t.model_copy(update={"cancelamento_pedido": True})
        case Concluiu(mensagem, link, resultado):
            _exigir(t, evento, EstadoTarefa.RODANDO)
            etapas = _etapas(
                t, agora, {EstadoEtapa.RODANDO: EstadoEtapa.FEITA, EstadoEtapa.PENDENTE: EstadoEtapa.PULADA}
            )
            return t.model_copy(
                update={
                    "estado": EstadoTarefa.CONCLUIDA,
                    "etapas": etapas,
                    "terminada_em": agora,
                    "mensagem": mensagem,
                    "link": link,
                    "resultado": dict(resultado),
                }
            )
        case Falhou(falha):
            _exigir(t, evento, EstadoTarefa.NA_FILA, EstadoTarefa.RODANDO)
            etapas = _etapas(t, agora, {EstadoEtapa.RODANDO: EstadoEtapa.FALHOU})
            return t.model_copy(
                update={
                    "estado": EstadoTarefa.FALHOU,
                    "etapas": etapas,
                    "terminada_em": agora,
                    "falha": falha,
                }
            )
        case Cancelou():
            # Rodando, só depois do pedido. O ouvinte levanta `Cancelada` entre duas etapas, então a que
            # rodava terminou e as pendentes nem começaram.
            _exigir_cancelavel(t)
            if t.estado is EstadoTarefa.RODANDO and not t.cancelamento_pedido:
                raise ValueError(f"tarefa {t.id}: Cancelou sem pedido de cancelamento")
            etapas = _etapas(t, agora, {EstadoEtapa.RODANDO: EstadoEtapa.FEITA})
            return t.model_copy(
                update={"estado": EstadoTarefa.CANCELADA, "etapas": etapas, "terminada_em": agora}
            )


# ---------- armazém ----------

INTERROMPIDA = FalhaTarefa(
    status=500,
    titulo="Tarefa interrompida",
    detalhe="O servidor reiniciou durante a tarefa. Rode a operação de novo.",
)
NAO_INICIADA = FalhaTarefa(
    status=503,
    titulo="Tarefa não iniciada",
    detalhe="O servidor desligou antes de a tarefa começar. Rode a operação de novo.",
)
NAO_ENFILEIRADA = FalhaTarefa(
    status=503,
    titulo="Tarefa não iniciada",
    detalhe="O servidor não conseguiu pôr a tarefa na fila. Rode a operação de novo.",
)


def _agora() -> datetime:
    return datetime.now(UTC)


class ArmazemTarefas:
    """Um JSON por tarefa em `<pasta>/<id>.json`. Ao abrir, a tarefa que ficou ativa vira falha."""

    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.marcar_interrompidas()

    def gravar(self, t: Tarefa) -> None:
        destino = self.pasta / f"{t.id}.json"
        temporario = destino.with_suffix(".tmp")
        temporario.write_text(t.model_dump_json(indent=2), encoding="utf-8", newline="\n")
        os.replace(temporario, destino)

    def ler(self, tarefa_id: str) -> Tarefa:
        """`KeyError` se a tarefa não existe. O id vem da URL: só 32 dígitos hexadecimais viram caminho."""
        if not _ID.fullmatch(tarefa_id):
            raise KeyError(tarefa_id)
        arquivo = self.pasta / f"{tarefa_id}.json"
        if not arquivo.is_file():
            raise KeyError(tarefa_id)
        return Tarefa.model_validate_json(arquivo.read_bytes())

    def listar(self) -> list[Tarefa]:
        """Todas as tarefas, das mais antigas às mais novas. Um arquivo ilegível vai ao log e fica de fora."""
        tarefas = []
        for arquivo in self.pasta.glob("*.json"):
            try:
                tarefas.append(Tarefa.model_validate_json(arquivo.read_bytes()))
            except (OSError, ValidationError):
                log.warning("tarefa ilegível ignorada: %s", arquivo, exc_info=True)
        return sorted(tarefas, key=lambda t: t.criada_em)

    def marcar_interrompidas(self) -> list[Tarefa]:
        """Nenhuma thread sobrevive ao reinício: toda tarefa ainda ativa no disco passa a falha."""
        interrompidas = [aplicar(t, Falhou(INTERROMPIDA), _agora(), {}) for t in self.listar() if t.ativa]
        for t in interrompidas:
            self.gravar(t)
            log.warning("tarefa %s (%s) interrompida pelo reinício", t.id, t.tipo)
        return interrompidas


# ---------- executor ----------


class TarefaEmAndamento(Exception):
    """Já há uma tarefa ativa no projeto. `tarefa` é ela."""

    def __init__(self, tarefa: Tarefa):
        self.tarefa = tarefa
        hora = (tarefa.iniciada_em or tarefa.criada_em).astimezone(UTC).strftime("%H:%M")
        super().__init__(
            f"Já há uma tarefa em andamento neste projeto: “{tarefa.titulo}”, iniciada por {tarefa.usuario} "
            f"às {hora} UTC. Aguarde terminar; a página avisa quando acabar."
        )


@dataclass(frozen=True)
class Resultado:
    """O que o trabalho devolve ao terminar: a mensagem da tela, um link opcional e dados para a página."""

    mensagem: str
    link: str | None = None
    dados: dict[str, object] = field(default_factory=dict)


Trabalho = Callable[[], Resultado]


FALHA_SEM_DESCRICAO = FalhaTarefa(
    status=500, titulo="Erro inesperado", detalhe="A falha não pôde ser descrita; veja o log do servidor."
)


def _descrita(descrever: Callable[[BaseException], FalhaTarefa], e: BaseException) -> FalhaTarefa:
    try:
        return descrever(e)
    except BaseException:
        log.exception("a descrição da falha também falhou")
        return FALHA_SEM_DESCRICAO


class _Trabalhadores:
    def __init__(self, nome: str, quantos: int, trabalhar: Callable[[queue.Queue], None]):
        self._nomes = [f"{nome}-{i}" for i in range(quantos)]
        self._trabalhar = trabalhar
        self._trava = threading.Lock()
        self._fila: queue.Queue | None = None
        self._encerrada = False
        self.threads: list[threading.Thread] = []

    def iniciar(self) -> None:
        with self._trava:
            self._encerrada = False
            self._ligar()

    def _ligar(self) -> queue.Queue:
        if self._fila is None:
            fila: queue.Queue = queue.Queue()
            threads: list[threading.Thread] = []
            try:
                for nome in self._nomes:
                    threads.append(self._comecar(nome, fila))
            except BaseException:
                for _ in self._nomes:
                    fila.put(None)
                raise
            self._fila, self.threads = fila, threads
        return self._fila

    def _comecar(self, nome: str, fila: queue.Queue) -> threading.Thread:
        thread = threading.Thread(target=self._trabalhar, args=(fila,), name=nome, daemon=True)
        thread.start()
        return thread

    def por(self, item: object) -> bool:
        with self._trava:
            if self._encerrada:
                return False
            self._ligar().put(item)
            return True

    def parar(self) -> list[threading.Thread]:
        with self._trava:
            fila, threads, self._fila, self._encerrada = self._fila, self.threads, None, True
        if fila is None:
            return []
        for _ in threads:
            fila.put(None)
        return threads


class Executor:
    """Fila e threads daemon: uma thread presa numa chamada ao LLM não segura a saída do processo.

    As leituras vêm da memória. Cada evento grava o JSON da tarefa; se a gravação falha, o estado em
    memória continua valendo e a falha vai ao log.
    """

    def __init__(
        self,
        armazem: ArmazemTarefas,
        *,
        trabalhadores: int = 2,
        relogio: Callable[[], datetime] = _agora,
        rotulos: Mapping[str, str] = {},
        descrever: Callable[[BaseException], FalhaTarefa],
    ):
        self._armazem = armazem
        self._relogio = relogio
        self._rotulos = dict(rotulos)
        self._descrever = descrever
        self._mudou = threading.Condition(threading.RLock())
        self._tarefas = {t.id: t for t in armazem.listar()}
        self._trabalhadores = _Trabalhadores("estudio-tarefas", trabalhadores, self._trabalhar)

    def iniciar(self) -> None:
        self._trabalhadores.iniciar()

    # ---------- consultas ----------

    def obter(self, tarefa_id: str) -> Tarefa:
        with self._mudou:
            tarefa = self._tarefas.get(tarefa_id)
        return tarefa if tarefa is not None else self._armazem.ler(tarefa_id)

    def ativa(self, projeto_id: str) -> Tarefa | None:
        with self._mudou:
            return next((t for t in self._tarefas.values() if t.projeto_id == projeto_id and t.ativa), None)

    def ativas_de(self, usuario: str) -> list[Tarefa]:
        with self._mudou:
            ativas = [t for t in self._tarefas.values() if t.usuario == usuario and t.ativa]
        return sorted(ativas, key=lambda t: t.criada_em)

    def recentes_de(self, usuario: str, limite: int = 10) -> list[Tarefa]:
        with self._mudou:
            dele = [t for t in self._tarefas.values() if t.usuario == usuario]
        return sorted(dele, key=lambda t: t.criada_em, reverse=True)[:limite]

    def aguardar(self, tarefa_id: str, timeout: float) -> Tarefa:
        """Espera a tarefa terminar. `TimeoutError` se ela segue ativa depois de `timeout` segundos."""
        with self._mudou:
            if not self._mudou.wait_for(lambda: not self.obter(tarefa_id).ativa, timeout):
                raise TimeoutError(f"tarefa {tarefa_id} ainda ativa depois de {timeout} s")
            return self.obter(tarefa_id)

    # ---------- comandos ----------

    def submeter(
        self,
        *,
        tipo: str,
        titulo: str,
        usuario: str,
        projeto_id: str | None,
        entrevista_id: str | None,
        etapas: Sequence[tuple[str, str]],
        trabalho: Trabalho,
        cancelavel: bool = True,
    ) -> Tarefa:
        """Põe o trabalho na fila. Com `projeto_id`, `TarefaEmAndamento` se o projeto já tem tarefa ativa.
        Entre `encerrar` e `iniciar`, a tarefa nasce falha com `NAO_INICIADA`."""
        tarefa = Tarefa(
            id=secrets.token_hex(16),
            tipo=tipo,
            titulo=titulo,
            usuario=usuario,
            projeto_id=projeto_id,
            entrevista_id=entrevista_id,
            etapas=[Etapa(chave=chave, rotulo=rotulo) for chave, rotulo in etapas],
            criada_em=self._relogio(),
            cancelavel=cancelavel,
        )
        with self._mudou:
            if projeto_id is not None and (outra := self.ativa(projeto_id)) is not None:
                raise TarefaEmAndamento(outra)
            self._guardar(tarefa)
            try:
                aceita = self._trabalhadores.por((tarefa.id, trabalho))
            except BaseException:
                self._aplicar(tarefa.id, Falhou(NAO_ENFILEIRADA))
                raise
            if not aceita:
                return self._aplicar(tarefa.id, Falhou(NAO_INICIADA))
        return tarefa

    def cancelar(self, tarefa_id: str, usuario_login: str, admin: bool) -> Tarefa:
        """Na fila, cancela na hora. Rodando, pede o cancelamento, que vale na próxima etapa."""
        with self._mudou:
            t = self.obter(tarefa_id)
            if t.usuario != usuario_login and not admin:
                raise PermissionError(
                    f"Só quem iniciou a tarefa ({t.usuario}) ou um administrador pode cancelá-la."
                )
            evento = Cancelou() if t.estado is EstadoTarefa.NA_FILA else PediuCancelamento()
            return self._guardar(aplicar(t, evento, self._relogio(), self._rotulos))

    def encerrar(self, timeout: float = 5.0) -> None:
        with self._mudou:
            for t in [t for t in self._tarefas.values() if t.estado is EstadoTarefa.NA_FILA]:
                self._aplicar(t.id, Falhou(NAO_INICIADA))
            parando = self._trabalhadores.parar()
        for thread in parando:
            thread.join(timeout)

    # ---------- threads ----------

    def _guardar(self, t: Tarefa) -> Tarefa:
        with self._mudou:
            self._tarefas[t.id] = t
            self._mudou.notify_all()
            try:
                self._armazem.gravar(t)
            except (OSError, ValueError):  # disco cheio ou `Resultado.dados` que não vira JSON
                log.exception("tarefa %s: estado %s não foi gravado no disco", t.id, t.estado.value)
        return t

    def _aplicar(self, tarefa_id: str, evento: Evento) -> Tarefa:
        with self._mudou:
            return self._guardar(aplicar(self._tarefas[tarefa_id], evento, self._relogio(), self._rotulos))

    def _iniciar(self, tarefa_id: str) -> bool:
        """Falso se a tarefa foi cancelada enquanto esperava na fila."""
        with self._mudou:
            if self._tarefas[tarefa_id].estado is not EstadoTarefa.NA_FILA:
                return False
            self._aplicar(tarefa_id, Iniciou())
            return True

    def _trabalhar(self, fila: queue.Queue) -> None:
        while (item := fila.get()) is not None:
            tarefa_id, trabalho = item
            try:
                if self._iniciar(tarefa_id):
                    self._aplicar(tarefa_id, self._executar(tarefa_id, trabalho))
            except BaseException:
                log.exception("tarefa %s: falha fora do trabalho", tarefa_id)
                self._falhar_se_ativa(tarefa_id)

    def _falhar_se_ativa(self, tarefa_id: str) -> None:
        try:
            with self._mudou:
                if self._tarefas[tarefa_id].estado not in TERMINAIS:
                    self._aplicar(tarefa_id, Falhou(FALHA_SEM_DESCRICAO))
        except BaseException:
            log.exception("tarefa %s: a falha também não pôde ser gravada", tarefa_id)

    def _executar(self, tarefa_id: str, trabalho: Trabalho) -> Evento:
        def ouvir(etapa: str) -> None:
            with self._mudou:
                if self._tarefas[tarefa_id].cancelamento_pedido:
                    raise progresso.Cancelada(etapa)
                self._aplicar(tarefa_id, EtapaIniciou(etapa))

        try:
            with progresso.ouvindo(ouvir):
                r = trabalho()
            return Concluiu(r.mensagem, r.link, r.dados)
        except progresso.Cancelada as e:
            if self._tarefas[tarefa_id].cancelamento_pedido:
                log.info("tarefa %s cancelada", tarefa_id)
                return Cancelou()
            log.exception("tarefa %s parou sem pedido de cancelamento", tarefa_id)
            return Falhou(_descrita(self._descrever, e))
        except BaseException as e:
            log.exception("tarefa %s falhou", tarefa_id)
            return Falhou(_descrita(self._descrever, e))


class SituacaoTurno(StrEnum):
    NA_FILA = "na_fila"
    RODANDO = "rodando"
    CONCLUIDO = "concluido"
    FALHOU = "falhou"


class PedidoTurno(StrEnum):
    RESPOSTA = "resposta"
    ILUSTRACAO = "ilustracao"


@dataclass(frozen=True)
class UltimoTurno:
    situacao: SituacaoTurno
    pedido: PedidoTurno
    versao: str
    falha: FalhaTarefa | None = None

    @property
    def ativo(self) -> bool:
        return self.situacao in (SituacaoTurno.NA_FILA, SituacaoTurno.RODANDO)


class FilaTurnos:
    def __init__(self, *, trabalhadores: int = 2, descrever: Callable[[BaseException], FalhaTarefa]):
        self._descrever = descrever
        self._mudou = threading.Condition()
        self._estados: dict[str, UltimoTurno] = {}
        self._pendentes: dict[str, Callable[[], object]] = {}
        self._trabalhadores = _Trabalhadores("estudio-turnos", trabalhadores, self._trabalhar)

    def iniciar(self) -> None:
        self._trabalhadores.iniciar()

    def estado(self, chave: str) -> UltimoTurno | None:
        with self._mudou:
            return self._estados.get(chave)

    def submeter(
        self, chave: str, trabalho: Callable[[], object], *, pedido: PedidoTurno, versao: str
    ) -> bool:
        with self._mudou:
            atual = self._estados.get(chave)
            if atual is not None and atual.ativo:
                return False
            estado = UltimoTurno(SituacaoTurno.NA_FILA, pedido, versao)
            if self._trabalhadores.por(chave):
                self._pendentes[chave] = trabalho
            else:
                estado = replace(estado, situacao=SituacaoTurno.FALHOU, falha=NAO_INICIADA)
            self._mudar(chave, estado)
        return True

    def limpar(self, chave: str) -> None:
        with self._mudou:
            if (atual := self._estados.get(chave)) is not None and not atual.ativo:
                del self._estados[chave]

    def aguardar(self, chave: str, timeout: float) -> UltimoTurno | None:
        with self._mudou:
            if not self._mudou.wait_for(lambda: not (e := self._estados.get(chave)) or not e.ativo, timeout):
                raise TimeoutError(f"turno de {chave} ainda ativo depois de {timeout} s")
            return self._estados.get(chave)

    def encerrar(self, timeout: float = 5.0) -> None:
        with self._mudou:
            for chave in self._pendentes:
                del self._estados[chave]
            self._pendentes.clear()
            self._mudou.notify_all()
            parando = self._trabalhadores.parar()
        for thread in parando:
            thread.join(timeout)

    def _mudar(self, chave: str, estado: UltimoTurno) -> None:
        with self._mudou:
            self._estados[chave] = estado
            self._mudou.notify_all()

    def _trabalhar(self, fila: queue.Queue) -> None:
        while (chave := fila.get()) is not None:
            try:
                self._rodar(chave)
            except BaseException:
                log.exception("turno de %s: falha fora do trabalho", chave)
                with self._mudou:
                    if (atual := self._estados.get(chave)) is not None and atual.ativo:
                        self._mudar(
                            chave, replace(atual, situacao=SituacaoTurno.FALHOU, falha=FALHA_SEM_DESCRICAO)
                        )

    def _rodar(self, chave: str) -> None:
        with self._mudou:
            trabalho = self._pendentes.pop(chave, None)
            if trabalho is None:
                return
            estado = replace(self._estados[chave], situacao=SituacaoTurno.RODANDO)
            self._mudar(chave, estado)
        try:
            trabalho()
        except BaseException as e:
            log.exception("turno de %s falhou", chave)
            self._mudar(
                chave, replace(estado, situacao=SituacaoTurno.FALHOU, falha=_descrita(self._descrever, e))
            )
        else:
            self._mudar(chave, replace(estado, situacao=SituacaoTurno.CONCLUIDO))
