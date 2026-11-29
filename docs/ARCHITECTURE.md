# Arquitetura do Estúdio de Requisitos

O Estúdio transforma transcrições de entrevistas com áreas de negócio do banco (PF e PJ, todos os produtos) em requisitos funcionais, requisitos não funcionais e regras de negócio. Ele também gera processos BPMN, diagramas de sequência, workflows de estados e jornadas do cliente. Cada requisito aponta para o trecho da entrevista que o sustenta ou para a decisão que o mudou. Cada projeto é um repositório Git que Claude Code e outros agentes leem direto.

Este documento explica como o código em `src/estudio/` se organiza e por quê. Para rodar o sandbox, leia o [README](../README.md). Para configurar Jira, Confluence, Azure DevOps e Databricks, leia [Conectores externos](conectores.md). O que ainda falta está em [Lacunas abertas](ROADMAP.md).

## Princípio do desenho

O LLM produz só dados tipados. Código determinístico faz o resto: confere as fontes, atribui os ids, desenha os diagramas, aplica as transições de estado e grava. A saída do LLM é entrada não confiável. A função `gerar_validado`, em `src/estudio/llm/porta.py`, valida cada resposta contra o modelo pydantic da tarefa. Se a validação falha, ela reenvia o pedido uma vez com a lista de erros e depois levanta `SaidaInvalida`.

O sandbox roda sem Azure. Cada dependência externa fica atrás de uma porta, com uma implementação fake e pelo menos uma real. Para o LLM e os conectores, trocar do sandbox para o banco é configuração. Para a autenticação e a remoção de PII, falta código. A seção [Portas e adaptadores](#portas-e-adaptadores) mostra o estado de cada porta.

## Pacotes e dependências

Nenhum pacote importa um pacote de uma linha abaixo dele na tabela.

| Pacote | Importa | Papel |
| --- | --- | --- |
| `domain` | nada | `models.py` é o contrato de dados. `states.py` tem as máquinas de estado e os papéis de cada transição. |
| `prompts` | `domain` | Um `.md` por tarefa do LLM, com versão no cabeçalho YAML, mais o `_comum.md`. |
| `llm` | `prompts` | Porta `LLM`, fábrica `criar_llm` e adaptadores. Só o `fake` lê `prompts`. |
| `store` | `domain` | `workspace.py`: o repositório Git de cada projeto. |
| `diagrams` | `domain` | Funções puras: modelo entra, notação e explicação numerada saem. |
| `connectors` | `domain` | Portas `FonteConhecimento`, `RastreadorTrabalho` e `Wiki`, com os adaptadores. |
| `pipeline` | `domain`, `llm`, `prompts`, `store`, `connectors` | Ingestão, remoção de PII, análise, verificação de fontes e questionamento. |
| `servicos.py` | `domain`, `llm`, `pipeline`, `store`, `connectors` | Classe `Estudio`: um método por caso de uso, com papel, transição e commit. |
| `web` | todos, menos `prompts` | FastAPI e Jinja sobre `Estudio`. |

`servicos.py` não importa `diagrams`. `Estudio` recebe o renderizador por injeção, tipado pelo protocolo `Renderizador` de `src/estudio/pipeline/analisar.py`. `criar_app` passa `estudio.diagrams.renderizar`.

## Fluxo de uma entrevista

A máquina `ENTREVISTA`, em `src/estudio/domain/states.py`, controla a ordem dos passos:

```
criada -> transcricoes_carregadas -> analisada -> em_questionamento -> entendimento_confirmado -> publicada
```

1. O analista cria o projeto e a entrevista, com título, área, entrevistados, produto, segmento e data.
2. O analista envia uma ou várias transcrições (`.txt`, `.md`, `.vtt` ou `.docx`). `ingest.ler` normaliza cada arquivo em segmentos numerados, com falante e horário quando existem. `redact` troca os dados pessoais por marcadores antes de qualquer gravação no Git e de qualquer chamada ao LLM.
3. O analista dispara a análise. O Estúdio gera requisitos, diagramas, perguntas e termos de glossário, como descreve [Análise em duas fases](#análise-em-duas-fases).
4. O analista inicia o questionamento. A área responde às perguntas em rodadas, e cada resposta vira uma decisão. Veja [Questionamento](#questionamento).
5. Sem nenhuma pergunta aberta, a área ou o analista confirma o entendimento compartilhado.
6. Cada requisito segue a máquina `REQUISITO` até `aprovado`, independente da entrevista.
7. O aprovador publica a entrevista. Veja [Publicação](#publicação).

Depois da análise e antes do questionamento, o analista pode carregar outra transcrição e analisar de novo. Veja [Reanálise](#reanálise). Com o entendimento confirmado, `reabrir` volta a entrevista a `em_questionamento`. Nesse estado nenhum caminho cria pergunta nova, porque as perguntas nascem só da análise.

## Análise em duas fases

`Estudio.analisar_entrevista` chama `executar_tarefas` e depois `consolidar`, ambas em `src/estudio/pipeline/analisar.py`. A divisão existe por causa da trava do workspace. Segurar a trava durante as chamadas ao LLM bloquearia o projeto por minutos. Alocar ids fora da trava deixaria duas operações do mesmo projeto pegarem o mesmo id.

**Fase 1, fora da trava.** `executar_tarefas` chama o LLM por tarefa, nesta ordem: `requisitos`, `processos`, `sequencias`, `workflows`, `jornadas`, `perguntas` e `glossario`. Os itens saem com ids provisórios.

- Só a tarefa `requisitos` é obrigatória. Se ela falha a validação duas vezes, a análise para com `SaidaInvalida`. A falha de validação de qualquer outra tarefa vai para a seção **Falhas de tarefa** do relatório, e a análise segue.
- Um `ErroProvedor` (rede, HTTP, recusa ou resposta truncada) para a análise em qualquer tarefa.
- As tarefas de diagrama e de perguntas recebem a lista dos requisitos aceitos, para ligar os itens a eles.
- O Estúdio zera o que o LLM não decide: o status do requisito volta a `rascunho`, `publicacoes` volta vazio, e os campos de resposta das perguntas ficam vazios.

**Verificação das fontes, por trecho.** `verificar_requisitos`, em `src/estudio/pipeline/fontes.py`, confere cada `Fonte` de cada requisito contra as transcrições redigidas:

- O trecho é normalizado (caixa, acentos e espaços) e precisa casar em fronteira de palavra.
- Se o trecho não está no segmento indicado, o Estúdio procura em todos os segmentos, primeiro os da mesma transcrição, e corrige a referência.
- Se o trecho não aparece em lugar nenhum, só aquela fonte sai. A remoção vai para a seção **Correções de fonte** do relatório.
- A verificação falha fechada. Um trecho que normaliza para menos de 8 caracteres ou menos de 3 palavras não vale como fonte.
- O requisito só é descartado quando não sobra nenhuma fonte e nenhuma decisão válida o sustenta. O descarte vai para a seção **Descartados** do relatório, com o motivo.

Diagramas e perguntas não têm fontes próprias. A rastreabilidade deles passa pelos requisitos ligados.

**Fase 2, sob a trava.** `consolidar` é determinística:

1. Troca os ids provisórios pelos definitivos, um prefixo por tipo (`RF`, `RNF`, `RN`, `PRC`, `SEQ`, `WFL`, `JOR`, `PRG`), e remapeia as referências cruzadas. Uma referência a item descartado ou inexistente sai e vira aviso.
2. Remove a dependência entre perguntas que fecha um ciclo. Sem isso, a fronteira nunca esvaziaria.
3. Marca candidatos a conflito: mesmo produto, mesmo ator e títulos com semelhança de 0,8 ou mais. Contra requisitos já gravados, só o requisito novo recebe a marca.
4. Renderiza cada diagrama. Só uma exceção do renderizador descarta o diagrama.
5. Escreve o relatório `entrevistas/<ENT>/analise.md`, com provedor, modelo e versão de cada prompt.

`analisar_entrevista` confere a transição antes da fase 1 e de novo dentro da transação. Assim, duas análises simultâneas da mesma entrevista não gravam as duas.

## Reanálise

A transição `analisar` só sai de `transcricoes_carregadas`. Para analisar de novo, você carrega outra transcrição com a entrevista em `analisada`. Depois de iniciar o questionamento, a entrevista não volta a esse estado.

A função `substituidos_na_reanalise`, em `src/estudio/servicos.py`, decide o que a nova análise substitui em vez de duplicar:

- Um requisito é substituído quando está em `rascunho`, tem fontes, e todas as fontes apontam para transcrições desta entrevista.
- Um diagrama é substituído quando tem requisitos ligados e todos estão na lista de requisitos substituídos. Um diagrama sem requisitos ligados fica.
- Requisitos em outro status ficam. Os requisitos novos são comparados com eles na detecção de conflitos.
- As perguntas abertas desta entrevista passam a `descartada`. Perguntas respondidas e decisões ficam.

A nova análise aloca os ids antes de remover os itens antigos. Por isso os ids novos ficam acima dos substituídos. A mensagem do commit lista os ids substituídos depois de `substitui`.

## Questionamento

O questionamento adapta as skills `grilling`, `to-questionnaire` e `domain-modeling` de [mattpocock/skills](https://github.com/mattpocock/skills). O código fica em `src/estudio/pipeline/questionamento.py`.

**Árvore e rodadas.** As perguntas formam uma árvore pelo campo `depende_de`. A fronteira é o conjunto das perguntas abertas cujas dependências não estão abertas. Cada rodada pega a fronteira inteira, numerada, e cada pergunta traz uma recomendação. A próxima rodada abre quando nenhuma pergunta da rodada atual está aberta. Você pode responder parte da rodada.

**Fatos e decisões.** Uma pergunta de natureza `fato` passa pelas fontes antes de chegar à área. Só uma pessoa responde a uma pergunta de natureza `decisao`.

**Busca de fatos nos conectores.** O caminho entre a configuração e a resposta é este:

1. `Estudio.configurado` chama `montar_conectores`, em `src/estudio/connectors/registry.py`. A função monta as fontes de `ESTUDIO_FONTES`, o rastreador de `ESTUDIO_RASTREADOR` e a wiki de `ESTUDIO_WIKI`. O padrão das três é `fake`.
2. `iniciar_questionamento` chama `resolver_fatos` antes de abrir a rodada 1. `responder_perguntas` chama de novo quando a rodada atual fecha.
3. Para cada pergunta de fato da fronteira, `buscar_em_todas` consulta todas as fontes em paralelo com o título da pergunta. Ela intercala os resultados e corta o total em 5.
4. Com resultados, o LLM recebe a tarefa `resolver_fato`. A resposta só vale se `resolvida` é verdadeiro, a resposta não é vazia, e a `evidencia` é a URL ou a ref de um dos resultados. A pergunta passa a `resolvida_por_fonte`, com `respondida_por` igual a `sistema`.
5. Sem resultado válido, a pergunta vira `decisao`. O corpo ganha o prefixo "fato não encontrado nas fontes". Se uma fonte falhou com `ErroConector`, o prefixo também diz "sem resposta de", com o nome da fonte e a causa. Assim a área sabe que a resposta pode estar numa fonte fora do ar.
6. O laço repete enquanto a fronteira tiver fatos, porque resolver um fato pode liberar outro.

Uma exceção de fonte que não é `ErroConector` é defeito e sobe.

**Respostas.** `responder` aceita três formas. "sim" e variantes como "ok" e "de acordo" aceitam a recomendação. Um número escolhe a opção. Qualquer outro texto é a resposta. Cada resposta vira uma `Decisao` no formato ADR, em `decisoes/DEC-NNNN.md`.

**Incorporação.** Para cada decisão, `incorporar` chama o LLM com os itens que a pergunta afeta e recebe as novas versões. A função aplica estas regras na fronteira:

- Só voltam itens que estavam entre os afetados.
- O requisito mantém `id`, `tipo`, `categoria_rnf`, `status`, `fontes` e `publicacoes` originais.
- O id da decisão entra em `decisoes` de cada requisito alterado.
- Conflitos só podem sair, nunca entrar. Os requisitos ligados a um diagrama também só podem sair.

As decisões, as perguntas, as novas versões e os termos de glossário entram num único commit.

**Questionário.** Ao abrir uma rodada com perguntas, o Estúdio grava `questionarios/<ENT>-rodada-NN.md` no workspace. A tela oferece o download para resposta assíncrona. O Estúdio não importa o arquivo respondido.

**Portão de confirmação.** `confirmar_entendimento` só passa com zero perguntas abertas na entrevista. Só depois disso a entrevista pode ser publicada.

## Publicação

`Estudio.publicar` exige a entrevista em `entendimento_confirmado` e o papel `aprovador` ou `admin`. O método publica os requisitos em `aprovado` que têm fonte nas transcrições da entrevista ou que uma decisão dela alterou. Diagramas não são publicados.

Para cada requisito:

1. O rastreador cria ou atualiza o item. O rótulo `req-<ID>` torna a operação idempotente.
2. A wiki cria ou atualiza a página `<projeto>/requisitos/<ID>`, com o corpo Markdown do requisito sem o front matter.
3. O requisito passa a `publicado` e guarda os links no campo `Requisito.publicacoes`.

O campo `publicacoes` é um `dict[str, str]` de destino para URL. A publicação grava as chaves `rastreador` e `wiki`. Com os conectores fake, as URLs começam com `memoria://`. A análise zera o campo. A incorporação e a transição `revisar` o mantêm. O corpo do `.md` do requisito mostra os links na seção **Publicações**.

O Estúdio chama o rastreador e a wiki antes do commit. Se uma chamada falha no meio, o workspace não muda. Os itens já enviados ficam no destino, e a próxima tentativa os atualiza, porque as duas portas são idempotentes.

A entrevista passa a `publicada` no mesmo commit dos requisitos. Nenhuma transição sai de `publicada`. Por fim, `Workspace.push` envia o repositório ao remote `origin`, se ele existir. Sem remote, a publicação termina só local.

A transição `publicar` do requisito só roda dentro de `Estudio.publicar`. `transicionar_requisito` recusa esse evento, para que nenhum requisito chegue a `publicado` sem passar pelo rastreador.

## Formatos de dados

- `src/estudio/domain/models.py` é o contrato. Não duplique formatos em outro lugar. Os modelos são imutáveis e recusam campo extra.
- `src/estudio/pipeline/tarefas.py` só embrulha os tipos do contrato na saída de cada tarefa do LLM.
- `src/estudio/domain/states.py` tem as únicas transições válidas e os papéis que podem dispará-las. O papel `admin` dispara qualquer transição.

## Workspace versionado (fonte de verdade dos artefatos)

Cada projeto é um repositório Git em `data/workspaces/<projeto>/`. A variável `ESTUDIO_DADOS` troca a pasta `data`. Cada caso de uso grava num único commit, com a pessoa logada como autora e o e-mail `<login>@estudio.local`. O histórico e o diff de cada artefato vêm do Git.

Um workspace depois de uma entrevista publicada tem esta forma. A árvore mostra um arquivo de cada tipo, com o primeiro id.

```
<projeto>/
	AGENTS.md
	CLAUDE.md
	GLOSSARY.md
	projeto.yaml
	entrevistas/
		ENT-0001/
			entrevista.yaml
			TRN-0001.md
			analise.md
	requisitos/
		RF-0001.md
		RNF-0001.md
		RN-0001.md
	processos/
		PRC-0001.json
		PRC-0001.bpmn
		PRC-0001.md
	sequencias/
		SEQ-0001.json
		SEQ-0001.mmd
		SEQ-0001.md
	workflows/
		WFL-0001.json
		WFL-0001.mmd
		WFL-0001.md
	jornadas/
		JOR-0001.json
		JOR-0001.mmd
		JOR-0001.md
	perguntas/
		PRG-0001.yaml
	decisoes/
		DEC-0001.md
	questionarios/
		ENT-0001-rodada-01.md
```

Para listar os arquivos de um workspace real, rode `git -C data/workspaces/<projeto> ls-files`.

- `AGENTS.md` é o índice para agentes. `transacao` o regenera em todo commit. `CLAUDE.md` tem só a linha `@AGENTS.md`.
- `TRN-NNNN.md` é a transcrição redigida, um segmento numerado por linha. O front matter traz os metadados.
- `requisitos/<id>.md` guarda um requisito `RF-`, `RNF-` ou `RN-`. O front matter YAML é o dado canônico. O corpo é a versão legível, gerada a partir dele.
- Nos diagramas, o `.json` é o modelo canônico, e o `.bpmn` ou `.mmd` é a notação gerada. O `.md` traz a figura e a seção **Explicação**. No Mermaid, a figura é um bloco cercado, que o GitHub e o Azure DevOps desenham. No BPMN, a figura é um link para o `.bpmn`. Se o verificador acusa algo, o `.md` ganha a seção **Avisos do verificador**.
- `decisoes/` e `questionarios/` só aparecem depois da primeira resposta e da primeira rodada.

O arquivo original de cada transcrição vai para `data/raw/<projeto>/<ENT>/<TRN>.<extensão>`. Essa pasta fica fora do Git, e o conteúdo dela não vai para o LLM.

**Transação.** `Workspace.transacao`, em `src/estudio/store/workspace.py`, abre a trava, deixa o caso de uso escrever, regenera o `AGENTS.md`, roda `git add -A` e faz o commit. Uma exceção dentro do bloco roda `git reset --hard HEAD` e `git clean -fd`. Escrita fora de transação levanta `ErroWorkspace`.

**Trava.** `Workspace.exclusivo` devolve um `threading.RLock` por diretório, guardado em memória. A trava só protege dentro de um processo.

**Git.** O Estúdio chama o `git` por subprocess, com argumentos em lista e sem shell. Ele ignora a configuração global e a do sistema e desliga o prompt de credencial. Cada caminho passa por `_relativo`, que recusa caminho absoluto, `..`, `:` e a pasta `.git`. Cada revisão passa por uma expressão regular.

## Diagramas: sem sobreposição por construção

O LLM produz só o modelo: `ProcessoBPMN`, `DiagramaSequencia`, `Workflow` ou `Jornada`. `estudio.diagrams.renderizar` escolhe o renderizador pelo tipo, valida o modelo e devolve `Artefatos` com a notação, a explicação numerada e os erros.

- **BPMN.** O layout é uma grade própria. Cada lane tem uma ou mais bandas nas linhas, e cada camada do caminho mais longo vira uma coluna. As arestas são ortogonais. Cada aresta tem a própria trilha nos vãos entre colunas e nos corredores entre bandas. Arestas de retorno descem e voltam pelo corredor do fundo. `verificar_layout`, em `src/estudio/diagrams/geometria.py`, confere o resultado. Ele acusa nó sobre nó, nó fora da lane, aresta que atravessa nó, segmentos colineares, paralelas a menos de 6 px, arestas que se encostam em T e pontas de seta que se tocam ou tocam outra aresta. Ele também acusa rótulo sobre nó, aresta, ponta de seta ou outro rótulo. A saída é BPMN 2.0 XML com DI, desenhado no navegador pelo bpmn-js.
- **Sequência.** Mermaid `sequenceDiagram` com `autonumber`.
- **Workflow.** Mermaid `stateDiagram-v2`.
- **Jornada.** Mermaid `journey`, com a largura da caixa calculada pelo texto.
- Todo texto do modelo passa por escape. No Mermaid, os caracteres de sintaxe viram entidades, e os ids viram aliases com prefixo. No XML, o texto passa por `escape` e `quoteattr`.
- A numeração dos passos é a mesma no diagrama e na explicação.

`renderizar` trata dois tipos de erro de jeitos diferentes. Um modelo inválido, como um fluxo para um nó inexistente, devolve a notação vazia com os erros. Um aviso do verificador devolve a notação completa com os erros. Nos dois casos o workspace grava o diagrama, e os erros vão para **Avisos do verificador**.

## Verificação visual

`verificar_layout` só vê a geometria que o Estúdio calcula. A quebra de linha, o tamanho do texto e a posição dos rótulos saem do Mermaid e do bpmn-js, no navegador. Por isso, a prova de que um diagrama sai limpo desenha o diagrama num navegador de verdade e mede o resultado. O [README](../README.md#verificação-visual) diz como rodar a prova.

**Como desenha.** `tests/visual/bateria.py` abre o Microsoft Edge headless pelo Playwright. Não há servidor nem rede. `page.route` serve uma página mínima com o CSS da aplicação, as bibliotecas vendorizadas (mermaid 12.4.0 e bpmn-js 18.33.1) e o `diagrama.js` real, com a mesma CSP da aplicação. Cada diagrama fica em tamanho natural. A bateria amplia a janela até o SVG inteiro caber, porque o hit-test só vale dentro da janela.

**O que mede.** `tests/visual/medicao.js` roda na página e mede cada texto linha a linha, por `tspan` ou por linha HTML. Ele acusa estes casos:

- Traço visível que cruza um texto sem elemento opaco por cima. A medição amostra o traço a cada 0,5 px e consulta `elementsFromPoint` em cada ponto.
- Texto sobre texto, e fundo de rótulo que cobre outro texto.
- Texto a menos de 1 px da borda da figura que o contém.
- Texto que invade figura alheia, inclusive figura pequena, como o ícone de tarefa e o círculo de ator.
- Texto cortado pela borda do SVG ou do `foreignObject`.
- Aresta que passa sob o rótulo de outra aresta.
- Erro de console ou `pageerror`.

Na sequência, `conferir_partes` também exige um SVG por parte, numeração contínua lida nos círculos do `autonumber` e no máximo 2000 px de altura por parte de até 12 mensagens. No BPMN, o teste exige antes que `verificar_layout` volte vazio. Assim, cada caso BPMN testa a afirmação de que verificador vazio implica zero sobreposição no navegador.

**Por que confiar.** Um detector que nunca acusa nada não prova nada. O controle negativo remove os fundos opacos do `SEQ-0001` e do `WFL-0001` e exige que o detector acuse `linha sobre texto`. Outros controles desfazem uma correção já feita e exigem que o defeito volte a ser acusado: o `wrap:` da sequência (texto cortado) e a altura da lane BPMN (título na borda). Um último controle faz a métrica de aresta sob rótulo contar também o próprio rótulo e exige que ela ache as arestas. `test_cobertura_da_bateria` garante o tamanho dos casos. São 86: 31 sequências de 15 a 40 mensagens, com blocos aninhados até 3 níveis e 3 a 8 participantes, 21 workflows de 10 a 20 estados, 16 jornadas de 5 a 8 etapas e 18 BPMN. Os BPMN são as 15 sementes mais densas das 250 do teste de propriedade, todas com 20 nós ou mais, e os 3 exemplos bancários. Os textos são longos e hostis, com acentos, `;`, `#`, aspas e palavras reservadas do Mermaid. Os geradores ficam em `tests/diagrams/gerador.py`, e os 6 exemplos de `src/estudio/diagrams/exemplos.py` entram na lista.

**O que a bateria achou.** Ela pegou defeitos que a geometria não via: mensagem de sequência cortada na borda, linha de rótulo coberta pelo fundo da linha de baixo, título de lane BPMN encostado na borda da faixa e quebra de linha diferente da do bpmn-js. Cada correção mudou a origem: o renderizador, o `diagrama.js` ou o `verificar_layout`. A medição mudou duas vezes. Ela passou a medir o texto linha a linha em vez da caixa do `text` inteiro, conferido numa screenshot só. Com isso parou de acusar o ícone de tarefa BPMN, e o defeito real no mesmo ponto, a quebra no hífen, só apareceu quando as figuras pequenas entraram na medição. A jornada cortada com reticências não veio da bateria: as reticências são do gerador, e a contagem foi feita na fonte. Um teste unitário a guarda. O workflow não precisou de mudança.

## Portas e adaptadores

| Porta | Onde | Implementações | Como trocar |
| --- | --- | --- | --- |
| `LLM` | `src/estudio/llm/porta.py` | `fake` (determinística e offline), `anthropic` (Anthropic API ou Claude no Microsoft Foundry) e `openai_compat` (Foundry `/openai/v1`, Azure OpenAI, OpenAI e Ollama) | Configuração: `ESTUDIO_LLM_PROVEDOR`. |
| `FonteConhecimento` | `src/estudio/connectors/base.py` | `fake`, `confluence`, `jira`, `azure_wiki`, `azure_boards` e `databricks` (Unity Catalog e SQL Statement API) | Configuração: `ESTUDIO_FONTES`, uma lista separada por vírgula. |
| `RastreadorTrabalho` | `src/estudio/connectors/base.py` | `fake`, `jira` e `azure_boards` | Configuração: `ESTUDIO_RASTREADOR`. |
| `Wiki` | `src/estudio/connectors/base.py` | `fake`, `confluence` e `azure_wiki` | Configuração: `ESTUDIO_WIKI`. |
| `Autenticacao` | `src/estudio/web/auth.py` | `AutenticacaoDev`, com usuários de desenvolvimento e papéis | Falta código. Entra ID OIDC não existe. Com `ESTUDIO_MODO_DEV=false`, `criar_app` levanta `ConfiguracaoInvalida` e a app não sobe. |
| `Redator` | `src/estudio/pipeline/redact.py` | `RedatorRegexBR`, com expressões regulares para dados brasileiros | Falta código. `Estudio` usa `RedatorRegexBR` como padrão, e nenhuma variável escolhe outro redator. Azure AI Language PII não existe. |
| `Renderizador` | `src/estudio/pipeline/analisar.py` | `estudio.diagrams.renderizar` | Não muda entre sandbox e banco. |

Três classes pydantic-settings leem a configuração `ESTUDIO_*` das variáveis de ambiente e do `.env`: `ConfiguracaoWeb`, `ConfiguracaoLLM` e `ConfiguracaoConectores`. As três usam `hide_input_in_errors`, para que um erro de validação não ecoe um segredo. O [README](../README.md#variáveis-de-ambiente) traz as tabelas de variáveis.

Algumas decisões dos adaptadores explicam comportamentos que parecem estranhos:

- O adaptador `anthropic` usa uma ferramenta com o schema da tarefa e `tool_choice` em `auto`. Os modelos Opus 5.5, Sonnet 5.5 e Fable a partir do 5.1 recusam `tool_choice` forçado com HTTP 400. A falta da chamada à ferramenta conta como erro de validação.
- O adaptador `openai_compat` usa `json_schema` com `strict` desligado. O modo estrito exige todos os campos em `required`, e o contrato tem valores padrão.
- Os conectores só repetem uma chamada que falhou quando a repetição não duplica nada: HTTP 429 sempre, e 5xx ou timeout só em operação idempotente.
- O Confluence acha a página pelo rótulo `estudio-<caminho>`, não pelo título. Renomear um requisito não deixa página órfã.
- O Databricks só roda SQL que passa pelo tipo `SqlSomenteLeitura`. Na dúvida, o parser bloqueia.

O registro dessas decisões está em `.audit/nucleo.tsv` e `.audit/conectores.tsv`.

## Camada web

A camada web, em `src/estudio/web/`, é uma casca fina sobre `Estudio`. Uma rota POST lê o formulário já conferido pela proteção CSRF em `request.state.form`, valida os campos e chama um caso de uso. Os formulários simples usam os modelos de `formularios.py`. Depois a rota grava um aviso na sessão e redireciona com 303. Os parâmetros de caminho são validados por expressão regular em `base.py`, como `^ENT-\d{4}$`.

`erros.py` transforma cada exceção de domínio numa página com status. Por exemplo, `AcessoNegado` vira 403, `TransicaoInvalida` vira 409, `NaoEncontrado` vira 404, e `ErroConector` e `ErroLLM` viram 502. O detalhe técnico vai só para o log. Sem sessão, a rota redireciona para `/entrar`.

As telas de entrada e a lista de projetos ficam na raiz:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/entrar` | `login.html` | Escolha de um usuário de desenvolvimento. `POST /entrar` abre a sessão, e `POST /sair` fecha. |
| `/entrar/retorno` | nenhuma | Retorno do provedor de identidade. O sandbox não usa. |
| `/projetos` | `projetos.html` | Lista de projetos e o formulário de novo projeto. |
| `/projetos/{projeto_id}` | `projeto.html` | Visão geral: entrevistas, requisitos por status e por tipo, diagramas, glossário, decisões e os 8 últimos commits. Também cria entrevista. |

Dentro de um projeto, os caminhos começam em `/projetos/{projeto_id}`:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/entrevistas/{entrevista_id}` | `entrevista.html` | Upload, botões dos eventos de `ENTREVISTA` que o papel pode disparar, relatório da análise, transcrições redigidas, requisitos e perguntas. |
| `/requisitos` | `requisitos.html` | Lista com filtro por tipo, status, segmento e produto. |
| `/requisitos/nao-funcionais` | `nao_funcionais.html` | Requisitos não funcionais por categoria. Marca o requisito sem métrica, isto é, sem número com unidade. |
| `/requisitos/{requisito_id}` | `requisito.html` | Detalhe, fontes com link ao segmento, decisões, conflitos, ações de `REQUISITO` e diff entre versões. |
| `/diagramas` | `diagramas.html` | Diagramas agrupados por tipo. |
| `/diagramas/{diagrama_id}` | `diagrama.html` | Visor, explicação numerada e diff do `.json` entre versões. |
| `/diagramas/{diagrama_id}/fonte` | nenhuma | Texto do `.bpmn` ou do `.mmd`. Com `baixar=true`, baixa o arquivo. |
| `/decisoes/{decisao_id}` | `decisao.html` | Decisão, pergunta de origem e requisitos afetados. |
| `/evidencias` | `evidencia.html` | Documento da fonte fake que respondeu a um fato. Só aceita URL `memoria://`. |
| `/historico` e `/historico/{sha}` | `historico.html` e `commit.html` | Commits do workspace e os arquivos de cada commit. |
| `/arquivo` | `arquivo.html` | Um arquivo numa revisão, ou o diff dele com `diff=true`. |

Dentro de uma entrevista, os caminhos começam em `/projetos/{projeto_id}/entrevistas/{entrevista_id}`:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/questionamento` | `questionamento.html` | Rodada atual com recomendação e opções, fatos resolvidos por fonte com a evidência, respostas anteriores e o portão de confirmação. |
| `/questionamento/rodadas/{numero}` | nenhuma | Download do questionário Markdown da rodada. |
| `/publicar` | `publicar.html` | Requisitos aprovados, pendentes e já publicados, destinos configurados e o campo do projeto no rastreador. |

As ações da entrevista são POST em `/transcricoes`, `/analisar`, `/questionamento/iniciar`, `/questionamento/responder`, `/confirmar`, `/reabrir` e `/publicar`. As do requisito são POST em `/requisitos/{requisito_id}/transicoes`. Uma exceção vira a tela `erro.html`. Todo usuário logado vê todas as telas. A tela só mostra o botão que o papel pode usar, e o caso de uso confere o papel de novo.

O visor de diagramas, em `src/estudio/web/static/js/diagrama.js`, busca a fonte na rota `/fonte` e desenha com o bpmn-js ou o Mermaid. O Mermaid roda com `securityLevel` igual a `strict`. O SVG que ele devolve é o único `innerHTML` do código. Depois de desenhar, o visor põe um retângulo opaco atrás de cada rótulo, para que nenhuma linha passe por cima do texto. Esse fundo só existe na tela. No GitHub e na wiki, só o diagrama de sequência protege os rótulos, com um halo branco na diretiva `%%{init}%%`.

## Segurança

Os controles valem no sandbox. Fora do modo dev, o cookie ganha `Secure` e as respostas ganham HSTS.

**PII.** `RedatorRegexBR` troca por marcador o e-mail, o CNPJ e o CPF com dígito verificador válido, o cartão que passa no Luhn, o telefone, a agência e a conta. Ele redige o texto de cada segmento, o nome do falante e o nome do arquivo. Nomes de pessoa e de empresa não saem. Na amostra `samples/transcricoes/a-capital-giro-pj.txt`, o nome do sócio fica no texto que vai ao Git e ao LLM.

**Upload.** O Estúdio aceita só `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo (`LIMITE_BYTES`). Um `.docx` passa por checagem de bomba de descompressão: até 500 entradas, até 20 MB descomprimidos e razão de compressão de até 100. O middleware `LimiteCorpo` recusa com 413 o corpo acima de `ESTUDIO_MAX_ARQUIVOS` vezes 5 MB, mais 1 MB.

**Saída do LLM.** O pydantic valida o schema, e `verificar_requisitos` confere os trechos. Jinja escapa o HTML de todo template, e o Markdown passa pelo markdown-it com `html=False`. Os diagramas escapam o texto no Mermaid e no XML.

**Sessão.** O `SessionMiddleware` do Starlette guarda a sessão no cookie `estudio_sessao`. O cookie é assinado, não cifrado, e sai com `HttpOnly` e `SameSite=Strict`. A sessão vale `ESTUDIO_SESSAO_HORAS` horas. Sem `ESTUDIO_SECRET_KEY` no modo dev, a chave é aleatória a cada início. Fora do modo dev, a chave é obrigatória e precisa ter pelo menos 32 caracteres.

**CSRF.** A dependência global `protegida`, em `src/estudio/web/seguranca.py`, roda em todo método que não é GET, HEAD ou OPTIONS. Ela lê o formulário com limite de arquivos e de 200 campos e confere o token da sessão no campo `csrf` ou no cabeçalho `X-CSRF-Token`. O login limpa a sessão e troca o token.

**Cabeçalhos.** O middleware `CabecalhosSeguranca` põe os cabeçalhos em toda resposta, inclusive estáticos, 413 e 500. A CSP é esta:

```
default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
```

Nenhuma página tem script inline. O `style-src` aceita `'unsafe-inline'` porque o Mermaid e o bpmn-js gravam `<style>` e atributos `style` no SVG. O Mermaid 12.4.0 e o bpmn-js 18.33.1 ficam em `src/estudio/web/static/vendor/`, sem CDN. Os outros cabeçalhos são `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy` e `Cross-Origin-Resource-Policy`. Página dinâmica sai com `Cache-Control: no-store`.

**Erros.** Um erro inesperado vira uma página 500 genérica dentro do `CabecalhosSeguranca`, para a resposta levar a CSP. O stack trace vai só para o log. A app desliga `/docs`, `/redoc` e `/openapi.json`, e `main()` desliga o cabeçalho `Server`.

**Logs.** O logger `estudio.connectors` registra método, host e caminho, sem cabeçalho e sem query string. `main()` põe o logger `httpx` em WARNING, porque a URL de busca leva a pergunta na query string.

**Auditoria.** Cada commit do workspace tem a pessoa como autora. O `analise.md` registra o provedor, o modelo e a versão de cada prompt.

## Mapeamento para o banco (Azure)

- **Hospedagem:** App Service ou Container Apps com VNet. A trava do workspace vive na memória do processo. Rode só um processo por pasta `ESTUDIO_DADOS`, num disco persistente.
- **Identidade:** Entra ID OIDC, com app roles nos valores de `Papel`. Falta código.
- **LLM:** Microsoft Foundry com Private Endpoint atrás do APIM, pelo adaptador `anthropic` ou `openai_compat`. É configuração.
- **Workspace:** Azure Repos como remote `origin` de cada workspace. Nada no Estúdio cria o remote ou a credencial.
- **Segredos:** o Estúdio lê só variáveis de ambiente e o `.env`. No Azure, o Key Vault precisa chegar como variável de ambiente.
- **PII:** Azure AI Language PII. Falta código.
- **Rastreador e wiki:** Azure Boards e Azure DevOps Wiki, ou Jira e Confluence. É configuração.
- **Fatos:** as mesmas fontes, mais Databricks com Unity Catalog. É configuração.

[Lacunas abertas](ROADMAP.md) detalha o que falta em cada item.
