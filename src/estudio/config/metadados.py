"""Metadados declarativos dos provedores de LLM e das conexões externas.

A tela de configuração desenha um formulário por descritor: rótulo, descrição, link da documentação e
os campos, com tipo, obrigatoriedade, ajuda e exemplo. Incluir um conector é incluir um descritor aqui
e o mapeamento dele em `estudio.config.store`, sem template novo.

O nome de cada campo é o nome do campo na configuração tipada (`ConfiguracaoLLM` ou a seção de
`ConfiguracaoConectores`). Por isso a variável de ambiente que vence o arquivo é derivável do nome:
`ESTUDIO_LLM_<CAMPO>` no LLM e `ESTUDIO_<SECAO>_<CAMPO>` nas conexões.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

TipoCampo = Literal["texto", "url", "segredo", "selecao", "numero"]
Papel = Literal["fonte", "rastreador", "wiki"]

TipoLLM = Literal[
    "claude_code", "anthropic", "foundry_claude", "foundry_openai", "azure_openai", "openai_compat", "fake"
]
TipoConexao = Literal["confluence", "jira", "azure_boards", "azure_wiki", "databricks", "fake"]


class Campo(BaseModel):
    model_config = ConfigDict(frozen=True)

    nome: str
    rotulo: str
    tipo: TipoCampo
    obrigatorio: bool = False
    ajuda: str = ""
    exemplo: str = ""
    opcoes: list[str] = []
    padrao: str = ""


class Descritor(BaseModel):
    model_config = ConfigDict(frozen=True)

    tipo: str
    rotulo: str
    descricao: str
    documentacao: str
    campos: list[Campo]
    papeis: list[Papel] = []  # só nas conexões
    secao: str = ""  # seção de `ConfiguracaoConectores`; só nas conexões

    def campo(self, nome: str) -> Campo | None:
        return next((c for c in self.campos if c.nome == nome), None)


class Metadados(BaseModel):
    model_config = ConfigDict(frozen=True)

    llm: list[Descritor]
    conexoes: list[Descritor]
    tarefas: dict[str, str]  # tarefa do LLM -> rótulo, para a tabela de modelo por tarefa


TAREFAS_LLM: dict[str, str] = {
    "requisitos": "Requisitos",
    "processos": "Processos BPMN",
    "sequencias": "Diagramas de sequência",
    "workflows": "Workflows de estados",
    "jornadas": "Jornadas do cliente",
    "perguntas": "Perguntas para você",
    "sugerir_rnf": "Sugerir RNF para você decidir",
    "materializar_rnf": "Ler a resposta livre sobre um RNF sugerido",
    "glossario": "Glossário",
    "incorporar_resposta": "Incorporar a resposta",
    "resolver_fato": "Resolver fato nas fontes",
    "avaliar_impacto": "Avaliar impacto de resposta alterada",
    "confrontar": "Confrontar as regras antes da conclusão",
    "enquadrar": "Enquadrar a entrevista por chat",
    "entrevistar": "Conduzir a entrevista por chat",
    "entrevistar_fundacao": "Conduzir a entrevista de fundação por chat",
    "entrevistar_skill": "Conduzir a entrevista de skill do projeto por chat",
    "ilustrar": "Ilustrar a conversa com um diagrama",
    "verdades": "Propor as verdades do projeto",
    "skill_projeto": "Propor os itens de uma skill do projeto",
    "aceite_processos": "Processos BPMN definitivos",
    "aceite_sequencias": "Sequências definitivas",
    "aceite_workflows": "Workflows definitivos",
    "aceite_jornadas": "Jornadas definitivas",
}

_MODELO_CLAUDE = Campo(
    nome="modelo",
    rotulo="Modelo",
    tipo="texto",
    ajuda="Id do modelo. Vazio usa o Claude Opus 5.5.",
    exemplo="claude-opus-5-5",
    padrao="claude-opus-5-5",
)
_TIMEOUT = Campo(
    nome="timeout",
    rotulo="Tempo limite por chamada (s)",
    tipo="numero",
    ajuda="Uma análise grande pode levar alguns minutos por tarefa.",
    exemplo="600",
    padrao="600",
)


def _deployment(exemplo: str) -> Campo:
    return Campo(
        nome="modelo",
        rotulo="Deployment",
        tipo="texto",
        obrigatorio=True,
        ajuda="Nome do deployment do modelo no recurso, como aparece no portal.",
        exemplo=exemplo,
    )


def _endpoint(exemplo: str, ajuda: str) -> Campo:
    return Campo(
        nome="base_url", rotulo="Endpoint", tipo="url", obrigatorio=True, ajuda=ajuda, exemplo=exemplo
    )


_AUTH_AZURE = Campo(
    nome="auth",
    rotulo="Autenticação",
    tipo="selecao",
    obrigatorio=True,
    opcoes=["api-key", "bearer"],
    padrao="api-key",
    ajuda="`api-key`: chave do recurso no cabeçalho api-key. `bearer`: token do Microsoft Entra ID.",
)
_CHAVE_AZURE = Campo(
    nome="api_key",
    rotulo="Chave ou token Entra ID",
    tipo="segredo",
    obrigatorio=True,
    ajuda="Chave do recurso (com api-key) ou token de acesso do Entra ID (com bearer). Em produção, "
    "prefira ESTUDIO_LLM_API_KEY vinda do Key Vault.",
)

DESCRITORES_LLM: dict[str, Descritor] = {
    d.tipo: d
    for d in [
        Descritor(
            tipo="claude_code",
            rotulo="Claude Code (local)",
            descricao="Usa o Claude Code instalado nesta máquina, em modo headless, com a conta já logada. "
            "Não pede chave. O custo de cada chamada vem do próprio Claude Code. Para indicar o executável, "
            "defina ESTUDIO_CLAUDE_CODE_EXECUTAVEL com o caminho absoluto.",
            documentacao="https://code.claude.com/docs/en/headless",
            campos=[_MODELO_CLAUDE, _TIMEOUT],
        ),
        Descritor(
            tipo="anthropic",
            rotulo="Claude API (Anthropic)",
            descricao="API de mensagens da Anthropic, com chave de API.",
            documentacao="https://platform.claude.com/docs/en/api/messages",
            campos=[
                _MODELO_CLAUDE,
                Campo(
                    nome="api_key",
                    rotulo="Chave de API",
                    tipo="segredo",
                    obrigatorio=True,
                    exemplo="sk-ant-...",
                ),
                Campo(
                    nome="base_url",
                    rotulo="URL base",
                    tipo="url",
                    ajuda="Vazio usa a API pública. Preencha para passar por um gateway (APIM).",
                    exemplo="https://api.anthropic.com",
                    padrao="https://api.anthropic.com",
                ),
                _TIMEOUT,
            ],
        ),
        Descritor(
            tipo="foundry_claude",
            rotulo="Claude no Microsoft Foundry",
            descricao="Modelos Claude implantados num recurso do Microsoft Foundry, pela API de mensagens.",
            documentacao="https://platform.claude.com/docs/en/build-with-claude/claude-in-microsoft-foundry",
            campos=[
                _endpoint(
                    "https://<recurso>.services.ai.azure.com/anthropic",
                    "Endpoint Anthropic do recurso, terminado em /anthropic.",
                ),
                _deployment("claude-opus-5-5"),
                _AUTH_AZURE,
                _CHAVE_AZURE,
                _TIMEOUT,
            ],
        ),
        Descritor(
            tipo="foundry_openai",
            rotulo="Modelos OpenAI no Microsoft Foundry",
            descricao="Modelos de chat implantados num recurso do Microsoft Foundry, pela API v1 compatível "
            "com OpenAI.",
            documentacao="https://learn.microsoft.com/azure/ai-foundry/",
            campos=[
                _endpoint(
                    "https://<recurso>.services.ai.azure.com/openai/v1",
                    "Endpoint OpenAI v1 do recurso, terminado em /openai/v1.",
                ),
                _deployment("gpt-deployment"),
                _AUTH_AZURE,
                _CHAVE_AZURE,
                _TIMEOUT,
            ],
        ),
        Descritor(
            tipo="azure_openai",
            rotulo="Azure OpenAI",
            descricao="Recurso Azure OpenAI, pela API v1.",
            documentacao="https://learn.microsoft.com/azure/ai-services/openai/",
            campos=[
                _endpoint(
                    "https://<recurso>.openai.azure.com/openai/v1",
                    "Endpoint do recurso, terminado em /openai/v1.",
                ),
                _deployment("gpt-deployment"),
                _AUTH_AZURE,
                _CHAVE_AZURE,
                _TIMEOUT,
            ],
        ),
        Descritor(
            tipo="openai_compat",
            rotulo="Compatível com OpenAI (OpenAI, Ollama)",
            descricao="Qualquer API `/chat/completions` com JSON schema: OpenAI, Ollama local ou um gateway.",
            documentacao="https://platform.openai.com/docs/api-reference/chat",
            campos=[
                Campo(
                    nome="base_url",
                    rotulo="URL base",
                    tipo="url",
                    obrigatorio=True,
                    ajuda="OpenAI: https://api.openai.com/v1. Ollama: http://localhost:11434/v1.",
                    exemplo="https://api.openai.com/v1",
                ),
                Campo(nome="modelo", rotulo="Modelo", tipo="texto", obrigatorio=True, exemplo="llama3.1"),
                Campo(
                    nome="auth",
                    rotulo="Autenticação",
                    tipo="selecao",
                    opcoes=["bearer", "basic"],
                    padrao="bearer",
                    ajuda="`bearer`: chave de API no cabeçalho Authorization. `basic`: usuário e senha do gateway.",
                ),
                Campo(
                    nome="usuario",
                    rotulo="Usuário",
                    tipo="texto",
                    ajuda="Só com autenticação basic.",
                ),
                Campo(
                    nome="api_key",
                    rotulo="Chave de API ou senha",
                    tipo="segredo",
                    ajuda="Com bearer, a chave de API; com basic, a senha. Vazio para um servidor que não pede chave.",
                ),
                _TIMEOUT,
            ],
        ),
        Descritor(
            tipo="fake",
            rotulo="Demonstração (offline)",
            descricao="LLM determinístico, sem rede e sem custo. Serve para demonstração e testes.",
            documentacao="",
            campos=[],
        ),
    ]
}


def _url(
    nome: str, rotulo: str, exemplo: str, ajuda: str = "", obrigatorio: bool = True, padrao: str = ""
) -> Campo:
    return Campo(
        nome=nome,
        rotulo=rotulo,
        tipo="url",
        obrigatorio=obrigatorio,
        exemplo=exemplo,
        ajuda=ajuda,
        padrao=padrao,
    )


def _texto(
    nome: str, rotulo: str, *, exemplo: str = "", ajuda: str = "", obrigatorio: bool = False, padrao: str = ""
) -> Campo:
    return Campo(
        nome=nome,
        rotulo=rotulo,
        tipo="texto",
        obrigatorio=obrigatorio,
        exemplo=exemplo,
        ajuda=ajuda,
        padrao=padrao,
    )


def _segredo(nome: str, rotulo: str, ajuda: str, obrigatorio: bool = True) -> Campo:
    return Campo(nome=nome, rotulo=rotulo, tipo="segredo", obrigatorio=obrigatorio, ajuda=ajuda)


_AZDO_COMUM = [
    _texto(
        "organizacao",
        "Organização",
        obrigatorio=True,
        exemplo="banco",
        ajuda="No Azure DevOps Server, a coleção.",
    ),
    _texto("projeto", "Projeto", obrigatorio=True, exemplo="Credito PJ"),
    _segredo(
        "pat", "Personal access token", "PAT da conta de serviço. Preencha o PAT ou o token Entra ID.", False
    ),
    _segredo("token_entra", "Token Entra ID", "Token de acesso do Entra ID, no lugar do PAT.", False),
    _url(
        "url",
        "URL da organização",
        "https://dev.azure.com",
        "Mude só no Azure DevOps Server.",
        False,
        "https://dev.azure.com",
    ),
]

DESCRITORES_CONEXAO: dict[str, Descritor] = {
    d.tipo: d
    for d in [
        Descritor(
            tipo="confluence",
            rotulo="Confluence",
            descricao="Busca páginas para responder perguntas de fato e publica os requisitos como páginas.",
            documentacao="https://developer.atlassian.com/cloud/confluence/rest/v2/intro/",
            papeis=["fonte", "wiki"],
            secao="confluence",
            campos=[
                _url("url", "URL do site", "https://banco.atlassian.net", "Sem /wiki no fim."),
                _texto("email", "E-mail da conta", obrigatorio=True, exemplo="svc-estudio@banco.com.br"),
                _segredo("token", "API token", "API token da conta de serviço."),
                _texto("espaco", "Espaço de publicação", exemplo="REQ", ajuda="Obrigatório para publicar."),
                _texto(
                    "pagina_pai_id",
                    "Página pai",
                    exemplo="123456789",
                    ajuda="Id da página sob a qual as novas são criadas.",
                ),
                _texto(
                    "espacos_busca",
                    "Espaços de busca",
                    exemplo="CRED,PLD",
                    ajuda="Separados por vírgula. Vazio busca em todos.",
                ),
            ],
        ),
        Descritor(
            tipo="jira",
            rotulo="Jira",
            descricao="Busca issues para responder perguntas de fato e publica os requisitos como issues.",
            documentacao="https://developer.atlassian.com/cloud/jira/platform/rest/v3/intro/",
            papeis=["fonte", "rastreador"],
            secao="jira",
            campos=[
                _url("url", "URL do site", "https://banco.atlassian.net"),
                Campo(
                    nome="implantacao",
                    rotulo="Implantação",
                    tipo="selecao",
                    obrigatorio=True,
                    opcoes=["cloud", "datacenter"],
                    padrao="cloud",
                    ajuda="No Cloud, o token é um API token e o e-mail é obrigatório. No Data Center, é um PAT.",
                ),
                _texto(
                    "email",
                    "E-mail da conta",
                    exemplo="svc-estudio@banco.com.br",
                    ajuda="Obrigatório no Cloud.",
                ),
                _segredo("token", "Token", "API token no Cloud, PAT no Data Center."),
                _texto("tipo_issue", "Tipo de issue", exemplo="Story", padrao="Story"),
                _texto(
                    "projetos_busca",
                    "Projetos de busca",
                    exemplo="CRED,CART",
                    ajuda="Separados por vírgula. Vazio busca em todos.",
                ),
            ],
        ),
        Descritor(
            tipo="azure_boards",
            rotulo="Azure Boards",
            descricao="Busca work items para responder perguntas de fato e publica os requisitos como work items.",
            documentacao="https://learn.microsoft.com/rest/api/azure/devops/wit/",
            papeis=["fonte", "rastreador"],
            secao="azdo",
            campos=[
                *_AZDO_COMUM,
                _texto("tipo_item", "Tipo de work item", exemplo="User Story", padrao="User Story"),
            ],
        ),
        Descritor(
            tipo="azure_wiki",
            rotulo="Azure DevOps Wiki",
            descricao="Busca páginas da wiki para responder perguntas de fato e publica os requisitos como páginas.",
            documentacao="https://learn.microsoft.com/rest/api/azure/devops/wiki/",
            papeis=["fonte", "wiki"],
            secao="azdo",
            campos=[
                *_AZDO_COMUM,
                _texto("wiki", "Wiki", obrigatorio=True, exemplo="Credito-PJ.wiki"),
                _url(
                    "url_busca",
                    "URL da busca",
                    "https://almsearch.dev.azure.com",
                    "Mude só no Azure DevOps Server.",
                    False,
                    "https://almsearch.dev.azure.com",
                ),
            ],
        ),
        Descritor(
            tipo="databricks",
            rotulo="Databricks",
            descricao="Consulta o Unity Catalog para responder perguntas de fato. Só leitura.",
            documentacao="https://docs.databricks.com/api/workspace/statementexecution",
            papeis=["fonte"],
            secao="databricks",
            campos=[
                _url("host", "Host do workspace", "https://adb-1234567890123456.7.azuredatabricks.net"),
                _segredo(
                    "token", "Token", "Token pessoal. Preencha o token ou o client id e o secret.", False
                ),
                _texto(
                    "client_id",
                    "Client id do service principal",
                    exemplo="00000000-0000-0000-0000-000000000000",
                ),
                _segredo(
                    "client_secret",
                    "Secret do service principal",
                    "Secret OAuth do service principal.",
                    False,
                ),
                _texto(
                    "warehouse_id",
                    "SQL warehouse",
                    exemplo="1234567890abcdef",
                    ajuda="Obrigatório com consultas SQL.",
                ),
                _texto(
                    "esquemas", "Esquemas", exemplo="main.crm,main.credito", ajuda="Separados por vírgula."
                ),
            ],
        ),
        Descritor(
            tipo="fake",
            rotulo="Dados de demonstração",
            descricao="Fonte, rastreador e wiki fictícios, em memória. Desligue fora do sandbox: os fatos "
            "que ela devolve são inventados.",
            documentacao="",
            papeis=["fonte", "rastreador", "wiki"],
            campos=[],
        ),
    ]
}


def metadados() -> Metadados:
    return Metadados(
        llm=list(DESCRITORES_LLM.values()), conexoes=list(DESCRITORES_CONEXAO.values()), tarefas=TAREFAS_LLM
    )


def nome_da_fonte(tipo: str) -> str:
    """O nome que a pessoa conhece, como Confluence; o próprio tipo, se ele não é de um conector daqui."""
    return DESCRITORES_CONEXAO[tipo].rotulo if tipo in DESCRITORES_CONEXAO else tipo
