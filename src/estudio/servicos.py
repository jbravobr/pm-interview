"""Casos de uso do Estúdio de Requisitos, chamados pela camada web.

Cada caso de uso aplica `estudio.domain.states` com os papéis do usuário e grava no workspace em um
único commit. As dependências externas (LLM, renderização de diagramas, fontes de conhecimento,
rastreador e wiki) chegam por injeção.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from estudio.connectors import Conectores, ConfiguracaoConectores, montar_conectores
from estudio.domain.models import (
    Entrevista,
    Papel,
    Projeto,
    Requisito,
    Segmento,
    StatusEntrevista,
    StatusPergunta,
    StatusRequisito,
    Transcricao,
    Usuario,
)
from estudio.domain.states import ENTREVISTA, REQUISITO, TransicaoInvalida
from estudio.llm import LLM, ConfiguracaoLLM, criar_llm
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


@dataclass
class Estudio:
    raiz: Path
    llm: LLM
    renderizar: Renderizador
    conectores: Conectores
    redator: Redator = field(default_factory=RedatorRegexBR)
    relogio: Callable[[], datetime] = field(default_factory=lambda: _agora)
    limite_upload: int = LIMITE_BYTES

    @classmethod
    def configurado(
        cls,
        raiz: Path,
        renderizar: Renderizador,
        *,
        llm: ConfiguracaoLLM | None = None,
        conectores: ConfiguracaoConectores | None = None,
    ) -> Estudio:
        """Monta LLM, fontes, rastreador e wiki a partir das variáveis `ESTUDIO_*`."""
        return cls(raiz, criar_llm(llm), renderizar, montar_conectores(conectores))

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
        Workspace(self.raiz / "workspaces", projeto.id).criar(projeto, usuario)
        return projeto

    def criar_entrevista(
        self,
        usuario: Usuario,
        projeto_id: str,
        *,
        titulo: str,
        area: str,
        entrevistados: list[str],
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
                entrevistados=entrevistados,
                produto=produto,
                segmento=segmento,
                data=data,
                status=StatusEntrevista.CRIADA,
                transcricoes=[],
            )
            with ws.transacao(usuario, f"entrevista({entrevista.id}): cria '{titulo}' com {area}") as w:
                w.salvar_entrevista(entrevista)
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
                for t in transcricoes:
                    w.salvar_transcricao(t)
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
            self.llm,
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
        return analise

    # ---------- questionamento ----------

    def _salvar_rodada(self, w: Workspace, entrevista: Entrevista, rodada: Rodada, usuario: Usuario) -> None:
        if rodada.perguntas:
            md = questionario_md(rodada, entrevista, de=usuario.nome, para=entrevista.area)
            w.salvar_questionario(entrevista.id, rodada.numero, md)

    def iniciar_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Rodada:
        ws = self.workspace(projeto_id)
        ENTREVISTA.disparar(ws.ler_entrevista(entrevista_id).status, "iniciar_questionamento", usuario.papeis)
        perguntas = resolver_fatos(
            ws.listar_perguntas(entrevista_id), self.conectores.fontes, self.llm, agora=self.relogio()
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
        return rodada

    def responder_perguntas(
        self, usuario: Usuario, projeto_id: str, entrevista_id: str, respostas: Mapping[str, str]
    ) -> Rodada | None:
        """Responde perguntas da fronteira. Fechada a rodada atual, abre a próxima (ou None, se não houver)."""
        _exigir(usuario, RESPONDER)
        if not respostas:
            raise ValueError("nenhuma resposta enviada")
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            if entrevista.status is not StatusEntrevista.EM_QUESTIONAMENTO:
                raise TransicaoInvalida(
                    f"{entrevista_id} não está em questionamento ({entrevista.status.value})"
                )
            perguntas = {p.id: p for p in ws.listar_perguntas(entrevista_id)}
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
                inc = incorporar(decisao, [i for i in afetados if i is not None], self.llm)
                itens.update({i.id: i for i in [*inc.requisitos, *inc.diagramas]})
                termos += inc.glossario

            lista = list(perguntas.values())
            rodada_atual = max((p.rodada or 0) for p in lista)
            nova: Rodada | None = None
            if not any(p.status is StatusPergunta.ABERTA and p.rodada == rodada_atual for p in lista):
                lista = resolver_fatos(lista, self.conectores.fontes, self.llm, agora=self.relogio())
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
        return entrevista

    def reabrir_questionamento(self, usuario: Usuario, projeto_id: str, entrevista_id: str) -> Entrevista:
        ws = self.workspace(projeto_id)
        with ws.exclusivo():
            entrevista = ws.ler_entrevista(entrevista_id)
            novo = ENTREVISTA.disparar(entrevista.status, "reabrir", usuario.papeis)
            entrevista = entrevista.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"reabrir({entrevista_id}): volta ao questionamento") as w:
                w.salvar_entrevista(entrevista)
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
            novo = REQUISITO.disparar(r.status, evento, usuario.papeis)
            r = r.model_copy(update={"status": novo})
            with ws.transacao(usuario, f"requisito({requisito_id}): {evento} -> {novo.value}") as w:
                w.salvar_requisito(r)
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
            return Publicacao(
                [r.id for r in publicados],
                [r.publicacoes["rastreador"] for r in publicados],
                [r.publicacoes["wiki"] for r in publicados],
                ws.push(),
            )
