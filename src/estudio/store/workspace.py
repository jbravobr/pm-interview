"""Workspace versionado: um repositório Git por projeto em `<raiz>/<slug>/`.

Toda escrita acontece dentro de `transacao(usuario, mensagem)`: os arquivos mudam, `AGENTS.md` é
regenerado e sai um único commit com o usuário como autor. Uma exceção desfaz a árvore até o HEAD.
O git roda por subprocess com argumentos em lista, sem shell e sem a configuração global da máquina.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal, Protocol, TypeVar
from urllib.parse import unquote, urlsplit

import yaml
from pydantic import BaseModel, SecretStr

from estudio.domain.models import (
    MARCA_CONTEXTO,
    TAG_ACEITE,
    Aceite,
    Decisao,
    DiagramaSequencia,
    Entrevista,
    Jornada,
    NaturezaPergunta,
    Pergunta,
    ProcessoBPMN,
    Projeto,
    PropostaSkill,
    PropostaVerdades,
    Requisito,
    SecaoSkill,
    SegmentoTranscricao,
    SkillProjeto,
    StatusEntrevista,
    StatusPergunta,
    TermoGlossario,
    TipoEntrevista,
    Transcricao,
    Usuario,
    Verdade,
    Workflow,
    numero_da_tag_aceite,
    tag_aceite,
)
from estudio.store.processos import rodar_com_prazo

log = logging.getLogger("estudio.store")
M = TypeVar("M", bound=BaseModel)
Diagrama = ProcessoBPMN | DiagramaSequencia | Workflow | Jornada

DIAGRAMAS: dict[str, tuple[str, type[BaseModel]]] = {
    "PRC": ("processos", ProcessoBPMN),
    "SEQ": ("sequencias", DiagramaSequencia),
    "WFL": ("workflows", Workflow),
    "JOR": ("jornadas", Jornada),
}

# A ordem das seções no SKILL.md. `checklist` é o título que o carregador de skills separa do corpo.
SECOES_SKILL = {
    SecaoSkill.USO: "Quando usar",
    SecaoSkill.TERMO: "Termos e siglas",
    SecaoSkill.REGRA: "Regras que sempre valem",
    SecaoSkill.EXCECAO: "Exceções",
    SecaoSkill.PAPEL: "Papéis e quem decide",
    SecaoSkill.ERRO_COMUM: "Erros comuns",
    SecaoSkill.PERGUNTA: "checklist",
}

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_ID = re.compile(r"^[A-Z]{2,5}-\d{4}$")
_PREFIXO = re.compile(r"^[A-Z]{2,5}$")
_REV = re.compile(r"^[0-9A-Za-z_][0-9A-Za-z_./~^@{}-]{0,99}$")
_TAG = re.compile(TAG_ACEITE)
_CREDENCIAL = re.compile(r"//\S*@")
_INICIO_DE_BLOCO = re.compile(r"^([#>*+=|~-])")
_LISTA_NUMERADA = re.compile(r"^(\d+)([.)])")
_FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_LINHA_TRN = re.compile(r"^(\d+)\. \[(\d{2}:\d{2}:\d{2}|--:--:--)\] \*\*(.*?):\*\* (.*)$")
_SEM_FALANTE = "—"
AUDITORIA = "auditoria/eventos.jsonl"
PRAZO_PUSH_S = 120
_MARCA_ORIGIN = "remote.origin.estudio"
# Sequência grande vem em partes, cada uma aberta por esta linha de comentário (`estudio.diagrams.mermaid`).
_PARTE_MERMAID = re.compile(r"^(?=%% Parte \d+ de \d+$)", re.MULTILINE)

_TRAVAS: dict[Path, threading.RLock] = {}
_TRAVAS_GUARDA = threading.Lock()


ACAO_LLM = "llm.chamada"  # a chamada ao modelo: registrada fora da operação, não conta como o evento dela


def _apagar(pasta: Path) -> None:
    """Apaga a pasta, com os objetos do git que o Windows marca como só leitura."""
    for arquivo in pasta.rglob("*"):
        if arquivo.is_file():
            arquivo.chmod(arquivo.stat().st_mode | stat.S_IWRITE)
    shutil.rmtree(pasta)


def _tem_evento_da_operacao(novas: bytes) -> bool:
    """R0: cada commit do projeto tem na trilha ao menos um evento que não é chamada ao LLM, e nenhuma linha
    corrompida."""
    try:
        acoes = [json.loads(linha)["acao"] for linha in novas.split(b"\n") if linha.strip()]
    except (json.JSONDecodeError, KeyError, TypeError, UnicodeDecodeError):
        return False
    return any(a != ACAO_LLM for a in acoes)


class ErroWorkspace(Exception):
    pass


class SemAuditoria(ErroWorkspace):
    """A transação mudou o repositório sem registrar o evento de auditoria da operação."""


class CaminhoInvalido(ErroWorkspace):
    pass


class NaoEncontrado(ErroWorkspace):
    pass


CausaRemota = Literal[
    "autenticacao", "nao_encontrado", "redirecionado", "recusado", "rede", "indisponivel", "provedor"
]  # fmt: skip
_CAUSAS_REMOTAS: tuple[tuple[CausaRemota, tuple[str, ...]], ...] = (
    ("redirecionado", ("error: 301", "error: 302", "error: 303", "error: 307", "error: 308")),
    ("autenticacao", ("could not read username", "could not read password", "authentication failed", "error: 401",
                      "error: 403", "access denied", "permission")),
    ("nao_encontrado", ("not found", "error: 404", "does not exist", "does not appear to be a git repository")),
    ("recusado", ("[remote rejected]", "[rejected]", "hook declined")),
    ("rede", ("could not resolve", "failed to connect", "couldn't connect", "connection refused", "timed out", "ssl",
              "certificate")),
)  # fmt: skip
_FRASES_REMOTAS: dict[CausaRemota, str] = {
    "autenticacao": "o servidor recusou a credencial",
    "nao_encontrado": "o servidor não achou o repositório",
    "redirecionado": "o servidor redirecionou para outro endereço, e o Estúdio não segue redirecionamento",
    "recusado": "o servidor recusou o envio (ramo protegido, regra do repositório ou histórico diferente)",
    "rede": "sem conexão com o servidor",
    "indisponivel": "o servidor não respondeu a tempo",
    "provedor": "o servidor devolveu um erro; o detalhe ficou no log do Estúdio",
}


class FalhaRemota(ErroWorkspace):
    """O git falhou ao falar com o remoto. A mensagem diz só a causa: o que o servidor respondeu fica no log."""

    def __init__(self, comando: str, causa: CausaRemota, mensagem: str = ""):
        super().__init__(mensagem or f"git {comando} falhou: {_FRASES_REMOTAS[causa]}")
        self.causa: CausaRemota = causa


class PrazoEsgotado(FalhaRemota):
    def __init__(self, comando: str):
        super().__init__(comando, "indisponivel", f"git {comando} não terminou em {PRAZO_PUSH_S:g} s")


def causa_remota(stderr: str) -> CausaRemota:
    texto = stderr.lower()
    return next((causa for causa, trechos in _CAUSAS_REMOTAS if any(t in texto for t in trechos)), "provedor")


class Artefatos(Protocol):
    fonte: str
    extensao: str
    explicacao_md: str
    erros: Sequence[str]


@dataclass(frozen=True)
class Commit:
    sha: str
    autor: str
    email: str
    data: str
    mensagem: str


def trava_de(diretorio: Path) -> threading.RLock:
    """Uma trava reentrante por diretório, compartilhada no processo."""
    with _TRAVAS_GUARDA:
        return _TRAVAS.setdefault(diretorio, threading.RLock())


def _yaml(dado: object) -> str:
    return yaml.safe_dump(dado, allow_unicode=True, sort_keys=False, width=100_000)


class Markdown(str):
    pass


def linha(texto: object) -> str:
    plano = " ".join(str(texto).split())
    plano = plano.replace("\\", "\\\\").replace("`", "\\`").replace("[", "\\[").replace("<", "&lt;")
    return _LISTA_NUMERADA.sub(r"\1\\\2", _INICIO_DE_BLOCO.sub(r"\\\1", plano))


def _celula(texto: object) -> str:
    return (texto if isinstance(texto, Markdown) else linha(texto)).replace("|", "\\|")


def sem_credencial(texto: str, segredos: Iterable[str] = ()) -> str:
    for segredo in sorted(segredos, key=len, reverse=True):
        texto = texto.replace(segredo, "***")
    return _CREDENCIAL.sub("//***@", texto)


def credenciais(url: str) -> set[str]:
    _, esquema, resto = url.partition("://")
    if not esquema or "@" not in resto:
        return set()
    usuario_e_senha = resto.rsplit("@", 1)[0]
    pedacos = [p for p in re.split(r"[:/]", usuario_e_senha) if len(p) >= 3]
    partes = {usuario_e_senha, *usuario_e_senha.split(":", 1)[1:], *pedacos}
    return {forma for p in partes for forma in (p, unquote(p)) if forma}


@dataclass(frozen=True)
class Origin:
    url: str
    pushurls: tuple[str, ...]
    gerenciado: bool
    outras_urls: tuple[str, ...] = ()

    @property
    def com_credencial(self) -> bool:
        return any(credenciais(u) for u in (self.url, *self.outras_urls, *self.pushurls))


@dataclass(frozen=True)
class CredencialGit:
    """Credencial do repositório remoto. Chega ao git só como `http.<origem>.extraHeader` no ambiente do processo
    (`GIT_CONFIG_COUNT`), nunca na URL, no `.git/config` ou num argumento, que aparece na lista de processos."""

    esquema: Literal["Basic", "Bearer"]
    token: SecretStr
    usuario: str = ""

    def cabecalho(self) -> str:
        token = self.token.get_secret_value()
        if self.esquema == "Bearer":
            return f"Authorization: Bearer {token}"
        return "Authorization: Basic " + base64.b64encode(f"{self.usuario}:{token}".encode()).decode("ascii")

    def segredos(self) -> set[str]:
        valor = self.cabecalho().partition(": ")[2]
        return {self.token.get_secret_value(), valor, valor.split(" ", 1)[1]}


def _ambiente_git(credencial: CredencialGit | None = None, url: str = "") -> dict[str, str]:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    if "GIT_SSH" not in os.environ:
        env["GIT_SSH_COMMAND"] = f"{os.environ.get('GIT_SSH_COMMAND', 'ssh')} -o BatchMode=yes"
    if credencial is not None:
        partes = urlsplit(url)
        origem = f"{partes.scheme}://{partes.netloc.rpartition('@')[2]}/"
        # O git escolhe o extraHeader pela URL de partida e o mantém depois de um 30x: seguir o redirecionamento
        # levaria o header ao outro servidor.
        pares = [(f"http.{origem}.extraHeader", credencial.cabecalho()), ("http.followRedirects", "false")]
        herdados = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
        env["GIT_CONFIG_COUNT"] = str(herdados + len(pares))
        for i, (chave, valor) in enumerate(pares, start=herdados):
            env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = chave, valor
    return env


def _rodar_remoto(args: Sequence[str], env: dict[str, str], segredos: Iterable[str], cwd: Path) -> str:
    """Saída em arquivo, não em pipe: um processo neto (`git-remote-https`) que herdasse o pipe prenderia a espera."""
    with tempfile.TemporaryFile() as saida, tempfile.TemporaryFile() as erro:
        codigo = rodar_com_prazo(
            ["git", *args],
            PRAZO_PUSH_S,
            stdin=subprocess.DEVNULL,
            stdout=saida,
            stderr=erro,
            env=env,
            cwd=cwd,
        )
        if codigo is None:
            raise PrazoEsgotado(_comando(args))
        if codigo != 0:
            erro.seek(0)
            texto = erro.read().decode("utf-8", errors="replace")
            causa = causa_remota(texto)
            detalhe = " ".join(sem_credencial(texto, segredos).split())[:2000]
            log.warning("git %s falhou (%s): %s", _comando(args), causa, detalhe)
            raise FalhaRemota(_comando(args), causa)
        saida.seek(0)
        return saida.read().decode("utf-8", errors="replace")


def listar_remoto(url: str, credencial: CredencialGit | None) -> list[str]:
    segredos = credencial.segredos() if credencial is not None else set()
    with tempfile.TemporaryDirectory() as fora_de_repositorio:
        saida = _rodar_remoto(
            ["ls-remote", url], _ambiente_git(credencial, url), segredos, Path(fora_de_repositorio)
        )
    return [linha.split("\t", 1)[1] for linha in saida.splitlines() if "\t" in linha]


def _comando(args: Sequence[str]) -> str:
    return next((a for a in args if not a.startswith("-") and "=" not in a), args[0])


def _falhou(args: Sequence[str], stderr: str, segredos: Iterable[str] = ()) -> ErroWorkspace:
    return ErroWorkspace(f"git {_comando(args)} falhou: {sem_credencial(stderr.strip(), segredos)[:300]}")


def partes_mermaid(fonte: str) -> list[str]:
    """A notação `.mmd` em diagramas completos, um por parte. Sem marcador de parte, a fonte inteira."""
    return [p.rstrip() + "\n" for p in _PARTE_MERMAID.split(fonte) if p.strip()]


def tabela(cabecalho: Sequence[str], linhas: Sequence[Sequence[object]]) -> str:
    if not linhas:
        return "_Nenhum._"
    partes = ["| " + " | ".join(cabecalho) + " |", "|" + "---|" * len(cabecalho)]
    partes += ["| " + " | ".join(_celula(c) for c in linha) + " |" for linha in linhas]
    return "\n".join(partes)


class Workspace:
    def __init__(self, raiz: Path, slug: str):
        if not SLUG.match(slug):
            raise CaminhoInvalido(f"slug inválido: {slug!r}")
        self.slug = slug
        self.dir = (Path(raiz) / slug).resolve()
        self._trava = trava_de(self.dir)
        self._dono: int | None = None

    # ---------- infraestrutura ----------

    def existe(self) -> bool:
        return (self.dir / ".git").is_dir()

    @property
    def arquivo_auditoria(self) -> Path:
        """Log de auditoria do projeto. `estudio.store.auditoria` acrescenta linhas sob a trava, fora de transação."""
        return self.dir / AUDITORIA

    def _git(self, *args: str) -> str:
        r = subprocess.run(
            ["git", "-C", str(self.dir), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_ambiente_git(),
            check=False,
        )
        if r.returncode != 0:
            raise _falhou(args, r.stderr)
        return r.stdout

    def _relativo(self, caminho: str) -> str:
        """Valida um caminho relativo ao workspace e devolve a forma POSIX. Bloqueia traversal e `.git`."""
        if "\0" in caminho or ":" in caminho or caminho.startswith(("/", "\\")):
            raise CaminhoInvalido(f"caminho inválido: {caminho!r}")
        p = PurePosixPath(caminho.replace("\\", "/"))
        if ".." in p.parts or (p.parts and p.parts[0] == ".git"):
            raise CaminhoInvalido(f"caminho inválido: {caminho!r}")
        alvo = (self.dir / p).resolve()
        if alvo != self.dir and not alvo.is_relative_to(self.dir):
            raise CaminhoInvalido(f"caminho fora do workspace: {caminho!r}")
        return p.as_posix()

    def _rev(self, rev: str) -> str:
        if not _REV.match(rev):
            raise CaminhoInvalido(f"revisão inválida: {rev!r}")
        return rev

    def _escrever(self, caminho: str, conteudo: str) -> None:
        if self._dono != threading.get_ident():
            raise ErroWorkspace("escrita fora de transação")
        alvo = self.dir / self._relativo(caminho)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(conteudo, encoding="utf-8", newline="\n")

    def _remover(self, caminho: str) -> None:
        if self._dono != threading.get_ident():
            raise ErroWorkspace("remoção fora de transação")
        (self.dir / self._relativo(caminho)).unlink(missing_ok=True)

    def ler_texto(self, caminho: str) -> str:
        alvo = self.dir / self._relativo(caminho)
        with self._trava:
            if not alvo.is_file():
                raise NaoEncontrado(caminho)
            return alvo.read_text(encoding="utf-8")

    @staticmethod
    def _autor(usuario: Usuario) -> tuple[str, ...]:
        return "-c", f"user.name={usuario.nome}", "-c", f"user.email={usuario.login}@estudio.local"

    def _commit(self, usuario: Usuario, mensagem: str) -> str | None:
        self._git("add", "-A")
        if not self._git("status", "--porcelain").strip():
            return None
        self._git(*self._autor(usuario), "commit", "-q", "-m", mensagem)
        return self.head()

    def head(self) -> str:
        return self._git("rev-parse", "HEAD").strip()

    def exclusivo(self) -> threading.RLock:
        """Trava do workspace, para alocar ids e gravar sem corrida: `with ws.exclusivo(): ...`."""
        return self._trava

    def tem_remote(self) -> bool:
        return "origin" in self._git("remote").split()

    def origin(self) -> Origin | None:
        with self._trava:
            linhas = self._git("config", "--local", "--list").splitlines()
        pares = [linha.partition("=")[::2] for linha in linhas if linha.startswith("remote.origin.")]
        if not pares:
            return None
        valores = lambda chave: [v for k, v in pares if k == chave]
        urls = valores("remote.origin.url") or [""]
        return Origin(
            urls[0],
            tuple(valores("remote.origin.pushurl")),
            valores(_MARCA_ORIGIN) == ["gerenciado"],
            tuple(urls[1:]),
        )

    def alinhar_origin(self, url: str) -> Origin | None:
        """O origin passa a ser só `url`, com a marca de gerenciado. Várias URLs ou pushurls viram essa uma.

        Devolve o origin posto à mão que saiu, para a auditoria."""
        with self._trava:
            atual = self.origin()
            if atual == Origin(url, (), gerenciado=True):
                return None
            if atual is None:
                self._git("remote", "add", "origin", url)
            else:
                self._git("config", "--replace-all", "remote.origin.url", url)
                if atual.pushurls:
                    self._git("config", "--unset-all", "remote.origin.pushurl")
            self._git("config", "--replace-all", _MARCA_ORIGIN, "gerenciado")
        return atual if atual is not None and not atual.gerenciado else None

    def tirar_origin_gerenciado(self) -> None:
        """Sem provedor configurado: o origin que o Estúdio pôs sai; um posto à mão fica."""
        with self._trava:
            atual = self.origin()
            if atual is not None and atual.gerenciado:
                self._git("remote", "remove", "origin")

    def push(self, url: str | None = None, credencial: CredencialGit | None = None) -> bool:
        """Envia o HEAD e as tags a `url`, e o header da credencial vale só para ela. Sem `url`, vai ao origin
        posto à mão, que não leva credencial do Estúdio. `False` quando não há para onde enviar."""
        with self._trava:
            if url is None and not self.tem_remote():
                return False
            ramo = self._git("symbolic-ref", "-q", "HEAD").strip()
            commit = self.head()
            do_origin = (
                []
                if url is not None
                else self._git("config", "--get-regexp", r"^remote\.origin\.(push)?url$").splitlines()
            )
        segredos = {
            s for u in [url or "", *(linha.partition(" ")[2] for linha in do_origin)] for s in credenciais(u)
        }
        _rodar_remoto(
            ["push", "-q", "--follow-tags", url or "origin", f"{commit}:{ramo}"],
            _ambiente_git(credencial, url or ""),
            segredos | (credencial.segredos() if credencial else set()),
            self.dir,
        )
        return True

    def _numeros_de_aceite(self, entrevista_id: str) -> dict[str, int]:
        listadas = self._git("tag", "--list", f"aceite/{self._id(entrevista_id)}*").split()
        numeros = {t: numero_da_tag_aceite(t, entrevista_id) for t in listadas}
        return {t: n for t, n in numeros.items() if n is not None}

    def tags_de_aceite(self, entrevista_id: str) -> list[str]:
        return list(self._numeros_de_aceite(entrevista_id))

    def proxima_tag_aceite(self, entrevista_id: str) -> str:
        return tag_aceite(entrevista_id, max(self._numeros_de_aceite(entrevista_id).values(), default=0) + 1)

    def criar(self, projeto: Projeto, usuario: Usuario, registrar: Callable[[Workspace], object]) -> str:
        """Cria o repositório num commit só, com o evento de criação que `registrar` grava na trilha (R0)."""
        if projeto.id != self.slug:
            raise ErroWorkspace(f"projeto {projeto.id!r} não corresponde ao workspace {self.slug!r}")
        with self._trava:
            if self.existe():
                raise ErroWorkspace(f"workspace já existe: {self.slug}")
            novo = not self.dir.exists()
            self.dir.mkdir(parents=True, exist_ok=True)
            self._git("init", "-q", "-b", "main")
            self._git("config", "core.autocrlf", "false")
            self._dono = threading.get_ident()
            try:
                self.salvar_projeto(projeto)
                self._escrever("CLAUDE.md", "@AGENTS.md\n")
                self.salvar_glossario([])
                registrar(self)
                log = self.arquivo_auditoria
                if not _tem_evento_da_operacao(log.read_bytes() if log.is_file() else b""):
                    raise SemAuditoria(f"projeto {projeto.id}: a criação não registrou evento de auditoria")
                self._escrever("AGENTS.md", self._agents_md())
                return self._commit(usuario, f"projeto: cria {projeto.nome}") or self.head()
            except BaseException:
                if novo:  # sem commit, a criação pode ser tentada de novo
                    _apagar(self.dir)
                raise
            finally:
                self._dono = None

    @contextmanager
    def transacao(self, usuario: Usuario, mensagem: str, *, tag: str | None = None) -> Iterator[Workspace]:
        """Uma operação de alto nível = um commit. Exceção dentro do bloco desfaz tudo até o HEAD.

        O desfazer preserva o log de auditoria como estava no início da transação: as linhas gravadas
        fora de transação, como as chamadas ao LLM, ficam; as da operação que falhou saem.
        """
        if tag is not None and not _TAG.match(tag):
            raise CaminhoInvalido(f"tag inválida: {tag!r}")
        with self._trava:
            if self._dono is not None:
                raise ErroWorkspace("transação aninhada")
            if not self.existe():
                raise NaoEncontrado(f"workspace inexistente: {self.slug}")
            self._dono = threading.get_ident()
            log = self.arquivo_auditoria
            tamanho = log.stat().st_size if log.is_file() else 0
            antes = self.head()
            try:
                yield self
                if not _tem_evento_da_operacao(log.read_bytes()[tamanho:] if log.is_file() else b""):
                    raise SemAuditoria(f"{mensagem}: a transação não registrou evento de auditoria")
                self._escrever("AGENTS.md", self._agents_md())
                self._commit(usuario, mensagem)
                if tag is not None:
                    self._git(*self._autor(usuario), "tag", "-a", tag, "-m", mensagem)
            except BaseException:
                preservado = log.read_bytes()[:tamanho] if tamanho else b""
                self._git("reset", "-q", "--hard", antes)
                self._git("clean", "-q", "-fd")
                if preservado:
                    log.parent.mkdir(parents=True, exist_ok=True)
                    log.write_bytes(preservado)
                raise
            finally:
                self._dono = None

    def proximo_id(self, prefixo: str) -> str:
        if not _PREFIXO.match(prefixo):
            raise ValueError(f"prefixo inválido: {prefixo!r}")
        padrao = re.compile(rf"^{prefixo}-(\d{{4}})")
        with self._trava:
            nomes = [p.name for p in self.dir.rglob("*") if ".git" not in p.relative_to(self.dir).parts]
            # Um id removido nunca volta: o link antigo abriria outro artefato. Contam também os arquivos do
            # HEAD (remoção ainda sem commit) e os já removidos em qualquer commit.
            try:
                rastreados = self._git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
                removidos = self._git("log", "--diff-filter=D", "--name-only", "--format=").splitlines()
            except ErroWorkspace:  # repositório sem nenhum commit ainda
                rastreados, removidos = [], []
            nomes += [PurePosixPath(c).name for c in (*rastreados, *removidos) if c]
            numeros = [int(m.group(1)) for nome in nomes if (m := padrao.match(nome))]
        return f"{prefixo}-{max(numeros, default=0) + 1:04d}"

    # ---------- histórico ----------

    def historico(self, caminho: str = ".") -> list[Commit]:
        rel = self._relativo(caminho)
        saida = self._git("log", "--follow", "--format=%H%x1f%an%x1f%ae%x1f%aI%x1f%s", "--", rel)
        return [Commit(*linha.split("\x1f")) for linha in saida.splitlines() if linha]

    def diff(self, caminho: str, rev_a: str, rev_b: str) -> str:
        return self._git("diff", self._rev(rev_a), self._rev(rev_b), "--", self._relativo(caminho))

    def ler_em(self, caminho: str, rev: str) -> str:
        return self._git("show", f"{self._rev(rev)}:{self._relativo(caminho)}")

    def arquivos(self, rev: str = "HEAD") -> list[str]:
        return self._git("ls-tree", "-r", "--name-only", self._rev(rev)).splitlines()

    def alteracoes(self, rev: str) -> list[tuple[str, str]]:
        """(status, caminho) de cada arquivo que o commit mudou: A, M ou D. O primeiro commit lista tudo como A."""
        saida = self._git("show", "--no-renames", "--name-status", "--format=", self._rev(rev))
        return [tuple(linha.split("\t", 1)) for linha in saida.splitlines() if linha]  # type: ignore[misc]

    # ---------- serialização ----------

    def _salvar_yaml(self, caminho: str, modelo: BaseModel) -> None:
        self._escrever(caminho, _yaml(modelo.model_dump(mode="json")))

    def _ler_yaml(self, caminho: str, tipo: type[M]) -> M:
        return tipo.model_validate(yaml.safe_load(self.ler_texto(caminho)))

    def _salvar_md(self, caminho: str, frente: dict, corpo: str) -> None:
        self._escrever(caminho, f"---\n{_yaml(frente)}---\n\n{corpo.rstrip()}\n")

    def _ler_md(self, caminho: str) -> tuple[dict, str]:
        texto = self.ler_texto(caminho)
        m = _FRONT.match(texto)
        if m is None:
            raise ErroWorkspace(f"{caminho}: front matter ausente")
        return yaml.safe_load(m.group(1)), texto[m.end() :]

    def _listar(self, padrao: str) -> list[Path]:
        with self._trava:
            return sorted(self.dir.glob(padrao))

    # ---------- projeto e entrevistas ----------

    def salvar_projeto(self, projeto: Projeto) -> None:
        self._salvar_yaml("projeto.yaml", projeto)

    def ler_projeto(self) -> Projeto:
        return self._ler_yaml("projeto.yaml", Projeto)

    def salvar_entrevista(self, entrevista: Entrevista) -> None:
        self._salvar_yaml(f"entrevistas/{entrevista.id}/entrevista.yaml", entrevista)

    def ler_entrevista(self, entrevista_id: str) -> Entrevista:
        return self._ler_yaml(f"entrevistas/{self._id(entrevista_id)}/entrevista.yaml", Entrevista)

    def listar_entrevistas(self) -> list[Entrevista]:
        return [self.ler_entrevista(p.parent.name) for p in self._listar("entrevistas/*/entrevista.yaml")]

    def salvar_analise(self, entrevista_id: str, markdown: str) -> None:
        self._escrever(f"entrevistas/{self._id(entrevista_id)}/analise.md", markdown)

    def salvar_desfecho(self, entrevista_id: str, markdown: str) -> None:
        self._escrever(f"entrevistas/{self._id(entrevista_id)}/desfecho.md", markdown)

    def ler_desfecho(self, entrevista_id: str) -> str:
        return self.ler_texto(f"entrevistas/{self._id(entrevista_id)}/desfecho.md")

    def salvar_proposta_verdades(self, proposta: PropostaVerdades) -> None:
        self._salvar_yaml(f"entrevistas/{proposta.entrevista_id}/verdades.yaml", proposta)

    def ler_proposta_verdades(self, entrevista_id: str) -> PropostaVerdades:
        return self._ler_yaml(f"entrevistas/{self._id(entrevista_id)}/verdades.yaml", PropostaVerdades)

    def salvar_proposta_skill(self, proposta: PropostaSkill) -> None:
        self._salvar_yaml(f"entrevistas/{proposta.skill.entrevista_id}/skill.yaml", proposta)

    def ler_proposta_skill(self, entrevista_id: str) -> PropostaSkill:
        return self._ler_yaml(f"entrevistas/{self._id(entrevista_id)}/skill.yaml", PropostaSkill)

    def salvar_aceite(self, aceite: Aceite) -> None:
        self._salvar_yaml(f"entrevistas/{aceite.entrevista_id}/aceite.yaml", aceite)

    def ler_aceite(self, entrevista_id: str) -> Aceite:
        return self._ler_yaml(f"entrevistas/{self._id(entrevista_id)}/aceite.yaml", Aceite)

    def listar_aceites(self) -> list[Aceite]:
        return [self.ler_aceite(p.parent.name) for p in self._listar("entrevistas/*/aceite.yaml")]

    @staticmethod
    def _id(id_: str) -> str:
        if not _ID.match(id_):
            raise CaminhoInvalido(f"id inválido: {id_!r}")
        return id_

    # ---------- transcrições ----------

    def salvar_transcricao(self, t: Transcricao) -> None:
        frente = t.model_dump(mode="json", exclude={"segmentos"})
        linhas = [
            f"{s.n}. [{s.inicio or '--:--:--'}] **{s.rotulo or _SEM_FALANTE}:** {s.texto}"
            for s in t.segmentos
        ]
        corpo = f"# {t.id} — {t.nome_arquivo}\n\nEntrevista {t.entrevista_id}. Segmentos numerados; PII removida.\n\n"
        if any(s.contexto for s in t.segmentos):
            corpo += f"Falante com «{MARCA_CONTEXTO.strip()}»: pergunta do entrevistador, contexto e não fonte.\n\n"
        self._salvar_md(f"entrevistas/{t.entrevista_id}/{t.id}.md", frente, corpo + "\n".join(linhas))

    def _caminho_transcricao(self, transcricao_id: str) -> str:
        achados = self._listar(f"entrevistas/*/{self._id(transcricao_id)}.md")
        if not achados:
            raise NaoEncontrado(transcricao_id)
        return achados[0].relative_to(self.dir).as_posix()

    def ler_transcricao(self, transcricao_id: str) -> Transcricao:
        frente, corpo = self._ler_md(self._caminho_transcricao(transcricao_id))
        segmentos = []
        for linha in corpo.splitlines():
            m = _LINHA_TRN.match(linha)
            if m:
                n, inicio, rotulo, texto = m.groups()
                falante, contexto = SegmentoTranscricao.do_rotulo(None if rotulo == _SEM_FALANTE else rotulo)
                segmentos.append(
                    SegmentoTranscricao(
                        n=int(n),
                        inicio=None if inicio == "--:--:--" else inicio,
                        falante=falante,
                        texto=texto,
                        contexto=contexto,
                    )
                )
        return Transcricao.model_validate({**frente, "segmentos": segmentos})

    def listar_transcricoes(self, entrevista_id: str) -> list[Transcricao]:
        return [self.ler_transcricao(t) for t in self.ler_entrevista(entrevista_id).transcricoes]

    # ---------- requisitos ----------

    def salvar_requisito(self, r: Requisito) -> None:
        self._salvar_md(f"requisitos/{r.id}.md", r.model_dump(mode="json"), self.corpo_requisito(r))

    def corpo_requisito(self, r: Requisito) -> str:
        linhas = [
            f"# {r.id} — {r.titulo}",
            "",
            f"**Tipo:** {r.tipo.value}"
            + (f" ({r.categoria_rnf.nome})" if r.categoria_rnf else "")
            + f" · **Status:** {r.status.value} · **Prioridade:** {r.prioridade.value}",
            f"**Segmento:** {r.segmento.value} · **Produto:** {r.produto} · **Ator:** {r.ator}"
            + (f" · **Jornada:** {r.jornada}" if r.jornada else ""),
            "",
            r.descricao,
            "",
            "## Critérios de aceite",
            "",
            "```gherkin",
            "\n\n".join(r.criterios_aceite),
            "```",
        ]
        if r.dados:
            linhas += ["", "## Dados", "", *(f"- {d}" for d in r.dados)]
        if r.regulatorio:
            linhas += ["", "## Regulatório", "", *(f"- {d}" for d in r.regulatorio)]
        if r.fontes:
            linhas += ["", "## Fontes", ""]
            for f in r.fontes:
                try:
                    alvo = f"../{self._caminho_transcricao(f.transcricao_id)}"
                except NaoEncontrado:
                    alvo = ""
                tempo = f" `{f.inicio}`" if f.inicio else ""
                linhas.append(f"- [{f.transcricao_id} #{f.segmento}]({alvo}){tempo}: “{f.trecho}”")
        if r.decisoes:
            linhas += ["", "## Decisões", "", *(f"- [{d}](../decisoes/{d}.md)" for d in r.decisoes)]
        if r.verdades:
            linhas += [
                "",
                "## Verdades do projeto",
                "",
                *(f"- [{v}](../verdades/{v}.md)" for v in r.verdades),
            ]
        if r.conflitos:
            linhas += ["", "## Possíveis conflitos", "", *(f"- [{c}]({c}.md)" for c in r.conflitos)]
        if r.publicacoes:
            linhas += ["", "## Publicações", "", *(f"- {d}: <{u}>" for d, u in r.publicacoes.items())]
        return "\n".join(linhas)

    def remover_requisito(self, requisito_id: str) -> None:
        self._remover(f"requisitos/{self._id(requisito_id)}.md")

    def ler_requisito(self, requisito_id: str) -> Requisito:
        frente, _ = self._ler_md(f"requisitos/{self._id(requisito_id)}.md")
        return Requisito.model_validate(frente)

    def listar_requisitos(self) -> list[Requisito]:
        return [self.ler_requisito(p.stem) for p in self._listar("requisitos/*.md")]

    # ---------- diagramas ----------

    def salvar_diagrama(self, modelo: Diagrama, artefatos: Artefatos) -> None:
        pasta, _ = DIAGRAMAS[modelo.id[:3]]
        extensao = artefatos.extensao.lstrip(".")
        base = f"{pasta}/{modelo.id}"
        self._escrever(f"{base}.json", modelo.model_dump_json(indent=2) + "\n")
        self._escrever(f"{base}.{extensao}", artefatos.fonte)
        if extensao == "mmd":
            # Uma cerca por parte: o GitHub e o Azure DevOps desenham um diagrama por bloco `mermaid`.
            pedacos = partes_mermaid(artefatos.fonte)
            figura = "\n\n".join(
                (f"**Parte {k} de {len(pedacos)}**\n\n" if len(pedacos) > 1 else "")
                + f"```mermaid\n{parte.rstrip()}\n```"
                for k, parte in enumerate(pedacos, start=1)
            )
        else:
            figura = f"Diagrama {extensao.upper()}: [{modelo.id}.{extensao}]({modelo.id}.{extensao})"
        # Objetivo e requisitos relacionados vêm da explicação; repeti-los aqui duplicava as seções.
        partes = [
            f"# {modelo.id} — {modelo.titulo}",
            "",
            figura,
            "",
            "## Explicação",
            "",
            artefatos.explicacao_md.rstrip(),
        ]
        if artefatos.erros:
            partes += ["", "## Avisos do verificador", "", *(f"- {e}" for e in artefatos.erros)]
        self._escrever(f"{base}.md", "\n".join(partes) + "\n")

    def remover_diagrama(self, diagrama_id: str) -> None:
        pasta, _ = DIAGRAMAS[self._id(diagrama_id)[:3]]
        for extensao in ("json", "bpmn", "mmd", "md"):
            self._remover(f"{pasta}/{diagrama_id}.{extensao}")

    def ler_diagrama(self, diagrama_id: str) -> Diagrama:
        pasta, tipo = DIAGRAMAS.get(self._id(diagrama_id)[:3], (None, None))
        if tipo is None:
            raise NaoEncontrado(diagrama_id)
        return tipo.model_validate_json(self.ler_texto(f"{pasta}/{diagrama_id}.json"))  # type: ignore[return-value]

    def listar_diagramas(self) -> list[Diagrama]:
        return [
            self.ler_diagrama(p.stem)
            for pasta, _ in DIAGRAMAS.values()
            for p in self._listar(f"{pasta}/*.json")
        ]

    # ---------- perguntas, decisões, glossário, questionários ----------

    def salvar_pergunta(self, p: Pergunta) -> None:
        self._salvar_yaml(f"perguntas/{p.id}.yaml", p)

    def ler_pergunta(self, pergunta_id: str) -> Pergunta:
        return self._ler_yaml(f"perguntas/{self._id(pergunta_id)}.yaml", Pergunta)

    def listar_perguntas(self, entrevista_id: str | None = None) -> list[Pergunta]:
        todas = [self.ler_pergunta(p.stem) for p in self._listar("perguntas/*.yaml")]
        return [p for p in todas if entrevista_id is None or p.entrevista_id == entrevista_id]

    def salvar_decisao(self, d: Decisao) -> None:
        corpo = [
            f"# {d.id} — {d.titulo}",
            "",
            f"- **Status:** {'aceita' if d.vigente else 'substituída ou revogada: não vale mais'}",
            f"- **Data:** {d.decidido_em.isoformat()}",
            f"- **Decidido por:** {d.decidido_por}",
            f"- **Pergunta:** [{d.pergunta_id}](../perguntas/{d.pergunta_id}.yaml)",
            *([f"- **Substitui:** [{d.substitui}]({d.substitui}.md)"] if d.substitui else []),
            "",
            "## Contexto",
            "",
            d.contexto,
            "",
            *(["## Recomendação", "", d.recomendacao, ""] if d.recomendacao else []),
            "## Decisão",
            "",
            d.decisao,
            "",
            "## Alternativas consideradas",
            "",
            *([f"- {a}" for a in d.alternativas] or ["_Nenhuma registrada._"]),
            "",
            "## Consequências",
            "",
            d.consequencias or "_Não registradas._",
        ]
        if d.afeta:
            corpo += ["", "## Itens afetados", "", *(f"- {a}" for a in d.afeta)]
        if d.revoga:
            corpo += ["", "## Requisitos revogados", "", *(f"- {r}" for r in d.revoga)]
        self._salvar_md(f"decisoes/{d.id}.md", d.model_dump(mode="json"), "\n".join(corpo))

    def salvar_verdade(self, v: Verdade) -> None:
        corpo = [
            f"# {v.id}",
            "",
            f"- **Status:** {'vigente' if v.vigente else 'substituída: não vale mais'}",
            f"- **Origem:** {f'entrevista de fundação {v.entrevista_id}' if v.entrevista_id else 'cadastro no projeto'}",
            *([f"- **Substitui:** [{v.substitui}]({v.substitui}.md)"] if v.substitui else []),
            "",
            v.texto,
        ]
        if v.fontes:
            corpo += [
                "",
                "## Fontes",
                "",
                *(f"- {f.transcricao_id} #{f.segmento}: “{f.trecho}”" for f in v.fontes),
            ]
        self._salvar_md(f"verdades/{v.id}.md", v.model_dump(mode="json"), "\n".join(corpo))

    def ler_verdade(self, verdade_id: str) -> Verdade:
        frente, _ = self._ler_md(f"verdades/{self._id(verdade_id)}.md")
        return Verdade.model_validate(frente)

    def listar_verdades(self) -> list[Verdade]:
        return [self.ler_verdade(p.stem) for p in self._listar("verdades/*.md")]

    def verdades_vigentes(self) -> list[Verdade]:
        return [v for v in self.listar_verdades() if v.vigente]

    @property
    def dir_skills(self) -> Path:
        """As skills aceitas do projeto, uma por pasta, no formato que `estudio.prompts` lê."""
        return self.dir / "skills"

    def salvar_skill(self, s: SkillProjeto) -> str:
        """Grava o `SKILL.md` gerado da skill aceita e devolve o caminho. Cada texto já vem numa linha só
        (`UmaLinha`), então nenhum abre seção nem fecha o cabeçalho."""
        frente = {
            "name": s.id,
            "description": s.descricao,
            "metadata": {
                "versao": s.versao,
                "nome": s.nome,
                "tipo": "conhecimento",
                "entrevista": s.entrevista_id,
            },
        }
        corpo: list[str] = []
        for secao, titulo in SECOES_SKILL.items():
            itens = [f"- {i.texto}" for i in s.itens if i.secao is secao]
            if itens or secao is SecaoSkill.PERGUNTA:
                corpo += [f"## {titulo}", "", *itens, ""]
        caminho = f"skills/{s.id}/SKILL.md"
        self._salvar_md(caminho, frente, "\n".join(corpo))
        return caminho

    def ler_decisao(self, decisao_id: str) -> Decisao:
        frente, _ = self._ler_md(f"decisoes/{self._id(decisao_id)}.md")
        return Decisao.model_validate(frente)

    def listar_decisoes(self) -> list[Decisao]:
        return [self.ler_decisao(p.stem) for p in self._listar("decisoes/*.md")]

    def salvar_glossario(self, termos: Sequence[TermoGlossario]) -> None:
        ordenados = sorted(termos, key=lambda t: t.termo.casefold())
        corpo = (
            "# Glossário\n\nTermos preferidos da área. Evite os sinônimos da coluna “Evitar”.\n\n"
            + tabela(
                ["Termo", "Definição", "Evitar", "Fonte"],
                [[t.termo, t.definicao, ", ".join(t.evitar), t.fonte or ""] for t in ordenados],
            )
        )
        self._salvar_md("GLOSSARY.md", {"termos": [t.model_dump(mode="json") for t in ordenados]}, corpo)

    def ler_glossario(self) -> list[TermoGlossario]:
        frente, _ = self._ler_md("GLOSSARY.md")
        return [TermoGlossario.model_validate(t) for t in frente.get("termos") or []]

    def atualizar_glossario(self, novos: Sequence[TermoGlossario]) -> None:
        """Mescla por termo (sem diferenciar caixa); a definição mais recente prevalece, salvo sobre o termo que a
        pessoa cadastrou."""
        termos = {t.termo.casefold(): t for t in self.ler_glossario()}
        for t in novos:
            atual = termos.get(t.termo.casefold())
            if t.cadastrado or atual is None or not atual.cadastrado:
                termos[t.termo.casefold()] = t
        self.salvar_glossario(list(termos.values()))

    def salvar_questionario(self, entrevista_id: str, rodada: int, markdown: str) -> str:
        caminho = f"questionarios/{self._id(entrevista_id)}-rodada-{rodada:02d}.md"
        self._escrever(caminho, markdown)
        return caminho

    # ---------- AGENTS.md ----------

    def _pronto_para_desenvolvimento(self, entrevistas: Sequence[Entrevista]) -> list[str]:
        aceites = {a.entrevista_id: a for a in self.listar_aceites()}
        prontas = [
            (e, aceites[e.id])
            for e in entrevistas
            if e.tipo is TipoEntrevista.NEGOCIO and e.status is StatusEntrevista.ACEITA and e.id in aceites
        ]
        linhas = [
            "## Pronto para desenvolvimento",
            "",
            (
                "Insumo de desenvolvimento são só as entrevistas desta seção, cada uma lida na tag do aceite dela "
                "(`git show <tag>:<caminho>`, ou `git worktree add <pasta> <tag>`): os requisitos com status "
                "`aprovado` listados, o desfecho e os diagramas definitivos. Requisito em `rascunho` ou `rejeitado`, "
                "diagrama da análise e entrevista fora desta seção não são insumo."
            ),
            "",
        ]
        if not prontas:
            return [*linhas, "_Nenhuma entrevista aceita ainda._", ""]
        for e, a in prontas:
            desfecho = f"entrevistas/{e.id}/desfecho.md"
            requisitos = ", ".join(f"[{r}](requisitos/{r}.md)" for r in a.requisitos)
            diagramas = ", ".join(f"[{d}]({DIAGRAMAS[d[:3]][0]}/{d}.md)" for d in a.diagramas)
            linhas += [
                f"### {e.id} — {linha(e.titulo)}",
                "",
                (
                    f"- **Tag:** `{a.tag}`, aceite de {linha(a.aceito_por)} em {a.aceito_em.date().isoformat()}. "
                    f"Exemplo: `git show {a.tag}:{desfecho}`."
                ),
                f"- **Desfecho:** [{desfecho}]({desfecho}), sha256 `{a.desfecho_sha256}`.",
                f"- **Requisitos aprovados:** {requisitos or 'nenhum'}.",
                f"- **Diagramas definitivos:** {diagramas or 'nenhum'}.",
                *(
                    [f"- **Ciclo de:** {e.ciclo_de}, a entrevista anterior desta cadeia."]
                    if e.ciclo_de
                    else []
                ),
                "",
            ]
        return linhas

    def _linhas_das_skills(self) -> list[list[object]]:
        linhas = []
        for arquivo in self._listar("skills/*/SKILL.md"):
            caminho = arquivo.relative_to(self.dir).as_posix()
            frente, _ = self._ler_md(caminho)
            meta = frente["metadata"]
            link, versao = Markdown(f"[{frente['name']}]({caminho})"), Markdown(f"`{meta['versao']}`")
            linhas.append([link, meta["nome"], versao, frente["description"], meta["entrevista"]])
        return linhas

    def _agents_md(self) -> str:
        projeto = self.ler_projeto()
        entrevistas = self.listar_entrevistas()
        requisitos = self.listar_requisitos()
        perguntas = self.listar_perguntas()
        tecnicas = [p for p in perguntas if p.natureza is NaturezaPergunta.TECNICA]
        abertas = [p for p in perguntas if p.status is StatusPergunta.ABERTA and p not in tecnicas]
        lacunas = [p for p in tecnicas if p.status is StatusPergunta.ABERTA]
        suspensas = [p for p in perguntas if p.status is StatusPergunta.SUSPENSA]
        aceitas = {e.id for e in entrevistas if e.status is StatusEntrevista.ACEITA}
        definitivos = {
            d: a.tag for a in self.listar_aceites() if a.entrevista_id in aceitas for d in a.diagramas
        }
        return "\n".join(
            [
                f"# AGENTS.md — {linha(projeto.nome)}",
                "",
                "> Gerado pelo Estúdio de Requisitos a cada commit. Não edite à mão: a próxima operação sobrescreve.",
                "",
                linha(projeto.descricao),
                "",
                f"Segmento: {projeto.segmento.value}. Produtos: {linha(', '.join(projeto.produtos)) or '—'}.",
                "",
                *self._pronto_para_desenvolvimento(entrevistas),
                "## Como ler este repositório",
                "",
                (
                    "- Todo artefato tem um id estável (`RF-0001`, `RNF-0001`, `RN-0001`, `PRC-0001`, `SEQ-0001`, "
                    "`WFL-0001`, `JOR-0001`, `PRG-0001`, `DEC-0001`, `ENT-0001`, `TRN-0001`). O id é o nome do arquivo."
                ),
                (
                    "- `requisitos/<id>.md`: o front matter YAML é o dado canônico; o "
                    "corpo é a versão legível gerada a partir dele."
                ),
                (
                    "- Diagramas: `<id>.json` é o modelo canônico; `.bpmn` ou `.mmd` é a notação gerada; `<id>.md` traz o "
                    "diagrama e a explicação numerada, com a mesma numeração do diagrama."
                ),
                (
                    "- `entrevistas/<ENT>/<TRN>.md`: transcrição com PII já removida, um segmento numerado por linha. "
                    "Cite trechos como `TRN-0001 #12`."
                ),
                (
                    "- `entrevistas/<ENT>/analise.md`: itens gerados, descartados e motivo, provedor, modelo e versões "
                    "de prompt."
                ),
                (
                    "- `entrevistas/<ENT>/desfecho.md`: o desfecho com que a pessoa concordou ao concluir a entrevista "
                    "(requisitos por tipo, decisões vigentes, fatos das fontes e glossário), regravado a cada conclusão. "
                    "O sha256 dele fica no evento `entrevista.aceitar`."
                ),
                (
                    "- `entrevistas/<ENT>/aceite.yaml`: a última conclusão da entrevista, com a tag, os requisitos "
                    "aprovados e os diagramas definitivos."
                ),
                (
                    "- `perguntas/<id>.yaml` e `decisoes/<id>.md` (ADR): o questionamento com a área. Toda decisão aponta "
                    "para a pergunta de origem; todo requisito alterado por decisão lista o id dela em `decisoes`."
                ),
                (
                    "- `verdades/<VRD>.md`: as verdades e os mandatos do projeto, que todo requisito respeita. Só vale "
                    "a de status vigente; todo requisito que se apoia numa verdade lista o id dela em `verdades`."
                ),
                (
                    "- `skills/<id>/SKILL.md`: as skills do projeto, no formato de Agent Skills. Cada uma traz os "
                    "termos, as regras, as exceções e os papéis de um assunto do negócio. Leia a do assunto antes de "
                    "construir o que ela cobre. O trecho que sustenta cada item está em `entrevistas/<ENT>/skill.yaml`, "
                    "da entrevista citada no cabeçalho dela."
                ),
                "- `questionarios/`: rodadas exportadas para resposta assíncrona.",
                "- `GLOSSARY.md`: use o termo preferido e evite os sinônimos listados.",
                (
                    "- `auditoria/eventos.jsonl`: log de auditoria só de acréscimo, uma linha por evento, encadeada por "
                    "hash. Não edite."
                ),
                "- Histórico e autoria: `git log --follow -- <arquivo>`. Cada commit é uma operação com autor humano.",
                "",
                "## Quando faltar informação",
                "",
                (
                    "Estes arquivos registram o que a área de negócio e os usuários disseram. Quem usa este "
                    "repositório para construir é outra pessoa: o engenheiro que está com você."
                ),
                "",
                (
                    "1. Procure antes de perguntar: o desfecho e os requisitos aprovados da entrevista, depois "
                    "`decisoes/`, `verdades/`, `GLOSSARY.md`, `skills/` e a transcrição citada na fonte."
                ),
                (
                    "2. Se a resposta não está aqui, pergunte ao engenheiro e espere. Não invente valor, regra, "
                    "sistema nem integração. Diga o id do item, o que falta e o que a resposta muda."
                ),
                (
                    "3. Trate como sem resposta a pergunta aberta ou suspensa, a lacuna técnica e a decisão que "
                    'registra uma pendência ou um "não sei". A recomendação delas é proposta do modelo, não decisão.'
                ),
                (
                    "4. Dúvida técnica, como stack, integração, dados e infraestrutura, quem responde é o engenheiro. "
                    "Dúvida de regra de negócio, que muda o que o sistema faz, o engenheiro leva à área: não a decida "
                    "por ela."
                ),
                (
                    "5. Quando dois itens se contradizem, mostre os dois ao engenheiro, com os ids, em vez de escolher um."
                ),
                "",
                "## Convenções para agentes",
                "",
                "- Requisito precisa de pelo menos uma fonte (trecho literal da transcrição) ou de uma decisão.",
                "- RNF traz métrica verificável; critérios de aceite em Gherkin (`Dado ... Quando ... Então ...`).",
                "- Não mude o status de um item à mão: quem muda é o Estúdio de Requisitos.",
                "- Não reintroduza dados pessoais; marcadores como `[CPF]` ficam como estão.",
                "- Ao propor mudança, cite o id do item e o segmento da transcrição ou a decisão que a sustenta.",
                "",
                "## Índice",
                "",
                "### Entrevistas",
                "",
                tabela(
                    ["Id", "Título", "Área", "Produto", "Status", "Desfecho"],
                    [
                        [
                            Markdown(f"[{e.id}](entrevistas/{e.id}/entrevista.yaml)"),
                            e.titulo,
                            e.area,
                            e.produto,
                            e.status.value,
                            Markdown(f"[desfecho.md](entrevistas/{e.id}/desfecho.md)")
                            if (self.dir / "entrevistas" / e.id / "desfecho.md").is_file()
                            else "—",
                        ]
                        for e in entrevistas
                    ],
                ),
                "",
                "### Skills do projeto",
                "",
                tabela(["Id", "Nome", "Versão", "Quando usar", "Entrevista"], self._linhas_das_skills()),
                "",
                "### Requisitos",
                "",
                tabela(
                    ["Id", "Tipo", "Status", "Prioridade", "Título"],
                    [
                        [
                            Markdown(f"[{r.id}](requisitos/{r.id}.md)"),
                            r.tipo.value,
                            r.status.value,
                            r.prioridade.value,
                            r.titulo,
                        ]
                        for r in requisitos
                    ],
                ),
                "",
                "### Diagramas",
                "",
                tabela(
                    ["Id", "Tipo", "Título", "Situação"],
                    [
                        [
                            Markdown(f"[{d.id}]({DIAGRAMAS[d.id[:3]][0]}/{d.id}.md)"),
                            DIAGRAMAS[d.id[:3]][0],
                            d.titulo,
                            Markdown(
                                f"definitivo, `{definitivos[d.id]}`"
                                if d.id in definitivos
                                else "não é insumo: da análise ou de um aceite anterior"
                            ),
                        ]
                        for d in self.listar_diagramas()
                    ],
                ),
                "",
                "### Perguntas abertas",
                "",
                tabela(
                    ["Id", "Natureza", "Rodada", "Título"],
                    [
                        [
                            Markdown(f"[{p.id}](perguntas/{p.id}.yaml)"),
                            p.natureza.value,
                            p.rodada or "—",
                            p.titulo,
                        ]
                        for p in abertas
                    ],
                ),
                "",
                "### Lacunas técnicas",
                "",
                (
                    "Perguntas que só o time técnico responde, como integração, origem dos dados e stack. A área de "
                    "negócio não as responde e elas não travam o aceite. A recomendação é a proposta do modelo, "
                    "ainda não decidida; o contexto está no arquivo da pergunta."
                ),
                "",
                tabela(
                    ["Id", "Entrevista", "Título", "Recomendação", "Afeta"],
                    [
                        [
                            Markdown(f"[{p.id}](perguntas/{p.id}.yaml)"),
                            p.entrevista_id,
                            p.titulo,
                            p.recomendacao,
                            ", ".join(p.afeta) or "—",
                        ]
                        for p in lacunas
                    ],
                ),
                "",
                "### Perguntas suspensas",
                "",
                (
                    "Têm resposta guardada, mas um pré-requisito foi reaberto. A resposta só volta a valer "
                    "quando o pré-requisito for respondido de novo."
                ),
                "",
                tabela(
                    ["Id", "Natureza", "Rodada", "Suspensa por", "Título"],
                    [
                        [
                            Markdown(f"[{p.id}](perguntas/{p.id}.yaml)"),
                            p.natureza.value,
                            p.rodada or "—",
                            p.reaberta_por or "—",
                            p.titulo,
                        ]
                        for p in suspensas
                    ],
                ),
                "",
                "### Decisões",
                "",
                tabela(
                    ["Id", "Título", "Pergunta"],
                    [
                        [Markdown(f"[{d.id}](decisoes/{d.id}.md)"), d.titulo, d.pergunta_id]
                        for d in self.listar_decisoes()
                    ],
                ),
                "",
            ]
        )
