"""LLM determinístico e offline, para demo e testes.

Lê a mensagem do usuário no formato de `estudio.prompts` e deriva a saída do próprio texto: frases com
gatilhos ("precisa", "deve", "tem que"...) viram requisitos com o trecho literal como fonte.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections.abc import Callable
from difflib import SequenceMatcher

from estudio.domain.models import CategoriaRNF, UsoLLM
from estudio.llm.porta import LLMInfo, RespostaLLM
from estudio.prompts import Linha, ler_usuario

_FRASE = re.compile(r"(?<=[.!?])\s+")
_PAPEL = re.compile(r"\(([^)]+)\)\s*$")
_GATILHOS = ("precisa", "deve", "tem que", "nao pode", "obrigatorio", "prazo", "segundos", "disponivel")
_FORTES = ("tem que", "nao pode", "obrigatorio", "deve")
_PARECIDO = 0.8
_TERMOS = {
    "alçada": "Limite de valor ou de risco até o qual um papel pode aprovar sem escalar.",
    "capital de giro": "Crédito de curto prazo que financia o caixa operacional da empresa.",
    "comitê de crédito": "Colegiado que aprova operações acima da alçada individual.",
    "rating": "Classificação interna de risco de crédito do cliente.",
    "garantia": "Bem ou direito vinculado à operação para reduzir o risco de crédito.",
    "contestação": "Pedido do cliente para revisar uma transação que não reconhece ou com problema.",
    "chargeback": "Estorno de uma transação de cartão pedido pelo emissor à bandeira.",
    "estorno": "Devolução do valor de uma transação ao cliente.",
    "suitability": "Verificação da adequação do produto de investimento ao perfil do cliente.",
    "perfil de investidor": "Classificação do cliente quanto a objetivos, situação financeira e tolerância a risco.",
    "crm": "Sistema de gestão do relacionamento com o cliente.",
    "pix": "Arranjo de pagamentos instantâneos do Banco Central do Brasil.",
    "open finance": "Compartilhamento padronizado de dados e serviços entre instituições, com consentimento.",
}


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))


def _ate_140(frase: str) -> str:
    return frase if len(frase) <= 140 else frase[:137].rstrip() + "..."


def _ator(linha: Linha) -> str:
    falante = linha.segmento.falante
    if not falante:
        return "Área de negócio"
    m = _PAPEL.search(falante)
    return m.group(1).strip() if m else falante


def _frases(linhas: list[Linha]):
    for linha in linhas:
        for frase in _FRASE.split(linha.segmento.texto):
            frase = frase.strip()
            if len(frase) >= 12:
                yield linha, frase


class LLMFake:
    def __init__(self) -> None:
        self.info = LLMInfo("fake", "fake-deterministico-1")
        self.chamadas: list[str] = []

    def gerar_json(self, tarefa: str, sistema: str, usuario: str, schema: dict) -> RespostaLLM:
        """Custo zero informado pelo próprio provedor; tokens estimados em 4 caracteres por token."""
        inicio = time.monotonic()
        self.chamadas.append(tarefa)
        contexto, linhas = ler_usuario(usuario)
        # A pergunta do entrevistador é contexto: o fake não a cita como fonte.
        linhas = [linha for linha in linhas if not linha.segmento.contexto]
        dados = _TAREFAS[tarefa](contexto, linhas)
        uso = UsoLLM(
            provedor=self.info.provedor,
            modelo=self.info.modelo,
            tarefa=tarefa,
            prompt_versao="",
            tokens_entrada=(len(sistema) + len(usuario)) // 4,
            tokens_saida=len(json.dumps(dados, ensure_ascii=False)) // 4,
            custo_usd=0.0,
            custo_origem="provedor",
            duracao_ms=int((time.monotonic() - inicio) * 1000),
        )
        return RespostaLLM(dados, uso)


def _vigente_citado(ctx: dict, frase: str) -> dict | None:
    n = _norm(frase)
    return next(
        (
            v
            for v in ctx.get("requisitos_vigentes", [])
            if SequenceMatcher(None, _norm(v["titulo"]), n).ratio() >= _PARECIDO
        ),
        None,
    )


def _requisitos(ctx: dict, linhas: list[Linha]) -> dict:
    contadores = {"RF": 0, "RNF": 0, "RN": 0}
    vistos: set[str] = set()
    saida = []
    for linha, frase in _frases(linhas):
        n = _norm(frase)
        if not any(g in n for g in _GATILHOS) or n in vistos or _vigente_citado(ctx, frase):
            continue
        vistos.add(n)
        if "segundos" in n or "disponivel" in n:
            tipo, prefixo = "nao_funcional", "RNF"
            categoria = "desempenho" if "segundos" in n else "disponibilidade"
        elif any(g in n for g in ("nao pode", "obrigatorio", "prazo")):
            tipo, prefixo, categoria = "regra_negocio", "RN", None
        else:
            tipo, prefixo, categoria = "funcional", "RF", None
        contadores[prefixo] += 1
        ator = _ator(linha)
        titulo = _ate_140(frase)
        saida.append(
            {
                "id": f"{prefixo}-{contadores[prefixo]:04d}",
                "tipo": tipo,
                "titulo": titulo,
                "descricao": f'{linha.segmento.falante or "A área"} afirmou: "{frase}"',
                "segmento": ctx.get("segmento", "AMBOS"),
                "produto": ctx.get("produto", "não informado"),
                "ator": ator,
                "categoria_rnf": categoria,
                "criterios_aceite": [
                    f"Dado o cenário descrito por {ator} Quando a regra for aplicada Então {frase.rstrip('.!?')}"
                ],
                "prioridade": "must" if any(g in n for g in _FORTES) else "should",
                "fontes": [
                    {
                        "transcricao_id": linha.transcricao_id,
                        "segmento": linha.segmento.n,
                        "trecho": frase,
                        "inicio": linha.segmento.inicio,
                    }
                ],
            }
        )
    return {"requisitos": saida}


def _papeis(linhas: list[Linha]) -> list[str]:
    papeis: list[str] = []
    for linha in linhas:
        ator = _ator(linha)
        if ator not in papeis:
            papeis.append(ator)
    return papeis or ["Área de negócio"]


def _ids_requisitos(ctx: dict, n: int) -> list[str]:
    return [r["id"] for r in ctx.get("requisitos", [])[:n]]


def _processos(ctx: dict, linhas: list[Linha]) -> dict:
    papeis = _papeis(linhas)[:3]
    lanes = [{"id": f"lane{i + 1}", "nome": p} for i, p in enumerate(papeis)]
    l1, l2, l3 = (lanes[min(i, len(lanes) - 1)]["id"] for i in range(3))
    nos = [
        ("n1", "inicio", "Solicitação recebida", l1),
        ("n2", "tarefa_usuario", "Registrar solicitação", l1),
        ("n3", "tarefa_usuario", "Analisar solicitação", l2),
        ("n4", "gateway_exclusivo", "Atende às regras?", l2),
        ("n5", "tarefa_servico", "Efetivar solicitação", l3),
        ("n6", "tarefa_usuario", "Comunicar recusa", l1),
        ("n7", "fim", "Solicitação efetivada", l3),
        ("n8", "fim", "Solicitação recusada", l1),
    ]
    fluxos = [
        ("f1", "n1", "n2", None),
        ("f2", "n2", "n3", None),
        ("f3", "n3", "n4", None),
        ("f4", "n4", "n5", "sim"),
        ("f5", "n4", "n6", "não"),
        ("f6", "n5", "n7", None),
        ("f7", "n6", "n8", None),
    ]
    produto = ctx.get("produto", "não informado")
    return {
        "processos": [
            {
                "id": "PRC-0001",
                "titulo": f"Processo de {produto}",
                "objetivo": f"Atender a solicitação de {produto} descrita na entrevista.",
                "segmento": ctx.get("segmento", "AMBOS"),
                "produto": produto,
                "lanes": lanes,
                "nos": [{"id": i, "tipo": t, "nome": nome, "lane": lane} for i, t, nome, lane in nos],
                "fluxos": [{"id": i, "origem": o, "destino": d, "condicao": c} for i, o, d, c in fluxos],
                "requisitos": _ids_requisitos(ctx, 3),
            }
        ]
    }


def _sequencias(ctx: dict, linhas: list[Linha]) -> dict:
    papeis = _papeis(linhas)[:2]
    atores = [{"id": f"Ator{i + 1}", "nome": p, "tipo": "ator"} for i, p in enumerate(papeis)]
    a1, a2 = atores[0]["id"], atores[-1]["id"]

    def msg(de: str, para: str, texto: str, tipo: str) -> dict:
        return {"kind": "mensagem", "de": de, "para": para, "texto": texto, "tipo": tipo}

    return {
        "sequencias": [
            {
                "id": "SEQ-0001",
                "titulo": f"Solicitação de {ctx.get('produto', 'produto')}",
                "objetivo": "Registrar e decidir a solicitação descrita na entrevista.",
                "participantes": [
                    *atores,
                    {"id": "Sistema", "nome": "Sistema", "tipo": "sistema"},
                    {"id": "Base", "nome": "Base de clientes", "tipo": "banco_dados"},
                ],
                "passos": [
                    msg(a1, "Sistema", "Registra solicitação", "sincrona"),
                    msg("Sistema", "Base", "Consulta dados do cliente", "sincrona"),
                    msg("Base", "Sistema", "Dados do cliente", "retorno"),
                    {
                        "kind": "bloco",
                        "tipo": "alt",
                        "condicao": "Regras atendidas",
                        "passos": [msg("Sistema", a2, "Encaminha para aprovação", "assincrona")],
                        "senao": [msg("Sistema", a1, "Informa pendência", "retorno")],
                        "condicao_senao": "Regras não atendidas",
                    },
                    msg("Sistema", a1, "Confirma resultado", "retorno"),
                ],
                "requisitos": _ids_requisitos(ctx, 2),
            }
        ]
    }


def _workflows(ctx: dict, linhas: list[Linha]) -> dict:
    papeis = _papeis(linhas)
    return {
        "workflows": [
            {
                "id": "WFL-0001",
                "titulo": f"Ciclo de vida da solicitação de {ctx.get('produto', 'produto')}",
                "entidade": f"Solicitação de {ctx.get('produto', 'produto')}",
                "objetivo": "Controlar a situação da solicitação do registro à decisão.",
                "estados": [
                    {"id": "Recebida", "nome": "Recebida", "inicial": True},
                    {"id": "EmAnalise", "nome": "Em análise"},
                    {"id": "Aprovada", "nome": "Aprovada", "final": True},
                    {"id": "Recusada", "nome": "Recusada", "final": True},
                ],
                "transicoes": [
                    {
                        "origem": "Recebida",
                        "destino": "EmAnalise",
                        "evento": "iniciar análise",
                        "ator": papeis[0],
                    },
                    {
                        "origem": "EmAnalise",
                        "destino": "Aprovada",
                        "evento": "aprovar",
                        "guarda": "regras atendidas",
                        "ator": papeis[-1],
                    },
                    {
                        "origem": "EmAnalise",
                        "destino": "Recusada",
                        "evento": "recusar",
                        "guarda": "regras não atendidas",
                    },
                ],
                "requisitos": _ids_requisitos(ctx, 2),
            }
        ]
    }


def _jornadas(ctx: dict, linhas: list[Linha]) -> dict:
    segmento = ctx.get("segmento", "AMBOS")
    produto = ctx.get("produto", "produto")
    papel = _papeis(linhas)[0]
    dor = next((f for _, f in _frases(linhas) if "prazo" in _norm(f)), None)

    def passo(acao: str, ator: str, canal: str, nota: int, **extra) -> dict:
        return {"acao": acao, "ator": ator, "canal": canal, "satisfacao": nota, **extra}

    return {
        "jornadas": [
            {
                "id": "JOR-0001",
                "titulo": f"Jornada de {produto}",
                "persona": f"Cliente {segmento} de {produto}",
                "segmento": segmento,
                "objetivo": f"Obter {produto} com previsibilidade.",
                "etapas": [
                    {
                        "nome": "Solicitação",
                        "passos": [passo(f"Solicita {produto}", "Cliente", "gerente", 3)],
                    },
                    {"nome": "Análise", "passos": [passo("Aguarda análise", papel, "agência", 2, dor=dor)]},
                    {"nome": "Resposta", "passos": [passo("Recebe a resposta", "Cliente", "app", 4)]},
                ],
                "requisitos": _ids_requisitos(ctx, 2),
            }
        ]
    }


def _perguntas(ctx: dict, linhas: list[Linha]) -> dict:
    ent, produto, area = (
        ctx.get("entrevista_id", "ENT-0001"),
        ctx.get("produto", "produto"),
        ctx.get("area", "área"),
    )
    reqs = ctx.get("requisitos", [])
    r1 = reqs[0]["id"] if reqs else None
    afeta1 = [r1] if r1 else []

    def p(n: int, titulo: str, corpo: str, rec: str, natureza: str, dep=(), afeta=(), opcoes=()) -> dict:
        return {
            "id": f"PRG-{n:04d}",
            "entrevista_id": ent,
            "titulo": titulo,
            "corpo": corpo,
            "opcoes": list(opcoes),
            "recomendacao": rec,
            "natureza": natureza,
            "depende_de": list(dep),
            "afeta": list(afeta),
        }

    perguntas = [
        p(
            1,
            f"Existe política vigente que defina as regras de {produto} citadas na entrevista?",
            "A entrevista cita regras sem dizer onde estão documentadas.",
            f"Usar a política vigente de {produto} como referência para os requisitos.",
            "fato",
            afeta=afeta1,
        ),
        p(
            2,
            "Os requisitos obrigatórios citados entram na primeira entrega?",
            "A entrevista não separa o que é essencial do que é desejável.",
            "Incluir na primeira entrega todos os requisitos marcados como must.",
            "decisao",
            afeta=afeta1,
            opcoes=("Sim, todos os must", "Só os regulatórios"),
        ),
        p(
            3,
            f"Quem aprova as exceções às regras de {produto}?",
            "A entrevista menciona exceções sem dono definido.",
            f"Atribuir a aprovação das exceções à área {area}.",
            "decisao",
            dep=("PRG-0001",),
            afeta=afeta1,
        ),
    ]
    for i, r in enumerate(reqs[1:4], start=4):
        perguntas.append(
            p(
                i,
                f"O requisito {r['id']} entra no escopo da primeira entrega?",
                f'Requisito citado: "{r["titulo"]}".',
                f"Manter o requisito {r['id']} no escopo da primeira entrega.",
                "decisao",
                dep=("PRG-0002",),
                afeta=(r["id"],),
            )
        )
    perguntas.append(
        p(
            len(perguntas) + 1,
            f"De qual sistema vêm os dados do cliente que a área de {area} hoje copia de uma tela para outra?",
            "A entrevista cita a cópia manual de dados sem dizer a origem; a área só sabe o nome do sistema.",
            "Ler os dados do cliente do sistema de cadastro corporativo, por integração, sem cópia manual.",
            "tecnica",
            afeta=afeta1,
        )
    )
    ligacoes = []
    for linha, frase in _frases(linhas):
        v = _vigente_citado(ctx, frase)
        if (
            v is None
            or _norm(frase) == _norm(v["titulo"])
            or any(v["id"] in lig["vigentes"] for lig in ligacoes)
        ):
            continue
        n = len(perguntas) + 1
        perguntas.append(
            p(
                n,
                f"O requisito vigente {v['id']} muda com o que foi dito neste ciclo?",
                f'Vigente: "{v["titulo"]}". Neste ciclo ({linha.transcricao_id} #{linha.segmento.n}): "{frase}".',
                f'Atualizar o requisito vigente {v["id"]} para: "{frase}"',
                "decisao",
            )
        )
        ligacoes.append({"pergunta": f"PRG-{n:04d}", "vigentes": [v["id"]]})
    return {"perguntas": perguntas, "ligacoes": ligacoes}


def _sugerir_rnf(ctx: dict, linhas: list[Linha]) -> dict:
    requisitos = ctx.get("requisitos", [])
    cobertas = {
        r.get("categoria_rnf") for r in [*requisitos, *ctx.get("rnf_vigentes", []), *ctx.get("recusadas", [])]
    }
    rf = [r["id"] for r in requisitos if r["tipo"] == "funcional"][:1]
    produto = ctx.get("produto", "produto")
    return {
        "sugestoes": [
            {
                "titulo": f"Atender a {c.nome} em {produto}",
                "descricao": f"O sistema de {produto} atende ao que a lista base pede para {c.nome}.",
                "categoria_rnf": c.value,
                "criterios_aceite": [
                    f"Dado o uso de {produto} Quando a área verificar {c.nome} Então o critério combinado é atendido"
                ],
                "prioridade": "should",
                "ator": "Área de negócio",
                "motivo": f"Nenhum requisito da entrevista trata de {c.nome}.",
                "motivado_por": rf,
            }
            for c in [c for c in CategoriaRNF if c.value not in cobertas][:2]
        ]
    }


def _materializar_rnf(ctx: dict, linhas: list[Linha]) -> dict:
    resposta = ctx["resposta"]
    if _norm(resposta).startswith("nao"):
        return {"adotar": False}
    sugestao = ctx["sugestao"]
    return {"adotar": True, "rnf": {**sugestao, "descricao": f"{sugestao['descricao']} {resposta}"}}


def _glossario(ctx: dict, linhas: list[Linha]) -> dict:
    texto = _norm(" ".join(linha.segmento.texto for linha in linhas))
    return {"termos": _termos_em(texto, ctx.get("entrevista_id"))}


def _termos_em(texto_normalizado: str, fonte: str | None) -> list[dict]:
    return [
        {"termo": termo, "definicao": definicao, "fonte": fonte}
        for termo, definicao in _TERMOS.items()
        if re.search(rf"\b{re.escape(_norm(termo))}\b", texto_normalizado)
    ]


def _incorporar(ctx: dict, linhas: list[Linha]) -> dict:
    decisao = ctx["decisao"]
    requisitos = []
    for r in ctx.get("requisitos", []):
        requisitos.append(
            {
                **r,
                "descricao": f"{r['descricao']}\n\nDecisão {decisao['id']}: {decisao['decisao']}",
                "decisoes": [*r.get("decisoes", []), decisao["id"]],
            }
        )
    texto = _norm(f"{decisao['titulo']} {decisao['decisao']}")
    return {"requisitos": requisitos, "glossario": _termos_em(texto, decisao["id"])}


def _avaliar_impacto(ctx: dict, linhas: list[Linha]) -> dict:
    """Previsível: reabre os dependentes diretos da alterada e mantém os indiretos. Uma resposta nova que
    fala em exceção abre uma pergunta nova."""
    alterada = ctx["pergunta_alterada"]
    veredictos = [
        {
            "pergunta_id": d["id"],
            "acao": "reabrir" if alterada["id"] in d["depende_de"] else "manter",
            "justificativa": (
                f"depende direto de {alterada['id']}, que mudou"
                if alterada["id"] in d["depende_de"]
                else f"só depende de {alterada['id']} de forma indireta"
            ),
        }
        for d in ctx.get("descendentes", [])
    ]
    novas = []
    if "excecao" in _norm(alterada["resposta_nova"]):
        novas.append(
            {
                "id": "PRG-0001",
                "entrevista_id": alterada.get("entrevista_id", "ENT-0001"),
                "titulo": f"Quem aprova a exceção prevista na nova resposta de {alterada['id']}?",
                "corpo": f"A resposta nova de {alterada['id']} admite exceção sem dono.",
                "recomendacao": "Atribuir a aprovação da exceção ao comitê de crédito.",
                "natureza": "decisao",
                "depende_de": [alterada["id"]],
                "afeta": alterada.get("afeta", [])[:1],
            }
        )
    return {"veredictos": veredictos, "novas_perguntas": novas}


def _resolver_fato(ctx: dict, linhas: list[Linha]) -> dict:
    resultados = ctx.get("resultados", [])
    if not resultados:
        return {"resolvida": False, "resposta": "Nenhum resultado nas fontes.", "evidencia": ""}
    r = resultados[0]
    return {"resolvida": True, "resposta": r["trecho"], "evidencia": r.get("url") or r.get("ref", "")}


_ROTEIRO = (
    "Quem participa desse processo hoje, e em que ordem cada um age?",
    "Que regras, limites ou prazos a solução precisa respeitar?",
    "O que acontece quando algo foge da regra, e quem decide a exceção?",
)
_PROPOR_ENCERRAR = (
    "Acho que já tenho o suficiente para a análise: quem participa, as regras e as exceções que você citou. "
    "Posso encerrar a entrevista?"
)
_CHEGA = re.compile(r"\b(basta|chega|so isso|encerr\w*)\b")


def _enquadrar(ctx: dict, linhas: list[Linha]) -> dict:
    intencao, projeto = ctx["intencao"], ctx.get("projeto", {})
    texto = _norm(intencao)
    produtos = projeto.get("produtos") or ["não informado"]
    primeira = _FRASE.split(intencao.strip())[0].rstrip(".!?")
    titulo = primeira[:1].upper() + primeira[1:]
    segmento = (
        "PJ"
        if re.search(r"\b(pj|empresas?|cnpj)\b", texto)
        else "PF"
        if re.search(r"\b(pf|pessoa fisica)\b", texto)
        else projeto.get("segmento", "AMBOS")
    )
    return {
        "titulo": _ate_140(titulo) if len(titulo) >= 5 else f"Entrevista sobre {produtos[0]}",
        "area": ctx.get("entrevista", {}).get("area") or projeto.get("nome", "Área de negócio"),
        "produto": next((p for p in produtos if _norm(p) in texto), produtos[0]),
        "segmento": segmento,
    }


_GATILHOS_VERDADE = ("toda ", "todo ", "sempre", "nunca", "obrigatori", "so pode", "proibid")


def _verdades(ctx: dict, linhas: list[Linha]) -> dict:
    """Uma verdade por frase de regra geral; o fake não troca as vigentes."""
    return {
        "verdades": [
            {
                "texto": frase,
                "fontes": [
                    {"transcricao_id": linha.transcricao_id, "segmento": linha.segmento.n, "trecho": frase}
                ],
            }
            for linha, frase in _frases(linhas)
            if any(g in _norm(frase) for g in _GATILHOS_VERDADE)
        ],
        "revogadas": [],
    }


# A primeira seção cujo gatilho aparece fica com a frase: a exceção e o papel citam a regra que qualificam.
_GATILHOS_SKILL = (
    ("pergunta", ("pergunte", "perguntar")),
    ("uso", ("use este guia", "use quando", "serve para")),
    ("termo", ("quer dizer", "significa", "e a sigla")),
    ("erro_comum", ("erro comum", "confund", "costuma errar")),
    ("excecao", ("exceto", "salvo", "a nao ser", "excecao")),
    ("papel", ("quem decide", "quem aprova", "decide se", "responsavel por")),
    ("regra", _GATILHOS_VERDADE),
)


def _skill_projeto(ctx: dict, linhas: list[Linha]) -> dict:
    """Um item por frase que traz um gatilho; o fake não troca nem retira os vigentes."""
    vigentes = {_norm(i["texto"]) for i in ctx.get("itens_vigentes", [])}
    itens = []
    for linha, frase in _frases(linhas):
        n = _norm(frase)
        secao = next((s for s, gatilhos in _GATILHOS_SKILL if any(g in n for g in gatilhos)), None)
        if secao is None or n in vigentes:
            continue
        fonte = {"transcricao_id": linha.transcricao_id, "segmento": linha.segmento.n, "trecho": frase}
        itens.append({"secao": secao, "texto": frase, "fontes": [fonte]})
    return {"itens": itens, "retirados": []}


def _ilustrar(ctx: dict, linhas: list[Linha]) -> dict:
    produto = ctx.get("enquadramento", {}).get("produto") or "produto"
    (processo,) = _processos({**ctx, "produto": produto, "requisitos": []}, linhas)["processos"]
    processo["titulo"] = f"Como entendi o fluxo de {produto}"
    return {
        "legenda": f"Fluxo de {produto} como entendi até aqui. Corrija o que estiver errado.",
        "processo": processo,
    }


def _entrevistar(ctx: dict, linhas: list[Linha]) -> dict:
    da_pessoa = [h["texto"] for h in ctx.get("historico", []) if h["de"] == "pessoa"]
    respostas = da_pessoa[1:]
    ultima = respostas[-1] if respostas else None
    basta = len(respostas) >= len(_ROTEIRO) or bool(ultima and _CHEGA.search(_norm(ultima)))
    levantado = list(ctx.get("levantado", []))
    if ultima:
        levantado.append(_FRASE.split(ultima.strip())[0][:160])
    pendentes = [t["id"] for t in ctx.get("checklist", []) if t["situacao"] == "pendente"]
    por_resposta = -(-len(ctx.get("checklist", [])) // len(_ROTEIRO))
    cobertos = pendentes if basta else pendentes[:por_resposta] if ultima else []
    situacao = "nao_sabe" if basta else "coberto"
    return {
        "pergunta": _PROPOR_ENCERRAR if basta else _ROTEIRO[len(respostas)],
        "levantado": levantado,
        "basta": basta,
        "ilustrar": len(respostas) == 1,
        "cobertura": [{"item": i, "situacao": situacao} for i in cobertos],
    }


_TAREFAS: dict[str, Callable[[dict, list[Linha]], dict]] = {
    "requisitos": _requisitos,
    "processos": _processos,
    "sequencias": _sequencias,
    "workflows": _workflows,
    "jornadas": _jornadas,
    "aceite_processos": _processos,
    "aceite_sequencias": _sequencias,
    "aceite_workflows": _workflows,
    "aceite_jornadas": _jornadas,
    "perguntas": _perguntas,
    "sugerir_rnf": _sugerir_rnf,
    "materializar_rnf": _materializar_rnf,
    "glossario": _glossario,
    "incorporar_resposta": _incorporar,
    "resolver_fato": _resolver_fato,
    "avaliar_impacto": _avaliar_impacto,
    "confrontar": lambda ctx, linhas: {"achados": [], "cenarios": []},
    "enquadrar": _enquadrar,
    "entrevistar": _entrevistar,
    "entrevistar_fundacao": _entrevistar,
    "entrevistar_skill": _entrevistar,
    "ilustrar": _ilustrar,
    "verdades": _verdades,
    "skill_projeto": _skill_projeto,
    "teste_conexao": lambda ctx, linhas: {"ok": True},
}
