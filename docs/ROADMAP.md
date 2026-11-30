# Lacunas abertas

Esta lista reúne o que falta no Estúdio de Requisitos e os riscos que o código aceita hoje. Cada item traz o contexto e a origem. A origem é o arquivo de código onde a lacuna está e, quando existe, a linha do registro de decisões que a anotou. As linhas do registro aparecem pelo carimbo da coluna `ts`. O desenho do sistema está em [Arquitetura do Estúdio de Requisitos](ARCHITECTURE.md).

A revisão da arquitetura acrescentou dois itens achados no código. O texto de cada um diz isso.

## Custo do LLM

### O provedor padrão tem custo e não tem teto

Com o executável `claude` no `PATH` e sem configuração salva, `provedor_padrao` escolhe o `claude_code`. Cada chamada roda `claude -p` com a conta logada no Claude Code e tem custo. O Estúdio não limita o gasto por chamada, por entrevista nem por mês. A falta de teto é decisão do usuário. As telas **Custo** mostram o gasto depois de cada chamada. O [README](../README.md#custo-com-o-llm-real) traz o custo medido numa entrevista de exemplo.

A interface avisa, mas não bloqueia. Um selo no menu lateral mostra o LLM em execução e marca "pago". Dois avisos mostram o custo antes da análise e antes do envio das respostas. Iniciar o questionamento, avaliar o impacto de uma alteração e confirmar a alteração também chamam o LLM e não mostram aviso. O `openai_compat` conta sempre como pago, porque a tela não sabe se ele aponta para um Ollama local.

- **Origem:** `src/estudio/llm/fabrica.py` (`provedor_padrao`), `src/estudio/web/apresentacao.py` (`PROVEDORES_LLM`) e `decisions.tsv`, linha `auditoria` de `2026-11-30T02:41:51Z`.

## Segurança e dados pessoais

### A remoção de PII usa só expressões regulares

`RedatorRegexBR` reconhece e-mail, CNPJ, CPF, cartão, telefone, agência e conta. Nomes de pessoa e de empresa passam. Na amostra `samples/transcricoes/a-capital-giro-pj.txt`, o nome do sócio e o da empresa ficam no texto que vai ao LLM e ao Git. A porta `Redator` existe, mas `Estudio` sempre usa `RedatorRegexBR`, e nenhuma variável escolhe outro redator. O Azure AI Language PII precisa de uma implementação da porta e de uma variável que a escolha.

- **Origem:** `src/estudio/pipeline/redact.py` e `src/estudio/servicos.py` (campo `redator` de `Estudio`).

### O selo de integridade da auditoria não detecta a reescrita do arquivo

Cada linha dos logs de auditoria guarda o próprio sha256 e o da linha anterior. O hash não usa chave, e nenhuma cópia do último hash fica fora do disco. `LogAuditoria.verificar_integridade` acusa a edição de uma linha. Ela não acusa duas mudanças que quem escreve no disco consegue fazer:

- Apagar as últimas linhas do arquivo.
- Reescrever o arquivo inteiro, com os hashes recalculados.

Nos dois casos, o selo continua verde. Para reproduzir, grave três eventos com `LogAuditoria.registrar`, apague a última linha do arquivo e chame `verificar_integridade`. O resultado é `ok=True`, com `linhas=2`.

O log do projeto, `auditoria/eventos.jsonl`, entra no Git do workspace a cada commit. Uma reescrita aparece em `git diff` antes do próximo commit e em `git log -p -- auditoria/eventos.jsonl` depois dele, a menos que o histórico do Git também seja reescrito. O log global, `<dados>/auditoria/app.jsonl`, fica fora do Git e não tem essa segunda prova. Um HMAC com a chave fora do disco, ou o último hash guardado em outro sistema, fecharia a lacuna.

- **Origem:** `src/estudio/store/auditoria.py` (`calcular_hash` e `verificar_integridade`).

### No modo dev, a chave dos segredos fica ao lado deles

Sem `ESTUDIO_CHAVE_CONFIG` e no modo dev, `Cofre.abrir` gera a chave Fernet em `<dados>/config/.chave`. O arquivo fica na mesma pasta do `conexoes.json` que ele decifra. Quem lê `data/config/` decifra todos os segredos salvos pela tela **Configurações**, e um backup de `data/` leva os dois juntos. O arquivo nasce com o modo `0o600`, mas no Windows esse modo não restringe a leitura. Fora do modo dev, a variável é obrigatória, e o Estúdio não cria nem lê o arquivo.

- **Origem:** `src/estudio/config/cofre.py` (`Cofre.abrir`).

### O logger httpx só fica em WARNING quando a app sobe por main()

`main()` põe o logger `httpx` em WARNING, porque a URL de busca do Jira e do Confluence leva a pergunta na query string. Um servidor ASGI que chama `criar_app` direto pula esse ajuste. Se a configuração de log desse servidor liga INFO no logger raiz, a URL completa vai para o log. O guia de conectores mostra o ajuste manual para esse caso.

- **Origem:** `src/estudio/web/app.py` (`main`) e `docs/conectores.md`, seção **Comportamento comum**.

## Questionamento e análise

### O Estúdio não importa o questionário respondido

Cada rodada gera `questionarios/<ENT>-rodada-NN.md` para resposta assíncrona. Nenhum código lê o arquivo de volta. Alguém precisa digitar as respostas recebidas por fora na tela **Questionamento**.

- **Origem:** `src/estudio/pipeline/questionamento.py` (`questionario_md`) e `src/estudio/web/rotas/entrevistas.py`.

### A reanálise não substitui diagrama sem requisitos ligados

`substituidos_na_reanalise` só substitui um diagrama quando ele tem requisitos ligados e todos eles foram substituídos. Um diagrama da análise anterior com `requisitos` vazio fica no workspace, e a nova análise grava outro ao lado.

- **Origem:** `src/estudio/servicos.py` (`substituidos_na_reanalise`). A regra entrou no commit `48d01a3`, anotado em `.audit/web.tsv`, linha `integracao` de `2026-11-29T21:02:42Z`.

### Um diagrama com modelo inválido é gravado com a notação vazia

A revisão da arquitetura achou este item. `renderizar` devolve `fonte` vazia e a lista de erros quando o modelo falha na validação, por exemplo com um fluxo para um nó inexistente. `consolidar` só descarta o diagrama quando `renderizar` levanta exceção, e `responder_perguntas` grava o que `renderizar` devolve. O workspace recebe um `.bpmn` ou `.mmd` vazio, com os erros na seção **Avisos do verificador**. O LLM fake só gera modelos válidos, então o sandbox não mostra o caso.

- **Origem:** `src/estudio/diagrams/__init__.py` (`renderizar`), `src/estudio/pipeline/analisar.py` (`consolidar`) e `src/estudio/servicos.py`. A escolha de devolver a fonte vazia está em `.audit/diagramas.tsv`, linha `contrato` de `2026-11-29T20:20:29Z`.

## Publicação e workspace

### A entrevista publicada não aceita transcrição nova

A máquina `ENTREVISTA` tem um só evento a partir de `publicada`: `alterar_resposta`, que volta a entrevista a `em_questionamento`. O evento `carregar_transcricao` não parte de `publicada`.

- **Origem:** `src/estudio/domain/states.py` (`ENTREVISTA`).

### O push do workspace para o Azure Repos não está montado

`Workspace.push` só envia quando o workspace tem um remote `origin`. Nada no Estúdio cria o remote nem a credencial. O `git` roda sem a configuração global, sem a do sistema e sem prompt de credencial. Por isso, um helper de credencial configurado só no `~/.gitconfig` não vale.

O push só acontece no fim de `Estudio.publicar`, depois do commit. Se ele falha, a tela mostra 409 "Conflito no repositório do projeto", embora o rastreador, a wiki e o commit já estejam feitos. A entrevista já está em `publicada`, então a tela não oferece nova tentativa.

- **Origem:** `src/estudio/store/workspace.py` (`push` e `_git`) e `src/estudio/servicos.py` (`publicar`).

### A trava do workspace vale só dentro de um processo

A revisão da arquitetura achou este item. `Workspace.exclusivo` devolve um `threading.RLock` guardado num dicionário em memória. Dois processos sobre a mesma pasta `ESTUDIO_DADOS`, como dois workers do uvicorn ou duas instâncias no App Service, não veem a trava um do outro. Eles podem alocar o mesmo id e gravar um por cima do outro.

- **Origem:** `src/estudio/store/workspace.py` (`_trava` e `exclusivo`).

## LLM, login e conectores

### Só o provedor claude_code rodou contra um modelo real

O `claude_code`, com o `claude-opus-5-5`, rodou a análise, o início do questionamento, duas rodadas de resposta e uma avaliação de impacto sobre a amostra `a-capital-giro-pj.txt`. Os prompts de `src/estudio/prompts/` passaram por esse modelo.

Os adaptadores `anthropic` e `openai_compat` só rodaram nos testes, contra `httpx.MockTransport`. Nenhuma chamada real passou pela API da Anthropic, pelo Claude no Microsoft Foundry, pelo Azure OpenAI, pela OpenAI nem pelo Ollama. No primeiro uso de cada serviço, confira a URL base, o cabeçalho de autenticação e a saída estruturada.

- **Origem:** `src/estudio/llm/anthropic.py`, `src/estudio/llm/openai_compat.py` e `tests/core/test_llm.py`. As rodadas reais estão em `.audit/rodada2-backend.tsv`, linha `fluxo-real` de `2026-11-29T23:31:43Z`, e em `.audit/arvore-decisao.tsv`, linha `rodada-real` de `2026-11-30T00:15:09Z`.

### O adaptador Anthropic não usa streaming

`AnthropicLLM.gerar_json` faz um POST sem `stream` e espera a resposta inteira. O timeout padrão é 600 s, e `max_tokens` é 16000. A conexão fica sem tráfego até o fim da geração. Um proxy no caminho com timeout menor que a geração pode cortar a chamada.

- **Origem:** `src/estudio/llm/anthropic.py`.

### O login pelo Entra ID só passou por um provedor simulado

Os testes do login usam um IdP falso, com `httpx.MockTransport` no discovery, no JWKS e no token endpoint. Nenhum login real passou por um tenant. A lista do que conferir no primeiro uso está em [O que não foi verificado contra um Entra real](entra-id.md#o-que-não-foi-verificado-contra-um-entra-real).

- **Origem:** `src/estudio/web/oidc.py` e `tests/web/test_entra.py`.

### Os conectores reais nunca falaram com um serviço real

Os testes dos conectores usam `httpx.MockTransport`. Nenhum conector chamou Jira, Confluence, Azure DevOps ou Databricks de verdade. A lista do que conferir no primeiro uso está em [Conectores externos](conectores.md), na seção **O que não foi verificado contra serviço real**.

- **Origem:** `src/estudio/connectors/` e `decisions.tsv`, linha de `2026-11-29T20:03:01Z`.

## Telas e verificação visual

### Fora da tela, os rótulos do Mermaid não têm fundo opaco

Na tela, `diagrama.js` põe um fundo opaco atrás de cada rótulo, e a explicação ocupa a largura toda, abaixo do visor. Os commits `e6b83bf` e `81bf4b9` fizeram essas duas correções. A bateria visual mede os diagramas nesse visor.

No GitHub e na wiki, o fundo opaco não existe. O diagrama de sequência conta só com o halo branco de 4 px da diretiva `%%{init}%%`. A medição do halo deixou 16 px de linha visível dentro dos rótulos, contra 68 px sem ele. O workflow não tem halo, e a transição pode passar por cima do rótulo. A bateria visual não mede esse caso.

- **Origem:** `src/estudio/web/static/js/diagrama.js` e `src/estudio/diagrams/mermaid.py`. Registro em `decisions.tsv`, linhas de `2026-11-29T20:23:12Z`, `2026-11-29T21:23:29Z` e `2026-11-29T21:45:32Z`, e em `.audit/web.tsv`, linha `diagramas` de `2026-11-29T20:42:03Z`.

### A verificação visual depende do Microsoft Edge

A bateria de diagramas e os testes de tela abrem o Edge da máquina pelo Playwright. Sem o Edge, `uv run pytest -m visual` marca como `skipped` todo teste que desenha, e o resultado não mostra falha. `uv run pytest -q` nem coleta esses testes. Numa máquina sem o Edge, uma suíte verde não prova nada sobre os diagramas nem sobre as telas. `scripts/verificar_visual.py` sai com 2 sem o Edge, e `scripts/verificar_telas.py` para com a exceção `EdgeAusente`.

- **Origem:** `tests/visual/bateria.py` e `tests/web/telas.py` (`EdgeAusente`) e `pyproject.toml` (`addopts`).

## Visão colaborativa

### Comentários e dúvidas existem só como proposta

O [ADR 0001](adr/0001-visao-colaborativa.md) propõe que desenvolvedores, PO, PM e entrevistados comentem os artefatos e marquem dúvidas, com os comentários guardados no workspace Git. Nada disso está no código. O código entrega só as URLs estáveis e as âncoras que o ADR pede às telas. Os papéis `colaborador` e `entrevistado`, o modelo `Comentario`, a máquina `DUVIDA` e o evento `incluir_pergunta` não existem.

- **Origem:** `docs/adr/0001-visao-colaborativa.md`, `src/estudio/domain/models.py` (`Papel`) e `src/estudio/domain/states.py`.

## Processo

### A revisão no-comments cobriu só parte do código

O registro mostra a revisão `no-comments` em dois lugares: nos conectores e na frente entrevista do redesenho. Nenhuma linha registra essa revisão no resto da camada web nem no backend da rodada 2, que trouxe o LLM real, a configuração salva, a auditoria e o custo. A auditoria da trilha, com a revisão por outro modelo, rodou no fim da rodada 2.

- **Origem:** `.audit/conectores.tsv`, linha `revisao` de `2026-11-29T19:58:47Z`, `.audit/redesenho.tsv`, linha `no-comments` de `2026-11-30T01:41:12Z`, `.audit/web.tsv`, linha `revisao` de `2026-11-29T21:08:51Z`, e `decisions.tsv`, linhas `auditoria` de `2026-11-30T02:41:51Z`.

### 16 arquivos não seguem o ruff format

`uv run ruff format --check .` acusa 16 arquivos. O registro anotou 13, anteriores à camada web. `uv run ruff check .` passa.

- **Origem:** `.audit/web.tsv`, linha `entrega` de `2026-11-29T21:21:01Z`.
