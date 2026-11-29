# Estúdio de Requisitos

O Estúdio de Requisitos transforma transcrições de entrevistas com áreas de negócio do banco em três tipos de artefato:

- **Requisitos:** funcionais, não funcionais e regras de negócio, com critérios de aceite em Gherkin.
- **Diagramas:** processo em BPMN, sequência, workflow de estados e jornada do cliente.
- **Decisões:** cada resposta da área a uma pergunta do Estúdio vira um registro no formato ADR.

Todo requisito cita o trecho da transcrição que o sustenta ou a decisão que o mudou. Cada projeto é um repositório Git, que Claude Code e outros agentes leem depois.

Este repositório é o sandbox. Ele roda na sua máquina, sem Azure, com LLM e conectores fake por padrão. O desenho do sistema está em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Rodar localmente

Você precisa de:

- Python 3.11 ou mais novo.
- [uv](https://docs.astral.sh/uv/).
- `git` no `PATH`. O Estúdio chama o `git` a cada gravação.

Na raiz do repositório, instale as dependências e suba o servidor:

```
uv sync
uv run estudio
```

Abra <http://127.0.0.1:8000> e entre com um dos usuários da lista.

No modo dev, o log mostra `ESTUDIO_SECRET_KEY ausente: chave de sessão aleatória; as sessões caem ao reiniciar`. O aviso é esperado. Depois de reiniciar o servidor, você entra de novo.

Rode o Estúdio a partir da raiz do repositório. Ele procura a pasta `data/` e o arquivo `.env` na pasta em que o processo começa.

Para rodar os testes e o lint:

```
uv run pytest -q
uv run ruff check .
```

Os testes ficam em `tests/core`, `tests/connectors`, `tests/diagrams` e `tests/web`. Para rodar só os testes da interface, use `uv run pytest -q tests/web`.

## Verificação visual

A bateria visual desenha cada diagrama no Microsoft Edge, como a tela do Estúdio desenha, e mede se figuras, textos e setas se sobrepõem. Ela precisa do Edge instalado. O Playwright, das dependências de dev, usa o Edge da máquina e não baixa navegador. Sem o Edge, os testes são pulados com o motivo.

A suíte normal pula a bateria. Na raiz do repositório, rode um destes comandos:

```
uv run pytest -m visual
uv run python scripts/verificar_visual.py
```

Os dois rodam os mesmos 86 casos, em cerca de 3 minutos. O pytest roda também dois controles do detector e um teste de cobertura. No script, `--tipo` limita a um tipo: `sequencia`, `workflow`, `jornada` ou `bpmn`. O script imprime, por tipo, o total, os aprovados, as falhas e o maior SVG. Nos BPMN, ele também diz se `verificar_layout` concorda com o navegador. Ele sai com 0 se tudo passa, com 1 se algum caso falha e com 2 sem o Edge.

As saídas ficam em `data/visual/`, fora do Git:

- `data/visual/<tipo>/<caso>.png`: a screenshot do visor de cada caso que falhou. A mensagem da falha cita o caminho. Com `--todas`, o script guarda a screenshot de todos os casos.
- `data/visual/relatorio.json`: o relatório completo do script, com as violações de cada caso.

O desenho da prova está em [Verificação visual, na arquitetura](docs/ARCHITECTURE.md#verificação-visual).

## Usuários de desenvolvimento e papéis

No modo dev, a tela **Entrar** lista usuários sem senha. A lista padrão é esta:

| Login | Nome na tela | Papel |
| --- | --- | --- |
| `ana` | Ana Analista | `analista` |
| `bruno` | Bruno Negócio | `area_negocio` |
| `carla` | Carla Aprovadora | `aprovador` |
| `admin` | Administração | `admin` |

Para trocar a lista, defina `ESTUDIO_USUARIOS_DEV` no formato `login=papel[+papel],...`. Um usuário pode ter mais de um papel:

```
ESTUDIO_USUARIOS_DEV=ana=analista+area_negocio,carla=aprovador
```

A variável substitui a lista padrão inteira. Um papel desconhecido ou um usuário sem papel impede a app de subir. O parser é a função `usuarios_dev` em `src/estudio/web/config.py`.

Todo usuário logado vê todas as telas. As ações dependem do papel. As máquinas de estado `ENTREVISTA` e `REQUISITO` em `src/estudio/domain/states.py` e as constantes `CRIAR` e `RESPONDER` em `src/estudio/servicos.py` definem as permissões:

| Papel | Na entrevista | No requisito |
| --- | --- | --- |
| `analista` | Cria projeto e entrevista. Carrega transcrições, analisa e inicia o questionamento. Responde perguntas. Confirma o entendimento e reabre o questionamento. | Envia o rascunho para revisão. Devolve o requisito em revisão. Rejeita o rascunho. Reabre o requisito publicado. |
| `area_negocio` | Responde perguntas. Confirma o entendimento e reabre o questionamento. | Valida o requisito em revisão. Devolve o requisito em revisão. Rejeita o rascunho e o requisito em revisão. |
| `aprovador` | Publica a entrevista com entendimento confirmado. | Aprova o requisito validado. Devolve o requisito validado. Rejeita o rascunho e o requisito em revisão. |
| `admin` | Faz tudo o que os outros papéis fazem. | Dispara qualquer transição. |

## Fluxo completo na interface

Neste roteiro, você leva uma entrevista da transcrição até a publicação, com as três transcrições de exemplo de `samples/transcricoes/`. O LLM fake e os conectores fake dispensam rede e chave de API.

Para trocar de usuário no meio do roteiro, clique em **Sair** no topo da página e entre com outro.

1. Entre como **Ana Analista**.
2. Em **Projetos**, preencha **Novo projeto** e clique em **Criar projeto**.
	O Estúdio cria o repositório `data/workspaces/<id>/`. O id vem do nome: "Crédito PJ" vira `credito-pj`. A visão geral do projeto mostra o id em **Workspace**.
3. Na visão geral, abra **Nova entrevista**, preencha os campos e clique em **Criar entrevista**.
	A entrevista ganha o id `ENT-0001`.
4. Na tela da entrevista, em **Carregar transcrições**, selecione os três arquivos de `samples/transcricoes/` e clique em **Carregar**.
	- O Estúdio aceita `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo. O limite é `LIMITE_BYTES` em `src/estudio/pipeline/ingest.py`. Um envio leva até `ESTUDIO_MAX_ARQUIVOS` arquivos.
	- Antes de gravar, o Estúdio troca CPF, CNPJ, e-mail, telefone, cartão, agência e conta por marcadores como `[CPF]`. CPF, CNPJ e cartão só saem quando o dígito verificador confere.
	- Só o texto redigido vai para o Git e para o LLM. O arquivo original vai para `data/raw/`, fora do Git.
	- O aviso lista `TRN-0001`, `TRN-0002` e `TRN-0003` e o total de dados pessoais removidos. A seção **Transcrições redigidas** mostra cada transcrição com os segmentos numerados.
5. Em **Próximos passos**, clique em **Analisar transcrições**.
	- O LLM gera requisitos, diagramas, perguntas e termos de glossário. Cada requisito cita trechos literais da transcrição.
	- O Estúdio confere cada trecho contra a transcrição redigida e remove o trecho que não aparece nela. Um requisito sem trecho conferido e sem decisão que o sustente é descartado.
	- O **Relatório da análise** lista os itens gerados, os descartados e o motivo de cada descarte.
6. Clique em **Iniciar questionamento**. A tela **Questionamento** abre a rodada 1.
	- Antes de abrir a rodada, o Estúdio procura a resposta de cada pergunta de fato nas fontes de `ESTUDIO_FONTES`. A resposta encontrada aparece em **Fatos resolvidos pelas fontes**, com a evidência, e não chega à área.
	- Um fato sem resposta nas fontes vira pergunta de decisão, marcada com "fato não encontrado nas fontes".
	- A rodada mostra todas as perguntas abertas cujas dependências já têm resposta. Cada pergunta traz uma recomendação.
7. Entre como **Bruno Negócio**, abra a entrevista e clique em **Abrir questionamento**.
	- Em cada pergunta, escolha **Aceitar recomendação**, uma das opções ou **Outra resposta**. Depois, clique em **Registrar respostas**.
	- Cada resposta vira uma decisão `DEC-NNNN` e gera uma nova versão dos requisitos e diagramas afetados.
	- Você pode responder parte da rodada. A rodada seguinte abre quando todas as perguntas da rodada atual têm resposta.
	- Para mandar a rodada a uma pessoa fora do Estúdio, clique em **Exportar questionário (Markdown)**. O Estúdio não importa o arquivo respondido. Registre as respostas recebidas nesta mesma tela.
8. Quando a tela mostrar "Fronteira vazia", clique em **Confirmar entendimento compartilhado**, em **Portão de confirmação**.
	A entrevista passa a `entendimento_confirmado`. Só nesse estado ela pode ser publicada. Para voltar a perguntar, use **Reabrir questionamento** na tela da entrevista.
9. Leve um requisito até `aprovado`. Abra o requisito em **Requisitos** e use os botões de **Ações**, nesta ordem:
	1. Como Ana, clique em **Enviar para revisão**.
	2. Como Bruno, clique em **Validar**.
	3. Como Carla, clique em **Aprovar**.

	Os botões **Devolver para rascunho**, **Rejeitar** e **Reabrir para revisão** cobrem as outras transições de `REQUISITO`.
10. Aprove todos os requisitos que você quer publicar antes do próximo passo. A publicação leva só os requisitos aprovados naquele momento. Nenhuma transição tira a entrevista do estado `publicada`.
11. Como Carla, abra a entrevista e clique em **Publicar…**. Confira o campo **Projeto no rastreador** e clique em **Publicar**.
	- O Estúdio envia ao rastreador e à wiki os requisitos aprovados que têm fonte nas transcrições da entrevista ou que alguma decisão dela alterou.
	- Cada requisito publicado passa a `publicado` e guarda os links no campo `publicacoes`. A entrevista passa a `publicada`.
	- Se o workspace tem um remote `origin`, o Estúdio faz push. Sem remote, o aviso diz que o repositório ficou só local.
	- Com os conectores fake, os links começam com `memoria://`. Os itens publicados ficam só na memória do processo.

Para incluir outra transcrição depois da análise, carregue o arquivo antes de iniciar o questionamento e analise de novo. A nova análise substitui os requisitos em rascunho e os diagramas que vieram só desta entrevista. As perguntas abertas da análise anterior ficam descartadas.

As outras telas do projeto ficam no menu lateral:

- **Requisitos** filtra por tipo, situação, segmento e produto.
- **Não funcionais** agrupa os requisitos não funcionais por categoria e marca os que não têm métrica.
- **Diagramas** desenha cada diagrama no navegador e baixa a fonte em **Baixar fonte**.
- **Glossário e decisões** lista os termos e as decisões do projeto.
- **Histórico** lista os commits do workspace e mostra o diff de cada arquivo.

## Onde ficam os artefatos

A pasta de dados é `data/` por padrão. A variável `ESTUDIO_DADOS` muda esse caminho.

| Caminho | Conteúdo | Versionado |
| --- | --- | --- |
| `data/workspaces/<projeto>/` | Um repositório Git por projeto, com os artefatos da tabela abaixo. | Sim, no repositório do projeto. |
| `data/raw/<projeto>/<ENT>/<TRN>.<extensão>` | O arquivo original de cada transcrição, com os dados pessoais. | Não. |

Cada operação na interface grava um commit no workspace. O autor do commit é a pessoa logada, com o e-mail `<login>@estudio.local`. A mensagem descreve a operação, por exemplo `requisito(RF-0001): validar -> validado`. Se a operação falha, o workspace volta ao último commit.

Um workspace tem esta estrutura:

| Caminho | Conteúdo |
| --- | --- |
| `AGENTS.md` | Índice para agentes, regenerado a cada commit. |
| `CLAUDE.md` | Uma linha: `@AGENTS.md`. |
| `projeto.yaml` | Dados do projeto. |
| `GLOSSARY.md` | Termos preferidos da área e sinônimos a evitar. |
| `entrevistas/<ENT>/entrevista.yaml` | Dados e status da entrevista. |
| `entrevistas/<ENT>/<TRN>.md` | Transcrição redigida, com um segmento numerado por linha. |
| `entrevistas/<ENT>/analise.md` | Relatório da análise: itens gerados, itens descartados com o motivo, provedor, modelo e versões de prompt. |
| `requisitos/<id>.md` | Um requisito `RF-`, `RNF-` ou `RN-`. O front matter YAML é o dado canônico, e o corpo é a versão legível. O requisito publicado guarda os links do rastreador e da wiki em `publicacoes`. |
| `processos/PRC-NNNN.json`, `.bpmn` e `.md` | Processo: modelo, BPMN 2.0 com DI e página. |
| `sequencias/SEQ-NNNN.json`, `.mmd` e `.md` | Diagrama de sequência: modelo, Mermaid e página. |
| `workflows/WFL-NNNN.json`, `.mmd` e `.md` | Workflow de estados: modelo, Mermaid e página. |
| `jornadas/JOR-NNNN.json`, `.mmd` e `.md` | Jornada do cliente: modelo, Mermaid e página. |
| `perguntas/PRG-NNNN.yaml` | Pergunta do questionamento, com status, rodada e resposta. |
| `decisoes/DEC-NNNN.md` | Decisão no formato ADR, ligada à pergunta de origem. |
| `questionarios/<ENT>-rodada-NN.md` | Rodada exportada para resposta assíncrona. |

O `.md` de cada diagrama traz o título, a figura e a seção **Explicação**, com a mesma numeração da figura. Nos diagramas Mermaid, a figura é um bloco `mermaid`. No BPMN, a figura é um link para o `.bpmn`. Quando o verificador do diagrama encontra um problema, a página ganha a seção **Avisos do verificador**.

Para listar os arquivos de um projeto real:

```
git -C data/workspaces/<projeto> ls-files
```

A seção [Workspace versionado](docs/ARCHITECTURE.md#workspace-versionado-fonte-de-verdade-dos-artefatos) da arquitetura descreve a mesma estrutura. O código que grava cada arquivo está em `src/estudio/store/workspace.py`.

## Usar o workspace com Claude Code e outros agentes

Cada workspace traz dois arquivos para agentes:

- `AGENTS.md`: o Estúdio regenera este arquivo em todo commit. Ele explica como ler o repositório, lista as convenções para agentes e indexa entrevistas, requisitos, diagramas, perguntas abertas e decisões. Não edite o arquivo à mão, porque a próxima operação o sobrescreve.
- `CLAUDE.md`: contém só a linha `@AGENTS.md`. O Claude Code lê o `CLAUDE.md` e importa o `AGENTS.md` por essa linha. Outros agentes que seguem a convenção `AGENTS.md` leem o arquivo direto.

Para abrir o Claude Code num projeto, entre no workspace e rode `claude`:

```
cd data/workspaces/credito-pj
claude
```

Troque `credito-pj` pelo id do projeto. Para ver o histórico de um artefato, rode `git log --follow -- requisitos/RF-0001.md` dentro do workspace.

O agente deve seguir as convenções do `AGENTS.md`. Entre elas, a mudança de status de um requisito passa só pelas transições de `estudio.domain.states`, e os marcadores como `[CPF]` ficam como estão.

Se um agente editar arquivos do workspace, faça commit das mudanças antes da próxima operação na interface. Cada operação roda `git add -A` e leva junto o que estiver sem commit, com a pessoa logada como autora. Se a operação falhar, o Estúdio roda `git reset --hard HEAD` e `git clean -fd`, e as mudanças sem commit se perdem.

## Variáveis de ambiente

O Estúdio lê a configuração de variáveis de ambiente e do arquivo `.env` da pasta em que o processo começa. Uma variável de ambiente vence o valor do `.env`. O `.env` está no `.gitignore`.

### Web

As variáveis da interface estão em `ConfiguracaoWeb`, em `src/estudio/web/config.py`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_MODO_DEV` | `true` | Liga o login de desenvolvimento. Com `false`, o cookie de sessão ganha `Secure`, as respostas ganham HSTS e a app exige `ESTUDIO_SECRET_KEY`. Hoje, com `false`, a app recusa subir, porque o login Entra ID ainda não existe. |
| `ESTUDIO_SECRET_KEY` | vazio | Chave que assina o cookie de sessão. Fora do modo dev, é obrigatória e precisa de 32 caracteres ou mais. Vazia no modo dev, a app gera uma chave aleatória a cada início. |
| `ESTUDIO_USUARIOS_DEV` | `ana=analista,bruno=area_negocio,carla=aprovador,admin=admin` | Usuários do login de desenvolvimento, no formato `login=papel[+papel],...`. |
| `ESTUDIO_DADOS` | `data` | Pasta que contém `workspaces/` e `raw/`. |
| `ESTUDIO_HOST` | `127.0.0.1` | Endereço em que o servidor escuta. |
| `ESTUDIO_PORTA` | `8000` | Porta do servidor. |
| `ESTUDIO_CHAVE_RASTREADOR` | `REQ` | Valor inicial do campo **Projeto no rastreador** na tela **Publicar**. No Jira, é a chave do projeto. No Azure Boards, é o nome do projeto. |
| `ESTUDIO_MAX_ARQUIVOS` | `10` | Máximo de arquivos por envio. O corpo de cada requisição fica limitado a esse número vezes 5 MB, mais 1 MB. |
| `ESTUDIO_SESSAO_HORAS` | `8` | Validade da sessão, em horas. |

### LLM

As variáveis do LLM usam o prefixo `ESTUDIO_LLM_` e estão em `ConfiguracaoLLM`, em `src/estudio/llm/fabrica.py`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_LLM_PROVEDOR` | `claude_code` se o executável `claude` existe; senão, `fake` | `claude_code`, `fake`, `anthropic` ou `openai_compat`. O `claude_code` roda o CLI local do Claude Code em modo headless (`claude -p`) com a conta já logada e devolve o custo de cada chamada. O `fake` roda offline e devolve sempre a mesma saída para a mesma entrada. |
| `ESTUDIO_LLM_MODELO` | vazio | Nome do modelo ou do deployment. No `anthropic`, vazio usa `claude-opus-5-5`. No `openai_compat`, é obrigatório. |
| `ESTUDIO_LLM_BASE_URL` | vazio | URL base da API. No `anthropic`, vazio usa `https://api.anthropic.com`. No `openai_compat`, é obrigatória. |
| `ESTUDIO_LLM_API_KEY` | vazio | Chave ou token da API. No `anthropic`, é obrigatória. |
| `ESTUDIO_LLM_AUTH` | vazio | Cabeçalho de autenticação: `x-api-key`, `api-key` ou `bearer`. Vazio usa `x-api-key` no `anthropic` e `bearer` no `openai_compat`. |
| `ESTUDIO_LLM_TIMEOUT` | `600` | Timeout de cada chamada, em segundos. |
| `ESTUDIO_LLM_TENTATIVAS` | `3` | Total de tentativas por chamada, contando a primeira. O Estúdio repete a chamada em HTTP 429, em HTTP 5xx e em falha de rede. |
| `ESTUDIO_LLM_MAX_TOKENS` | `16000` | Limite de tokens da resposta. Só o `anthropic` usa este valor. |

A docstring de `src/estudio/llm/anthropic.py` traz a URL base do Claude no Microsoft Foundry. A de `src/estudio/llm/openai_compat.py` traz as URLs do Foundry, do Azure OpenAI, da OpenAI e do Ollama.

### Conectores

Os conectores leem `ConfiguracaoConectores`, em `src/estudio/connectors/config.py`. Três variáveis escolhem as implementações:

| Variável | Padrão | Valores |
| --- | --- | --- |
| `ESTUDIO_FONTES` | `fake` | Lista separada por vírgula com as fontes que respondem perguntas de fato: `fake`, `confluence`, `jira`, `azure_wiki`, `azure_boards` e `databricks`. |
| `ESTUDIO_RASTREADOR` | `fake` | Destino dos requisitos publicados: `fake`, `jira` ou `azure_boards`. |
| `ESTUDIO_WIKI` | `fake` | Destino das páginas publicadas: `fake`, `confluence` ou `azure_wiki`. |

Cada conector real pede as próprias variáveis, com os prefixos `ESTUDIO_JIRA_`, `ESTUDIO_CONFLUENCE_`, `ESTUDIO_AZDO_` e `ESTUDIO_DATABRICKS_`. O guia [Conectores externos](docs/conectores.md) traz as tabelas dessas variáveis, exemplos de `.env` e as permissões mínimas de cada serviço.

## Segurança no sandbox

Os controles HTTP estão em `src/estudio/web/seguranca.py`, `src/estudio/web/auth.py` e `src/estudio/web/app.py`.

- **Sessão:** o cookie `estudio_sessao` é assinado e sai com `HttpOnly` e `SameSite=Strict`.
- **CSRF:** todo POST confere o token da sessão, no campo `csrf` ou no cabeçalho `X-CSRF-Token`. O login troca o token.
- **CSP:** toda resposta leva esta política:

	```
	default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
	```

	Nenhuma página tem script inline. O `style-src` aceita `'unsafe-inline'` porque o Mermaid e o bpmn-js gravam `<style>` e atributos `style` no SVG que desenham. Sem essa permissão, o diagrama sai sem forma.
- **JavaScript sem CDN:** o Mermaid 12.4.0 e o bpmn-js 18.33.1 ficam em `src/estudio/web/static/vendor/`. O arquivo `VERSIONS.txt` dessa pasta registra as versões.
- **Login:** o login de desenvolvimento só funciona com `ESTUDIO_MODO_DEV=true`. Fora do modo dev, a app recusa subir até alguém implementar o Entra ID OIDC como outra implementação da porta `Autenticacao`, em `src/estudio/web/auth.py`. A docstring desse arquivo descreve a implementação esperada, e a rota `GET /entrar/retorno` já existe.

A seção de segurança de [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) cobre os outros controles, como a remoção de PII e o tratamento da saída do LLM.

## Do sandbox para o Azure do banco

A tabela segue a seção [Mapeamento para o banco (Azure)](docs/ARCHITECTURE.md#mapeamento-para-o-banco-azure) e a tabela [Portas e adaptadores](docs/ARCHITECTURE.md#portas-e-adaptadores) da arquitetura. A última coluna diz se a troca é configuração ou se falta código.

| Componente | No sandbox | No banco | Como trocar |
| --- | --- | --- | --- |
| Hospedagem | `uv run estudio` em `127.0.0.1:8000` | App Service ou Container Apps com VNet | Implantação. |
| Porta `Autenticacao` | Usuários de desenvolvimento, em `AutenticacaoDev` | Entra ID OIDC, com app roles nos valores de `Papel` | Falta código. |
| Porta `LLM` | `fake` | Microsoft Foundry com Private Endpoint atrás de APIM, pelo adaptador `anthropic` ou `openai_compat` | Configuração em `ESTUDIO_LLM_*`. |
| Porta `Redator` | `RedatorRegexBR`, com expressões regulares para dados brasileiros | Azure AI Language PII | Falta código. |
| Repositório do workspace | Git local, sem remote | Azure Repos como remote `origin` | Adicione o remote no workspace. A publicação faz o push. |
| Porta `FonteConhecimento` | `fake` | Confluence, Azure DevOps Wiki, Jira, Azure Boards e Databricks com Unity Catalog | Configuração em `ESTUDIO_FONTES`. |
| Porta `RastreadorTrabalho` | `fake` | Azure Boards ou Jira | Configuração em `ESTUDIO_RASTREADOR`. |
| Porta `Wiki` | `fake` | Azure DevOps Wiki ou Confluence | Configuração em `ESTUDIO_WIKI`. |
| Segredos | Variável de ambiente ou `.env` | Key Vault | O Estúdio lê só variáveis de ambiente e o `.env`. |

O Estúdio roda o `git` sem a configuração global, sem a configuração do sistema e sem prompt de credencial. Por isso, um helper de credencial configurado só no seu `~/.gitconfig` não vale para o push do workspace.

## Mapa do código

| Caminho | Conteúdo |
| --- | --- |
| `src/estudio/domain/` | `models.py` é o contrato de dados de todo artefato. `states.py` tem as máquinas de estado da entrevista e do requisito, com os papéis de cada transição. |
| `src/estudio/llm/` | Porta `LLM`, fábrica `ESTUDIO_LLM_*` e adaptadores `fake`, `anthropic` e `openai_compat`. |
| `src/estudio/prompts/` | Prompts de cada tarefa do LLM, em Markdown e com versão. |
| `src/estudio/pipeline/` | Ingestão do upload, remoção de PII, análise, verificação dos trechos citados e questionamento. |
| `src/estudio/store/` | `workspace.py`: repositório Git do projeto, um commit por operação, leitura e escrita dos artefatos e geração do `AGENTS.md`. |
| `src/estudio/diagrams/` | Gera BPMN 2.0 com DI e Mermaid a partir do modelo, com a explicação numerada e o verificador de sobreposição. |
| `src/estudio/connectors/` | Portas `FonteConhecimento`, `RastreadorTrabalho` e `Wiki`, com Jira, Confluence, Azure DevOps, Databricks e fake. |
| `src/estudio/servicos.py` | Casos de uso da classe `Estudio`: aplica papéis e transições e grava cada operação num commit. |
| `src/estudio/web/` | FastAPI e Jinja: rotas em `rotas/`, telas em `templates/`, sessão, CSRF e CSP, e JavaScript em `static/`. |

Fora de `src/`, `samples/transcricoes/` traz as transcrições de exemplo, e `scripts/demo_diagramas.py` grava diagramas de exemplo em `data/demo_diagramas/`.

Para ir além deste README:

- [Arquitetura do Estúdio](docs/ARCHITECTURE.md): fluxo, formatos de dados, workspace, diagramas, portas, segurança e mapeamento para o Azure.
- [Conectores externos](docs/conectores.md): configuração e operação de Jira, Confluence, Azure DevOps e Databricks.
