from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi import Path as PathParam
from fastapi.responses import HTMLResponse, JSONResponse, Response
from markupsafe import Markup
from pydantic import SecretStr

from estudio import progresso
from estudio.config import (
    Campo,
    CampoVisao,
    ConexaoVisao,
    ConfiguracaoNegada,
    ConfiguracaoStore,
    Descritor,
    ErroConfiguracao,
    PerfilVisao,
    ResultadoTeste,
)
from estudio.config.permissoes import (
    QUEM_POR_MODO,
    ROTULOS_PAPEL,
    ROTULOS_QUEM,
    Concessao,
    TipoQuem,
    VersaoAntiga,
)
from estudio.config.repositorio import MARCADOR, PROVEDORES_GIT, AcaoCredencial, TrocarCredencial
from estudio.domain.models import Papel, Usuario
from estudio.llm import PRECOS_PADRAO, TAREFA_TESTE, Preco
from estudio.servicos import Estudio
from estudio.store.workspace import SLUG, NaoEncontrado
from estudio.tarefas import Executor, Resultado, Tarefa
from estudio.web.apresentacao import ROTULOS_ETAPAS
from estudio.web.base import EstudioDep, TarefasDep, avisar, ir, pagina, templates, url_tarefa, usuario_atual
from estudio.web.seguranca import CAMPO_CSRF

log = logging.getLogger("estudio.web")
router = APIRouter(prefix="/configuracoes")

TIPO_TESTE_LLM = "testar_llm"
SESSAO_TESTE_CONEXAO = "teste_conexao"
SESSAO_TESTE_REPOSITORIO = "teste_repositorio"
LINHAS_EM_BRANCO = 3
MAX_LINHAS = 500
# Cada linha de permissão manda tipo, valor, remover e uma caixa por papel; o formulário, csrf, linhas e versao.
CAMPOS_POR_ROTA = {"/configuracoes/permissoes": MAX_LINHAS * (3 + len(ROTULOS_PAPEL)) + 3}
TipoDescritor = Annotated[str, PathParam(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
TarefaId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{32}$")]

AVISO_REMONTAGEM = (
    "Configuração salva, mas o Estúdio não conseguiu montar o provedor ativo: {motivo}. "
    "Ele segue com a configuração anterior até você corrigir."
)

# ---------- apresentação: rótulo, tipo de selo e ícone ----------

ORIGENS: dict[str, tuple[str, str, str]] = {
    "ambiente": ("Variável de ambiente", "roxo", "lock"),
    "arquivo": ("Salvo nesta tela", "info", "file-check"),
    "padrao": ("Padrão do Estúdio", "", "circle-dashed"),
    "vazio": ("Não definido", "", "circle-dashed"),
}
PAPEIS: dict[str, tuple[str, str]] = {
    "fonte": ("Fonte de fatos", "search"),
    "rastreador": ("Rastreador", "list-checks"),
    "wiki": ("Wiki", "book-open"),
}
# Causa de um teste que falhou: título curto e ícone. O limite de taxa leva relógio e tom de alerta.
CAUSAS: dict[str, tuple[str, str]] = {
    "configuracao": ("Configuração incompleta", "settings"),
    "autenticacao": ("Credencial recusada", "key-round"),
    "nao_encontrado": ("Endereço ou modelo não encontrado", "search"),
    "limite_taxa": ("Limite de requisições atingido", "clock"),
    "indisponivel": ("Serviço indisponível", "circle-pause"),
    "rede": ("Sem conexão com o endereço", "plug"),
    "resposta_invalida": ("Resposta fora do formato esperado", "circle-help"),
    "provedor": ("O provedor não completou a chamada", "circle-x"),
    "redirecionado": ("O endereço redireciona para outro", "route"),
    "recusado": ("O servidor recusou a operação", "ban"),
}
CAMPOS_PRECO: list[tuple[str, str]] = [
    ("entrada", "Entrada"),
    ("saida", "Saída"),
    ("cache_leitura", "Leitura de cache"),
    ("cache_escrita", "Escrita de cache"),
]


# ---------- formato dos dados da tela ----------


def _frase(texto: str) -> str:
    texto = texto.strip().rstrip(".")
    return f"{texto[:1].upper()}{texto[1:]}."


@dataclass(frozen=True)
class ErroTela:
    """Erro devolvido na própria tela: o cartão (`alvo`), o campo destacado e o que a pessoa digitou."""

    alvo: str
    mensagem: str  # frase completa, para o aviso do cartão
    campo: str | None = None
    no_campo: str = ""  # a mesma frase sem o nome do conector, ao lado do campo
    digitado: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def de(
        cls, e: ErroConfiguracao, alvo: str, digitado: Mapping[str, str] | None = None, rotulo: str = ""
    ) -> ErroTela:
        texto = str(e)
        curto = texto.removeprefix(f"{rotulo}: ") if rotulo else texto
        return cls(alvo, _frase(texto), e.campo, _frase(curto), dict(digitado or {}))


@dataclass(frozen=True)
class Cartao:
    """Um descritor dos metadados cruzado com a visão dele: tudo o que o macro de formulário desenha."""

    id: str  # âncora do cartão e prefixo dos ids dos campos
    desc: Descritor
    visao: PerfilVisao | ConexaoVisao
    erro: ErroTela | None = None

    @property
    def pares(self) -> list[tuple[Campo, CampoVisao]]:
        por_nome = {v.nome: v for v in self.visao.campos}
        return [(c, por_nome[c.nome]) for c in self.desc.campos]

    def valor(self, nome: str) -> str:
        """Depois de um erro, o que a pessoa digitou. Senão, o valor salvo nesta tela; o padrão fica no placeholder."""
        if self.erro is not None and nome in self.erro.digitado:
            return self.erro.digitado[nome]
        v = next((v for v in self.visao.campos if v.nome == nome), None)
        return (v.valor or "") if v is not None and v.origem == "arquivo" else ""

    def modelo_da_tarefa(self, tarefa: str) -> str:
        chave = f"tarefa:{tarefa}"
        if self.erro is not None and chave in self.erro.digitado:
            return self.erro.digitado[chave]
        return getattr(self.visao, "modelos_por_tarefa", {}).get(tarefa, "")

    def com_erro(self, nome: str) -> bool:
        return self.erro is not None and self.erro.campo == nome


def _cartoes(
    prefixo: str, descritores: Sequence[Descritor], visoes: Sequence[Any], erro: ErroTela | None
) -> list[Cartao]:
    por_tipo = {v.tipo: v for v in visoes}
    return [
        Cartao(
            f"{prefixo}-{d.tipo}",
            d,
            por_tipo[d.tipo],
            erro if erro is not None and erro.alvo == f"{prefixo}-{d.tipo}" else None,
        )
        for d in descritores
    ]


# ---------- dependências e peças comuns ----------


def admin_atual(request: Request) -> Usuario:
    usuario = usuario_atual(request)
    if Papel.ADMIN not in usuario.papeis:
        raise ConfiguracaoNegada(f"{usuario.login} tentou abrir {request.url.path}: só o papel admin")
    return usuario


AdminDep = Annotated[Usuario, Depends(admin_atual)]


def _store(estudio: Estudio) -> ConfiguracaoStore:
    if estudio.configuracao is None:
        raise ErroConfiguracao("este Estúdio foi montado sem a configuração salva; reinicie o servidor")
    return estudio.configuracao


def _descritor(descritores: Sequence[Descritor], tipo: str) -> Descritor:
    desc = next((d for d in descritores if d.tipo == tipo), None)
    if desc is None:
        raise NaoEncontrado(f"configuração desconhecida: {tipo}")
    return desc


def _form(request: Request) -> dict[str, str]:
    return {k: v for k, v in request.state.form.items() if isinstance(v, str) and k != CAMPO_CSRF}


def _quer_json(request: Request) -> bool:
    return request.headers.get("accept", "").startswith("application/json")


def _campos_do_form(desc: Descritor, form: Mapping[str, str]) -> tuple[dict[str, str], dict[str, str | None]]:
    """Campos e segredos do descritor. Segredo em branco fica como está; "remover" apaga o salvo.

    Campo que vem de variável de ambiente sai na tela sem `name`, então não chega aqui."""
    campos: dict[str, str] = {}
    segredos: dict[str, str | None] = {}
    for c in desc.campos:
        if c.tipo == "segredo":
            if form.get(f"remover:{c.nome}"):
                segredos[c.nome] = None
            elif valor := form.get(c.nome, "").strip():
                segredos[c.nome] = valor
        elif c.nome in form:
            campos[c.nome] = form[c.nome]
    return campos, segredos


def _numero(form: Mapping[str, str], nome: str, rotulo: str) -> float | None:
    """Número digitado em pt-BR (vírgula ou ponto). Vazio vira `None`."""
    texto = form.get(nome, "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        valor = float(texto)
    except ValueError:
        raise ErroConfiguracao(f"{rotulo} precisa ser um número, como 5,42", campo=nome) from None
    if not math.isfinite(valor) or valor < 0:
        raise ErroConfiguracao(f"{rotulo} precisa ser um número maior ou igual a zero", campo=nome)
    return valor


def _remontar(request: Request, estudio: Estudio, sucesso: str, destino: str) -> Response:
    """Remonta LLM e conectores. Se não der, a mudança fica salva e a tela avisa por quê."""
    try:
        estudio.recarregar_configuracao()
    except ValueError as e:  # ErroConfiguracao e as recusas das fábricas, como o Claude Code ausente
        log.warning("configuração salva, mas a remontagem falhou: %s", e)
        avisar(request, AVISO_REMONTAGEM.format(motivo=str(e).strip().rstrip(".")), "alerta")
    else:
        avisar(request, sucesso)
    return ir(destino)


def _mudar(
    request: Request,
    estudio: Estudio,
    mudanca: Callable[[], None],
    *,
    sucesso: str,
    destino: str,
    tela: Callable[[ErroTela], Response],
    alvo: str,
    digitado: Mapping[str, str] | None = None,
    rotulo: str = "",
) -> Response:
    try:
        mudanca()
    except ErroConfiguracao as e:
        return tela(ErroTela.de(e, alvo, digitado, rotulo))
    return _remontar(request, estudio, sucesso, destino)


def _macro(nome: str) -> Callable[..., Markup]:
    return getattr(templates.env.get_template("_configuracoes.html").module, nome)


def _contexto(ativa: str, **extra: Any) -> dict[str, Any]:
    return {
        "secao": "configuracoes",
        "aba": ativa,
        "origens": ORIGENS,
        "papeis": PAPEIS,
        "causas": CAUSAS,
        **extra,
    }


# ---------- início ----------


@router.get("")
def inicio(admin: AdminDep) -> Response:
    return ir("/configuracoes/llm")


# ---------- modelo de linguagem ----------


def _ultimos_testes(executor: Executor, login: str) -> dict[str, Tarefa]:
    """O teste mais recente da pessoa para cada perfil de LLM. O perfil vai no tipo da tarefa."""
    ultimos: dict[str, Tarefa] = {}
    for t in executor.recentes_de(login, limite=50):
        tipo, _, perfil = t.tipo.partition(":")
        if tipo == TIPO_TESTE_LLM:
            ultimos.setdefault(perfil, t)
    return ultimos


def _tela_llm(
    request: Request,
    estudio: Estudio,
    admin: Usuario,
    executor: Executor,
    erro: ErroTela | None = None,
    status: int = 200,
) -> Response:
    store = _store(estudio)
    meta, visao = store.metadados(), store.visao()
    cartoes = _cartoes("llm", meta.llm, visao.perfis, erro)
    ativo = next(c for c in cartoes if c.visao.ativo)
    return pagina(
        request,
        "configuracoes_llm.html",
        _contexto(
            "llm",
            visao=visao,
            cartoes=cartoes,
            ativo=ativo,
            tarefas_llm=meta.tarefas,
            testes=_ultimos_testes(executor, admin.login),
            em_execucao=estudio.llm.info,
        ),
        status,
    )


@router.get("/llm")
def llm(request: Request, admin: AdminDep, estudio: EstudioDep, executor: TarefasDep) -> Response:
    return _tela_llm(request, estudio, admin, executor)


@router.post("/llm/{tipo}")
def salvar_llm(
    request: Request, tipo: TipoDescritor, admin: AdminDep, estudio: EstudioDep, executor: TarefasDep
) -> Response:
    store = _store(estudio)
    desc = _descritor(store.metadados().llm, tipo)
    form = _form(request)
    campos, segredos = _campos_do_form(desc, form)
    modelos = (
        {t: form.get(f"tarefa:{t}", "") for t in store.metadados().tarefas}
        if any(k.startswith("tarefa:") for k in form)
        else None
    )
    return _mudar(
        request,
        estudio,
        lambda: store.salvar_perfil_llm(
            admin, tipo, campos=campos, segredos=segredos, modelos_por_tarefa=modelos
        ),
        sucesso=f"{desc.rotulo}: configuração salva.",
        destino=f"/configuracoes/llm#llm-{tipo}",
        tela=lambda e: _tela_llm(request, estudio, admin, executor, e, 400),
        alvo=f"llm-{tipo}",
        digitado={**campos, **{f"tarefa:{t}": m for t, m in (modelos or {}).items()}},
        rotulo=desc.rotulo,
    )


@router.post("/llm/{tipo}/ativar")
def ativar_llm(
    request: Request, tipo: TipoDescritor, admin: AdminDep, estudio: EstudioDep, executor: TarefasDep
) -> Response:
    store = _store(estudio)
    desc = _descritor(store.metadados().llm, tipo)
    return _mudar(
        request,
        estudio,
        lambda: store.ativar_llm(admin, tipo),
        sucesso=f"{desc.rotulo} agora é o provedor em uso. As tarefas que já rodam terminam com o anterior.",
        destino=f"/configuracoes/llm#llm-{tipo}",
        tela=lambda e: _tela_llm(request, estudio, admin, executor, e, 400),
        alvo=f"llm-{tipo}",
        rotulo=desc.rotulo,
    )


def _mensagem_teste(r: ResultadoTeste) -> str:
    return r.mensagem if r.ok else f"O teste não passou: {r.mensagem}"


@router.post("/llm/{tipo}/testar")
def testar_llm(
    request: Request, tipo: TipoDescritor, admin: AdminDep, estudio: EstudioDep, executor: TarefasDep
) -> Response:
    """A chamada de teste roda em segundo plano: um provedor lento não prende a requisição."""
    store = _store(estudio)
    desc = _descritor(store.metadados().llm, tipo)

    def trabalho() -> Resultado:
        progresso.notificar(TAREFA_TESTE)
        r = store.testar_llm(admin, tipo)
        return Resultado(_mensagem_teste(r), f"/configuracoes/llm#llm-{tipo}", r.model_dump(mode="json"))

    t = executor.submeter(
        tipo=f"{TIPO_TESTE_LLM}:{tipo}",
        titulo=f"Teste de conexão: {desc.rotulo}",
        usuario=admin.login,
        projeto_id=None,
        entrevista_id=None,
        etapas=[(TAREFA_TESTE, ROTULOS_ETAPAS[TAREFA_TESTE])],
        trabalho=trabalho,
        cancelavel=False,
    )
    if _quer_json(request):
        return JSONResponse(
            {
                "tarefa": t.id,
                "url": url_tarefa(t.id),
                "estado": f"{url_tarefa(t.id)}?formato=json",
                "resultado": f"/configuracoes/llm/testes/{t.id}",
            },
            status_code=202,
        )
    return ir(url_tarefa(t.id))


@router.get("/llm/testes/{tarefa_id}")
def resultado_teste_llm(tarefa_id: TarefaId, admin: AdminDep, executor: TarefasDep) -> Response:
    """O resultado de um teste de LLM já desenhado, para o `configuracoes.js` pôr no cartão."""
    try:
        t = executor.obter(tarefa_id)
    except KeyError:
        raise NaoEncontrado(f"teste inexistente: {tarefa_id}") from None
    if t.tipo.partition(":")[0] != TIPO_TESTE_LLM:
        raise NaoEncontrado(f"teste inexistente: {tarefa_id}")
    return HTMLResponse(str(_macro("teste_llm")(t, CAUSAS)))


# ---------- fontes e publicação ----------


def _tela_conexoes(
    request: Request, estudio: Estudio, erro: ErroTela | None = None, status: int = 200
) -> Response:
    store = _store(estudio)
    meta, visao = store.metadados(), store.visao()
    habilitadas = [c for c in visao.conexoes if c.habilitada]
    teste = request.session.pop(SESSAO_TESTE_CONEXAO, None)
    return pagina(
        request,
        "configuracoes_conexoes.html",
        _contexto(
            "conexoes",
            visao=visao,
            cartoes=_cartoes("conexao", meta.conexoes, visao.conexoes, erro),
            rotulos={c.tipo: c.rotulo for c in visao.conexoes},
            habilitadas=habilitadas,
            opcoes={p: [c for c in habilitadas if p in c.papeis] for p in ("rastreador", "wiki")},
            servem_ao_papel={
                p: [d.rotulo for d in meta.conexoes if p in d.papeis] for p in ("rastreador", "wiki")
            },
            erro_publicacao=erro if erro is not None and erro.alvo == "publicacao" else None,
            teste=teste,
        ),
        status,
    )


@router.get("/conexoes")
def conexoes(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    return _tela_conexoes(request, estudio)


@router.post("/conexoes/{tipo}")
def salvar_conexao(request: Request, tipo: TipoDescritor, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    desc = _descritor(store.metadados().conexoes, tipo)
    form = _form(request)
    campos, segredos = _campos_do_form(desc, form)
    habilitada = form.get("habilitada") == "sim"
    return _mudar(
        request,
        estudio,
        lambda: store.salvar_conexao(admin, tipo, habilitada=habilitada, campos=campos, segredos=segredos),
        sucesso=f"{desc.rotulo}: {'habilitada' if habilitada else 'desligada'} e salva.",
        destino=f"/configuracoes/conexoes#conexao-{tipo}",
        tela=lambda e: _tela_conexoes(request, estudio, e, 400),
        alvo=f"conexao-{tipo}",
        digitado={**campos, "habilitada": "sim" if habilitada else ""},
        rotulo=desc.rotulo,
    )


@router.post("/conexoes/{tipo}/testar")
def testar_conexao(request: Request, tipo: TipoDescritor, admin: AdminDep, estudio: EstudioDep) -> Response:
    """Uma busca de uma palavra, que só lê: curta o bastante para rodar na própria requisição."""
    store = _store(estudio)
    _descritor(store.metadados().conexoes, tipo)
    dados = store.testar_conexao(admin, tipo).model_dump(mode="json")
    if _quer_json(request):
        return JSONResponse({"resultado": dados, "html": str(_macro("resultado_teste")(dados, CAUSAS))})
    request.session[SESSAO_TESTE_CONEXAO] = {"tipo": tipo, "resultado": dados}
    return ir(f"/configuracoes/conexoes#conexao-{tipo}")


@router.post("/publicacao")
def publicacao(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    form = _form(request)
    escolha = {p: form.get(p) or None for p in ("rastreador", "wiki")}
    return _mudar(
        request,
        estudio,
        lambda: store.definir_publicacao(admin, **escolha),
        sucesso="Destino da publicação salvo.",
        destino="/configuracoes/conexoes#publicacao",
        tela=lambda e: _tela_conexoes(request, estudio, e, 400),
        alvo="publicacao",
        digitado={p: v for p, v in escolha.items() if v},
    )


# ---------- preços e câmbio ----------


def _tela_custos(
    request: Request, estudio: Estudio, erro: ErroTela | None = None, status: int = 200
) -> Response:
    visao = _store(estudio).visao()
    barras = sorted(
        (p for p in visao.precos if p.preco.saida is not None or p.preco.entrada is not None),
        key=lambda p: -(p.preco.saida or p.preco.entrada or 0.0),
    )
    escala = max((max(p.preco.saida or 0.0, p.preco.entrada or 0.0) for p in barras), default=0.0)
    return pagina(
        request,
        "configuracoes_custos.html",
        _contexto(
            "custos",
            visao=visao,
            com_padrao=set(PRECOS_PADRAO),
            campos_preco=CAMPOS_PRECO,
            barras=barras,
            escala=escala,
            sem_preco=[p.modelo for p in visao.precos if p.preco == Preco()],
            erro=erro,
        ),
        status,
    )


@router.get("/custos")
def custos(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    return _tela_custos(request, estudio)


@router.post("/custos/taxa")
def taxa(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    form = _form(request)

    def mudanca() -> None:
        store.definir_taxa_usd_brl(admin, _numero(form, "usd_brl", "A taxa USD→BRL"))

    return _mudar(
        request,
        estudio,
        mudanca,
        sucesso="Taxa USD→BRL salva."
        if form.get("usd_brl", "").strip()
        else "Taxa USD→BRL removida: o custo aparece só em dólar.",
        destino="/configuracoes/custos#cambio",
        tela=lambda e: _tela_custos(request, estudio, e, 400),
        alvo="cambio",
        digitado={"usd_brl": form.get("usd_brl", "")},
    )


@router.post("/custos/precos")
def preco(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    form = _form(request)
    modelo = form.get("modelo", "").strip()

    def mudanca() -> None:
        valores = {nome: _numero(form, nome, rotulo) for nome, rotulo in CAMPOS_PRECO}
        store.definir_preco(admin, modelo, Preco(**valores))

    return _mudar(
        request,
        estudio,
        mudanca,
        sucesso=f"Preço de {modelo} salvo.",
        destino="/configuracoes/custos#precos",
        tela=lambda e: _tela_custos(request, estudio, e, 400),
        alvo="preco-novo" if form.get("novo") else f"preco:{modelo}",
        digitado={k: form.get(k, "") for k in ("modelo", *(n for n, _ in CAMPOS_PRECO))},
    )


@router.post("/custos/precos/padrao")
def preco_padrao(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    modelo = _form(request).get("modelo", "").strip()
    return _mudar(
        request,
        estudio,
        lambda: store.definir_preco(admin, modelo, None),
        sucesso=f"{modelo} voltou ao preço padrão."
        if modelo in PRECOS_PADRAO
        else f"Preço de {modelo} removido: o custo dele fica como estimativa parcial.",
        destino="/configuracoes/custos#precos",
        tela=lambda e: _tela_custos(request, estudio, e, 400),
        alvo=f"preco:{modelo}",
    )


def _tela_repositorio(
    request: Request, estudio: Estudio, erro: ErroTela | None = None, status: int = 200
) -> Response:
    store = _store(estudio)
    projetos = estudio.listar_projetos()
    repositorio = estudio.repositorio()
    return pagina(
        request,
        "configuracoes_repositorio.html",
        _contexto(
            "repositorio",
            visao=store.visao_repositorio(),
            provedores=PROVEDORES_GIT,
            marcador=MARCADOR,
            projetos=projetos,
            exemplo=repositorio.url(projetos[0].id) if projetos else None,
            com_senha=estudio.origens_com_senha(),
            manuais=list(estudio.origens_manuais()),
            teste=request.session.pop(SESSAO_TESTE_REPOSITORIO, None),
            erro=erro,
        ),
        status,
    )


@router.get("/repositorio")
def repositorio(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    return _tela_repositorio(request, estudio)


@router.post("/repositorio")
def salvar_repositorio(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    form = _form(request)
    provedor = form.get("provedor", "nenhum")
    token = form.get("credencial", "").strip()
    credencial: AcaoCredencial = "remover" if form.get("remover_credencial") else "manter"
    if token:
        credencial = TrocarCredencial(SecretStr(token))
    try:
        mudanca = store.salvar_repositorio(
            admin,
            provedor=provedor,
            modelo_url=form.get("modelo_url", ""),
            usuario_git=form.get("usuario_git", ""),
            credencial=credencial,
            push_no_aceite=form.get("push_no_aceite") == "sim",
        )
    except ErroConfiguracao as e:
        digitado = {k: form.get(k, "") for k in ("provedor", "modelo_url", "usuario_git", "push_no_aceite")}
        return _tela_repositorio(request, estudio, ErroTela.de(e, "repositorio", digitado), 400)
    alinhamento = estudio.alinhar_remotos(admin)
    if provedor == "nenhum":
        avisar(request, "Repositório salvo: os aceites ficam só neste servidor.")
    else:
        avisar(
            request,
            f"Repositório salvo. O endereço de {len(alinhamento.alinhados)} projeto(s) já segue o modelo.",
        )
    if alinhamento.falhas:
        motivos = "; ".join(f"{p} ({motivo})" for p, motivo in alinhamento.falhas.items())
        avisar(
            request,
            f"Não deu para ajustar o endereço remoto de {len(alinhamento.falhas)} projeto(s): {motivos}. "
            "O Estúdio tenta de novo antes do próximo envio de cada um.",
            "alerta",
        )
    if mudanca == "descartada":
        avisar(
            request,
            "A credencial salva foi descartada porque o provedor ou o servidor mudou: ela não vai a outro "
            "servidor. Cole a credencial deste servidor e salve de novo.",
            "alerta",
        )
    return ir("/configuracoes/repositorio")


@router.post("/repositorio/testar")
def testar_repositorio(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    store = _store(estudio)
    projeto = _form(request).get("projeto", "")
    if not SLUG.match(projeto):
        raise NaoEncontrado(f"projeto inválido: {projeto!r}")
    estudio.workspace(projeto)
    resultado = store.testar_repositorio(admin, projeto).model_dump(mode="json")
    request.session[SESSAO_TESTE_REPOSITORIO] = {"projeto": projeto, "resultado": resultado}
    return ir("/configuracoes/repositorio#testar")


@dataclass(frozen=True)
class LinhaPermissao:
    n: int
    tipo: str
    valor: str = ""
    papeis: frozenset[str] = frozenset()
    remover: bool = False


def _modo(request: Request) -> str:
    return request.app.state.cfg_web.modo_auth.value


def _linhas_do_form(form: Mapping[str, str], modo: str) -> list[LinhaPermissao]:
    """Sem `linhas` ou `versao` o formulário chegou cortado: salvar apagaria as permissões que não vieram."""
    if "versao" not in form or not form.get("linhas", "").isdigit():
        raise ErroConfiguracao(
            "o formulário chegou incompleto. Recarregue a página e salve de novo", campo="linhas"
        )
    total = int(form["linhas"])
    if total > MAX_LINHAS:
        raise ErroConfiguracao(
            f"a tela aceita até {MAX_LINHAS} linhas, e chegaram {total}; remova as que sobram", campo="linhas"
        )
    linhas = []
    for n in range(1, total + 1):
        prefixo = f"linha-{n}-"
        linhas.append(
            LinhaPermissao(
                n,
                form.get(prefixo + "tipo") or QUEM_POR_MODO[modo][0],
                form.get(prefixo + "valor", "").strip(),
                frozenset(p.value for p in ROTULOS_PAPEL if form.get(prefixo + p.value)),
                bool(form.get(prefixo + "remover")),
            )
        )
    return linhas


def _concessoes(linhas: Sequence[LinhaPermissao]) -> tuple[list[Concessao], list[int]]:
    concessoes, numeros = [], []
    for linha in linhas:
        if linha.remover or not (linha.valor or linha.papeis):
            continue
        if linha.tipo not in ROTULOS_QUEM:
            raise ErroConfiguracao(f"linha {linha.n}: tipo desconhecido", campo=f"linha-{linha.n}")
        tipo: TipoQuem = linha.tipo
        concessoes.append(
            Concessao(tipo=tipo, valor=linha.valor, papeis=frozenset(Papel(p) for p in linha.papeis))
        )
        numeros.append(linha.n)
    return concessoes, numeros


def _tela_permissoes(
    request: Request,
    estudio: Estudio,
    linhas: Sequence[LinhaPermissao] | None = None,
    erro: ErroTela | None = None,
    status: int = 200,
    versao: str | None = None,
) -> Response:
    """Com `linhas` (o que a pessoa digitou), a tela volta com a `versao` em que ela se baseou."""
    modo = _modo(request)
    if linhas is None:
        linhas = [
            LinhaPermissao(n, c.tipo, c.valor, frozenset(p.value for p in c.papeis))
            for n, c in enumerate(_store(estudio).permissoes(modo=modo), start=1)
        ]
    em_branco = [
        LinhaPermissao(len(linhas) + k, QUEM_POR_MODO[modo][0])
        for k in range(1, min(LINHAS_EM_BRANCO, MAX_LINHAS - len(linhas)) + 1)
    ]
    return pagina(
        request,
        "configuracoes_permissoes.html",
        _contexto(
            "permissoes",
            modo=modo,
            variavel="ESTUDIO_ENTRA_PAPEIS" if modo == "entra" else "ESTUDIO_USUARIOS_DEV",
            base=request.app.state.permissoes_base,
            linhas=[*linhas, *em_branco],
            tipos=[(t, ROTULOS_QUEM[t]) for t in QUEM_POR_MODO[modo]],
            rotulos_quem=ROTULOS_QUEM,
            rotulos_papel={p.value: r for p, r in ROTULOS_PAPEL.items()},
            max_linhas=MAX_LINHAS,
            no_limite=not em_branco,
            versao=versao if versao is not None else _store(estudio).versao_permissoes(modo),
            erro=erro,
        ),
        status,
    )


@router.get("/permissoes")
def permissoes(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    return _tela_permissoes(request, estudio)


@router.post("/permissoes")
def salvar_permissoes(request: Request, admin: AdminDep, estudio: EstudioDep) -> Response:
    modo = _modo(request)
    form = _form(request)
    linhas: list[LinhaPermissao] | None = None
    try:
        linhas = _linhas_do_form(form, modo)
        concessoes, numeros = _concessoes(linhas)
        _store(estudio).salvar_permissoes(
            admin,
            concessoes,
            modo=modo,
            base=request.app.state.permissoes_base,
            linhas=numeros,
            versao=form["versao"],
        )
    except VersaoAntiga as e:
        return _tela_permissoes(request, estudio, None, ErroTela.de(e, "permissoes"), 409)
    except ErroConfiguracao as e:
        versao = form.get("versao") if linhas is not None else None
        return _tela_permissoes(request, estudio, linhas, ErroTela.de(e, "permissoes"), 400, versao)
    avisar(request, "Permissões salvas. Já valem, também para quem está dentro.")
    return ir("/configuracoes/permissoes")
