"""Prompts versionados por tarefa, perfis de domínio e formato único da mensagem do usuário.

Cada `<tarefa>.md` começa com um cabeçalho YAML que traz `versao:`. O texto de sistema enviado ao LLM é
`_comum.md` + `<tarefa>.md`, com cada marcador `{{chave}}` trocado pelo trecho do perfil de domínio. A versão
composta vai para o relatório da análise (auditoria).

Um perfil de domínio é uma skill no formato padrão de skills de agentes: `src/estudio/skills/<id>/SKILL.md`, com
`name`, `description` e `metadata` (`versao`, `nome`) no cabeçalho YAML, depois uma seção `## <chave>` por
marcador. Um domínio novo é uma pasta nova.

A mensagem do usuário tem duas seções: o contexto em JSON e a transcrição, uma linha por segmento:
`[TRN-0001 #12 00:01:02 | Nome (Papel)] texto`. O LLM fake lê o mesmo formato com `ler_usuario`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cache, lru_cache
from pathlib import Path
from types import MappingProxyType

import yaml

from estudio.domain.models import SegmentoTranscricao, TipoEntrevista, Transcricao

ACEITE = {f"aceite_{t}": t for t in ("processos", "sequencias", "workflows", "jornadas")}
_COM_ARQUIVO = (
    "requisitos",
    "processos",
    "sequencias",
    "workflows",
    "jornadas",
    "perguntas",
    "sugerir_rnf",
    "materializar_rnf",
    "glossario",
    "incorporar_resposta",
    "resolver_fato",
    "avaliar_impacto",
    "confrontar",
    "enquadrar",
    "entrevistar",
    "entrevistar_fundacao",
    "entrevistar_skill",
    "ilustrar",
    "verdades",
    "skill_projeto",
)
TAREFAS = (*_COM_ARQUIVO, *ACEITE)

_DIR = Path(__file__).parent
_SKILLS = _DIR.parent / "skills"
_METODOS = (
    _SKILLS  # o método é do app, não da instalação: fica nesta pasta mesmo quando as skills mudam de lugar
)
_CABECALHO = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_MARCADOR = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
_SECAO = re.compile(r"^## (.*)$", re.MULTILINE)
_LINHA = re.compile(
    r"^\[(?P<trn>[A-Z]{2,5}-\d{4}) #(?P<n>\d+)(?: (?P<inicio>\d{2}:\d{2}:\d{2}))?(?: \| (?P<falante>[^\]]+))?\] "
    r"(?P<texto>.*)$"
)
_CONTEXTO = re.compile(r"^# Contexto\n```json\n(?P<json>.*?)\n```$", re.DOTALL | re.MULTILINE)


class DominioInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    tarefa: str
    versao: str
    texto: str


@dataclass(frozen=True)
class PerfilDominio:
    id: str
    nome: str
    versao: str
    trechos: Mapping[str, str]


TIPOS_SKILL = ("perfil", "conhecimento", "metodo", "roteiro")
# O roteiro de um tipo de entrevista: os temas que ela cobre. Como o método, ninguém o escolhe. O tipo sem roteiro
# cobre os temas das skills escolhidas.
ROTEIROS = {TipoEntrevista.FUNDACAO: "fundacao", TipoEntrevista.SKILL: "skill-projeto"}
# O método de condução das tarefas que fazem perguntas. Ninguém o escolhe: ele entra sozinho nessas tarefas.
METODOS = dict.fromkeys(("entrevistar", "entrevistar_fundacao", "entrevistar_skill", "perguntas"), "grilling")


@dataclass(frozen=True)
class ItemChecklist:
    """Um tema de negócio que a entrevista precisa cobrir (F4). O id é `<skill>#<posição>`; numa skill do projeto,
    `<skill>@<versão>#<posição>`."""

    id: str
    texto: str


@dataclass(frozen=True)
class Skill:
    """Uma skill no formato padrão. O perfil preenche os marcadores; a de conhecimento vira seção própria.

    A seção `## checklist` sai do corpo e vira `checklist`: ela guia a cobertura, não é texto do prompt. As do app
    vêm de `src/estudio/skills`; as do projeto, do repositório dele (`ler_skills_do_projeto`).
    """

    id: str
    nome: str
    versao: str
    tipo: str
    descricao: str
    corpo: str
    checklist: tuple[ItemChecklist, ...] = ()
    do_projeto: bool = False


@dataclass(frozen=True)
class SelecaoSkills:
    """As skills de uma entrevista: exatamente um perfil e as de conhecimento, na ordem escolhida.

    A do app vem pelo id. A do projeto vem já lida: o conteúdo dela é parte da chave do cache de `carregar`, então a
    versão nova vale na chamada seguinte e duas skills de mesmo id, de projetos diferentes, não se misturam.
    """

    perfil: str
    conhecimento: tuple[str | Skill, ...] = ()


def _raiz(diretorio: Path | None) -> Path:
    return _SKILLS if diretorio is None else diretorio


def _ler_skill(skill_id: str, diretorio: Path | None = None) -> Skill:
    arquivo = _raiz(diretorio) / skill_id / "SKILL.md"
    if not arquivo.is_file():
        raise DominioInvalido(f"sem skill {skill_id!r}")
    cabecalho, corpo = _ler(arquivo)
    if cabecalho.get("name") != skill_id or not cabecalho.get("description"):
        raise DominioInvalido(f"skill {skill_id}: o cabeçalho precisa de name igual à pasta e de description")
    meta = cabecalho.get("metadata") or {}
    tipo = meta.get("tipo", "perfil")
    if tipo not in TIPOS_SKILL:
        raise DominioInvalido(f"skill {skill_id}: tipo {tipo!r} fora de {TIPOS_SKILL}")
    corpo, itens = _separar_checklist(skill_id, corpo)
    return Skill(
        skill_id, str(meta["nome"]), str(meta["versao"]), tipo, str(cabecalho["description"]), corpo, itens
    )


_CHECKLIST = re.compile(
    r"^## checklist[ \t]*\n(?P<itens>.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL | re.IGNORECASE
)


def _separar_checklist(skill_id: str, corpo: str) -> tuple[str, tuple[ItemChecklist, ...]]:
    m = _CHECKLIST.search(corpo)
    if m is None:
        return corpo, ()
    linhas = [ln.strip() for ln in m["itens"].splitlines() if ln.strip()]
    if fora := [ln for ln in linhas if not ln.startswith("- ")]:
        raise DominioInvalido(
            f"skill {skill_id}: o checklist aceita só itens '- ...'; fora do formato: {fora[0]!r}"
        )
    itens = tuple(ItemChecklist(f"{skill_id}#{n}", ln[2:].strip()) for n, ln in enumerate(linhas, start=1))
    return corpo[: m.start()] + corpo[m.end() :], itens


def checklist(dominio: str | SelecaoSkills) -> tuple[ItemChecklist, ...]:
    """Os temas de negócio da entrevista: os do perfil, depois os de cada skill de conhecimento, na ordem."""
    selecao = dominio if isinstance(dominio, SelecaoSkills) else SelecaoSkills(dominio)
    return tuple(i for s in (selecao.perfil, *selecao.conhecimento) for i in _lida(s).checklist)


def checklist_do_roteiro(roteiro_id: str) -> tuple[ItemChecklist, ...]:
    """Os temas de um tipo de entrevista, do roteiro na pasta do app (F5b-2)."""
    skill = _ler_skill(roteiro_id, _METODOS)
    if skill.tipo != "roteiro":
        raise DominioInvalido(f"skill {roteiro_id} não é roteiro: é {skill.tipo}")
    return skill.checklist


def skills_disponiveis(diretorio: Path | None = None) -> list[Skill]:
    """As skills instaladas no app, uma por pasta `<id>/SKILL.md`."""
    return [_ler_skill(p.parent.name, diretorio) for p in sorted(_raiz(diretorio).glob("*/SKILL.md"))]


def ler_skills_do_projeto(diretorio: Path) -> list[Skill]:
    """As skills aceitas de um projeto (F7), lidas do repositório dele a cada chamada.

    O id do tema leva a versão: a posição muda quando um tema sai, e a conversa em andamento daria por respondido um
    tema que ninguém perguntou.
    """
    return [
        replace(
            s,
            do_projeto=True,
            checklist=tuple(
                ItemChecklist(f"{s.id}@{s.versao}#{n}", i.texto) for n, i in enumerate(s.checklist, start=1)
            ),
        )
        for s in skills_disponiveis(diretorio)
    ]


def dominios(diretorio: Path | None = None) -> list[str]:
    """Os perfis instalados: as skills de tipo `perfil`."""
    return [s.id for s in skills_disponiveis(diretorio) if s.tipo == "perfil"]


@cache
def ler_perfil(dominio: str, diretorio: Path | None = None) -> PerfilDominio:
    if not (_raiz(diretorio) / dominio / "SKILL.md").is_file():
        raise DominioInvalido(f"domínio sem perfil: {dominio!r}; perfis: {', '.join(dominios(diretorio))}")
    skill = _ler_skill(dominio, diretorio)
    if skill.tipo != "perfil":
        raise DominioInvalido(f"skill {dominio} não é perfil: é de {skill.tipo}")
    corpo = skill.corpo
    antes, *secoes = _SECAO.split(corpo)
    chaves = secoes[::2]
    if antes.strip() or len(set(chaves)) < len(chaves):
        raise DominioInvalido(f"perfil {dominio}: texto antes da primeira seção ou seção repetida")
    trechos = {chave: trecho.strip("\n") for chave, trecho in zip(chaves, secoes[1::2], strict=True)}
    return PerfilDominio(dominio, skill.nome, skill.versao, MappingProxyType(trechos))


def compor(tarefa: str, perfil: PerfilDominio) -> Prompt:
    """`_comum` + tarefa com os marcadores trocados pelos trechos do perfil.

    O perfil precisa ter exatamente as chaves que os prompts usam: chave faltando, chave sobrando ou `{{`
    restante depois da troca levantam `DominioInvalido`.
    """
    if tarefa not in TAREFAS:
        raise KeyError(f"tarefa sem prompt: {tarefa}")
    faltam = sorted(_marcadores() - set(perfil.trechos))
    sobram = sorted(set(perfil.trechos) - _marcadores())
    if faltam or sobram:
        raise DominioInvalido(
            f"perfil {perfil.id}: marcadores sem trecho {faltam}; trechos que nenhum prompt usa {sobram}"
        )
    versao_comum, comum = _prompt("_comum")
    if tarefa in ACEITE:
        (versao_base, base), (versao, variante) = _prompt(ACEITE[tarefa]), _prompt("aceite")
        texto, versao = f"{base}\n\n{variante}", f"{versao}+{ACEITE[tarefa]}@{versao_base}"
    else:
        versao, texto = _prompt(tarefa)
    composto = _MARCADOR.sub(lambda m: perfil.trechos[m[1]], f"{comum}\n\n{texto}")
    if "{{" in composto:
        raise DominioInvalido(
            f"perfil {perfil.id}: o prompt de {tarefa} ainda tem '{{{{' depois da composição"
        )
    versao = f"{tarefa}@{versao}+comum@{versao_comum}+dominio:{perfil.id}@{perfil.versao}"
    if metodo_id := METODOS.get(tarefa):
        metodo = _ler_skill(metodo_id, _METODOS)
        composto += f"\n\n## Método de condução: {metodo.nome}\n\n{metodo.corpo.strip()}"
        versao += f"+metodo:{metodo.id}@{metodo.versao}"
    return Prompt(tarefa, versao, composto)


_TITULO_MD = re.compile(r"^(#{1,4}) ", re.MULTILINE)


def _lida(s: str | Skill) -> Skill:
    return s if isinstance(s, Skill) else _ler_skill(s)


def _conhecimento(s: str | Skill) -> Skill:
    skill = _lida(s)
    if skill.tipo != "conhecimento":
        raise DominioInvalido(f"skill {skill.id} não é de conhecimento: é {skill.tipo}")
    return skill


# Com limite: cada versão de uma skill de projeto é uma chave nova.
@lru_cache(maxsize=512)
def carregar(tarefa: str, dominio: str | SelecaoSkills) -> Prompt:
    """O prompt da tarefa com o perfil e, numa seção própria no fim, as skills de conhecimento (F3)."""
    selecao = dominio if isinstance(dominio, SelecaoSkills) else SelecaoSkills(dominio)
    prompt = compor(tarefa, ler_perfil(selecao.perfil))
    if not selecao.conhecimento:
        return prompt
    extras = [_conhecimento(i) for i in selecao.conhecimento]
    secoes = [f"### {s.nome}\n" + _TITULO_MD.sub(r"##\1 ", s.corpo.strip()) for s in extras]
    texto = f"{prompt.texto}\n\n## Conhecimento das skills desta entrevista\n\n" + "\n\n".join(secoes)
    versao = f"{prompt.versao}+skills:" + ",".join(f"{s.id}@{s.versao}" for s in extras)
    return Prompt(tarefa, versao, texto)


@cache
def _marcadores() -> frozenset[str]:
    return frozenset(
        c for nome in ("_comum", "aceite", *_COM_ARQUIVO) for c in _MARCADOR.findall(_prompt(nome)[1])
    )


@cache
def _prompt(nome: str) -> tuple[str, str]:
    cabecalho, corpo = _ler(_DIR / f"{nome}.md")
    return str(cabecalho["versao"]), corpo.strip()


def _ler(arquivo: Path) -> tuple[dict, str]:
    bruto = arquivo.read_text(encoding="utf-8")
    m = _CABECALHO.match(bruto)
    if m is None:
        raise ValueError(f"{arquivo.name} sem cabeçalho YAML")
    return yaml.safe_load(m.group(1)), bruto[m.end() :]


@dataclass(frozen=True)
class Linha:
    transcricao_id: str
    segmento: SegmentoTranscricao


def montar_usuario(contexto: dict, transcricoes: Iterable[Transcricao] = ()) -> str:
    partes = ["# Contexto", "```json", json.dumps(contexto, ensure_ascii=False, indent=2), "```"]
    linhas = [_formatar(t.id, s) for t in transcricoes for s in t.segmentos]
    if linhas:
        partes += ["", "# Transcrição", *linhas]
    return "\n".join(partes)


def _formatar(trn: str, s: SegmentoTranscricao) -> str:
    inicio = f" {s.inicio}" if s.inicio else ""
    falante = f" | {s.rotulo}" if s.rotulo else ""
    return f"[{trn} #{s.n}{inicio}{falante}] {s.texto}"


def ler_usuario(texto: str) -> tuple[dict, list[Linha]]:
    m = _CONTEXTO.search(texto)
    contexto = json.loads(m.group("json")) if m else {}
    linhas = []
    for bruta in texto.splitlines():
        lm = _LINHA.match(bruta)
        if lm:
            falante, so_contexto = SegmentoTranscricao.do_rotulo(lm["falante"])
            seg = SegmentoTranscricao(
                n=int(lm["n"]), falante=falante, inicio=lm["inicio"], texto=lm["texto"], contexto=so_contexto
            )
            linhas.append(Linha(lm["trn"], seg))
    return contexto, linhas
