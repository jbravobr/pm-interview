"""Como as telas de auditoria, de perguntas e respostas e de custo leem o log. Funções puras, sem FastAPI.

A ação de um evento é `familia.verbo` (`pergunta.alterar`). A família dá o ícone e o tom da linha do tempo;
a ação dá o rótulo em pt-BR e o resumo dos detalhes. Ação fora do registro aparece com o nome cru.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time
from urllib.parse import quote, urlencode

from estudio.domain.models import EventoAuditoria, StatusRequisito
from estudio.store.auditoria import ACAO_LLM, RespostaAuditada
from estudio.store.custos import LinhaCusto
from estudio.web.apresentacao import ROTULOS_ETAPAS, evidencia_href, milhar, rotulo

PASSO = 200  # eventos por página; "Mostrar mais" soma outro passo
LIMITE_MAXIMO = 20_000


# ---------- famílias e ações ----------


@dataclass(frozen=True)
class Familia:
    chave: str
    rotulo: str
    icone: str
    tom: str  # classe `tom-<tom>` do CSS da frente


FAMILIAS: dict[str, Familia] = {
    f.chave: f
    for f in (
        Familia("projeto", "Projeto", "folder-kanban", "marca"),
        Familia("entrevista", "Entrevista", "messages-square", "info"),
        Familia("transcricao", "Transcrição", "file-text", "neutro"),
        Familia("questionamento", "Questionamento", "list-tree", "roxo"),
        Familia("pergunta", "Pergunta", "message-circle-question", "roxo"),
        Familia("decisao", "Decisão", "scale", "alerta"),
        Familia("requisito", "Requisito", "list-checks", "sucesso"),
        Familia("verdade", "Verdade do projeto", "milestone", "marca"),
        Familia("glossario", "Glossário", "book-open", "marca"),
        Familia("skill", "Skill do projeto", "notebook-text", "marca"),
        Familia("conversa", "Conversa por chat", "messages-square", "info"),
        Familia("llm", "Modelo de linguagem", "bot", "acento"),
        Familia("config", "Configuração", "settings", "neutro"),
        Familia("auth", "Sessão", "log-in", "info"),
    )
}
OUTROS = Familia("outros", "Outros", "circle-dot", "neutro")

ACOES: dict[str, str] = {
    "projeto.criar": "Projeto criado",
    "projeto.trocar_origin": "Endereço remoto posto à mão substituído",
    "entrevista.criar": "Entrevista criada",
    "entrevista.analisar": "Transcrições analisadas",
    "entrevista.confirmar": "Entendimento confirmado",
    "entrevista.reabrir": "Questionamento reaberto",
    "entrevista.aceitar": "Entrevista concluída",
    "entrevista.devolver": "Entrevista devolvida à área",
    "entrevista.requisito_revisado": "Conclusão desfeita por requisito revisado",
    "entrevista.publicar": "Publicação no rastreador e na wiki",
    "entrevista.enviar": "Envio ao repositório remoto",
    "entrevista.skills": "Skills da entrevista trocadas",
    "entrevista.conversar": "Conversa por chat aberta",
    "entrevista.enquadrar": "Enquadramento da conversa confirmado",
    "entrevista.conversa_expirada": "Conversa expirada sem resposta",
    "entrevista.conversa_descartada": "Conversa descartada",
    "entrevista.propor_verdades": "Verdades propostas",
    "verdade.vigente": "Verdade passou a valer",
    "verdade.encerrada": "Verdade deixou de valer",
    "glossario.cadastrar": "Termo do glossário cadastrado",
    "glossario.remover": "Termo do glossário removido",
    "entrevista.propor_skill": "Skill do projeto proposta",
    "skill.vigente": "Versão da skill passou a valer",
    "conversa.turno": "Turno da conversa",
    "conversa.turno_descartado": "Turno da conversa descartado",
    "conversa.apagada": "Conversa apagada",
    "transcricao.carregar": "Transcrição carregada",
    "questionamento.iniciar": "Questionamento iniciado",
    "questionamento.rodada": "Rodada de perguntas aberta",
    "questionamento.confrontar": "Regras confrontadas",
    "pergunta.responder": "Pergunta respondida",
    "pergunta.resolver_fonte": "Pergunta resolvida pelas fontes",
    "pergunta.alterar": "Resposta alterada",
    "pergunta.reaberta": "Pergunta reaberta",
    "pergunta.suspensa": "Pergunta suspensa",
    "pergunta.retomada": "Pergunta retomada",
    "pergunta.nova": "Pergunta nova",
    "pergunta.impacto_avaliado": "Impacto da resposta avaliado",
    "pergunta.rascunho": "Rascunho de resposta",
    "pergunta.rascunho_gravado": "Rascunho gravado",
    "decisao.substituida": "Decisão substituída",
    "requisito.transicionar": "Requisito mudou de situação",
    "requisito.revisado": "Requisito voltou para revisão",
    "requisito.rejeitado_ignorado": "Requisito rejeitado mantido",
    "requisito.restaurado": "Requisito restaurado",
    ACAO_LLM: "Chamada ao modelo",
    "config.alterar": "Configuração alterada",
    "config.testar_llm": "Teste do modelo de linguagem",
    "config.testar_conexao": "Teste de conexão",
    "config.testar_repositorio": "Teste do repositório Git",
    "auth.login": "Entrada no Estúdio",
    "auth.login_falhou": "Entrada recusada",
    "auth.logout": "Saída do Estúdio",
}


def familia_de(acao: str) -> Familia:
    return FAMILIAS.get(acao.split(".", 1)[0], OUTROS)


def rotulo_acao(acao: str) -> str:
    return ACOES.get(acao, acao)


def rotulo_tarefa(tarefa: str) -> str:
    return ROTULOS_ETAPAS.get(tarefa, tarefa)


def falhou(e: EventoAuditoria) -> bool:
    if e.acao == "auth.login_falhou":
        return True
    if e.uso_llm is not None and not e.uso_llm.sucesso:
        return True
    return e.detalhes.get("ok") is False


# ---------- resumo legível dos detalhes ----------


def _curto(valor: object, limite: int = 140) -> str:
    texto = " ".join(str(valor).split())
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{milhar(n)} {um if n == 1 else varios}"


def _enum(tipo: type, valor: object) -> str:
    try:
        return rotulo(tipo(valor))
    except ValueError:
        return str(valor)


def _citar(valor: object, limite: int = 140) -> str:
    return f"“{_curto(valor, limite)}”" if valor not in (None, "") else "sem resposta"


def _projeto_criar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    produtos = ", ".join(str(p) for p in d.get("produtos") or []) or "sem produtos"  # type: ignore[union-attr]
    return f"{_citar(d.get('nome'))} · produtos: {produtos}"


def _entrevista_criar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    pessoas = int(d.get("entrevistados") or 0)  # type: ignore[call-overload]
    return (
        f"{_citar(d.get('titulo'))} com {d.get('area', '—')} · {d.get('produto', '—')} · "
        f"{_plural(pessoas, 'entrevistado', 'entrevistados')}"
    )


def _entrevista_analisar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    requisitos = sum((d.get("requisitos") or {}).values())  # type: ignore[union-attr]
    diagramas = sum((d.get("diagramas") or {}).values())  # type: ignore[union-attr]
    perguntas = int(d.get("perguntas") or 0)  # type: ignore[call-overload]
    return (
        f"{_plural(requisitos, 'requisito', 'requisitos')}, {_plural(diagramas, 'diagrama', 'diagramas')} e "
        f"{_plural(perguntas, 'pergunta', 'perguntas')} com {d.get('modelo', 'o modelo')}"
    )


def _transcricao(d: Mapping[str, object], e: EventoAuditoria) -> str:
    segmentos = int(d.get("segmentos") or 0)  # type: ignore[call-overload]
    pii = int(d.get("pii_removidas") or 0)  # type: ignore[call-overload]
    tamanho = int(d.get("bytes") or 0)  # type: ignore[call-overload]
    return (
        f"{d.get('arquivo', '—')} · {_plural(segmentos, 'segmento', 'segmentos')} · "
        f"{milhar(max(1, round(tamanho / 1024)))} KB · "
        f"{_plural(pii, 'dado pessoal removido', 'dados pessoais removidos')}"
    )


def _questionamento_iniciar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    perguntas = int(d.get("perguntas") or 0)  # type: ignore[call-overload]
    fatos = int(d.get("fatos_resolvidos") or 0)  # type: ignore[call-overload]
    return (
        f"Rodada {d.get('rodada', 1)} com {_plural(perguntas, 'pergunta', 'perguntas')} · "
        f"{_plural(fatos, 'fato resolvido', 'fatos resolvidos')} pelas fontes"
    )


def _rodada(d: Mapping[str, object], e: EventoAuditoria) -> str:
    perguntas = len(d.get("perguntas") or [])  # type: ignore[arg-type]
    return f"Rodada {d.get('numero', '—')} com {_plural(perguntas, 'pergunta', 'perguntas')}"


def _confrontar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    perguntas, criterios, descartes = (
        len(d.get(chave) or []) for chave in ("perguntas", "criterios_em", "descartes")
    )
    return (
        f"Passada {d.get('passada', '—')}: {_plural(perguntas, 'pergunta nova', 'perguntas novas')}, "
        f"critério novo em {_plural(criterios, 'requisito', 'requisitos')}, "
        f"{_plural(descartes, 'achado descartado', 'achados descartados')}"
    )


def _responder(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"{_citar(d.get('titulo'), 90)}: {_citar(d.get('resposta'))}"


def _resolver_fonte(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"{_citar(d.get('titulo'), 90)}: {_citar(d.get('resposta'))} pelas fontes"


def _alterar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"De {_citar(d.get('antes'), 80)} para {_citar(d.get('depois'), 80)} · motivo: {_curto(d.get('motivo', '—'))}"


def _reaberta(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"Reaberta pela mudança em {d.get('origem', '—')}: {_curto(d.get('justificativa', '—'))}"


def _suspensa(d: Mapping[str, object], e: EventoAuditoria) -> str:
    aguarda = ", ".join(str(a) for a in d.get("aguarda") or []) or "—"  # type: ignore[union-attr]
    return f"Aguarda {aguarda} depois da mudança em {d.get('origem', '—')}"


def _retomada(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"Volta a valer: {_citar(d.get('resposta'))}"


def _nova(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return _citar(d.get("titulo"))


def _impacto(d: Mapping[str, object], e: EventoAuditoria) -> str:
    veredictos = len(d.get("veredictos") or [])  # type: ignore[arg-type]
    novas = len(d.get("novas") or [])  # type: ignore[arg-type]
    contexto = {"resposta": " na resposta", "alteracao": " na alteração"}.get(str(d.get("contexto")), "")
    return (
        f"{_plural(veredictos, 'veredicto', 'veredictos')}{contexto} · "
        f"{_plural(novas, 'pergunta nova sugerida', 'perguntas novas sugeridas')}"
    )


def _rascunho(d: Mapping[str, object], e: EventoAuditoria) -> str:
    fase = {
        "primeiro": "Primeiro rascunho salvo",
        "editado": "Rascunho de outra pessoa editado",
        "enviado": "Rascunho enviado como resposta",
    }.get(str(d.get("fase")), "Rascunho")
    return f"{fase} · {_plural(int(d.get('caracteres') or 0), 'caractere', 'caracteres')}"  # type: ignore[call-overload]


def _substituida(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"Substituída por {d.get('nova', '—')} na pergunta {d.get('pergunta_id', '—')}"


def _transicionar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    pela = f" pela decisão {decisao}" if (decisao := d.get("decisao_id")) else ""
    return f"De {_enum(StatusRequisito, d.get('de'))} para {_enum(StatusRequisito, d.get('para'))}{pela}"


def _rejeitado_ignorado(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return (
        f"{e.alvo or '—'} está rejeitado; a decisão {d.get('decisao_id', '—')} "
        f"da {d.get('pergunta_id', '—')} não o muda"
    )


def _confirmar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"{_plural(int(d.get('perguntas') or 0), 'pergunta conferida', 'perguntas conferidas')}"  # type: ignore[call-overload]


def _ids(d: Mapping[str, object], chave: str) -> list[str]:
    valor = d.get(chave)
    return [str(v) for v in valor] if isinstance(valor, list) else []


def _propor_verdades(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return (
        f"{_plural(int(d.get('verdades') or 0), 'verdade proposta', 'verdades propostas')} · "  # type: ignore[call-overload]
        f"{milhar(len(_ids(d, 'revogadas')))} a revogar · "
        f"{_plural(int(d.get('descartes') or 0), 'descartada', 'descartadas')}"  # type: ignore[call-overload]
    )


def _aceitar_verdades(d: Mapping[str, object]) -> str:
    partes = [
        _plural(len(_ids(d, "verdades")), "verdade vigente", "verdades vigentes"),
        _plural(len(_ids(d, "encerradas")), "verdade encerrada", "verdades encerradas"),
        _plural(len(_ids(d, "revisados")), "requisito de volta a rascunho", "requisitos de volta a rascunho"),
    ]
    if d.get("tag"):
        partes.append(f"tag {d['tag']}")
    return " · ".join(partes)


def _verdade_vigente(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return _citar(d.get("texto")) + (f" · substitui {d['substitui']}" if d.get("substitui") else "")


def _verdade_encerrada(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"Substituída por {', '.join(_ids(d, 'substituida_por')) or 'nenhuma'}"


def _propor_skill(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return (
        f"{d.get('skill', '—')} {d.get('versao', '—')} · "
        f"{_plural(int(d.get('itens') or 0), 'item', 'itens')} · "  # type: ignore[call-overload]
        f"{_plural(int(d.get('retirados') or 0), 'retirado', 'retirados')} · "  # type: ignore[call-overload]
        f"{_plural(int(d.get('descartes') or 0), 'descartado', 'descartados')}"  # type: ignore[call-overload]
    )


def _skill_vigente(d: Mapping[str, object], e: EventoAuditoria) -> str:
    itens = _plural(int(d.get("itens") or 0), "item", "itens")  # type: ignore[call-overload]
    return f"{_curto(d.get('nome', '—'))} {d.get('versao', '—')} · {itens}"


def _aceitar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    if "verdades" in d:
        return _aceitar_verdades(d)
    if "skill" in d:
        return f"Skill {d['skill']} {d.get('versao', '—')} vigente · tag {d.get('tag', '—')}"
    partes = [_plural(len(_ids(d, "aprovados")), "requisito aprovado", "requisitos aprovados")]
    if sem_dona := len(_ids(d, "sem_dona")):
        partes.append(f"{milhar(sem_dona)} sem entrevista dona, fora da conclusão")
    if "diagramas" in d:
        partes.append(_plural(len(_ids(d, "diagramas")), "diagrama definitivo", "diagramas definitivos"))
    if d.get("tag"):
        partes.append(f"tag {d['tag']}")
    return " · ".join(partes)


def _enviar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    if d.get("ok"):
        return f"HEAD e tag {d.get('tag', '—')} enviados ao remoto"
    return f"Falhou: {_curto(d.get('erro', '—'), 120)}"


def _devolver(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"{d.get('pergunta', '—')} aberta na rodada {d.get('rodada', '—')}: {_curto(d.get('motivo', '—'), 100)}"


def _requisito_revisado(d: Mapping[str, object], e: EventoAuditoria) -> str:
    requisitos: list[str] = list(d.get("requisitos") or [])  # type: ignore[call-overload]
    voltou = "voltou" if len(requisitos) == 1 else "voltaram"
    return f"{', '.join(requisitos)} {voltou} a rascunho por mudança em {d.get('origem', '—')}; falta concluir de novo"


def _publicar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    requisitos = len(d.get("requisitos") or [])  # type: ignore[arg-type]
    chave = d.get("chave_rastreador")
    return f"{_plural(requisitos, 'requisito publicado', 'requisitos publicados')}" + (
        f" no rastreador {chave}" if chave else ""
    )


def _llm(d: Mapping[str, object], e: EventoAuditoria) -> str:
    """Tarefa, modelo, tokens e custo já aparecem nos campos do uso; o resumo só diz a falha."""
    if e.uso_llm is None:
        return rotulo_tarefa(str(d.get("tarefa", e.alvo or "")))
    if e.uso_llm.sucesso:
        return ""
    status = f", HTTP {d['status']}" if "status" in d else ""
    return f"O modelo não respondeu ({d.get('erro', 'erro')}{status})"


def _config_alterar(d: Mapping[str, object], e: EventoAuditoria) -> str:
    if e.alvo == "custos:usd_brl":
        taxa = d.get("usd_brl")
        return (
            "Câmbio removido"
            if taxa is None
            else f"Câmbio definido: US$ 1 = R$ {str(taxa).replace('.', ',')}"
        )
    if "de" in d and "para" in d:
        return f"De {d['de'] or '—'} para {d['para']}"
    if e.alvo == "permissoes" and isinstance(d.get("depois"), list):
        return f"Permissões: {len(d.get('antes') or [])} linha(s) antes, {len(d['depois'])} depois"
    if e.alvo == "repositorio" and isinstance(d.get("depois"), dict):
        antes, depois = d.get("antes") or {}, d["depois"]
        return f"Repositório: {antes.get('provedor', '—')} para {depois.get('provedor')}; credencial {d.get('credencial')}"
    campos = ", ".join(sorted(d)) or "sem campos"
    return f"{e.alvo or 'Configuração'}: {campos}"


def _config_teste(d: Mapping[str, object], e: EventoAuditoria) -> str:
    destino = (e.alvo or "").split(":", 1)[-1]
    if d.get("ok"):
        return f"{destino} respondeu em {milhar(int(d.get('latencia_ms') or 0))} ms"  # type: ignore[call-overload]
    return f"{destino} falhou ({d.get('causa') or 'sem causa'})"


def _login(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return "Sessão aberta pela pessoa"


def _login_falhou(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return f"Motivo: {_curto(d.get('motivo', '—'))}"


def _logout(d: Mapping[str, object], e: EventoAuditoria) -> str:
    return "Sessão encerrada pela pessoa"


def _generico(d: Mapping[str, object], e: EventoAuditoria) -> str:
    simples = [f"{k}: {_curto(v, 40)}" for k, v in d.items() if isinstance(v, str | int | float | bool)]
    return " · ".join(simples[:4])


RESUMOS: dict[str, Callable[[Mapping[str, object], EventoAuditoria], str]] = {
    "projeto.criar": _projeto_criar,
    "projeto.trocar_origin": lambda d, e: (
        f"{', '.join(d.get('anterior') or ['—'])} deu lugar a {d.get('novo')}"
    ),
    "entrevista.criar": _entrevista_criar,
    "entrevista.analisar": _entrevista_analisar,
    "entrevista.confirmar": _confirmar,
    "entrevista.reabrir": lambda d, e: "A entrevista volta a receber respostas",
    "entrevista.aceitar": _aceitar,
    "entrevista.devolver": _devolver,
    "entrevista.requisito_revisado": _requisito_revisado,
    "entrevista.publicar": _publicar,
    "entrevista.enviar": _enviar,
    "entrevista.propor_verdades": _propor_verdades,
    "verdade.vigente": _verdade_vigente,
    "verdade.encerrada": _verdade_encerrada,
    "entrevista.propor_skill": _propor_skill,
    "skill.vigente": _skill_vigente,
    "transcricao.carregar": _transcricao,
    "questionamento.iniciar": _questionamento_iniciar,
    "questionamento.rodada": _rodada,
    "questionamento.confrontar": _confrontar,
    "pergunta.responder": _responder,
    "pergunta.resolver_fonte": _resolver_fonte,
    "pergunta.alterar": _alterar,
    "pergunta.reaberta": _reaberta,
    "pergunta.suspensa": _suspensa,
    "pergunta.retomada": _retomada,
    "pergunta.nova": _nova,
    "pergunta.impacto_avaliado": _impacto,
    "pergunta.rascunho": _rascunho,
    "decisao.substituida": _substituida,
    "requisito.transicionar": _transicionar,
    "requisito.revisado": _transicionar,
    "requisito.rejeitado_ignorado": _rejeitado_ignorado,
    ACAO_LLM: _llm,
    "config.alterar": _config_alterar,
    "config.testar_llm": _config_teste,
    "config.testar_conexao": _config_teste,
    "config.testar_repositorio": _config_teste,
    "auth.login": _login,
    "auth.login_falhou": _login_falhou,
    "auth.logout": _logout,
}


def resumo(e: EventoAuditoria) -> str:
    try:
        return RESUMOS.get(e.acao, _generico)(e.detalhes, e)
    except (TypeError, ValueError, AttributeError):
        # Detalhes de outra versão do log: o resumo cai no genérico e os detalhes completos seguem visíveis.
        return _generico(e.detalhes, e)


# ---------- links para os artefatos ----------


@dataclass(frozen=True)
class Link:
    texto: str
    href: str | None = None


_ROTAS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(RF|RNF|RN)-\d{4}$"), "requisitos"),
    (re.compile(r"^(PRC|SEQ|WFL|JOR)-\d{4}$"), "diagramas"),
    (re.compile(r"^DEC-\d{4}$"), "decisoes"),
    (re.compile(r"^ENT-\d{4}$"), "entrevistas"),
    (re.compile(r"^PRG-\d{4}$"), "perguntas"),
)
_TRANSCRICAO = re.compile(r"^TRN-\d{4}$")
_ABA_CONFIG = {
    "llm": "llm",
    "conexao": "conexoes",
    "publicacao": "conexoes",
    "custos": "custos",
    "repositorio": "repositorio",
}
_RELACIONADOS = (
    "decisao_id",
    "decisao_anterior",
    "decisao_substituida",
    "decisao_revogada",
    "nova",
    "pergunta_id",
)
_RELACIONADOS_LISTA = ("requisitos", "perguntas", "aguarda", "itens_alterados")
MAX_RELACIONADOS = 8


def href_artefato(projeto_id: str | None, id_: str, entrevista_id: str | None = None) -> str | None:
    """URL estável do artefato (ver `docs/adr/0001-visao-colaborativa.md`); a transcrição abre na entrevista."""
    if projeto_id is None:
        return None
    if id_ == projeto_id:
        return f"/projetos/{projeto_id}"
    for padrao, rota in _ROTAS:
        if padrao.match(id_):
            return f"/projetos/{projeto_id}/{rota}/{id_}"
    if _TRANSCRICAO.match(id_) and entrevista_id:
        return f"/projetos/{projeto_id}/entrevistas/{entrevista_id}#{id_}"
    return None


def _alvo(e: EventoAuditoria) -> Link | None:
    if e.alvo is None:
        return None
    if e.acao == ACAO_LLM:
        return Link(rotulo_tarefa(e.alvo))
    if e.acao.startswith("config."):
        aba = _ABA_CONFIG.get(e.alvo.split(":", 1)[0])
        return Link(e.alvo, f"/configuracoes/{aba}" if aba else None)
    return Link(e.alvo, href_artefato(e.projeto, e.alvo, e.entrevista_id))


def _relacionados(e: EventoAuditoria) -> list[Link]:
    ids: list[str] = [str(e.detalhes[k]) for k in _RELACIONADOS if isinstance(e.detalhes.get(k), str)]
    for k in _RELACIONADOS_LISTA:
        valor = e.detalhes.get(k)
        if isinstance(valor, list):
            ids.extend(str(v) for v in valor if isinstance(v, str))
    vistos = {e.alvo, e.entrevista_id}
    saida = []
    for id_ in ids:
        href = href_artefato(e.projeto, id_, e.entrevista_id)
        if href and id_ not in vistos:
            vistos.add(id_)
            saida.append(Link(id_, href))
    return saida


# ---------- filtros pela URL ----------

_ACAO = re.compile(r"^[a-z_]{1,40}(\.[a-z_]{1,40})?$")
_ENTREVISTA = re.compile(r"^ENT-\d{4}$")


@dataclass(frozen=True)
class Filtros:
    usuario: str | None = None
    acao: str | None = None  # família (`pergunta`) ou ação exata (`pergunta.alterar`)
    entrevista: str | None = None
    desde: date | None = None
    ate: date | None = None
    limite: int = PASSO

    @property
    def ativos(self) -> bool:
        return any((self.usuario, self.acao, self.entrevista, self.desde, self.ate))

    def consulta(self) -> dict[str, object]:
        """Argumentos de `LogAuditoria.consultar`. O período é em dias UTC, com o último dia inteiro."""
        return {
            "usuario": self.usuario,
            "acao": self.acao,
            "entrevista_id": self.entrevista,
            "desde": datetime.combine(self.desde, time.min, UTC) if self.desde else None,
            "ate": datetime.combine(self.ate, time.max, UTC) if self.ate else None,
        }

    def query(self, **troca: object) -> str:
        """Query string destes filtros, com `troca` por cima; vazio e o limite padrão ficam fora."""
        f = replace(self, **troca)  # type: ignore[arg-type]
        pares = {
            "usuario": f.usuario,
            "acao": f.acao,
            "entrevista": f.entrevista,
            "desde": f.desde.isoformat() if f.desde else None,
            "ate": f.ate.isoformat() if f.ate else None,
            "limite": f.limite if f.limite != PASSO else None,
        }
        return urlencode({k: v for k, v in pares.items() if v is not None})


def _data(valor: str, nome: str, erros: list[str]) -> date | None:
    try:
        return date.fromisoformat(valor)
    except ValueError:
        erros.append(f"A data “{_curto(valor, 20)}” em “{nome}” não foi entendida: use o seletor de data.")
        return None


def filtros_da_query(q: Mapping[str, str], *, com_entrevista: bool = True) -> tuple[Filtros, list[str]]:
    """Fronteira da URL: texto cru vira `Filtros`. Valor inválido é ignorado e vira um aviso em pt-BR."""
    erros: list[str] = []

    def texto(chave: str) -> str | None:
        valor = (q.get(chave) or "").strip()
        return valor or None

    usuario = texto("usuario")
    if usuario and len(usuario) > 120:
        erros.append("O filtro de pessoa é longo demais e foi ignorado.")
        usuario = None
    acao = texto("acao")
    if acao and not _ACAO.match(acao):
        erros.append(f"A ação “{_curto(acao, 40)}” não existe e foi ignorada.")
        acao = None
    entrevista = texto("entrevista") if com_entrevista else None
    if entrevista and not _ENTREVISTA.match(entrevista):
        erros.append(f"A entrevista “{_curto(entrevista, 20)}” não existe e foi ignorada.")
        entrevista = None
    desde = _data(v, "desde", erros) if (v := texto("desde")) else None
    ate = _data(v, "até", erros) if (v := texto("ate")) else None
    if desde and ate and desde > ate:
        erros.append("A data inicial vem depois da final: nenhum evento cabe nesse período.")
    try:
        limite = int(texto("limite") or PASSO)
    except ValueError:
        limite = PASSO
    limite = min(max(limite, PASSO), LIMITE_MAXIMO)
    return Filtros(usuario, acao, entrevista, desde, ate, limite), erros


@dataclass(frozen=True)
class GrupoAcoes:
    familia: Familia
    acoes: list[tuple[str, str]]  # (ação, rótulo)


def opcoes_acao(presentes: Iterable[str], selecionada: str | None = None) -> list[GrupoAcoes]:
    """Ações do log agrupadas por família, na ordem do registro. A selecionada entra mesmo sem eventos."""
    acoes = set(presentes) | ({selecionada} if selecionada and "." in selecionada else set())
    ordem = {a: i for i, a in enumerate(ACOES)}
    grupos: dict[str, list[str]] = {}
    for a in acoes:
        grupos.setdefault(familia_de(a).chave, []).append(a)
    if selecionada and "." not in selecionada:
        grupos.setdefault(selecionada if selecionada in FAMILIAS else OUTROS.chave, [])
    ordem_familias = [*FAMILIAS, OUTROS.chave]
    return [
        GrupoAcoes(
            FAMILIAS.get(chave, OUTROS),
            [(a, rotulo_acao(a)) for a in sorted(grupos[chave], key=lambda a: (ordem.get(a, len(ordem)), a))],
        )
        for chave in ordem_familias
        if chave in grupos
    ]


# ---------- linha do tempo ----------


@dataclass(frozen=True)
class ItemEvento:
    linha: int  # número da linha no arquivo, a partir de 1
    evento: EventoAuditoria
    rotulo: str
    familia: Familia
    tom: str
    falhou: bool
    resumo: str
    alvo: Link | None
    relacionados: list[Link]
    tarefa: str | None  # rótulo da tarefa, só em chamada ao modelo
    detalhes_json: str
    quebrado: bool = False

    @property
    def hora(self) -> str:
        return self.evento.ts.astimezone(UTC).strftime("%H:%M:%S")


@dataclass(frozen=True)
class Dia:
    data: date
    rotulo: str
    itens: list[ItemEvento] = field(default_factory=list)


DIAS_SEMANA = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)
MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip


def data_extensa(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def rotulo_dia(d: date, hoje: date) -> str:
    """Hoje, Ontem ou o dia da semana, sempre com a data por extenso."""
    distancia = (hoje - d).days
    prefixo = {0: "Hoje", 1: "Ontem"}.get(distancia, DIAS_SEMANA[d.weekday()].capitalize())
    return f"{prefixo}, {data_extensa(d)}"


def apresentar(linha: int, e: EventoAuditoria, quebrada: int | None = None) -> ItemEvento:
    f = familia_de(e.acao)
    erro = falhou(e)
    completos = {"detalhes": e.detalhes} if e.detalhes else {}
    if e.uso_llm is not None:
        completos["uso_llm"] = e.uso_llm.model_dump(mode="json")
    return ItemEvento(
        linha=linha,
        evento=e,
        rotulo=rotulo_acao(e.acao),
        familia=f,
        tom="erro" if erro else f.tom,
        falhou=erro,
        resumo=resumo(e),
        alvo=_alvo(e),
        relacionados=_relacionados(e)[:MAX_RELACIONADOS],
        tarefa=rotulo_tarefa(e.uso_llm.tarefa) if e.uso_llm else None,
        detalhes_json=json.dumps(completos, ensure_ascii=False, indent=2) if completos else "",
        quebrado=linha == quebrada,
    )


def numerar(
    todos: Sequence[EventoAuditoria], filtrados: Sequence[EventoAuditoria]
) -> list[tuple[int, EventoAuditoria]]:
    """Número da linha de cada evento filtrado. `filtrados` é uma subsequência de `todos`, na mesma ordem."""
    saida, i = [], 0
    for e in filtrados:
        while i < len(todos) and todos[i] != e:
            i += 1
        saida.append((i + 1, e))
        i += 1
    return saida


def agrupar_por_dia(itens: Iterable[ItemEvento], hoje: date) -> list[Dia]:
    """Na ordem recebida (a tela manda o mais recente primeiro); um grupo por dia UTC."""
    dias: list[Dia] = []
    for item in itens:
        d = item.evento.ts.astimezone(UTC).date()
        if not dias or dias[-1].data != d:
            dias.append(Dia(d, rotulo_dia(d, hoje)))
        dias[-1].itens.append(item)
    return dias


@dataclass(frozen=True)
class Integridade:
    ok: bool
    linhas: int
    linha: int | None = None
    motivo: str | None = None
    legivel: bool = True  # False: os eventos nem se leem, só o selo aparece


@dataclass(frozen=True)
class VisaoAuditoria:
    filtros: Filtros
    erros: list[str]
    total: int
    filtrados: int
    dias: list[Dia]
    mostrados: int
    integridade: Integridade
    quebrada_visivel: bool
    limite_quebrada: int | None  # limite que põe a linha quebrada na tela, sem filtros
    usuarios: list[str]
    acoes: list[GrupoAcoes]
    entrevistas: list[str]
    por_familia: list[tuple[Familia, int]]
    por_usuario: list[tuple[str, int]]
    contagem: Counter[str]  # eventos por ação, no log inteiro
    chamadas_llm: int
    custo_llm: float
    ultimo: datetime | None

    @property
    def tem_mais(self) -> bool:
        return self.mostrados < self.filtrados


def montar_visao(
    todos: Sequence[EventoAuditoria],
    filtrados: Sequence[EventoAuditoria],
    integridade: Integridade,
    filtros: Filtros,
    erros: Sequence[str],
    hoje: date,
) -> VisaoAuditoria:
    numerados = numerar(todos, filtrados)
    recentes = mais_recentes(numerados)[: filtros.limite]
    itens = [apresentar(n, e, integridade.linha) for n, e in recentes]
    familias = Counter(familia_de(e.acao).chave for e in filtrados)
    llm = [e.uso_llm for e in todos if e.acao == ACAO_LLM and e.uso_llm is not None]
    return VisaoAuditoria(
        filtros=filtros,
        erros=list(erros),
        total=len(todos),
        filtrados=len(filtrados),
        dias=agrupar_por_dia(itens, hoje),
        mostrados=len(itens),
        integridade=integridade,
        quebrada_visivel=any(i.quebrado for i in itens),
        limite_quebrada=_limite_para_linha(todos, integridade.linha),
        usuarios=sorted({e.usuario for e in todos}),
        acoes=opcoes_acao((e.acao for e in todos), filtros.acao),
        entrevistas=sorted({e.entrevista_id for e in todos if e.entrevista_id}),
        por_familia=[(FAMILIAS.get(k, OUTROS), n) for k, n in familias.most_common()],
        por_usuario=Counter(e.usuario for e in filtrados).most_common(6),
        contagem=Counter(e.acao for e in todos),
        chamadas_llm=len(llm),
        custo_llm=round(sum(u.custo_usd for u in llm), 6),
        ultimo=max((e.ts for e in todos), default=None),
    )


def mais_recentes(numerados: Iterable[tuple[int, EventoAuditoria]]) -> list[tuple[int, EventoAuditoria]]:
    """Do mais recente ao mais antigo pela data do evento; empate, a linha de baixo primeiro.

    A ordem do arquivo é a de gravação, e um relógio fora de ordem não pode embaralhar os dias.
    """
    return sorted(numerados, key=lambda par: (par[1].ts, par[0]), reverse=True)


def _limite_para_linha(todos: Sequence[EventoAuditoria], linha: int | None) -> int | None:
    if linha is None or not 0 < linha <= len(todos):
        return None
    ordem = [n for n, _ in mais_recentes(enumerate(todos, start=1))]
    posicao = ordem.index(linha) + 1
    return min(max(PASSO, -(-posicao // PASSO) * PASSO), LIMITE_MAXIMO)


# ---------- perguntas e respostas ----------

ORIGENS_RESPOSTA: dict[str, tuple[str, str, str]] = {
    "area": ("Resposta registrada", "sucesso", "users"),
    "fonte": ("Resolvida pelas fontes", "info", "database"),
    "alteracao": ("Resposta alterada", "alerta", "pencil"),
    "reabertura": ("Reaberta", "roxo", "rotate-ccw"),
}


@dataclass(frozen=True)
class PerguntaAuditada:
    id: str
    titulo: str
    corpo: str
    rodada: int | None
    registros: list[RespostaAuditada]

    @property
    def vigente(self) -> RespostaAuditada | None:
        """A última resposta, se ainda vale; a reabertura deixa a pergunta sem resposta."""
        ultimo = self.registros[-1]
        return None if ultimo.origem == "reabertura" else ultimo


def agrupar_respostas(respostas: Iterable[RespostaAuditada]) -> list[PerguntaAuditada]:
    """Uma entrada por pergunta, na ordem em que cada uma recebeu o primeiro registro."""
    grupos: dict[str, list[RespostaAuditada]] = {}
    for r in respostas:
        grupos.setdefault(r.pergunta_id, []).append(r)
    return [
        PerguntaAuditada(pid, rs[-1].titulo, rs[-1].corpo, next((r.rodada for r in rs if r.rodada), None), rs)
        for pid, rs in grupos.items()
    ]


def contar_origens(respostas: Iterable[RespostaAuditada]) -> dict[str, int]:
    contagem = Counter(r.origem for r in respostas)
    return {o: contagem.get(o, 0) for o in ORIGENS_RESPOSTA}


def href_evidencia(projeto_id: str, evidencia: str | None) -> str | None:
    rota = f"/projetos/{projeto_id}/evidencias?url={quote(evidencia or '', safe='')}"
    return evidencia_href(evidencia, rota)


# ---------- custo ----------


@dataclass(frozen=True)
class LinhaParticipacao:
    linha: LinhaCusto
    rotulo: str
    href: str | None
    fracao: float  # 0 a 100


def tokens(linha: LinhaCusto) -> int:
    return linha.tokens_entrada + linha.tokens_saida + linha.tokens_cache_leitura + linha.tokens_cache_escrita


def por_custo(total: LinhaCusto) -> bool:
    """Participação pelo custo quando há custo; com tudo a zero (ou sem preço), pelos tokens."""
    return total.custo_usd > 0


def participacao(
    linhas: Iterable[LinhaCusto],
    total: LinhaCusto,
    rotular: Callable[[str], str] = str,
    ligar: Callable[[str], str | None] = lambda chave: None,
) -> list[LinhaParticipacao]:
    medir: Callable[[LinhaCusto], float] = (lambda l: l.custo_usd) if por_custo(total) else tokens
    base = medir(total)
    return [
        LinhaParticipacao(
            l, rotular(l.chave), ligar(l.chave), round(100 * medir(l) / base, 1) if base else 0.0
        )
        for l in linhas
    ]


def composicao_tokens(total: LinhaCusto) -> list[dict[str, object]]:
    """Segmentos da barra de composição dos tokens, na ordem da legenda."""
    return [
        {"rotulo": "Entrada", "valor": total.tokens_entrada, "classe": "serie-cat-1"},
        {"rotulo": "Saída", "valor": total.tokens_saida, "classe": "serie-cat-2"},
        {"rotulo": "Cache lido", "valor": total.tokens_cache_leitura, "classe": "serie-cat-3"},
        {"rotulo": "Cache gravado", "valor": total.tokens_cache_escrita, "classe": "serie-cat-4"},
    ]


def periodo(inicio: datetime | None, fim: datetime | None) -> str | None:
    if inicio is None or fim is None:
        return None
    a, b = inicio.astimezone(UTC), fim.astimezone(UTC)
    if a.date() == b.date():
        return f"{a:%d/%m/%Y}, das {a:%H:%M} às {b:%H:%M} UTC"
    return f"De {a:%d/%m/%Y %H:%M} a {b:%d/%m/%Y %H:%M} UTC"
