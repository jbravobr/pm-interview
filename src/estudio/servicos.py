"""Casos de uso do Estúdio de Requisitos, chamados pela camada web.

Cada caso de uso aplica `estudio.domain.states` com os papéis do usuário e grava no workspace em um
único commit. As dependências externas (LLM, renderização de diagramas, fontes de conhecimento,
rastreador e wiki) chegam por injeção.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from estudio.config import ConfiguracaoStore
from estudio.connectors import (
    Conectores,
    ConfiguracaoConectores,
    FonteConhecimento,
    ResultadoBusca,
    montar_conectores,
)
from estudio.domain.models import (
    Entrevista,
    Entrevistado,
    Papel,
    Pergunta,
    Projeto,
    Requisito,
    Segmento,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    Transcricao,
    UsoLLM,
    Usuario,
)
from estudio.domain.states import ENTREVISTA, REQUISITO, TransicaoInvalida
from estudio.llm import LLM, ConfiguracaoLLM, ErroLLM, ErroProvedor, RespostaLLM, criar_llm
from estudio.pipeline.analisar import Analise, Diagrama, Numerador, Renderizador, consolidar, executar_tarefas
from estudio.pipeline.ingest import LIMITE_BYTES, ler
from estudio.pipeline.questionamento import (
    Rodada,
    fronteira,
    incorporar,
    nova_rodada,
    pode_confirmar,
    questionario_md,
    resolver_fatos,
    responder,
)
from estudio.pipeline.redact import Redator, RedatorRegexBR, redigir_segmentos
from estudio.prompts import TAREFAS, carregar
from estudio.store.auditoria import (
    ACAO_LLM,
    ACAO_RESOLVER_FONTE,
    ACAO_RESPONDER,
    LogAuditoria,
    RespostaAuditada,
    log_do_projeto,
    log_global,
    perguntas_e_respostas,
)
from estudio.store.custos import Custos, ResumoCusto
from estudio.store.workspace import SLUG, NaoEncontrado, Workspace

A, N, P = Papel.ANALISTA, Papel.AREA_NEGOCIO, Papel.APROVADOR
EVENTO_PUBLICAR = "publicar"  # no requisito, só por `publicar`: sem ele o item não chega ao rastreador


class AcessoNegado(PermissionError):
    pass


class ConfirmacaoBloqueada(Exception):
    pass


@dataclass(frozen=True)
class Arquivo:
    nome: str
    conteudo: bytes


@dataclass(frozen=True)
class Publicacao:
    requisitos: list[str]
    itens: list[str]
    paginas: list[str]
    push: bool


CRIAR = frozenset({A})  # projeto e entrevista
RESPONDER = frozenset({A, N})  # perguntas da rodada


def permitido(usuario: Usuario, permitidos: frozenset[Papel]) -> bool:
    return bool(usuario.papeis & (permitidos | {Papel.ADMIN}))


def _exigir(usuario: Usuario, permitidos: frozenset[Papel]) -> None:
    if not permitido(usuario, permitidos):
        raise AcessoNegado(f"{usuario.login} não tem nenhum dos papéis {sorted(permitidos)}")


def slug(nome: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:63].rstrip("-")


def _agora() -> datetime:
    return datetime.now(UTC)


def substituidos_na_reanalise(
    entrevista: Entrevista, requisitos: Sequence[Requisito], diagramas: Sequence[Diagrama]
) -> tuple[set[str], set[str]]:
    """O que a nova análise da entrevista substitui, em vez de duplicar.

    Requisitos em rascunho cujas fontes são todas transcrições desta entrevista e diagramas cujos
    requisitos vinculados estão todos entre eles. Os demais estados ficam intactos.
    """
    transcricoes = set(entrevista.transcricoes)
    req = {
        r.id
        for r in requisitos
        if r.status is StatusRequisito.RASCUNHO
        and r.fontes
        and all(f.transcricao_id in transcricoes for f in r.fontes)
    }
    diag = {d.id for d in diagramas if d.requisitos and set(d.requisitos) <= req}
    return req, diag


def _sem_front_matter(texto: str) -> str:
    return texto.split("\n---\n", 1)[1].lstrip() if texto.startswith("---\n") else texto


@dataclass(frozen=True)
class FonteRedigida:
    """O que vem dos conectores passa pelo redator antes de chegar ao prompt, ao workspace e ao log."""

    fonte: FonteConhecimento
    redator: Redator

    @property
    def nome(self) -> str:
        return self.fonte.nome

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        def redigir(texto: str) -> str:
            return self.redator.redigir(texto).texto if texto else texto

        return [
            ResultadoBusca(r.fonte, redigir(r.titulo), redigir(r.trecho), redigir(r.url), redigir(r.ref))
            for r in self.fonte.buscar(consulta, limite)
        ]


class LLMAuditado:
    """Repassa ao LLM e entrega o uso de cada chamada, com sucesso ou falha, a quem registra."""

    def __init__(self, llm: LLM, registrar: Callable[[UsoLLM, dict[str, object]], None]):
        self.info = llm.info
        self._llm = llm
        self._registrar = registrar

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        inicio = time.monotonic()
        try:
            resposta = self._llm.gerar_json(tarefa, sistema, usuario, schema)
        except ErroLLM as e:
            uso = e.uso or UsoLLM(
                provedor=self.info.provedor,
                modelo=self.info.modelo,
                tarefa=tarefa,
                prompt_versao="",
                duracao_ms=int((time.monotonic() - inicio) * 1000),
            )
            detalhes: dict[str, object] = {"tarefa": tarefa, "sucesso": False, "erro": type(e).__name__}
            if isinstance(e, ErroProvedor) and e.status is not None:
                detalhes["status"] = e.status
            self._registrar(uso.model_copy(update={"sucesso": False}), detalhes)
            raise
        self._registrar(resposta.uso, {"tarefa": tarefa, "sucesso": True})
        return resposta


def _dados_pergunta(p: Pergunta) -> dict[str, object]:
    respondida_em = p.respondida_em.isoformat() if p.respondida_em else None
    return {
        "rodada": p.rodada,
        "titulo": p.titulo,
        "corpo": p.corpo,
        "natureza": p.natureza.value,
        "respondida_em": respondida_em,
    }


def _por_fonte(antes: Sequence[Pergunta], depois: Sequence[Pergunta]) -> list[Pergunta]:
    """Perguntas que a busca nas fontes acabou de resolver."""
    resolvidas = {p.id for p in antes if p.status is StatusPergunta.RESOLVIDA_POR_FONTE}
    return [p for p in depois if p.status is StatusPergunta.RESOLVIDA_POR_FONTE and p.id not in resolvidas]


@dataclass
class Estudio:
    raiz: Path
    llm: LLM
    renderizar: Renderizador
    conectores: Conectores
    redator: Redator = field(default_factory=RedatorRegexBR)
    relogio: Callable[[], datetime] = field(default_factory=lambda: _agora)
    limite_upload: int = LIMITE_BYTES
    configuracao: ConfiguracaoStore | None = None

    @classmethod
    def configurado(
        cls,
        raiz: Path,
        renderizar: Renderizador,
        *,
        llm: ConfiguracaoLLM | None = None,
        conectores: ConfiguracaoConectores | None = None,
    ) -> Estudio:
        """Monta LLM, fontes, rastreador e wiki pela configuração em `<raiz>/config/conexoes.json`.

        As variáveis `ESTUDIO_*` vencem o arquivo. Uma configuração passada aqui vence as duas.
        """
        store = ConfiguracaoStore(raiz)
        return cls(
            raiz,
            criar_llm(llm, store.tabela_precos()) if llm else store.montar_llm(),
            renderizar,
            montar_conectores(conectores) if conectores else store.montar_conectores(),
            configuracao=store,
        )

    def recarregar_configuracao(self) -> None:
        """Remonta LLM e conectores depois de uma mudança na configuração. Chamadas em curso seguem com os antigos."""
        if self.configuracao is not None:
            self.llm = self.configuracao.montar_llm()
            self.conectores = self.configuracao.montar_conectores()

    # ---------- auditoria e custo ----------

    def auditoria(self, projeto_id: str) -> LogAuditoria:
        return log_do_projeto(self.workspace(projeto_id), self.relogio)

    def auditoria_global(self) -> LogAuditoria:
        """Login, logout, mudança de configuração e teste de conexão."""
        return log_global(self.raiz, self.relogio)

    def _custos(self, projeto_id: str) -> Custos:
        taxa = self.configuracao.taxa_usd_brl() if self.configuracao is not None else None
        return Custos(self.auditoria(projeto_id), taxa)

    def custo_entrevista(self, projeto_id: str, entrevista_id: str) -> ResumoCusto:
        self.workspace(projeto_id).ler_entrevista(entrevista_id)
        return self._custos(projeto_id).resumo_entrevista(entrevista_id)

    def custo_projeto(self, projeto_id: str) -> ResumoCusto:
        return self._custos(projeto_id).resumo_projeto()

    def perguntas_e_respostas(self, projeto_id: str, entrevista_id: str) -> list[RespostaAuditada]:
        """Perguntas e respostas da entrevista reconstruídas só pelo log de auditoria."""
        eventos = self.auditoria(projeto_id).consultar(entrevista_id=entrevista_id)
        return perguntas_e_respostas(eventos, entrevista_id)

    def _registrar(
        self,
        ws: Workspace,
        usuario: Usuario,
        acao: str,
        *,
        entrevista_id: str | None = None,
        alvo: str | None = None,
        detalhes: dict[str, object] | None = None,
    ) -> None:
        log_do_projeto(ws, self.relogio).registrar(
            usuario.login, acao, projeto=ws.slug, entrevista_id=entrevista_id, alvo=alvo, detalhes=detalhes
        )

    def _fontes(self) -> list[FonteConhecimento]:
        return [FonteRedigida(f, self.redator) for f in self.conectores.fontes]

    def _llm_auditado(self, usuario: Usuario, ws: Workspace, entrevista_id: str) -> LLM:
        log = log_do_projeto(ws, self.relogio)

        def registrar(uso: UsoLLM, detalhes: dict[str, object]) -> None:
            versao = carregar(uso.tarefa).versao if uso.tarefa in TAREFAS else ""
            log.registrar(
                usuario.login,
                ACAO_LLM,
                projeto=ws.slug,
                entrevista_id=entrevista_id,
                alvo=uso.tarefa,
                detalhes=detalhes,
                uso_llm=uso.model_copy(update={"prompt_versao": versao}),
            )

        return LLMAuditado(self.llm, registrar)

    def _registrar_resolvidas(
        self,
        w: Workspace,
        usuario: Usuario,
        entrevista_id: str,
        antes: Sequence[Pergunta],
        depois: Sequence[Pergunta],
    ) -> None:
        for p in _por_fonte(antes, depois):
            self._registrar(
                w,
                usuario,
                ACAO_RESOLVER_FONTE,
                entrevista_id=entrevista_id,
                alvo=p.id,
                detalhes={
                    **_dados_pergunta(p),
                    "resposta": p.resposta,
                    "evidencia": p.evidencia,
                    "respondida_por": p.respondida_por,
                },
            )

    def _registrar_rodada(self, w: Workspace, usuario: Usuario, entrevista_id: str, rodada: Rodada) -> None:
        if rodada.perguntas:
            self._registrar(
                w,
                usuario,
                "questionamento.rodada",
                entrevista_id=entrevista_id,
                detalhes={"numero": rodada.numero, "perguntas": [p.id for p in rodada.perguntas]},
            )

    def listar_projetos(self) -> list[Projeto]:
        raiz = self.raiz / "workspaces"
        nomes = sorted(p.name for p in raiz.iterdir() if (p / ".git").is_dir()) if raiz.is_dir() else []
        return [Workspace(raiz, n).ler_projeto() for n in nomes if SLUG.match(n)]

    def workspace(self, projeto_id: str) -> Workspace:
        ws = Workspace(self.raiz / "workspaces", projeto_id)
        if not ws.existe():
            raise NaoEncontrado(f"projeto inexistente: {projeto_id}")
        return ws

    # ---------- projeto e entrevista ----------

    def criar_projeto(
        self, usuario: Usuario, *, nome: str, descricao: str, segmento: Segmento, produtos: list[str]
    ) -> Projeto:
        _exigir(usuario, CRIAR)
        projeto = Projeto(
            id=slug(nome),
            nome=nome,
            descricao=descricao,
            segmento=segmento,
            produtos=produtos,
            criado_por=usuario.login,
            criado_em=self.relogio(),
        )
        ws = Workspace(self.raiz / "workspaces", projeto.id)
        ws.criar(projeto, usuario)
        self._registrar(
            ws,
            usuario,
            "projeto.criar",
            alvo=projeto.id,
            detalhes={"nome": nome, "segmento": projeto.segmento.value, "produtos": produtos},
        )
        return projeto

    def criar_entrevista(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        titulo: str,
        area: str,
        entrevistados: Sequence[str | Entrevistado],
        produto: str,
        segmento: Segmento,
        data: str,
    ) -> Entrevista:
        _exigir(usuario, CRIAR)
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = Entrevista(
                id=ws.proximo_id("ENT"),
                titulo=titulo,
                area=area,
                entrevistados=list(entrevistados),
                criada_por=usuario.login,
                criada_em=self.relogio(),
                produto=produto,
                segmento=segmento,
                data=data,
                status=StatusEntrevista.CRIADA,
                transcricoes=[],
            )
            with ws.transacao(usuario, f"entrevista({entrevista.id}): cria '{titulo}' com {area}") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.criar",
                    entrevista_id=entrevista.id,
                    alvo=entrevista.id,
                    detalhes={
                        "titulo": titulo,
                        "area": area,
                        "produto": produto,
                        "segmento": entrevista.segmento.value,
                        "data": data,
                        "entrevistados": len(entrevista.entrevistados),
                    },
                )
        return entrevista

    # ---------- transcrições ----------

    def carregar_transcricoes(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, arquivos: Sequence[Arquivo]
    ) -> list[Transcricao]:
        """Valida, normaliza e redige PII antes de gravar. O original fica em `raw/`, fora do Git."""
        if not arquivos:
            raise ValueError("nenhum arquivo enviado")
        ws = self.workspace(projeto_id)
        ENTREVISTA.disparar(ws.ler_entrevista(entrevista_id).status, "carregar_transcricao", usuario.papeis)
        lidos = [(a, ler(a.nome, a.conteudo, self.limite_upload)) for a in arquivos]
        with ws.exclusivo():
            numerar = Numerador(ws.proximo_id)
            transcricoes = []
            for arquivo, lido in lidos:
                segmentos, remocoes = redigir_segmentos(lido.segmentos, self.redator)
                nome = self.redator.redigir(re.split(r"[\\/]", arquivo.nome)[-1])
                transcricoes.append(
                    Transcricao(
                        id=numerar("TRN"),
                        entrevista_id=entrevista_id,
                        nome_arquivo=nome.texto,
                        formato=lido.formato,
                        segmentos=segmentos,
                        pii_removidas=sum((remocoes + nome.remocoes).values()),
                        carregada_por=usuario.login,
                        carregada_em=self.relogio(),
                    )
                )
            total = sum(t.pii_removidas for t in transcricoes)
            mensagem = f"transcricoes({entrevista_id}): carrega {', '.join(t.id for t in transcricoes)} ({total} PII removidas)"
            with ws.transacao(usuario, mensagem) as w:
                entrevista = w.ler_entrevista(entrevista_id)
                novo = ENTREVISTA.disparar(entrevista.status, "carregar_transcricao", usuario.papeis)
                for t, (arquivo, _) in zip(transcricoes, lidos, strict=True):
                    w.salvar_transcricao(t)
                    self._registrar(
                        w,
                        usuario,
                        "transcricao.carregar",
                        entrevista_id=entrevista_id,
                        alvo=t.id,
                        detalhes={
                            "arquivo": t.nome_arquivo,
                            "formato": t.formato,
                            "bytes": len(arquivo.conteudo),
                            "segmentos": len(t.segmentos),
                            "pii_removidas": t.pii_removidas,
                        },
                    )
                ids = [*entrevista.transcricoes, *(t.id for t in transcricoes)]
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo, "transcricoes": ids}))
        for t, (arquivo, _) in zip(transcricoes, lidos, strict=True):
            destino = self.raiz / "raw" / projeto_id / entrevista_id / f"{t.id}.{t.formato}"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(arquivo.conteudo)
        return transcricoes

    # ---------- análise ----------

    def analisar_entrevista(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Analise:
        ws = self.workspace(projeto_id)
        entrevista = ws.ler_entrevista(entrevista_id)
        ENTREVISTA.disparar(entrevista.status, "analisar", usuario.papeis)
        bruto = executar_tarefas(
            entrevista,
            ws.listar_transcricoes(entrevista_id),
            self._llm_auditado(usuario, ws, entrevista_id),
            decisoes_validas=frozenset(d.id for d in ws.listar_decisoes()),
        )
        with ws.exclusivo():
            existentes = ws.listar_requisitos()
            velhos_req, velhos_diag = substituidos_na_reanalise(entrevista, existentes, ws.listar_diagramas())
            analise = consolidar(
                bruto,
                proximo_id=ws.proximo_id,
                renderizar=self.renderizar,
                existentes=[q for q in existentes if q.id not in velhos_req],
            )
            r = analise.resultado
            diagramas: list[Diagrama] = [*r.processos, *r.sequencias, *r.workflows, *r.jornadas]
            mensagem = (
                f"analisar({entrevista_id}): {len(r.requisitos)} requisitos, {len(diagramas)} diagramas, "
                f"{len(r.perguntas)} perguntas, {len(bruto.descartes)} descartes ({self.llm.info.provedor}/"
                f"{self.llm.info.modelo})"
            )
            if velhos_req or velhos_diag:
                mensagem += f"; substitui {', '.join(sorted(velhos_req | velhos_diag))}"
            with ws.transacao(usuario, mensagem) as w:
                entrevista = w.ler_entrevista(entrevista_id)
                novo = ENTREVISTA.disparar(entrevista.status, "analisar", usuario.papeis)
                for velho in velhos_req:
                    w.remover_requisito(velho)
                for velho in velhos_diag:
                    w.remover_diagrama(velho)
                for anterior in w.listar_perguntas(entrevista_id):
                    if (
                        anterior.status is StatusPergunta.ABERTA
                    ):  # reanálise: a nova árvore substitui a antiga
                        w.salvar_pergunta(anterior.model_copy(update={"status": StatusPergunta.DESCARTADA}))
                for requisito in r.requisitos:
                    w.salvar_requisito(requisito)
                for d in diagramas:
                    w.salvar_diagrama(d, analise.artefatos[d.id])
                for p in r.perguntas:
                    w.salvar_pergunta(p)
                w.atualizar_glossario(r.glossario)
                w.salvar_analise(entrevista_id, analise.relatorio_md)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                self._registrar(
                    w,
                    usuario,
                    "entrevista.analisar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "provedor": self.llm.info.provedor,
                        "modelo": self.llm.info.modelo,
                        "requisitos": dict(Counter(q.id.split("-")[0] for q in r.requisitos)),
                        "rnf_por_categoria": dict(
                            Counter(
                                q.categoria_rnf.value for q in r.requisitos if q.categoria_rnf is not None
                            )
                        ),
                        "diagramas": {
                            "processos": len(r.processos),
                            "sequencias": len(r.sequencias),
                            "workflows": len(r.workflows),
                            "jornadas": len(r.jornadas),
                        },
                        "perguntas": len(r.perguntas),
                        "glossario": len(r.glossario),
                        "descartes": len(bruto.descartes),
                        "correcoes_de_fonte": len(bruto.correcoes),
                        "falhas_de_tarefa": [f.tarefa for f in bruto.falhas],
                        "substituidos": sorted(velhos_req | velhos_diag),
                    },
                )
        return analise

    # ---------- questionamento ----------

    def _salvar_rodada(self, w: Workspace, entrevista: Entrevista, rodada: Rodada, usuario: Usuario) -> None:
        if rodada.perguntas:
            md = questionario_md(rodada, entrevista, de=usuario.nome, para=entrevista.area)
            w.salvar_questionario(entrevista.id, rodada.numero, md)

    def iniciar_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Rodada:
        ws = self.workspace(projeto_id)
        ENTREVISTA.disparar(ws.ler_entrevista(entrevista_id).status, "iniciar_questionamento", usuario.papeis)
        antes = ws.listar_perguntas(entrevista_id)
        perguntas = resolver_fatos(
            antes,
            self._fontes(),
            self._llm_auditado(usuario, ws, entrevista_id),
            agora=self.relogio(),
        )
        rodada, perguntas = nova_rodada(perguntas)
        por_fonte = sum(p.status is StatusPergunta.RESOLVIDA_POR_FONTE for p in perguntas)
        mensagem = (
            f"questionar({entrevista_id}): rodada {rodada.numero} com {len(rodada.perguntas)} perguntas, "
            f"{por_fonte} fatos resolvidos por fonte"
        )
        with ws.transacao(usuario, mensagem) as w:
            entrevista = w.ler_entrevista(entrevista_id)
            novo = ENTREVISTA.disparar(entrevista.status, "iniciar_questionamento", usuario.papeis)
            entrevista = entrevista.model_copy(update={"status": novo})
            for p in perguntas:
                w.salvar_pergunta(p)
            self._salvar_rodada(w, entrevista, rodada, usuario)
            w.salvar_entrevista(entrevista)
            self._registrar(
                w,
                usuario,
                "questionamento.iniciar",
                entrevista_id=entrevista_id,
                alvo=entrevista_id,
                detalhes={
                    "rodada": rodada.numero,
                    "perguntas": len(rodada.perguntas),
                    "fatos_resolvidos": por_fonte,
                },
            )
            self._registrar_resolvidas(w, usuario, entrevista_id, antes, perguntas)
            self._registrar_rodada(w, usuario, entrevista_id, rodada)
        return rodada

    def responder_perguntas(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, respostas: Mapping[str, str]
    ) -> Rodada | None:
        """Responde perguntas da fronteira. Fechada a rodada atual, abre a próxima (ou None, se não houver)."""
        _exigir(usuario, RESPONDER)
        if not respostas:
            raise ValueError("nenhuma resposta enviada")
        # Texto livre do usuário: redigido uma vez, aqui, antes de virar pergunta, decisão, evento ou prompt.
        respostas = {pid: self.redator.redigir(texto).texto for pid, texto in respostas.items()}
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            if entrevista.status is not StatusEntrevista.EM_QUESTIONAMENTO:
                raise TransicaoInvalida(
                    f"{entrevista_id} não está em questionamento ({entrevista.status.value})"
                )
            perguntas = {p.id: p for p in ws.listar_perguntas(entrevista_id)}
            llm = self._llm_auditado(usuario, ws, entrevista_id)
            fora = sorted(set(respostas) - {p.id for p in fronteira(list(perguntas.values()))})
            if fora:
                raise ValueError(f"perguntas fora da fronteira ou inexistentes: {fora}")

            numerar = Numerador(ws.proximo_id)
            decisoes = []
            itens: dict[str, Requisito | Diagrama] = {}
            termos = []
            for pid, texto in respostas.items():
                pergunta, decisao = responder(
                    perguntas[pid], texto, usuario, decisao_id=numerar("DEC"), agora=self.relogio()
                )
                perguntas[pid] = pergunta
                decisoes.append(decisao)
                afetados = [itens.get(i) or self._ler_item(ws, i) for i in pergunta.afeta]
                inc = incorporar(decisao, [i for i in afetados if i is not None], llm)
                itens.update({i.id: i for i in [*inc.requisitos, *inc.diagramas]})
                termos += inc.glossario

            lista = antes = list(perguntas.values())
            rodada_atual = max((p.rodada or 0) for p in lista)
            nova: Rodada | None = None
            if not any(p.status is StatusPergunta.ABERTA and p.rodada == rodada_atual for p in lista):
                lista = resolver_fatos(lista, self._fontes(), llm, agora=self.relogio())
                proxima, lista = nova_rodada(lista)
                nova = proxima if proxima.perguntas else None

            mensagem = (
                f"responder({entrevista_id}): {', '.join(respostas)} -> {', '.join(d.id for d in decisoes)}"
                + (f"; abre rodada {nova.numero}" if nova else "")
            )
            with ws.transacao(usuario, mensagem) as w:
                for d in decisoes:
                    w.salvar_decisao(d)
                for p in lista:
                    w.salvar_pergunta(p)
                for item in itens.values():
                    if isinstance(item, Requisito):
                        w.salvar_requisito(item)
                    else:
                        w.salvar_diagrama(item, self.renderizar(item))
                w.atualizar_glossario(termos)
                if nova:
                    self._salvar_rodada(w, entrevista, nova, usuario)
                for d in decisoes:
                    p = perguntas[d.pergunta_id]
                    self._registrar(
                        w,
                        usuario,
                        ACAO_RESPONDER,
                        entrevista_id=entrevista_id,
                        alvo=p.id,
                        detalhes={
                            **_dados_pergunta(p),
                            "opcoes": p.opcoes,
                            "recomendacao": p.recomendacao,
                            "resposta_digitada": respostas[p.id],
                            "resposta": p.resposta,
                            "respondida_por": usuario.login,
                            "decisao_id": d.id,
                            "itens_alterados": sorted(i for i in itens if i in p.afeta),
                        },
                    )
                self._registrar_resolvidas(w, usuario, entrevista_id, antes, lista)
                if nova:
                    self._registrar_rodada(w, usuario, entrevista_id, nova)
        return nova

    @staticmethod
    def _ler_item(ws: Workspace, item_id: str) -> Requisito | Diagrama | None:
        try:
            return (
                ws.ler_diagrama(item_id)
                if item_id[:3] in ("PRC", "SEQ", "WFL", "JOR")
                else ws.ler_requisito(item_id)
            )
        except NaoEncontrado:
            return None

    def confirmar_entendimento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Entrevista:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = ENTREVISTA.disparar(entrevista.status, "confirmar_entendimento", usuario.papeis)
            perguntas = ws.listar_perguntas(entrevista_id)
            if not pode_confirmar(perguntas):
                abertas = [p.id for p in perguntas if p.status is StatusPergunta.ABERTA]
                raise ConfirmacaoBloqueada(f"{entrevista_id}: perguntas abertas {abertas}")
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"confirmar({entrevista_id}): entendimento confirmado") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w,
                    usuario,
                    "entrevista.confirmar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={"perguntas": len(perguntas)},
                )
        return entrevista

    def reabrir_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Entrevista:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = ENTREVISTA.disparar(entrevista.status, "reabrir", usuario.papeis)
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"reabrir({entrevista_id}): volta ao questionamento") as w:
                w.salvar_entrevista(entrevista)
                self._registrar(
                    w, usuario, "entrevista.reabrir", entrevista_id=entrevista_id, alvo=entrevista_id
                )
        return entrevista

    # ---------- aprovação e publicação ----------

    def transicionar_requisito(
        self, usuario: Usuario, projeto_id: str, requisito_id: str, evento: str
    ) -> Requisito:
        if evento == EVENTO_PUBLICAR:
            raise TransicaoInvalida("um requisito só é publicado pela publicação da entrevista")
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            r = ws.ler_requisito(requisito_id)
            anterior = r.status
            novo = REQUISITO.disparar(r.status, evento, usuario.papeis)
            r = r.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"requisito({requisito_id}): {evento} -> {novo.value}") as w:
                w.salvar_requisito(r)
                self._registrar(
                    w,
                    usuario,
                    "requisito.transicionar",
                    alvo=requisito_id,
                    detalhes={"evento": evento, "de": anterior.value, "para": novo.value},
                )
        return r

    def requisitos_da_entrevista(self, ws: Workspace, entrevista: Entrevista) -> list[Requisito]:
        """Requisitos com fonte numa transcrição da entrevista ou alterados por decisão dela."""
        perguntas: set[str] = {p.id for p in ws.listar_perguntas(entrevista.id)}
        decisoes = {d.id for d in ws.listar_decisoes() if d.pergunta_id in perguntas}
        transcricoes = set(entrevista.transcricoes)
        return [
            r
            for r in ws.listar_requisitos()
            if any(f.transcricao_id in transcricoes for f in r.fontes) or decisoes & set(r.decisoes)
        ]

    def publicar(
        self,
        usuario: Usuario,
        projeto_id: str,
        entrevista_id: str,
        *,
        chave_rastreador: str,
    ) -> Publicacao:
        """Envia os requisitos aprovados ao rastreador e à wiki (portas idempotentes) e faz push, se houver remote."""
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = ENTREVISTA.disparar(entrevista.status, "publicar", usuario.papeis)
            aprovados = [
                r
                for r in self.requisitos_da_entrevista(ws, entrevista)
                if r.status is StatusRequisito.APROVADO
            ]
            publicados: list[Requisito] = []
            for r in aprovados:
                item = self.conectores.rastreador.publicar_requisito(r, chave_rastreador)
                markdown = _sem_front_matter(ws.ler_texto(f"requisitos/{r.id}.md"))
                pagina = self.conectores.wiki.publicar_pagina(
                    f"{projeto_id}/requisitos/{r.id}", f"{r.id} — {r.titulo}", markdown
                )
                publicacoes = {**r.publicacoes, "rastreador": item.url, "wiki": pagina.url}
                status = REQUISITO.disparar(r.status, "publicar", usuario.papeis)
                publicados.append(r.model_copy(update={"status": status, "publicacoes": publicacoes}))
            mensagem = f"publicar({entrevista_id}): {len(publicados)} requisitos ({', '.join(r.id for r in publicados)})"
            with ws.transacao(usuario, mensagem) as w:
                for r in publicados:
                    w.salvar_requisito(r)
                w.salvar_entrevista(entrevista.model_copy(update={"status": novo}))
                self._registrar(
                    w,
                    usuario,
                    "entrevista.publicar",
                    entrevista_id=entrevista_id,
                    alvo=entrevista_id,
                    detalhes={
                        "chave_rastreador": chave_rastreador,
                        "requisitos": [r.id for r in publicados],
                        "publicacoes": {r.id: dict(r.publicacoes) for r in publicados},
                    },
                )
            return Publicacao(
                [r.id for r in publicados],
                [r.publicacoes["rastreador"] for r in publicados],
                [r.publicacoes["wiki"] for r in publicados],
                ws.push(),
            )
