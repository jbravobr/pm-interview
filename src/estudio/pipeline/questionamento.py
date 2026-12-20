"""Questionamento com a área, adaptado de mattpocock/skills (grilling, to-questionnaire, domain-modeling).

As perguntas formam uma árvore por `depende_de`. A fronteira são as abertas com dependências resolvidas.
Cada rodada mostra a fronteira inteira, numerada, com recomendação; "sim" aceita a recomendação.
Pergunta de fato é resolvida pelas fontes de conhecimento quando possível; sem resultado, vira decisão
marcada. Cada resposta humana gera uma `Decisao` e novas versões dos itens afetados.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Literal, NamedTuple

from estudio.connectors import FalhaFonte, FonteConhecimento, ResultadoBusca, buscar_em_todas
from estudio.domain.models import (
    Decisao,
    DiagramaSequencia,
    Entrevista,
    Jornada,
    NaturezaPergunta,
    Pergunta,
    ProcessoBPMN,
    Requisito,
    RespostaRegistrada,
    RNFSugerido,
    StatusPergunta,
    StatusRequisito,
    TermoGlossario,
    TipoRequisito,
    Usuario,
    Workflow,
)
from estudio.domain.states import REQUISITO
from estudio.llm import LLM, gerar_validado
from estudio.pipeline.fontes import normalizar, trecho_presente
from estudio.pipeline.tarefas import Contradicao, SaidaIncorporacao, SaidaMaterializarRNF, SaidaResolverFato
from estudio.prompts import carregar, montar_usuario

Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada
MARCA_FATO_NAO_ENCONTRADO = "fato não encontrado nas fontes"
# Sem fonte configurada não houve busca: a área confirma ou corrige a recomendação com o que sabe.
MARCA_SEM_FONTE = "nenhuma fonte de conhecimento configurada; confirme ou corrija a recomendação"
MARCA_FONTE_CONTRADIZ = "a fonte e o requisito não valem juntos"
NAO_SEI = "Não sei: registrar como ponto em aberto."
MOTIVO_ALTERACAO = "alterada pelo usuário"
RESPOSTAS_SIM = frozenset({"sim", "s", "ok", "aceito", "de acordo", "concordo"})
# Pendente bloqueia os dependentes e o portão de confirmação. A suspensa espera o pré-requisito reaberto.
PENDENTES = frozenset({StatusPergunta.ABERTA, StatusPergunta.SUSPENSA})
RESPONDIDAS = frozenset({StatusPergunta.RESPONDIDA, StatusPergunta.RESOLVIDA_POR_FONTE})
COM_RESPOSTA = RESPONDIDAS | {StatusPergunta.SUSPENSA}
_TEMAS = {
    "RF": "Requisitos funcionais",
    "RNF": "Requisitos não funcionais",
    "RN": "Regras de negócio",
    "PRC": "Processos",
    "SEQ": "Sequências",
    "WFL": "Ciclos de vida",
    "JOR": "Jornadas",
}
TEMA_RNF_SUGERIDO = "RNF sugeridos pelo modelo"
_DIAGRAMAS = {
    "processos": ProcessoBPMN,
    "sequencias": DiagramaSequencia,
    "workflows": Workflow,
    "jornadas": Jornada,
}


class PerguntaFechada(ValueError):
    pass


@dataclass(frozen=True)
class Rodada:
    numero: int
    perguntas: list[Pergunta]


@dataclass(frozen=True)
class Incorporacao:
    requisitos: list[Requisito]
    diagramas: list[Diagrama]
    glossario: list[TermoGlossario]
    ignorados: list[str]
    revogados: list[str]  # requisitos recebidos que a decisão tira do escopo


@dataclass(frozen=True)
class Progresso:
    total: int  # sem as descartadas
    respondidas: int  # pela área ou pelas fontes
    suspensas: int
    abertas: int
    rascunhos: int


def da_area(perguntas: Sequence[Pergunta]) -> list[Pergunta]:
    """As perguntas que a área de negócio responde. A técnica (F6) é lacuna para o time técnico: fica fora da
    rodada, do progresso e do portão de confirmação, e não trava a pergunta de negócio que dependa dela."""
    return [p for p in perguntas if p.natureza is not NaturezaPergunta.TECNICA]


def trava(p: Pergunta) -> bool:
    """Pendente da área: trava as dependentes e o portão de confirmação. A técnica aberta não trava."""
    return p.status in PENDENTES and p.natureza is not NaturezaPergunta.TECNICA


def fronteira(perguntas: Sequence[Pergunta]) -> list[Pergunta]:
    por_id = {p.id: p for p in perguntas}
    return [
        p
        for p in da_area(perguntas)
        if p.status is StatusPergunta.ABERTA
        and not any(trava(por_id[d]) for d in p.depende_de if d in por_id)
    ]


def progresso(perguntas: Sequence[Pergunta]) -> Progresso:
    vivas = [p for p in da_area(perguntas) if p.status is not StatusPergunta.DESCARTADA]
    return Progresso(
        total=len(vivas),
        respondidas=sum(p.status in RESPONDIDAS for p in vivas),
        suspensas=sum(p.status is StatusPergunta.SUSPENSA for p in vivas),
        abertas=sum(p.status is StatusPergunta.ABERTA for p in vivas),
        rascunhos=sum(bool(p.rascunho) and p.status is StatusPergunta.ABERTA for p in vivas),
    )


def nova_rodada(perguntas: Sequence[Pergunta]) -> tuple[Rodada, list[Pergunta]]:
    """Numera a próxima rodada e marca nela toda a fronteira. Rodada vazia quando a fronteira está vazia."""
    numero = max((p.rodada or 0 for p in perguntas), default=0) + 1
    na_rodada = {p.id for p in fronteira(perguntas)}
    if not na_rodada:
        return Rodada(numero, []), list(perguntas)
    atualizadas = [p.model_copy(update={"rodada": numero}) if p.id in na_rodada else p for p in perguntas]
    return Rodada(numero, [p for p in atualizadas if p.id in na_rodada]), atualizadas


@dataclass(frozen=True)
class PerguntaPendente:
    pergunta: str
    status: StatusPergunta

    def __str__(self) -> str:
        return f"{self.pergunta} {self.status.value}"


@dataclass(frozen=True)
class ConflitoAberto:
    requisito: str
    com: str

    def __str__(self) -> str:
        return f"{self.requisito} em conflito com {self.com}"


@dataclass(frozen=True)
class SemCriterio:
    requisito: str

    def __str__(self) -> str:
        return f"{self.requisito} funcional sem critério de aceite"


Bloqueio = PerguntaPendente | ConflitoAberto | SemCriterio


def bloqueios(
    perguntas: Sequence[Pergunta], requisitos: Sequence[Requisito], projeto: Sequence[Requisito] = ()
) -> list[Bloqueio]:
    situacao = {r.id: r.status for r in [*projeto, *requisitos]}
    vivos = {i for i, s in situacao.items() if s is not StatusRequisito.REJEITADO}
    da_entrevista = sorted((r for r in requisitos if r.id in vivos), key=lambda r: r.id)
    conflitos: dict[frozenset[str], Bloqueio] = {}
    for r in da_entrevista:
        for outro in r.conflitos:
            if outro in vivos and outro != r.id:
                conflitos.setdefault(frozenset((r.id, outro)), ConflitoAberto(r.id, outro))
    return [
        *(PerguntaPendente(p.id, p.status) for p in perguntas if trava(p)),
        *conflitos.values(),
        *(
            SemCriterio(r.id)
            for r in da_entrevista
            if r.tipo is TipoRequisito.FUNCIONAL and not any(c.strip() for c in r.criterios_aceite)
        ),
    ]


ADOTAR = "Adotar o requisito não funcional sugerido como está, com os valores sugeridos."
NAO_ADOTAR = "Não adotar o requisito sugerido."
MARCA_VALOR_SUGERIDO = " (valor sugerido, a confirmar com a área)"


def pergunta_de_rnf(
    pergunta_id: str, entrevista_id: str, sugestao: RNFSugerido, depende_de: Sequence[str]
) -> Pergunta:
    criterios = "\n".join(f"- {c}" for c in sugestao.criterios_aceite)
    return Pergunta(
        id=pergunta_id,
        entrevista_id=entrevista_id,
        titulo=f"RNF sugerido pelo modelo: {sugestao.titulo.strip().rstrip(' .:;!?')}?",
        corpo=(
            "**Sugestão do modelo: não foi dito na entrevista.** O modelo propõe este requisito não funcional a "
            "partir da lista base do domínio. Ele só entra nos requisitos se a área o adotar.\n\n"
            f"- **Categoria:** {sugestao.categoria_rnf.nome}\n"
            f"- **Prioridade sugerida:** {sugestao.prioridade.value}\n"
            f"- **Ator:** {sugestao.ator}\n\n"
            f"{sugestao.descricao}\n\n"
            f"Critérios de aceite sugeridos:\n\n{criterios}\n\n"
            f"**Por que sugerir:** {sugestao.motivo}"
        ),
        opcoes=[ADOTAR, NAO_ADOTAR],
        recomendacao=ADOTAR,
        natureza=NaturezaPergunta.DECISAO,
        depende_de=list(depende_de),
        rnf_sugerido=sugestao,
    )


def resolver_fatos(
    perguntas: Sequence[Pergunta],
    fontes: Sequence[FonteConhecimento],
    llm: LLM,
    *,
    dominio: str,
    agora: datetime | None = None,
    limite: int = 5,
    requisitos: Mapping[str, Requisito] = MappingProxyType({}),
) -> list[Pergunta]:
    """Resolve pelas fontes as perguntas de fato da fronteira, até não restar fato na fronteira."""
    agora = agora or datetime.now(UTC)
    atuais = list(perguntas)
    em_jogo = {i: r for i, r in requisitos.items() if r.status is not StatusRequisito.REJEITADO}
    while alvos := [p for p in fronteira(atuais) if p.natureza is NaturezaPergunta.FATO]:
        resolvidas = {
            p.id: _resolver_fato(
                p, fontes, llm, dominio, agora, limite, [em_jogo[i] for i in p.afeta if i in em_jogo]
            )
            for p in alvos
        }
        atuais = [resolvidas.get(p.id, p) for p in atuais]
    return atuais


def _resolver_fato(
    p: Pergunta,
    fontes: Sequence[FonteConhecimento],
    llm: LLM,
    dominio: str,
    agora: datetime,
    limite: int,
    afetados: Sequence[Requisito],
) -> Pergunta:
    if not fontes:
        return p.model_copy(
            update={"natureza": NaturezaPergunta.DECISAO, "corpo": f"**[{MARCA_SEM_FONTE}]** {p.corpo}"}
        )
    busca = buscar_em_todas(fontes, p.titulo, limite)
    resultados = busca.resultados
    if resultados:
        prompt = carregar("resolver_fato", dominio)
        contexto = {
            "pergunta": {"id": p.id, "titulo": p.titulo, "corpo": p.corpo},
            "resultados": [
                {"fonte": r.fonte, "titulo": r.titulo, "trecho": r.trecho, "url": r.url, "ref": r.ref}
                for r in resultados
            ],
            "requisitos": [
                r.model_dump(mode="json", include={"id", "titulo", "descricao", "criterios_aceite"})
                for r in afetados
            ],
        }
        saida = gerar_validado(
            llm, "resolver_fato", prompt.texto, montar_usuario(contexto), SaidaResolverFato
        )
        evidencias = {r.url for r in resultados if r.url} | {r.ref for r in resultados if r.ref}
        if saida.resolvida and saida.resposta.strip() and saida.evidencia in evidencias:
            if contradicoes := _contradicoes_confirmadas(
                saida.contradicoes, afetados, [r for r in resultados if saida.evidencia in (r.url, r.ref)]
            ):
                return _fato_contradito(p, saida.resposta, saida.evidencia, contradicoes)
            return p.model_copy(
                update={
                    "status": StatusPergunta.RESOLVIDA_POR_FONTE,
                    "resposta": saida.resposta,
                    "evidencia": saida.evidencia,
                    "respondida_por": "sistema",
                    "respondida_em": agora,
                }
            )
    return p.model_copy(
        update={"natureza": NaturezaPergunta.DECISAO, "corpo": f"**[{_marca(busca.falhas)}]** {p.corpo}"}
    )


def _contradicoes_confirmadas(
    contradicoes: Sequence[Contradicao], afetados: Sequence[Requisito], resultados: Sequence[ResultadoBusca]
) -> list[Contradicao]:
    textos = {r.id: "\n".join([r.titulo, r.descricao, *r.criterios_aceite]) for r in afetados}
    return [
        c
        for c in contradicoes
        if trecho_presente(c.trecho_requisito, textos.get(c.requisito, ""))
        and any(trecho_presente(c.trecho_fonte, r.trecho) for r in resultados)
    ]


def _fato_contradito(
    p: Pergunta, resposta: str, evidencia: str, contradicoes: Sequence[Contradicao]
) -> Pergunta:
    lados = "\n".join(
        f"- A fonte diz “{c.trecho_fonte.strip()}”, e {c.requisito} diz “{c.trecho_requisito.strip()}”. "
        f"{c.caso.strip()}"
        for c in contradicoes
    )
    ids = ", ".join(dict.fromkeys(c.requisito for c in contradicoes))
    vale_a_fonte = f"Vale o que a fonte diz: {resposta.strip()}"
    return p.model_copy(
        update={
            "natureza": NaturezaPergunta.DECISAO,
            "corpo": f"**[{MARCA_FONTE_CONTRADIZ}]** {p.corpo}\n\n{lados}\n\nFonte: {evidencia}",
            "opcoes": [vale_a_fonte, f"Vale o que está em {ids}, e a fonte está desatualizada.", NAO_SEI],
            "recomendacao": vale_a_fonte,
        }
    )


def _marca(falhas: Sequence[FalhaFonte]) -> str:
    """A área precisa saber que a resposta pode estar numa fonte que não respondeu."""
    if not falhas:
        return MARCA_FATO_NAO_ENCONTRADO
    fora = ", ".join(f"{f.fonte} ({f.causa.value})" for f in falhas)
    return f"{MARCA_FATO_NAO_ENCONTRADO}; sem resposta de: {fora}"


def aceita_recomendacao(resposta: str) -> bool:
    return normalizar(resposta).strip(" .!") in RESPOSTAS_SIM


def interpretar(pergunta: Pergunta, resposta: str) -> tuple[str, bool]:
    """Texto decidido e se ele aceita a recomendação. "sim" aceita; um número escolhe a opção."""
    texto = resposta.strip()
    if not texto:
        raise ValueError(f"{pergunta.id}: resposta vazia")
    if aceita_recomendacao(texto):
        return pergunta.recomendacao, True
    if texto.isdigit() and 1 <= int(texto) <= len(pergunta.opcoes):
        return pergunta.opcoes[int(texto) - 1], False
    if NAO_SEI in pergunta.opcoes and normalizar(texto).strip(" .!") == "nao sei":
        return NAO_SEI, False
    return texto, False


def validar_alteracao(pergunta: Pergunta, resposta: str) -> str:
    """Texto decidido da alteração. Só muda a pergunta com resposta vigente, e para algo diferente."""
    if pergunta.status not in RESPONDIDAS:
        raise ValueError(f"{pergunta.id} não tem resposta vigente para alterar ({pergunta.status.value})")
    decidido, _ = interpretar(pergunta, resposta)
    if decidido == pergunta.resposta:
        raise ValueError(f"{pergunta.id}: a nova resposta é igual à vigente")
    return decidido


_SEM_RESPOSTA = {
    "resposta": None,
    "respondida_por": None,
    "respondida_em": None,
    "evidencia": None,
    "decisao_id": None,
}
_SEM_RASCUNHO = {"rascunho": None, "rascunho_por": None, "rascunho_em": None}


def registro(pergunta: Pergunta, por: str, agora: datetime, motivo: str) -> RespostaRegistrada:
    """A resposta vigente, pronta para o histórico."""
    return RespostaRegistrada(
        resposta=pergunta.resposta or "",
        respondida_por=pergunta.respondida_por or "",
        respondida_em=pergunta.respondida_em or agora,
        decisao_id=pergunta.decisao_id,
        substituida_em=agora,
        substituida_por=por,
        motivo=motivo,
    )


def responder(
    pergunta: Pergunta, resposta: str, usuario: Usuario, *, decisao_id: str, agora: datetime | None = None
) -> tuple[Pergunta, Decisao]:
    """Registra a resposta humana. Na pergunta reaberta, a decisão nova substitui a do histórico."""
    if pergunta.status is not StatusPergunta.ABERTA:
        raise PerguntaFechada(f"{pergunta.id} não está aberta ({pergunta.status.value})")
    decidido, aceita = interpretar(pergunta, resposta)
    agora = agora or datetime.now(UTC)
    respondida = pergunta.model_copy(
        update={
            "status": StatusPergunta.RESPONDIDA,
            "resposta": decidido,
            "respondida_por": usuario.login,
            "respondida_em": agora,
            "decisao_id": decisao_id,
            "reaberta_por": None,
            **_SEM_RASCUNHO,
        }
    )
    anterior = pergunta.historico[-1].decisao_id if pergunta.historico else None
    origem = "Recomendação aceita." if aceita else "Resposta registrada."
    return respondida, _decisao(respondida, origem, usuario, agora, anterior)


def alterar(
    pergunta: Pergunta,
    resposta: str,
    usuario: Usuario,
    motivo: str,
    *,
    decisao_id: str,
    agora: datetime | None = None,
) -> tuple[Pergunta, Decisao]:
    """Troca a resposta vigente. A antiga vai para o histórico; a pergunta de fato vira decisão humana."""
    decidido = validar_alteracao(pergunta, resposta)
    agora = agora or datetime.now(UTC)
    antiga = registro(pergunta, usuario.login, agora, f"{MOTIVO_ALTERACAO}: {motivo}")
    alterada = pergunta.model_copy(
        update={
            **_SEM_RESPOSTA,
            **_SEM_RASCUNHO,
            "natureza": NaturezaPergunta.DECISAO,
            "status": StatusPergunta.RESPONDIDA,
            "resposta": decidido,
            "respondida_por": usuario.login,
            "respondida_em": agora,
            "decisao_id": decisao_id,
            "historico": [*pergunta.historico, antiga],
            "reaberta_por": None,
        }
    )
    return alterada, _decisao(alterada, f"Alteração: {motivo}", usuario, agora, pergunta.decisao_id)


def reabrir(pergunta: Pergunta, origem: str, justificativa: str, por: str, agora: datetime) -> Pergunta:
    """Volta a pergunta a aberta. A resposta vigente vai para o histórico com o motivo."""
    antiga = registro(pergunta, por, agora, f"reaberta por {origem}: {justificativa}")
    return pergunta.model_copy(
        update={
            **_SEM_RESPOSTA,
            "status": StatusPergunta.ABERTA,
            "historico": [*pergunta.historico, antiga],
            "reaberta_por": origem,
        }
    )


def _decisao(
    pergunta: Pergunta, origem: str, usuario: Usuario, agora: datetime, substitui: str | None
) -> Decisao:
    decidido = pergunta.resposta or ""
    afeta = f" Itens afetados: {', '.join(pergunta.afeta)}." if pergunta.afeta else ""
    return Decisao(
        id=pergunta.decisao_id or "",
        titulo=pergunta.titulo,
        contexto=pergunta.corpo,
        decisao=decidido,
        recomendacao=pergunta.recomendacao,
        alternativas=[o for o in pergunta.opcoes if o != decidido],
        consequencias=origem + afeta,
        pergunta_id=pergunta.id,
        decidido_por=usuario.login,
        decidido_em=agora,
        afeta=pergunta.afeta,
        substitui=substitui,
    )


def incorporar(
    decisao: Decisao,
    itens_afetados: Sequence[Requisito | Diagrama],
    llm: LLM,
    *,
    dominio: str,
    substituida: Decisao | None = None,
) -> Incorporacao:
    """Gera as novas versões dos itens afetados e os termos de glossário que a decisão fixa.

    Fronteira: só itens recebidos voltam; id, tipo, fontes, status e publicações ficam os originais; a decisão entra
    em `decisoes` de cada requisito alterado; conflitos só podem sair, nunca entrar; só requisito recebido é revogado.
    Com `substituida`, o LLM recebe também a decisão anterior, para desfazer o que ela impôs.
    """
    originais = {i.id: i for i in itens_afetados}
    requisitos = [i for i in itens_afetados if isinstance(i, Requisito)]
    contexto = {
        "decisao": decisao.model_dump(mode="json"),
        **({"decisao_substituida": substituida.model_dump(mode="json")} if substituida else {}),
        "requisitos": [r.model_dump(mode="json") for r in requisitos],
        **{
            nome: [d.model_dump(mode="json") for d in itens_afetados if isinstance(d, tipo)]
            for nome, tipo in _DIAGRAMAS.items()
        },
    }
    prompt = carregar("incorporar_resposta", dominio)
    saida = gerar_validado(
        llm, "incorporar_resposta", prompt.texto, montar_usuario(contexto), SaidaIncorporacao
    )

    ignorados: list[str] = []
    novos_requisitos: list[Requisito] = []
    for r in saida.requisitos:
        orig = originais.get(r.id)
        if not isinstance(orig, Requisito):
            ignorados.append(f"{r.id}: não estava entre os itens afetados")
            continue
        novo = Requisito.model_validate(
            {
                **r.model_dump(),
                "tipo": orig.tipo,
                "categoria_rnf": orig.categoria_rnf,
                "status": orig.status,
                "fontes": orig.fontes,
                "publicacoes": orig.publicacoes,
                "decisoes": orig.decisoes,
                "conflitos": [c for c in r.conflitos if c in orig.conflitos],
            }
        )
        if novo != orig:
            novos_requisitos.append(
                novo.model_copy(update={"decisoes": list(dict.fromkeys([*orig.decisoes, decisao.id]))})
            )
    novos_diagramas: list[Diagrama] = []
    for nome in _DIAGRAMAS:
        for d in getattr(saida, nome):
            orig = originais.get(d.id)
            if type(orig) is not type(d):
                ignorados.append(f"{d.id}: não estava entre os itens afetados")
                continue
            novo_diagrama = d.model_copy(
                update={"requisitos": [x for x in d.requisitos if x in orig.requisitos]}
            )
            if novo_diagrama != orig:
                novos_diagramas.append(novo_diagrama)
    glossario = [t.model_copy(update={"fonte": decisao.id}) for t in saida.glossario]
    revogados = []
    for rid in dict.fromkeys(saida.revogados):
        if isinstance(originais.get(rid), Requisito):
            revogados.append(rid)
        else:
            ignorados.append(f"{rid}: revogado sem estar entre os requisitos afetados")
    return Incorporacao(novos_requisitos, novos_diagramas, glossario, ignorados, revogados)


EventoDaDecisao = Literal["revisar", "rejeitar", "restaurar"]


def eventos_da_decisao(
    status: StatusRequisito, *, revoga: bool, devolve: bool, muda: bool
) -> list[EventoDaDecisao]:
    """Os eventos de `REQUISITO` que uma decisão dispara num requisito afetado, em ordem.

    `revoga`: a decisão tira o requisito do escopo. `devolve`: a decisão substituída o revogou e a nova não o revoga.
    `muda`: a decisão reescreve o requisito ou substitui a decisão que o sustenta."""
    aprovado = status is StatusRequisito.APROVADO
    if revoga:
        return [] if status is StatusRequisito.REJEITADO else [*(["revisar"] if aprovado else []), "rejeitar"]
    if devolve and status is StatusRequisito.REJEITADO:
        return ["restaurar"]
    return ["revisar"] if muda and aprovado else []


class Transicao(NamedTuple):
    requisito: str
    evento: EventoDaDecisao
    de: StatusRequisito
    para: StatusRequisito
    decisao: str


CONTEUDO_RNF = frozenset({"titulo", "descricao", "criterios_aceite", "prioridade", "ator"})


def base_da_adocao(sugestao: RNFSugerido, vivo: Requisito | None, da_pergunta: frozenset[str]) -> RNFSugerido:
    if vivo is None or set(vivo.decisoes) <= da_pergunta:
        return sugestao
    return sugestao.model_copy(update={c: getattr(vivo, c) for c in CONTEUDO_RNF})


def rnf_adotado(sugestao: RNFSugerido, decisao: Decisao, llm: LLM, *, dominio: str) -> RNFSugerido | None:
    if decisao.decisao in (ADOTAR, NAO_ADOTAR):
        return _valores_confirmados(sugestao) if decisao.decisao == ADOTAR else None
    contexto = {
        "pergunta": {"id": decisao.pergunta_id, "titulo": decisao.titulo},
        "sugestao": sugestao.model_dump(mode="json"),
        "resposta": decisao.decisao,
    }
    prompt = carregar("materializar_rnf", dominio)
    saida = gerar_validado(
        llm, "materializar_rnf", prompt.texto, montar_usuario(contexto), SaidaMaterializarRNF
    )
    if not saida.adotar or saida.rnf is None:
        return None
    return saida.rnf.model_copy(update={"categoria_rnf": sugestao.categoria_rnf})


def _valores_confirmados(sugestao: RNFSugerido) -> RNFSugerido:
    def tirar(texto: str) -> str:
        return texto.replace(MARCA_VALOR_SUGERIDO, "")

    return sugestao.model_copy(
        update={
            "titulo": tirar(sugestao.titulo),
            "descricao": tirar(sugestao.descricao),
            "criterios_aceite": [tirar(c) for c in sugestao.criterios_aceite],
        }
    )


def materializar_rnf(
    adotado: RNFSugerido | None,
    decisao: Decisao,
    vivo: Requisito | None,
    *,
    entrevista: Entrevista,
    novo_id: Callable[[], str],
) -> tuple[Requisito | None, Transicao | None]:
    if vivo is None and adotado is None:
        return None, None
    if vivo is None:
        return Requisito(
            **adotado.model_dump(exclude={"motivo", "motivado_por"}),
            id=novo_id(),
            tipo=TipoRequisito.NAO_FUNCIONAL,
            segmento=entrevista.segmento,
            produto=entrevista.produto,
            decisoes=[decisao.id],
        ), None
    conteudo = {} if adotado is None else adotado.model_dump(include=CONTEUDO_RNF)
    eventos: list[EventoDaDecisao] = ["revisar"] if vivo.status is StatusRequisito.APROVADO else []
    if adotado is None:
        eventos.append("rejeitar")
    status = vivo.status
    for evento in eventos:
        status = REQUISITO.destino(status, evento)
    novo = Requisito.model_validate(
        {
            **vivo.model_dump(),
            **conteudo,
            "status": status,
            "decisoes": list(dict.fromkeys([*vivo.decisoes, decisao.id])),
        }
    )
    return novo, Transicao(vivo.id, eventos[-1], vivo.status, status, decisao.id) if eventos else None


def questionario_md(rodada: Rodada, entrevista: Entrevista, *, de: str, para: str) -> str:
    """Exporta a rodada no formato to-questionnaire, para resposta assíncrona."""
    temas: dict[str, list[tuple[int, Pergunta]]] = {}
    for i, p in enumerate(rodada.perguntas, start=1):
        prefixo = p.afeta[0].split("-")[0] if p.afeta else ""
        tema = TEMA_RNF_SUGERIDO if p.rnf_sugerido else _TEMAS.get(prefixo, "Geral")
        temas.setdefault(tema, []).append((i, p))
    linhas = [
        f"# Questionário — {entrevista.titulo} — rodada {rodada.numero:02d}",
        "",
        "## Propósito",
        "",
        (
            f"Fechar as dúvidas que restaram da entrevista {entrevista.id} ({entrevista.area}, {entrevista.produto}) "
            "antes de confirmar o entendimento."
        ),
        "",
        "## De / Para",
        "",
        f"- **De:** {de}",
        f"- **Para:** {para}",
        "",
        "## Contexto",
        "",
        (
            f"Entrevista de {entrevista.data} com {', '.join(e.nome for e in entrevista.entrevistados) or 'a área'}. "
            f"Esta rodada traz {len(rodada.perguntas)} pergunta(s) cujas dependências já foram respondidas. "
            "As respostas podem abrir uma nova rodada."
        ),
        "",
        "## Como responder",
        "",
        "- Escreva a resposta na linha que começa com `>`, logo abaixo de cada pergunta.",
        "- Responda **sim** para aceitar a recomendação como está.",
        "- Para escolher uma opção, escreva o número dela.",
        "- Se não souber, escreva quem sabe.",
    ]
    for tema, itens in temas.items():
        linhas += ["", f"## {tema}"]
        for i, p in itens:
            linhas += ["", f"### {i}. {p.titulo} (`{p.id}`)", "", p.corpo]
            if p.opcoes:
                linhas += ["", "Opções:", "", *(f"{n}. {o}" for n, o in enumerate(p.opcoes, start=1))]
            if p.afeta:
                linhas += ["", f"Afeta: {', '.join(p.afeta)}"]
            linhas += ["", f"**Recomendação:** {p.recomendacao}", "", "> "]
    linhas += ["", "## Algo mais?", "", "Há algo que não perguntamos e que muda o entendimento?", "", "> "]
    return "\n".join(linhas) + "\n"
