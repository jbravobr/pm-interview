# Lacunas abertas

Esta lista reúne o que falta no Estúdio de Requisitos e os riscos que o código aceita hoje. Cada item traz o contexto e a origem. A origem é o arquivo de código onde a lacuna está e, quando existe, a linha do registro de decisões que a anotou. As linhas do registro aparecem pelo carimbo da coluna `ts`. O desenho do sistema está em [Arquitetura do Estúdio de Requisitos](ARCHITECTURE.md).

A revisão da arquitetura acrescentou dois itens achados no código. O texto de cada um diz isso. A revisão de 2026-12-03 trouxe para cá as pendências abertas das fases F4 a F7 da branch `feat/entrevista-por-chat`. A revisão de 2026-12-17 conferiu a lista contra o código da branch `feat/plano-melhoria-f0-f1`. Ela tirou um item que o código resolveu. Os três itens achados na mesma revisão, o envio do aceite das verdades ao remoto, o botão de encerrar a conversa de fundação e dois textos de tela sobre a transcrição do chat, foram resolvidos no mesmo dia. A F6a acrescentou o último item da seção **Questionamento e análise**. A revisão de 2026-12-19 conferiu a lista contra o app sem papéis, sem confirmação em separado e sem aceite por outra pessoa. Ela tirou a seção **Separação de funções**, reescreveu os itens que citavam essas regras e acrescentou o item do login `sistema`.

## Custo do LLM

### O provedor real tem custo e não tem teto

O Estúdio recusa criar projeto até alguém escolher o provedor, na tela **Configurações › Modelo de linguagem** ou em `ESTUDIO_LLM_PROVEDOR`. A recusa vale só para criar projeto. Sem escolha, `provedor_padrao` ainda indica o `claude_code`, se o executável `claude` está no `PATH`, e o `fake`, se não está. Um projeto que já existe roda as tarefas com esse provedor, e o Claude Code gera custo sem que ninguém o tenha escolhido.

Escolhido o `claude_code`, cada chamada roda `claude -p` com a conta logada no Claude Code e tem custo. O Estúdio presume o Claude Code instalado e logado e não confere a conta. Ele não limita o gasto por chamada, por entrevista nem por mês. A falta de teto é decisão do usuário. As telas **Custo** mostram o gasto depois de cada chamada. O [README](../README.md#custo-com-o-llm-real) traz o custo medido numa entrevista de exemplo.

A interface avisa, mas não bloqueia. Um selo no menu lateral mostra o LLM em execução e marca "pago". Os avisos aparecem antes da análise, no encerramento da conversa por chat, no envio das respostas e na conclusão da entrevista. Iniciar o questionamento, o início da conversa por chat, cada fala do chat, o pedido de diagrama da conversa, avaliar o impacto de uma alteração, confirmar a alteração e **Propor as verdades** também chamam o LLM e não mostram aviso de custo. Só **Propor as verdades** mostra o tempo esperado, "cerca de 1 minuto com o modelo real". Na rodada A9, cada diagrama da conversa custou cerca de US$ 0,13. O `openai_compat` conta sempre como pago, porque a tela não sabe se ele aponta para um Ollama local.

- **Origem:** `src/estudio/llm/fabrica.py` (`provedor_padrao`), `src/estudio/config/store.py` (`llm_escolhido`), `src/estudio/servicos.py` (`criar_projeto`), `src/estudio/web/apresentacao.py` (`PROVEDORES_LLM`) e `decisions.tsv`, linha `auditoria` de `2026-11-30T02:41:51Z`.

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

### Uma pergunta de fato reaberta e resolvida pela fonte deixa rastro velho

Quando uma alteração reabre uma pergunta de fato e a fonte a resolve na confirmação, um requisito aprovado continua citando a decisão que deixou de valer. Uma pergunta que depende dela fica suspensa, sem caminho para voltar a valer.

- **Origem:** `src/estudio/servicos.py` (`confirmar_alteracao` e a resolução de fatos) e `decisions.tsv`, linha `F5-revisao` de `2026-12-01T14:16:01Z`.

### O serviço aceita resposta a pergunta fora da rodada atual

`responder_perguntas` confere se cada pergunta está na fronteira, não na rodada atual. Pela tela isso não acontece, porque a rodada só lista as perguntas dela. Uma chamada direta ao `POST` em `.../questionamento/responder` responde a uma pergunta que entrou na fronteira depois que a rodada abriu.

- **Origem:** `src/estudio/servicos.py` (`responder_perguntas`) e `decisions.tsv`, linha `F5-revisao` de `2026-12-01T14:16:01Z`.

### O time técnico não responde às lacunas técnicas dentro do Estúdio

A análise separa as perguntas de natureza `tecnica` e as entrega como lacunas ao time técnico, na seção **Lacunas técnicas** do `AGENTS.md` e no cartão de mesmo nome da tela **Questionamento**. A decisão do MVP é que o time técnico trabalha fora do Estúdio. O Estúdio não tem entrevista técnica nem papéis, e o técnico leva o `AGENTS.md` e as lacunas para o próprio ciclo com um modelo de linguagem.

O custo dessa decisão é que o Estúdio não recebe a resposta. Depois que o questionamento começa, nenhum caso de uso responde, fecha ou descarta uma lacuna. Ela continua `aberta` no cartão e no `AGENTS.md`, mesmo depois que o time técnico a resolve por fora, e o Estúdio não guarda a resposta do time. Quem lê o `AGENTS.md` não distingue a lacuna resolvida da pendente. Uma entrevista técnica fecharia a lacuna dentro do Estúdio. Ela não está no MVP e não tem escopo definido.

Na gravação do vídeo, em 2026-12-19, o `perguntas.md` na versão 1.5.0 rodou com o `claude-opus-5-5` e gerou 21 lacunas técnicas em 48 perguntas, em duas análises. Ninguém conferiu se a separação entre o detalhe técnico e a pergunta de negócio está certa.

- **Origem:** `src/estudio/pipeline/questionamento.py` (`da_area` e `trava`), `src/estudio/store/workspace.py` (`_agents_md`), `src/estudio/domain/models.py` (`NaturezaPergunta`) e `decisions.tsv`, linha `F6` de `2026-12-18T01:07:36Z`.

## Conclusão, publicação e workspace

### A entrevista concluída só muda por um ciclo, e a tela só abre ciclo por chat

A máquina `ENTREVISTA` não tem `carregar_transcricao` a partir de `aceita`. Para mudar o que foi concluído, você abre um novo ciclo, ou altera uma resposta, que volta a entrevista a `em_questionamento`. O estado `aceita` é o que a tela chama de **Concluída**. Na tela, o novo ciclo começa sempre como entrevista por chat, também na entrevista de fundação. `Estudio.criar_entrevista` aceita `ciclo_de`, mas nenhuma rota passa esse campo a ele. A rota do ciclo passa o campo a `iniciar_conversa` e a `criar_fundacao`.

Uma transcrição só chega a um ciclo por um caminho indireto. Quando alguém descarta a conversa do ciclo, ou quando ela expira, o ciclo volta a `criada` e aceita transcrição carregada. Esse ciclo continua sendo o ciclo seguinte da entrevista concluída. Como cada entrevista tem um ciclo seguinte só, a concluída não abre outro ciclo, e nenhuma tela desfaz a ligação.

- **Origem:** `src/estudio/domain/states.py` (`ENTREVISTA`), `src/estudio/servicos.py` (`criar_entrevista`, `_anterior_do_ciclo` e `ciclo_seguinte`) e `src/estudio/web/rotas/conversas.py` (`ciclo`).

### O envio ao remoto nunca falou com um provedor real

A tela **Repositório Git** configura Azure Repos, GitHub, GitLab ou um servidor genérico, e a conclusão da entrevista e a publicação enviam o repositório ao remoto. Os testes do envio usam repositórios locais. O registro de decisões não tem envio a um provedor real. O Estúdio não cria o repositório no provedor: ele precisa existir antes do primeiro envio. No primeiro uso, confira a credencial, o cabeçalho de autenticação de cada provedor e o envio da tag.

- **Origem:** `src/estudio/store/workspace.py` (`push`), `src/estudio/config/repositorio.py` e `tests/core/test_aceite.py`.

### A impressão digital do desfecho inclui os requisitos rejeitados

`impressao` calcula o hash de cada requisito do desfecho e também de cada rejeitado. A tela de conclusão compara essa impressão com a gravada na última conclusão da entrevista e lista a diferença em **O que mudou desde a última conclusão**. Uma mudança num requisito rejeitado conta, então, como mudança do desfecho.

- **Origem:** `src/estudio/pipeline/desfecho.py` (`impressao`) e `decisions.tsv`, linha `fechamento` de `2026-12-01T03:37:41Z`.

### A trava do workspace vale só dentro de um processo

A revisão da arquitetura achou este item. `Workspace.exclusivo` devolve um `threading.RLock` guardado num dicionário em memória. Dois processos sobre a mesma pasta `ESTUDIO_DADOS`, como dois workers do uvicorn ou duas instâncias no App Service, não veem a trava um do outro. Eles podem alocar o mesmo id e gravar um por cima do outro.

- **Origem:** `src/estudio/store/workspace.py` (`_trava` e `exclusivo`).

## Entrevista por chat

### A tela da conversa relê a auditoria a cada 2 segundos

Enquanto espera a resposta do entrevistador, `conversa.js` consulta o estado a cada 2 segundos. Cada leitura da conversa confere o sha256 dos turnos contra o log de auditoria do projeto, e por isso lê o log. O custo dessa leitura num log grande não foi medido.

- **Origem:** `src/estudio/web/static/js/conversa.js`, `src/estudio/store/conversas.py` e `decisions.tsv`, linha `F6` de `2026-12-02T02:48:41Z`.

### O serviço aceita mudar a conversa sem a versão

A tela manda a versão da conversa em cada fala, encerramento e descarte, para que uma aba velha não grave numa conversa nova. Os métodos de `Estudio` aceitam `versao=None` e, nesse caso, não conferem a versão.

- **Origem:** `src/estudio/servicos.py` (`falar`, `encerrar_conversa` e `descartar_conversa`) e `decisions.tsv`, linha `F6-revisao` de `2026-12-02T04:25:47Z`.

## LLM, login e conectores

### Só o provedor claude_code rodou contra um modelo real

O `claude_code`, com o `claude-opus-5-5`, rodou a análise, o início do questionamento, duas rodadas de resposta e uma avaliação de impacto sobre a amostra `a-capital-giro-pj.txt`. Em 2026-12-03, a rodada A9 da F7 rodou os prompts novos: `enquadrar`, `entrevistar`, `ilustrar`, `sugerir_rnf`, `materializar_rnf` e as quatro tarefas do aceite, em 60 chamadas e US$ 7,47. Cada prompt rodou poucas vezes, numa amostra só. A rodada A9 vem antes do checklist de temas, das rodadas com recomendação da `grilling`, das perguntas do entrevistador na transcrição do chat e da entrevista de fundação. Os prompts `entrevistar`, `perguntas` e `requisitos` mudaram depois dela. As tarefas `entrevistar_fundacao` e `verdades` não aparecem em nenhuma rodada com modelo real no registro de decisões.

O chat de hoje rodou uma vez, em 2026-12-19, na gravação do vídeo: 67 chamadas e US$ 16,07. O `entrevistar` na versão 2.0.0 citou as verdades, usou a skill do projeto, buscou nas fontes e apontou regras que não batiam entre uma verdade e uma página. O `enquadrar` na versão 1.2.0 propôs os temas da necessidade. Foi um caso só, e as respostas vieram de outro modelo, não de uma pessoa. Três pontos ficam sem medida:

- As buscas nas fontes só rodaram contra fontes simuladas.
- Nenhuma fala pediu algo contrário a uma verdade. O entrevistador confrontou documentos e respostas entre si, mas esse caso não apareceu.
- No novo ciclo, a análise trouxe perguntas e diagramas, mas nenhum requisito revisado. O ciclo não chegou à conclusão.

Os adaptadores `anthropic` e `openai_compat` só rodaram nos testes, contra `httpx.MockTransport`. Nenhuma chamada real passou pela API da Anthropic, pelo Claude no Microsoft Foundry, pelo Azure OpenAI, pela OpenAI nem pelo Ollama.

O `openai_compat` aceita dois modos de autenticação: `bearer`, com chave de API, e `basic`, com usuário e senha do gateway no cabeçalho `Authorization: Basic`. Nenhum dos dois modos falou com um gateway real. No primeiro uso de cada serviço, confira a URL base, o cabeçalho de autenticação e a saída estruturada.

- **Origem:** `src/estudio/llm/anthropic.py`, `src/estudio/llm/openai_compat.py`, `src/estudio/llm/_http.py` (`cabecalho_auth`) e `tests/core/test_llm.py`. As rodadas reais estão em `.audit/rodada2-backend.tsv`, linha `fluxo-real` de `2026-11-29T23:31:43Z`, em `.audit/arvore-decisao.tsv`, linha `rodada-real` de `2026-11-30T00:15:09Z`, e em `decisions.tsv`, linha `F7-A9` de `2026-12-03T01:05:15Z`.

### As estimativas de tempo das telas estão abaixo do medido

As telas estimam cerca de 5 minutos para a análise, de 1 a 4 minutos para uma rodada de respostas e cerca de 2 minutos para a conclusão. Na gravação do vídeo, em 2026-12-19, a análise levou 6 min 52 s, a rodada com 8 respostas levou 9 min 32 s e a conclusão levou 5 min 19 s. A tarefa roda em segundo plano e termina do mesmo jeito. Mudar os textos pede capturar de novo as imagens do manual.

- **Origem:** `src/estudio/web/apresentacao.py`, `src/estudio/web/templates/tarefa.html`, `aceitar.html`, `alterar.html` e `questionamento.html`.

### O prazo do claude_code pode deixar um processo filho vivo

O `git` roda com um prazo que, no fim, mata a árvore inteira de processos. O adaptador `claude_code` usa o `timeout` de `subprocess.run`, que mata só o processo direto. No prazo, um processo filho do `claude` pode ficar vivo.

- **Origem:** `src/estudio/llm/claude_code.py`, `src/estudio/store/processos.py` e `decisions.tsv`, linha `F4` de `2026-12-01T07:12:06Z`.

### O prazo do git no Linux não rodou

`rodar_com_prazo` mata a árvore de processos por um Job Object no Windows e por um grupo de processos no POSIX. Os testes rodaram só no Windows, e o ramo POSIX nunca rodou. O App Service e o Container Apps rodam Linux.

- **Origem:** `src/estudio/store/processos.py` e `decisions.tsv`, linha `F4` de `2026-12-01T07:12:06Z`.

### O adaptador Anthropic não usa streaming

`AnthropicLLM.gerar_json` faz um POST sem `stream` e espera a resposta inteira. O timeout padrão é 600 s, e `max_tokens` é 16000. A conexão fica sem tráfego até o fim da geração. Um proxy no caminho com timeout menor que a geração pode cortar a chamada.

- **Origem:** `src/estudio/llm/anthropic.py`.

### O login `sistema` não é reservado

`SISTEMA` é o usuário interno que resolve fatos e expira conversas. No login de desenvolvimento, nada impede uma pessoa com o login `sistema` em `ESTUDIO_USUARIOS_DEV`. Os eventos dela se confundiriam, na auditoria e na autoria dos commits, com os do Estúdio. No Entra ID, o login sempre leva o sufixo do `oid`, e o caso não ocorre.

- **Origem:** `src/estudio/servicos.py` (`SISTEMA`) e `src/estudio/web/config.py` (`usuarios_dev`).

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

### A tela de concluir é longa

A tela de conclusão, em `/aceitar`, mostra o desfecho inteiro antes do botão **Concluir entrevista**. Numa entrevista com muitos requisitos, a pessoa rola muito até a ação.

- **Origem:** `src/estudio/web/templates/aceitar.html` e `decisions.tsv`, linha `fechamento` de `2026-12-01T03:37:41Z`. A tela **Confirmar** da linha de origem não existe mais.

### A tela Publicação rola na horizontal a 1024 px

`scripts/verificar_telas.py` mede 10 px de rolagem horizontal na aba **Publicação** a 1024 px. A falha já existia antes da F7.

- **Origem:** `src/estudio/web/templates/publicar.html` e `decisions.tsv`, linha `F7` de `2026-12-02T13:38:24Z`.

## Visão colaborativa

### Comentários e dúvidas existem só como proposta

O [ADR 0001](adr/0001-visao-colaborativa.md) propõe que desenvolvedores, PO, PM e entrevistados comentem os artefatos e marquem dúvidas, com os comentários guardados no workspace Git. Nada disso está no código. A revisão de 2026-12-19 do ADR registra que o Estúdio não tem mais papéis nem regra de participação. Por isso, os papéis `colaborador` e `entrevistado` do ADR perdem o chão, e quem comenta de fora precisaria de outro desenho de acesso. O código entrega só as URLs estáveis e as âncoras que o ADR pede às telas. O modelo `Comentario`, a máquina `DUVIDA` e o evento `incluir_pergunta` não existem.

- **Origem:** `docs/adr/0001-visao-colaborativa.md`, `src/estudio/domain/models.py` e `src/estudio/domain/states.py`.

## Processo

### A revisão no-comments cobriu só parte do código

O registro mostra a revisão `no-comments` em dois lugares: nos conectores e na frente entrevista do redesenho. Nenhuma linha registra essa revisão no resto da camada web nem no backend da rodada 2, que trouxe o LLM real, a configuração salva, a auditoria e o custo. A auditoria da trilha, com a revisão por outro modelo, rodou no fim da rodada 2.

- **Origem:** `.audit/conectores.tsv`, linha `revisao` de `2026-11-29T19:58:47Z`, `.audit/redesenho.tsv`, linha `no-comments` de `2026-11-30T01:41:12Z`, `.audit/web.tsv`, linha `revisao` de `2026-11-29T21:08:51Z`, e `decisions.tsv`, linhas `auditoria` de `2026-11-30T02:41:51Z`.

### 19 arquivos não seguem o ruff format

Em 2026-12-17, `uv run ruff format --check .` acusa 19 arquivos: 11 em `src/estudio/` e 8 em `tests/`. Em 2026-12-03, eram 17. O registro anotou 13, anteriores à camada web. `uv run ruff check .` passa.

- **Origem:** `.audit/web.tsv`, linha `entrega` de `2026-11-29T21:21:01Z`.
