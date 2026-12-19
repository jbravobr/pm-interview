# Conectores externos: configuração e operação

O Estúdio fala com sistemas externos por três portas. A [seção Portas e adaptadores da arquitetura](ARCHITECTURE.md#portas-e-adaptadores) mostra onde elas entram no desenho.

| Porta | Uso | Etapa do fluxo |
| --- | --- | --- |
| `FonteConhecimento` | Dá ao entrevistador os fatos de que ele precisa e responde perguntas de fato antes que elas virem perguntas de decisão. | Conversa por chat, em cada resposta do entrevistador. Questionamento, ao iniciar, ao fechar cada rodada e na confirmação de uma alteração |
| `RastreadorTrabalho` | Publica requisitos aprovados como itens de trabalho. | Publicação, depois de concluir a entrevista |
| `Wiki` | Publica páginas Markdown. | Publicação, depois de concluir a entrevista |

As fontes valem para a instalação inteira. Você as conecta uma vez, em **Configurações › Fontes e publicação**, e todos os projetos as usam. Nenhum projeto tem fontes próprias.

Na conversa por chat, o entrevistador busca nas fontes antes de perguntar. Na primeira pergunta, a busca é automática e usa o título e o produto da entrevista. Nas respostas seguintes, ele pede até 3 consultas por vez e dá até 2 voltas às fontes por resposta. Cada busca devolve até 5 resultados. Os fatos achados aparecem no cartão **O que o entrevistador já sabe**, com a evidência, e cada recomendação mostra em qual fato se apoia. Uma fonte que não responde aparece no aviso "Sem resposta agora". Se um fato contradiz o que você disse ou uma verdade do projeto, o entrevistador mostra a contradição e pergunta qual vale.

A publicação é opcional. Concluir a entrevista já aprova os requisitos e grava a tag `aceite/ENT-NNNN` no repositório Git do projeto, que é o produto final para quem desenvolve. O nome `aceite` ficou na tag, no arquivo `aceite.yaml` e na rota `/aceitar`. Na tela, a ação se chama **Concluir entrevista**. A partir da segunda conclusão da mesma entrevista, a tag ganha o número, como `aceite/ENT-NNNN-2` e `aceite/ENT-NNNN-3`. Publicar envia os requisitos aprovados ao rastreador e à wiki, grava os links em cada requisito e faz um commit no repositório do projeto. Com o envio automático ligado em **Configurações › Repositório Git**, a publicação também envia o repositório ao remoto. Qualquer pessoa logada publica, na aba **Publicação** de uma entrevista concluída.

Cada porta tem uma implementação fake, em memória, e implementações reais via REST. O padrão é fake nas três portas. Trocar fake por real é só configuração. Os conectores reais, porém, só rodaram contra transporte simulado. Antes do primeiro uso, leia [O que não foi verificado contra serviço real](#o-que-não-foi-verificado-contra-serviço-real).

| Nome | `FonteConhecimento` | `RastreadorTrabalho` | `Wiki` |
| --- | --- | --- | --- |
| `fake` | sim | sim | sim |
| `confluence` | sim | não | sim |
| `jira` | sim | sim | não |
| `azure_wiki` | sim | não | sim |
| `azure_boards` | sim | sim | não |
| `databricks` | sim | não | não |

A função `montar_conectores()`, em `src/estudio/connectors/registry.py`, lê a configuração e monta os conectores sem chamar a rede. Um nome fora desta tabela ou uma variável obrigatória ausente levanta `ConfiguracaoInvalida` com a lista de opções ou de variáveis que faltam.

## Trocar fake por real

Você configura os conectores pela tela ou por variáveis de ambiente.

**Pela tela.** Qualquer pessoa logada abre **Configurações › Fontes e publicação**, em `/configuracoes/conexoes`. Nela você configura, testa e habilita cada conector. Os conectores habilitados viram as fontes de fatos. Na mesma tela, você escolhe o rastreador e a wiki da publicação. A tela grava em `<dados>/config/conexoes.json`, com os segredos cifrados pela chave de `ESTUDIO_CHAVE_CONFIG`.

Uma variável de ambiente vence o arquivo, campo a campo. A tela mostra esse campo só para leitura.

**Por variáveis de ambiente.** Siga estes passos. Guarde segredos só em variável de ambiente, no Key Vault ou na tela. Nunca faça commit deles. O `.env` já está no `.gitignore`.

1. Escolha o rastreador em `ESTUDIO_RASTREADOR`: `jira`, `azure_boards` ou `fake`.
2. Escolha a wiki em `ESTUDIO_WIKI`: `confluence`, `azure_wiki` ou `fake`.
3. Liste as fontes de fatos em `ESTUDIO_FONTES`, separadas por vírgula. Exemplo: `confluence,databricks,jira`.
4. Defina as variáveis obrigatórias de cada conector escolhido. A seção de cada conector traz a tabela.
5. Na pasta onde o Estúdio roda, confira a montagem:

	```
	uv run python -c "from estudio.connectors import montar_conectores; print(montar_conectores())"
	```

	A saída é um `Conectores(fontes=[...], rastreador=..., wiki=...)`, com um objeto por conector, como `<estudio.connectors.jira.JiraConector object at 0x...>`. Com uma variável ausente, o erro termina em `ConfiguracaoInvalida: faltam variáveis: ESTUDIO_JIRA_URL, ESTUDIO_JIRA_TOKEN`. O comando lê só o ambiente e o `.env`. Ele não lê o `conexoes.json`.

O Estúdio lê a configuração com estas regras:

- Cada seção vira um prefixo. O campo `url` da seção `jira` é lido de `ESTUDIO_JIRA_URL`.
- Listas aceitam valores separados por vírgula. Os espaços em volta de cada valor são ignorados.
- `ESTUDIO_DATABRICKS_CONSULTAS` é JSON.
- O arquivo `.env` da pasta onde o processo começa também é lido. Uma variável de ambiente vence o valor do `.env`.
- A credencial vale só para o servidor para o qual foi dada. Quem troca o esquema, o host ou a porta de uma URL pela tela informa a credencial de novo.
- Quando a credencial vem do ambiente, a URL também precisa vir do ambiente. A tela recusa a troca da URL e cita a variável a definir, como `ESTUDIO_JIRA_URL`.
- Um nome repetido em `ESTUDIO_FONTES` conta uma vez.

Sem nenhuma fonte, o Estúdio não busca nada. Isso acontece, por exemplo, com `ESTUDIO_FONTES=` definida e vazia. No questionamento, a pergunta de fato vira pergunta de decisão e chega a você com a recomendação do modelo e a marca `nenhuma fonte de conhecimento configurada; confirme ou corrija a recomendação`. A marca é diferente de `fato não encontrado nas fontes`, que aparece quando as fontes buscaram e nada serviu. Você confirma ou corrige a recomendação. Na conversa por chat, o entrevistador pergunta tudo a você, e o cartão **O que o entrevistador já sabe** avisa "Nenhuma fonte conectada".

Os conectores reais de Jira, Confluence, Azure DevOps e Databricks foram testados só contra transporte simulado. Nenhum falou com o serviço de verdade. A seção [O que não foi verificado contra serviço real](#o-que-não-foi-verificado-contra-serviço-real) lista o que conferir no primeiro uso.

Fora do sandbox, tire `fake` de `ESTUDIO_FONTES`. A fonte fake devolve documentos fictícios marcados como `confluence`, `jira` e `databricks`, com URL `memoria://`.

### Exemplo: Atlassian Cloud

```dotenv
ESTUDIO_RASTREADOR=jira
ESTUDIO_WIKI=confluence
ESTUDIO_FONTES=confluence,jira

ESTUDIO_JIRA_URL=https://banco.atlassian.net
ESTUDIO_JIRA_EMAIL=svc-estudio@banco.com.br
ESTUDIO_JIRA_TOKEN=<api-token-da-conta-de-servico>
ESTUDIO_JIRA_PROJETOS_BUSCA=CRED,CART

ESTUDIO_CONFLUENCE_URL=https://banco.atlassian.net
ESTUDIO_CONFLUENCE_EMAIL=svc-estudio@banco.com.br
ESTUDIO_CONFLUENCE_TOKEN=<api-token-da-conta-de-servico>
ESTUDIO_CONFLUENCE_ESPACO=REQ
ESTUDIO_CONFLUENCE_PAGINA_PAI_ID=123456789
ESTUDIO_CONFLUENCE_ESPACOS_BUSCA=CRED,PLD,CART
```

### Exemplo: Azure DevOps e Databricks

```dotenv
ESTUDIO_RASTREADOR=azure_boards
ESTUDIO_WIKI=azure_wiki
ESTUDIO_FONTES=azure_wiki,azure_boards,databricks

ESTUDIO_AZDO_ORGANIZACAO=banco
ESTUDIO_AZDO_PROJETO=Credito PJ
ESTUDIO_AZDO_WIKI=Credito-PJ.wiki
ESTUDIO_AZDO_PAT=<pat-com-work-items-e-wiki-read-write>

ESTUDIO_DATABRICKS_HOST=https://adb-1234567890123456.7.azuredatabricks.net
ESTUDIO_DATABRICKS_CLIENT_ID=<application-id-do-service-principal>
ESTUDIO_DATABRICKS_CLIENT_SECRET=<secret-oauth-do-service-principal>
ESTUDIO_DATABRICKS_ESQUEMAS=main.crm,main.credito
ESTUDIO_DATABRICKS_WAREHOUSE_ID=<id-do-sql-warehouse>
ESTUDIO_DATABRICKS_CONSULTAS={"propostas_por_status": {"descricao": "Quantidade de propostas de crédito PJ por status", "sql": "SELECT status, count(*) AS total FROM main.credito.propostas GROUP BY status"}}
```

## Jira

| Variável | Obrigatória | Padrão | Descrição |
| --- | --- | --- | --- |
| `ESTUDIO_JIRA_URL` | sim | sem padrão | URL base do site, como `https://banco.atlassian.net`. No Data Center, inclua o caminho de contexto, se houver. |
| `ESTUDIO_JIRA_TOKEN` | sim | sem padrão | API token no Cloud. PAT no Data Center. |
| `ESTUDIO_JIRA_EMAIL` | só no Cloud | sem padrão | E-mail da conta dona do API token. |
| `ESTUDIO_JIRA_IMPLANTACAO` | não | `cloud` | `cloud` ou `datacenter`. |
| `ESTUDIO_JIRA_TIPO_ISSUE` | não | `Story` | Tipo da issue criada na publicação. |
| `ESTUDIO_JIRA_PROJETOS_BUSCA` | não | vazio | Chaves de projeto que a busca consulta. Vazio consulta todo projeto visível para a conta. |

A implantação define a API, o formato da descrição e a autenticação:

| | `cloud` | `datacenter` |
| --- | --- | --- |
| API | REST v3 | REST v2 |
| Busca | `GET /rest/api/3/search/jql` | `GET /rest/api/2/search` |
| Issues | `/rest/api/3/issue` | `/rest/api/2/issue` |
| Descrição | ADF | wiki markup |
| Autenticação | Basic com e-mail e API token | PAT como Bearer |

**Busca.** O conector monta um JQL `text ~ "<palavra>"` com até 8 palavras da pergunta, unidas por `OR`, sem palavras vazias como "de" e "para". Com `ESTUDIO_JIRA_PROJETOS_BUSCA`, ele restringe a busca com `project in (...)`. Uma chave de projeto fora do padrão `[A-Za-z][A-Za-z0-9_]{0,49}` é recusada antes de chegar ao JQL.

**Publicação.** O argumento `projeto` de `publicar_requisito` é a chave do projeto Jira, como `CRED`. A identidade da issue é o rótulo `req-<ID>` no campo `labels`, por exemplo `req-RF-0001`.

1. O conector busca `project = "<projeto>" AND labels = "req-<ID>"`, da issue mais antiga para a mais nova.
2. Se acha, faz `PUT` na mais antiga com `summary` e `description`. Rótulos, tipo e demais campos ficam como estão.
3. Se não acha, faz `POST` com `summary`, `description`, o tipo `ESTUDIO_JIRA_TIPO_ISSUE` e o rótulo.

O `summary` é `<ID> <título>`. A descrição traz texto, ficha, critérios de aceite, dados, regulatório e rastreabilidade. Ela termina com um aviso: a próxima publicação sobrescreve edições feitas no Jira. O link devolvido é `<ESTUDIO_JIRA_URL>/browse/<chave>`.

**Permissões mínimas.** Use uma conta de serviço com estas permissões:

- **Browse Projects** nos projetos de busca.
- **Browse Projects**, **Create Issues** e **Edit Issues** no projeto de publicação.

O API token clássico herda as permissões do usuário dono dele. Use um token clássico da conta de serviço.

**A conferir.** API tokens com escopo (`read:jira-work`, `write:jira-work`) exigem o gateway `https://api.atlassian.com/ex/jira/{cloudId}`. Nesse caso, o link `/browse` gerado não aponta para o site.

## Confluence

| Variável | Obrigatória | Padrão | Descrição |
| --- | --- | --- | --- |
| `ESTUDIO_CONFLUENCE_URL` | sim | sem padrão | URL base do site, sem `/wiki`. O conector acrescenta `/wiki`. |
| `ESTUDIO_CONFLUENCE_EMAIL` | sim | sem padrão | E-mail da conta dona do API token. |
| `ESTUDIO_CONFLUENCE_TOKEN` | sim | sem padrão | API token. |
| `ESTUDIO_CONFLUENCE_ESPACO` | só com `ESTUDIO_WIKI=confluence` | sem padrão | Chave do espaço de publicação. |
| `ESTUDIO_CONFLUENCE_PAGINA_PAI_ID` | não | sem padrão | ID da página sob a qual as páginas novas são criadas. |
| `ESTUDIO_CONFLUENCE_ESPACOS_BUSCA` | não | vazio | Chaves de espaço que a busca consulta. Vazio consulta todo espaço visível para a conta. |

O conector atende só o Confluence Cloud, porque usa a API v2 (`/wiki/api/v2/pages`). A autenticação é Basic com e-mail e API token.

**Busca.** O conector faz CQL `type = page AND (text ~ "<palavra>" OR ...)` em `GET /wiki/rest/api/search`, com até 8 palavras da pergunta. Com `ESTUDIO_CONFLUENCE_ESPACOS_BUSCA`, ele restringe a busca com `space in (...)`.

**Publicação.** A identidade da página é o rótulo `estudio-<caminho>` no espaço `ESTUDIO_CONFLUENCE_ESPACO`. O caminho vira minúsculas sem acento, `/` vira `_` e os outros caracteres especiais viram `-`. O caminho `credito-pj/requisitos/RF-0001` gera o rótulo `estudio-credito-pj_requisitos_rf-0001`. O título serve só para exibição, então renomear um requisito atualiza a mesma página.

1. O conector busca, via CQL, a página do espaço que tem o rótulo.
2. Se acha, lê a versão com `GET /wiki/api/v2/pages/{id}` e faz `PUT` no mesmo caminho com `version.number + 1`.
3. Se não acha, resolve o ID do espaço com `GET /wiki/api/v2/spaces?keys=<espaço>` e cria a página com `POST /wiki/api/v2/pages`.
4. Depois de criar, aplica o rótulo com `POST /wiki/rest/api/content/{id}/label`.

**Conversão de Markdown.** O corpo vai em storage format. O conversor cobre cabeçalhos, parágrafos, listas sem aninhamento, tabelas GFM e código cercado. No texto corrido, ele converte código inline, negrito e links `http` e `https`. Itens recuados entram na lista do nível de cima. Citação e itálico saem como texto literal. O Confluence não renderiza Mermaid nativamente. Por isso, um bloco `mermaid` vira a macro de código com `language` igual a `none` e título `mermaid`.

**Limitações.**

- O Confluence exige título único por espaço. Se já existe uma página com o mesmo título e sem o rótulo, a criação falha. O conector não sobrescreve página alheia de propósito. Para resolver, renomeie a página existente. Para adotá-la, aplique nela o rótulo esperado: a próxima publicação a sobrescreve.
- Se a criação dá certo e o rótulo falha, a página fica sem identidade. A publicação seguinte esbarra no título. Aplique o rótulo à mão.

**Permissões mínimas.** Dê à conta de serviço **View** nos espaços de busca. No espaço de publicação, dê **View**, **Add pages** e permissão para editar páginas.

**A conferir.**

- Os escopos granulares de um token com escopo: `read:page:confluence`, `write:page:confluence`, `read:space:confluence`, `search:confluence` e `write:label:confluence`.
- A busca CQL depende do índice de busca. Uma página criada há poucos segundos pode ainda não aparecer pelo rótulo. Uma segunda publicação nesse intervalo tentaria criar a página de novo e falharia pelo título.

## Azure DevOps

Os conectores `azure_boards` e `azure_wiki` compartilham as variáveis `ESTUDIO_AZDO_*`.

| Variável | Obrigatória | Padrão | Descrição |
| --- | --- | --- | --- |
| `ESTUDIO_AZDO_ORGANIZACAO` | sim | sem padrão | Organização. No Azure DevOps Server, a coleção. |
| `ESTUDIO_AZDO_PROJETO` | sim | sem padrão | Projeto que a busca consulta. No Wiki, também o projeto de publicação. |
| `ESTUDIO_AZDO_PAT` | esta ou a próxima | sem padrão | PAT. Vence o token Entra se as duas estiverem definidas. |
| `ESTUDIO_AZDO_TOKEN_ENTRA` | esta ou a anterior | sem padrão | Token de acesso do Entra ID. |
| `ESTUDIO_AZDO_WIKI` | só no `azure_wiki` | sem padrão | Nome ou ID da wiki, como `Credito-PJ.wiki`. |
| `ESTUDIO_AZDO_TIPO_ITEM` | não | `User Story` | Tipo do work item criado. No processo Scrum, use `Product Backlog Item`. |
| `ESTUDIO_AZDO_URL` | não | `https://dev.azure.com` | URL base. Troque para o Azure DevOps Server. |
| `ESTUDIO_AZDO_URL_BUSCA` | não | `https://almsearch.dev.azure.com` | URL base da Search API. Troque para o Azure DevOps Server. |

Todas as chamadas usam `api-version=7.1`.

**Autenticação.**

- Com `ESTUDIO_AZDO_PAT`, o conector envia Basic com usuário vazio e o PAT como senha.
- Com `ESTUDIO_AZDO_TOKEN_ENTRA`, ele envia o token como Bearer. Emita o token para o recurso `499b84ac-1321-427f-aa17-267ca6975798/.default`. O conector não renova o token. Renove-o fora do Estúdio, atualize a variável e monte os conectores de novo.

Um PAT inválido faz o Azure DevOps responder HTTP 203 com uma página de login. O conector trata essa resposta como erro de `autenticacao`.

**Permissões mínimas.** Dê ao PAT só os escopos que o conector usa:

- **Work Items (Read & write)**, `vso.work_write`, para o `azure_boards`.
- **Wiki (Read & write)**, `vso.wiki_write`, para o `azure_wiki`.

A busca na wiki exige a extensão de busca habilitada na organização.

### Azure Boards

**Busca.** O conector roda um WIQL em `POST /{org}/{projeto}/_apis/wit/wiql`, no projeto `ESTUDIO_AZDO_PROJETO`. O WIQL procura até 8 palavras da pergunta em `System.Title` e `System.Description`. Em seguida, lê os itens com `GET /{org}/{projeto}/_apis/wit/workitems?ids=...`.

**Publicação.** O argumento `projeto` de `publicar_requisito` é o nome do projeto no Azure DevOps. A identidade do item é a tag `req-<ID>` no campo `System.Tags`.

1. O conector procura, via WIQL, os itens do projeto com a tag.
2. Se acha, atualiza o de menor id com `PATCH`. A atualização troca `System.Title`, `System.Description` e `Microsoft.VSTS.Common.AcceptanceCriteria`. A tag e os demais campos ficam como estão.
3. Se não acha, cria um item do tipo `ESTUDIO_AZDO_TIPO_ITEM` com `POST .../_apis/wit/workitems/$<tipo>`. A tag entra só na criação.

As duas operações enviam JSON Patch com `Content-Type: application/json-patch+json`. A descrição e os critérios vão em HTML. Como no Jira, a descrição termina com o aviso de que a próxima publicação sobrescreve edições. O link devolvido é `<ESTUDIO_AZDO_URL>/{org}/{projeto}/_workitems/edit/{id}`.

**Limitação.** O processo Basic não tem o campo `Microsoft.VSTS.Common.AcceptanceCriteria`. Use outro processo.

### Azure DevOps Wiki

**Publicação.** O `caminho` vira o path da página. O caminho `credito-pj/requisitos/RF-0001` vira `/credito-pj/requisitos/RF-0001`. O título entra só como comentário da versão: `Estúdio de Requisitos: <título>`. O Markdown vai sem conversão, e a wiki renderiza blocos `mermaid` cercados.

1. O conector lê a página com `GET /{org}/{projeto}/_apis/wiki/wikis/{wiki}/pages?path=<path>`.
2. Se a resposta é 404, cria a página com `PUT` no mesmo endereço, sem `If-Match`.
3. Se a página existe, atualiza com `PUT` e `If-Match` igual ao ETag lido. Uma página sem ETag gera erro `resposta_invalida`.

Se outra pessoa editar a página entre o `GET` e o `PUT`, o ETag fica velho e a publicação falha. Publique de novo.

**Busca.** O conector chama a Search API em `POST https://almsearch.dev.azure.com/{org}/{projeto}/_apis/search/wikisearchresults`, no projeto `ESTUDIO_AZDO_PROJETO`. No Azure DevOps Server, defina `ESTUDIO_AZDO_URL_BUSCA`.

**A conferir.**

- Se a Pages API cria automaticamente as páginas pai ausentes, como `/credito-pj/requisitos`.
- Se a versão do Azure DevOps Server em uso aceita `api-version=7.1`.

## Databricks

O Databricks é uma fonte de fatos sobre dados. Ele não publica nada.

| Variável | Obrigatória | Padrão | Descrição |
| --- | --- | --- | --- |
| `ESTUDIO_DATABRICKS_HOST` | sim | sem padrão | URL do workspace. |
| `ESTUDIO_DATABRICKS_TOKEN` | este ou o par OAuth | sem padrão | PAT. Vence o OAuth se os dois estiverem definidos. |
| `ESTUDIO_DATABRICKS_CLIENT_ID` | com o secret | sem padrão | Application ID do service principal. |
| `ESTUDIO_DATABRICKS_CLIENT_SECRET` | com o client id | sem padrão | Secret OAuth do service principal. |
| `ESTUDIO_DATABRICKS_ESQUEMAS` | não | vazio | Esquemas no formato `catalogo.esquema`, separados por vírgula. Sem esquemas, a busca no catálogo não devolve nada. |
| `ESTUDIO_DATABRICKS_WAREHOUSE_ID` | só com consultas | sem padrão | ID do SQL warehouse que executa as consultas. |
| `ESTUDIO_DATABRICKS_CONSULTAS` | não | `{}` | JSON que liga cada nome de consulta a `{"descricao": "...", "sql": "..."}`. |

**Autenticação.**

- Com `ESTUDIO_DATABRICKS_TOKEN`, o conector envia o PAT como Bearer.
- Com `ESTUDIO_DATABRICKS_CLIENT_ID` e `ESTUDIO_DATABRICKS_CLIENT_SECRET`, ele usa OAuth M2M. Pede o token por client credentials em `{host}/oidc/v1/token`, com escopo `all-apis`, e guarda o token até 60 s antes de expirar.

**Busca no catálogo.** Para cada esquema, o conector lista as tabelas com `GET /api/2.1/unity-catalog/tables`. Ele filtra por termo no nome da tabela, no comentário e nas colunas. Não há cache: cada busca lista as tabelas de novo.

**Consultas configuradas.** O conector executa só as consultas de `ESTUDIO_DATABRICKS_CONSULTAS`. Uma consulta roda quando ao menos metade dos termos da pergunta aparece no nome ou na descrição dela. Cada busca roda no máximo duas consultas.

1. O conector envia a consulta para `POST /api/2.0/sql/statements` com `wait_timeout` igual a `ESTUDIO_TIMEOUT_S` menos 5 s, limitado a 50 s. Com o padrão, o `wait_timeout` é 25 s. Com `ESTUDIO_TIMEOUT_S` abaixo de 10, o `wait_timeout` é 0 s e o conector só consulta o estado.
2. Se ela não termina, ele consulta o estado a cada 2 s, por até 120 s.
3. Se o tempo estoura, ele cancela a consulta e levanta erro `indisponivel`.

O `wait_timeout` fica sempre abaixo do timeout HTTP. Assim, o cliente não desiste do `POST` enquanto o Databricks ainda segura a resposta.

**Bloqueador de SQL.** A configuração recusa SQL que não seja somente leitura. O bloqueador é conservador:

- Aceita um único comando que começa com `SELECT`, `WITH` ou `DESCRIBE`. Um `;` final é aceito.
- Recusa comentários, `;` no meio, barra invertida dentro de literal e literal sem fechamento.
- Recusa estas palavras fora de literais: `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `UPSERT`, `DROP`, `CREATE`, `ALTER`, `TRUNCATE`, `RENAME`, `GRANT`, `REVOKE`, `COPY`, `OPTIMIZE`, `VACUUM`, `ANALYZE`, `REFRESH`, `REPAIR`, `MSCK`, `CACHE`, `UNCACHE`, `CLEAR`, `RESTORE`, `CLONE`, `CALL`, `EXECUTE`, `EXEC`, `LOAD`, `SET`, `RESET`, `USE`, `INTO`, `OVERWRITE`.

Uma consulta proibida derruba a carga da configuração inteira, e nenhum conector é montado. O bloqueador é defesa em profundidade. O controle real é o principal ter só permissão de leitura.

**Permissões mínimas do service principal.**

- `USE CATALOG` e `USE SCHEMA` nos esquemas listados.
- `BROWSE` nas tabelas, se basta ler metadados. Caso contrário, `SELECT`.
- `SELECT` nas tabelas que as consultas configuradas usam.
- `CAN USE` no SQL warehouse.
- Nenhum `MODIFY`.

## Fake

O fake é o padrão das três portas. Tudo fica em memória e some quando o processo termina.

- A fonte fake busca em dados semente fictícios de crédito PJ, PLD e cartões, definidos em `src/estudio/connectors/fake.py`.
- O rastreador fake é idempotente pelo par projeto e `req-<ID>`. Ele devolve links `memoria://rastreador/...`.
- A wiki fake é idempotente pelo caminho. Ela devolve links `memoria://wiki/...`.

## Comportamento comum

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_TIMEOUT_S` | `30` | Timeout de cada requisição HTTP, em segundos. |
| `ESTUDIO_TENTATIVAS` | `4` | Total de tentativas por requisição, contando a primeira. |

**Nova tentativa.** O cliente HTTP espera 0,5 s, 1 s, 2 s e assim por diante, dobrando até o teto de 30 s.

| Situação | Repete? |
| --- | --- |
| HTTP 429 | Sempre, em qualquer método. |
| HTTP 500, 502, 503 ou 504, timeout ou falha de conexão | Só em operação idempotente. |
| Qualquer outro status | Não. |

As operações idempotentes são `GET` e `PUT`, mais as chamadas que o conector marca como seguras para repetir. Essas chamadas são as buscas por `POST` (WIQL e Search API), o `PATCH` de atualização no Azure Boards, o rótulo no Confluence, a execução e o cancelamento de consulta no Databricks e o pedido de token OAuth. Os `POST` que criam issue, página ou work item não se repetem.

O cliente respeita o cabeçalho `Retry-After`, em segundos ou em data HTTP. Se o `Retry-After` passa de 30 s, o cliente desiste na hora.

**Erros.** Toda falha vira `ErroConector`, com o conector, a causa, a mensagem e o status HTTP.

| Causa | Origem |
| --- | --- |
| `autenticacao` | HTTP 401 ou 403. HTTP 203 do Azure DevOps com PAT inválido. |
| `nao_encontrado` | HTTP 404 ou 410. |
| `limite_taxa` | HTTP 429 depois da última tentativa, ou com `Retry-After` acima de 30 s. |
| `indisponivel` | HTTP 5xx, timeout, falha de conexão ou consulta Databricks que estoura o tempo. |
| `resposta_invalida` | Outros 4xx, corpo que não é JSON, campo esperado ausente ou consulta Databricks que falha. |

**Busca em várias fontes.** A função `buscar_em_todas` consulta as fontes em paralelo. Ela intercala os resultados: o primeiro de cada fonte, depois o segundo, e corta no limite total. Uma fonte que levanta `ErroConector` vira uma `FalhaFonte` no resultado, e as outras fontes seguem. Qualquer outra exceção é defeito e sobe.

**Logs.** O logger `estudio.connectors` registra método, host e caminho, sem cabeçalho e sem query string. A mensagem de erro traz também até 300 caracteres do corpo de erro devolvido pelo serviço. Segredos não aparecem em log nem em `repr`.

O logger `httpx` registra a URL completa em INFO, com a query string. Nas buscas do Jira e do Confluence, a query string leva as palavras da pergunta. `uv run estudio` sobe pelo `main()`, que já põe esse logger em WARNING. Se um servidor ASGI chama `criar_app` direto e a pergunta pode conter dado sensível, ajuste o logger:

```python
import logging

logging.getLogger("httpx").setLevel(logging.WARNING)
```

## Verificar

Rode os testes dos conectores:

```
uv run pytest tests/connectors -q
```

A saída termina com a contagem de testes `passed`, sem nenhum `failed`. Todos os testes usam `httpx.MockTransport` e não acessam a rede.

## O que não foi verificado contra serviço real

Os conectores reais foram testados só contra transporte simulado. Nenhum falou com Jira, Confluence, Azure DevOps ou Databricks de verdade. Confira estes pontos no primeiro uso:

- Jira: API token com escopo exige o gateway `api.atlassian.com`, e o link `/browse` não aponta para o site.
- Confluence: os escopos granulares de um token com escopo.
- Confluence: o atraso do índice de busca logo depois de criar uma página.
- Azure DevOps Wiki: a criação automática de páginas pai ausentes.
- Azure DevOps Server: o suporte a `api-version=7.1`.
