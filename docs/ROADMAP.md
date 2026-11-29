# Lacunas abertas

Esta lista reúne o que falta no Estúdio de Requisitos. Cada item traz o contexto e a origem. A origem é o arquivo de código onde a lacuna está e, quando existe, a linha do registro de decisões que a anotou. As linhas do registro aparecem pelo carimbo da coluna `ts`. O desenho do sistema está em [Arquitetura do Estúdio de Requisitos](ARCHITECTURE.md).

A revisão da arquitetura acrescentou dois itens achados no código. O texto de cada um diz isso.

## Segurança e dados pessoais

### O login Entra ID OIDC não existe

Fora do modo dev, `_autenticacao` levanta `ConfiguracaoInvalida`, e a app não sobe. O único login é `AutenticacaoDev`, que lista usuários sem senha. A docstring de `src/estudio/web/auth.py` descreve a implementação esperada: `state`, `nonce` e PKCE na sessão, validação do `id_token` pelo JWKS e o claim `roles` mapeado para `Papel`. A rota `GET /entrar/retorno` já existe.

- **Origem:** `src/estudio/web/app.py` (`_autenticacao`) e `src/estudio/web/auth.py`.

### A remoção de PII usa só expressões regulares

`RedatorRegexBR` reconhece e-mail, CNPJ, CPF, cartão, telefone, agência e conta. Nomes de pessoa e de empresa passam. Na amostra `samples/transcricoes/a-capital-giro-pj.txt`, o nome do sócio e o da empresa ficam no texto que vai ao LLM e ao Git. A porta `Redator` existe, mas `Estudio` sempre usa `RedatorRegexBR`, e nenhuma variável escolhe outro redator. O Azure AI Language PII precisa de uma implementação da porta e de uma variável que a escolha.

- **Origem:** `src/estudio/pipeline/redact.py` e `src/estudio/servicos.py` (campo `redator` de `Estudio`).

### O logger httpx só fica em WARNING quando a app sobe por main()

`main()` põe o logger `httpx` em WARNING, porque a URL de busca do Jira e do Confluence leva a pergunta na query string. Um servidor ASGI que chama `criar_app` direto pula esse ajuste. Se a configuração de log desse servidor liga INFO no logger raiz, a URL completa vai para o log. O guia de conectores ainda pede o ajuste manual.

- **Origem:** `src/estudio/web/app.py` (`main`) e `docs/conectores.md`, seção **Comportamento comum**.

## Questionamento e análise

### O Estúdio não importa o questionário respondido

Cada rodada gera `questionarios/<ENT>-rodada-NN.md` para resposta assíncrona. Nenhum código lê o arquivo de volta. Alguém precisa digitar as respostas recebidas por fora na tela **Questionamento**.

- **Origem:** `src/estudio/pipeline/questionamento.py` (`questionario_md`) e `src/estudio/web/rotas/entrevistas.py`.

### responder_perguntas segura a trava do projeto durante o LLM

`Estudio.responder_perguntas` roda inteiro dentro de `ws.exclusivo()`. Nesse bloco ele chama `incorporar`, que faz uma chamada ao LLM por resposta. Quando a rodada fecha, ele também chama `resolver_fatos`, com busca nas fontes e mais chamadas ao LLM. Com um LLM real, cada chamada pode levar até 600 s por tentativa, e qualquer outra gravação no mesmo projeto espera. `analisar_entrevista` já evita o problema com duas fases: LLM fora da trava, gravação dentro. `Estudio.publicar` tem o mesmo padrão, com as chamadas ao rastreador e à wiki dentro da trava.

- **Origem:** `src/estudio/servicos.py`. A decisão das duas fases está em `.audit/nucleo.tsv`, linha de `2026-11-29T19:52:32Z`.

### A reanálise não substitui diagrama sem requisitos ligados

`substituidos_na_reanalise` só substitui um diagrama quando ele tem requisitos ligados e todos eles foram substituídos. Um diagrama da análise anterior com `requisitos` vazio fica no workspace, e a nova análise grava outro ao lado.

- **Origem:** `src/estudio/servicos.py` (`substituidos_na_reanalise`). A regra entrou no commit `48d01a3`, anotado em `.audit/web.tsv`, linha `integracao` de `2026-11-29T21:02:42Z`.

### Um diagrama com modelo inválido é gravado com a notação vazia

A revisão da arquitetura achou este item. `renderizar` devolve `fonte` vazia e a lista de erros quando o modelo falha na validação, por exemplo com um fluxo para um nó inexistente. `consolidar` só descarta o diagrama quando `renderizar` levanta exceção, e `responder_perguntas` grava o que `renderizar` devolve. O workspace recebe um `.bpmn` ou `.mmd` vazio, com os erros na seção **Avisos do verificador**. O LLM fake só gera modelos válidos, então o sandbox não mostra o caso.

- **Origem:** `src/estudio/diagrams/__init__.py` (`renderizar`), `src/estudio/pipeline/analisar.py` (`consolidar`) e `src/estudio/servicos.py`. A escolha de devolver a fonte vazia está em `.audit/diagramas.tsv`, linha `contrato` de `2026-11-29T20:20:29Z`.

## Publicação e workspace

### Nenhuma transição tira a entrevista de publicada

A máquina `ENTREVISTA` não tem evento a partir de `publicada`. Um requisito reaberto com `revisar` volta a `rascunho` e pode chegar a `aprovado` de novo. Mesmo assim, ele não volta ao rastreador nem à wiki pela entrevista de origem. `Estudio.publicar` exige a entrevista em `entendimento_confirmado`, e `transicionar_requisito` recusa o evento `publicar`. A entrevista publicada também não aceita transcrição nova.

- **Origem:** `src/estudio/domain/states.py` (`ENTREVISTA`) e `src/estudio/servicos.py` (`publicar` e `transicionar_requisito`).

### O push do workspace para o Azure Repos não está montado

`Workspace.push` só envia quando o workspace tem um remote `origin`. Nada no Estúdio cria o remote nem a credencial. O `git` roda sem a configuração global, sem a do sistema e sem prompt de credencial. Por isso, um helper de credencial configurado só no `~/.gitconfig` não vale.

O push só acontece no fim de `Estudio.publicar`, depois do commit. Se ele falha, a tela mostra 409 "Conflito no repositório do projeto", embora o rastreador, a wiki e o commit já estejam feitos. A entrevista já está em `publicada`, então a tela não oferece nova tentativa.

- **Origem:** `src/estudio/store/workspace.py` (`push` e `_git`) e `src/estudio/servicos.py` (`publicar`).

### A trava do workspace vale só dentro de um processo

A revisão da arquitetura achou este item. `Workspace.exclusivo` devolve um `threading.RLock` guardado num dicionário em memória. Dois processos sobre a mesma pasta `ESTUDIO_DADOS`, como dois workers do uvicorn ou duas instâncias no App Service, não veem a trava um do outro. Eles podem alocar o mesmo id e gravar um por cima do outro.

- **Origem:** `src/estudio/store/workspace.py` (`_trava` e `exclusivo`).

## LLM e conectores

### O LLM real ainda não foi usado

O sandbox roda com `ESTUDIO_LLM_PROVEDOR=fake` por decisão do usuário, porque o ambiente não tem chave de LLM. Os adaptadores `anthropic` e `openai_compat` só rodaram nos testes, contra `httpx.MockTransport`. Os prompts de `src/estudio/prompts/` nunca passaram por um modelo real.

- **Origem:** `src/estudio/llm/fabrica.py` e `decisions.tsv`, linha de `2026-11-29T19:56:18Z`.

### O adaptador Anthropic não usa streaming

`AnthropicLLM.gerar_json` faz um POST sem `stream` e espera a resposta inteira. O timeout padrão é 600 s, e `max_tokens` é 16000. A conexão fica sem tráfego até o fim da geração. Um proxy no caminho com timeout menor que a geração pode cortar a chamada.

- **Origem:** `src/estudio/llm/anthropic.py`.

### Os conectores reais nunca falaram com um serviço real

Os testes dos conectores usam `httpx.MockTransport`. Nenhum conector chamou Jira, Confluence, Azure DevOps ou Databricks de verdade. A lista do que conferir no primeiro uso está em [Conectores externos](conectores.md), na seção **O que não foi verificado contra serviço real**.

- **Origem:** `src/estudio/connectors/` e `decisions.tsv`, linha de `2026-11-29T20:03:01Z`.

## Telas

### A legibilidade da sequência e do painel de explicação está em correção

A conferência visual das telas achou rótulos riscados pela linha de vida no diagrama de sequência e o painel de explicação estreito. Os commits `e6b83bf`, `81bf4b9` e `326801e` tratam os dois problemas na tela: um fundo opaco atrás de cada rótulo e a explicação em largura total, abaixo do visor. Quando esta lista foi escrita, o registro ainda não tinha a linha que fecha a rodada de correção.

Fora da tela, no GitHub e na wiki, o fundo opaco não existe. O diagrama de sequência conta só com o halo branco de 4 px da diretiva `%%{init}%%`. A medição do halo deixou 16 px de linha visível dentro dos rótulos, contra 68 px sem ele. O workflow não tem halo, e a transição pode passar por cima do rótulo.

- **Origem:** `src/estudio/web/static/js/diagrama.js` e `src/estudio/diagrams/mermaid.py`. Registro em `decisions.tsv`, linhas de `2026-11-29T20:23:12Z` e `2026-11-29T21:23:29Z`, e em `.audit/web.tsv`, linha `diagramas` de `2026-11-29T20:42:03Z`.

## Processo

### A camada web não passou por no-comments nem por show-me-your-work

A barra da fase web foi pytest verde, ruff limpo, screenshots conferidas e fluxo completo no navegador. As skills `no-comments` e `show-me-your-work` não rodaram sobre ela.

- **Origem:** `.audit/web.tsv`, linha `revisao` de `2026-11-29T21:08:51Z`.

### 13 arquivos não seguem o ruff format

`uv run ruff format --check .` acusa 13 arquivos. O problema é anterior à camada web. `uv run ruff check .` passa.

- **Origem:** `.audit/web.tsv`, linha `entrega` de `2026-11-29T21:21:01Z`.
