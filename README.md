# Estúdio de Requisitos

O Estúdio de Requisitos transforma transcrições de entrevistas com áreas de negócio do banco em três tipos de artefato:

- **Requisitos:** funcionais, não funcionais e regras de negócio, com critérios de aceite em Gherkin.
- **Diagramas:** processo em BPMN, sequência, workflow de estados e jornada do cliente.
- **Decisões:** cada resposta da área a uma pergunta do Estúdio vira um registro no formato ADR.

Todo requisito cita o trecho da transcrição que o sustenta ou a decisão que o mudou. Cada projeto é um repositório Git, que Claude Code e outros agentes leem depois.

Este repositório é o sandbox. Ele roda na sua máquina, sem Azure, com conectores fake por padrão. O LLM padrão é o Claude Code da máquina, se o executável `claude` existe, e o LLM fake, se não existe. O Claude Code tem custo. Leia [Rodar localmente](#rodar-localmente) antes de subir o servidor.

## O que o Estúdio faz

Estas são as capacidades que o código desta branch entrega:

- **Análise.** O LLM lê as transcrições redigidas e gera requisitos, diagramas, perguntas e termos de glossário. O Estúdio confere cada trecho citado contra a transcrição e descarta o requisito que fica sem fonte.
- **Questionamento por rodadas.** As perguntas formam uma árvore de dependências. Cada rodada traz as perguntas abertas cujas dependências já têm resposta, cada uma com uma recomendação. Uma pergunta de fato passa antes pelas fontes configuradas. Cada resposta vira uma decisão `DEC-NNNN` e uma nova versão dos itens que ela afeta.
- **Árvore de decisão.** A aba mostra cada pergunta abaixo da pergunta de que depende, com o histórico de respostas. Para alterar uma resposta, o Estúdio mostra antes a prévia do impacto: as perguntas que reabrem, as que mantêm a resposta, as que ficam suspensas e as novas. Nada é gravado antes da confirmação.
- **Rascunho e retomada.** A tela do questionamento salva o que a pessoa marca ou escreve antes do envio. O painel lista as entrevistas em questionamento para continuar, primeiro as que têm um rascunho seu.
- **Auditoria.** Cada operação vira um commit no repositório do projeto, com a pessoa como autora, e um evento num log encadeado por hash. As telas filtram os eventos e exportam CSV.
- **Custo por entrevista.** Cada chamada ao LLM guarda os tokens e o custo. As telas somam o custo por tarefa, por modelo, por entrevista, por projeto e por mês. Um selo no menu lateral diz quando o LLM em execução gera custo.
- **Configurações plug'n'play.** O `admin` troca o LLM, as fontes de fatos, o rastreador e a wiki na tela **Configurações**, sem reiniciar o servidor. Os segredos ficam cifrados.
- **Tarefas em segundo plano.** A análise, as rodadas, a alteração de resposta e a publicação rodam fora da requisição, com barra de progresso, cancelamento e aviso de término.
- **Login pelo Entra ID.** `ESTUDIO_AUTH=entra` troca o login de desenvolvimento pelo Microsoft Entra ID, com os papéis vindos de app roles ou de grupos.
- **Publicação.** O aprovador envia os requisitos aprovados ao rastreador e à wiki.
- **Verificação visual.** Dois scripts abrem o Microsoft Edge e medem os diagramas e as telas como a pessoa os vê.

## Rodar localmente

Você precisa de:

- Python 3.11 ou mais novo.
- [uv](https://docs.astral.sh/uv/).
- `git` no `PATH`. O Estúdio chama o `git` a cada gravação.
- O [Claude Code](https://code.claude.com/docs/en/headless) instalado e logado, se você quer o LLM real. Sem ele, o Estúdio usa o LLM fake.
- O Microsoft Edge, se você quer rodar a [verificação visual](#verificação-visual).

Rode cada comando na raiz do repositório. O Estúdio procura a pasta `data/` e o arquivo `.env` na pasta em que o processo começa.

1. Escolha o LLM.
	Se o executável `claude` está no `PATH`, o Estúdio usa o Claude Code com a conta logada. Cada chamada tem custo, e o Estúdio não tem teto de gasto. A seção [Custo com o LLM real](#custo-com-o-llm-real) traz o custo medido. Para rodar sem custo e sem rede, ponha esta linha no arquivo `.env`:

	```
	ESTUDIO_LLM_PROVEDOR=fake
	```

	Com ela, o Estúdio usa o LLM fake, que devolve sempre a mesma saída para a mesma entrada. A variável vence o provedor salvo na tela **Configurações**, e a tela não a troca.
2. Instale as dependências:

	```
	uv sync
	```

3. Suba o servidor:

	```
	uv run estudio
	```

	No modo dev, o log mostra `ESTUDIO_SECRET_KEY ausente: chave de sessão aleatória; as sessões caem ao reiniciar`. O aviso é esperado. Depois de reiniciar o servidor, você entra de novo.
4. Abra <http://127.0.0.1:8000> e entre com um dos [usuários de desenvolvimento](#usuários-de-desenvolvimento-e-papéis).

### Custo com o LLM real

O custo abaixo foi medido em novembro de 2026, com o provedor `claude_code` e o modelo `claude-opus-5-5`. A entrevista teve uma transcrição, `samples/transcricoes/a-capital-giro-pj.txt`. Os valores são os que o Claude Code informou em `total_cost_usd`, somados pelo Estúdio.

| Etapa | Tempo | Custo |
| --- | --- | --- |
| Análise e início do questionamento | 311 s | US$ 1,42 |
| Respostas da rodada 1 | 278 s | US$ 1,27 |
| Respostas da rodada 2 | 46 s | US$ 0,20 |
| Avaliação do impacto de uma resposta alterada | 5 s | US$ 0,07 |
| Confirmação da alteração | 44 s | US$ 0,20 |
| Total, em 22 chamadas ao modelo | 684 s | US$ 3,16 |

O custo cresce com o tamanho das transcrições e com o número de perguntas. Para acompanhar o gasto, abra a tela **Custo** do projeto ou da entrevista. O painel mostra o custo do mês.

A interface avisa, mas não bloqueia. No pé do menu lateral, ao lado de **Sandbox**, um selo mostra o LLM em execução, como "Claude Code · pago". Com o LLM fake, o selo diz **Demonstração offline**, e nenhum aviso aparece. Na entrevista, o passo **Analisar transcrições** mostra quanto uma análise custa em média com esse provedor, pela auditoria de todos os projetos. Sem histórico, o aviso diz que ainda não há análise com o provedor. Na tela **Questionamento**, o envio das respostas mostra quanto a entrevista custou até agora. Iniciar o questionamento e alterar uma resposta também chamam o LLM, sem aviso.

### Testes e lint

Para rodar os testes e o lint:

```
uv run pytest -q
uv run ruff check .
```

Os testes ficam em `tests/auditoria`, `tests/config`, `tests/connectors`, `tests/core`, `tests/diagrams`, `tests/visual` e `tests/web`. Para rodar só os testes da interface, use `uv run pytest -q tests/web`.

## Documentação

Estas páginas cobrem o que este README não cobre:

- [Arquitetura do Estúdio](docs/ARCHITECTURE.md): como o código se organiza e por quê. Cobre o fluxo, os formatos de dados, o workspace, as tarefas em segundo plano, a configuração, a camada web, a segurança e o mapeamento para o Azure.
- [Lacunas abertas](docs/ROADMAP.md): o que falta e os riscos que o código aceita hoje.
- [Conectores externos](docs/conectores.md): configuração e operação de Jira, Confluence, Azure DevOps e Databricks.
- [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md): registro do aplicativo, papéis, variáveis e diagnóstico.
- [Criar um perfil de domínio](docs/dominios.md): o arquivo que troca persona, normas e exemplos dos prompts, e a variável `ESTUDIO_DOMINIO`.
- [ADR 0001: comentários e dúvidas ficam no workspace Git](docs/adr/0001-visao-colaborativa.md): a proposta da visão colaborativa, ainda sem código.
- [Mapa de SHAs](docs/auditoria/mapa-sha.tsv): o histórico foi reescrito em 2026-11-30 para trocar o e-mail do autor. As trilhas de decisão anteriores a essa data citam SHAs antigos. Procure o prefixo na primeira coluna para achar o commit atual.

Para aprender o uso pela interface, com as telas, comece por estes dois materiais:

- [Manual do Estúdio de Requisitos](docs/manual/MANUAL.md): um tutorial do login à publicação, guias de tarefa e a referência de papéis, estados e telas.
- [Vídeo do tour](docs/video/estudio-de-requisitos-tour.mp4): o mesmo percurso em 16 minutos, com narração. A [página do vídeo](docs/video/README.md) traz os capítulos, a legenda e como regravar.

As imagens do manual e o vídeo ficam no Git LFS. Se um deles abrir como texto, rode `git lfs pull`.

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

Fora do modo dev, o login é pelo Microsoft Entra ID, e os papéis vêm dos app roles ou dos grupos da pessoa. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) explica o registro do aplicativo e o mapeamento dos papéis.

Todo usuário logado vê todas as telas dos projetos. Só o papel `admin` vê **Configurações** e a auditoria global. As ações dependem do papel. As máquinas de estado `ENTREVISTA` e `REQUISITO` em `src/estudio/domain/states.py` e as constantes `CRIAR` e `RESPONDER` em `src/estudio/servicos.py` definem as permissões:

| Papel | Na entrevista | No requisito |
| --- | --- | --- |
| `analista` | Cria projeto e entrevista. Carrega transcrições, analisa e inicia o questionamento. Responde perguntas e altera uma resposta registrada. Confirma o entendimento e reabre o questionamento. | Envia o rascunho para revisão. Devolve o requisito em revisão. Rejeita o rascunho. Reabre para revisão o requisito em revisão, validado, aprovado ou publicado. |
| `area_negocio` | Responde perguntas e altera uma resposta registrada. Confirma o entendimento e reabre o questionamento. | Valida o requisito em revisão. Devolve o requisito em revisão. Rejeita o rascunho e o requisito em revisão. Reabre para revisão o requisito em revisão, validado, aprovado ou publicado. |
| `aprovador` | Publica a entrevista com entendimento confirmado. | Aprova o requisito validado. Devolve o requisito validado. Rejeita o rascunho e o requisito em revisão. |
| `admin` | Faz tudo o que os outros papéis fazem. Vê e muda as **Configurações**. | Dispara qualquer transição. |

## Fluxo completo na interface

Neste roteiro, você leva uma entrevista da transcrição até a publicação, com as três transcrições de exemplo de `samples/transcricoes/`. O LLM fake e os conectores fake dispensam rede e chave de API.

Se o executável `claude` existe na máquina, o LLM padrão é o Claude Code, que chama o modelo real e tem custo. Para seguir o roteiro com o LLM fake, defina `ESTUDIO_LLM_PROVEDOR=fake` antes de subir o servidor.

Para trocar de usuário no meio do roteiro, clique em **Sair** no topo da página e entre com outro.

A análise, o início do questionamento, o envio de respostas, a alteração de resposta e a publicação rodam em segundo plano. O botão leva à página da tarefa, que mostra a barra de progresso e as etapas. No fim, a página mostra o resultado e o botão **Ver o resultado**. Você pode sair da página da tarefa. O selo no topo das outras telas mostra as suas tarefas em andamento, e uma notificação avisa quando cada uma termina. Outra pessoa logada abre a página da sua tarefa e vê o tipo, o título, o estado, as etapas e o projeto. O resultado, a falha e o link ficam só para você e para o `admin`.

1. Na tela **Entrar**, escolha **Ana Analista** e clique em **Entrar**.
2. No **Painel**, clique em **Novo projeto**, preencha o formulário e clique em **Criar projeto**.
	O Estúdio cria o repositório `data/workspaces/<id>/`. O id vem do nome: "Crédito PJ" vira `credito-pj`. O cabeçalho da visão geral do projeto mostra o id depois de "repositório".
3. Na visão geral, clique em **Nova entrevista** e preencha os campos.
	Em **Entrevistados**, escreva o nome de cada pessoa ouvida igual ao falante da transcrição. Cargo, área e contato são opcionais. O contato aceita só e-mail ou login corporativo.
4. Clique em **Criar entrevista**.
	A entrevista ganha o id `ENT-0001`.
5. Na tela da entrevista, em **Carregar transcrições**, escolha ou arraste os três arquivos de `samples/transcricoes/` e clique em **Carregar e redigir**.
	- O Estúdio aceita `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo. O limite é `LIMITE_BYTES` em `src/estudio/pipeline/ingest.py`. Um envio leva até `ESTUDIO_MAX_ARQUIVOS` arquivos.
	- Antes de gravar, o Estúdio troca CPF, CNPJ, e-mail, telefone, cartão, agência e conta por marcadores como `[CPF]`. CPF, CNPJ e cartão só saem quando o dígito verificador confere.
	- Só o texto redigido vai para o Git e para o LLM. O arquivo original vai para `data/raw/`, fora do Git.
	- O aviso lista `TRN-0001`, `TRN-0002` e `TRN-0003` e o total de dados pessoais removidos. A seção **Transcrições redigidas** mostra cada transcrição com os segmentos numerados.
6. Em **Próximos passos**, clique em **Analisar transcrições**.
	- A página da tarefa mostra uma etapa por tarefa do LLM, de **Requisitos** a **Glossário**, e a etapa **Gravar no repositório do projeto**.
	- O LLM gera requisitos, diagramas, perguntas e termos de glossário. Cada requisito cita trechos literais da transcrição.
	- O Estúdio confere cada trecho contra a transcrição redigida e remove o trecho que não aparece nela. Um requisito sem trecho conferido e sem decisão que o sustente é descartado.
	- No fim, a página mostra "Análise concluída", com o total de requisitos, diagramas e perguntas.
7. Clique em **Ver o resultado**.
	O **Relatório da análise** da entrevista resume os itens gerados e os descartados. Em **Relatório completo, como está no repositório**, cada descarte traz o motivo.
8. Em **Próximos passos**, clique em **Iniciar questionamento**.
	- Antes de abrir a rodada, o Estúdio procura a resposta de cada pergunta de fato nas fontes em uso. A resposta encontrada aparece na tela **Questionamento**, em **Fatos resolvidos pelas fontes**, com a evidência, e não chega à área.
	- Um fato sem resposta nas fontes vira pergunta de decisão, marcada com "fato não encontrado nas fontes".
	- No fim, a página da tarefa mostra "Rodada 1 aberta" e o número de perguntas.
9. Entre como **Bruno Negócio**, abra a entrevista e clique em **Abrir o questionamento**.
	A tela **Questionamento** mostra a rodada atual: todas as perguntas abertas cujas dependências já têm resposta. Cada pergunta traz uma recomendação.
10. Em cada pergunta, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**. Depois, clique em **Registrar respostas**.
	- O que você marca ou escreve fica salvo como rascunho antes do envio. Se você sair, o rascunho volta quando você abre a tela de novo.
	- Na tarefa, cada resposta vira uma decisão `DEC-NNNN` e gera uma nova versão dos requisitos e diagramas afetados.
	- Você pode responder parte da rodada. A rodada seguinte abre quando todas as perguntas da rodada atual têm resposta.
	- Para mandar a rodada a uma pessoa fora do Estúdio, clique em **Exportar questionário (Markdown)**. O Estúdio não importa o arquivo respondido. Registre as respostas recebidas nesta mesma tela.
11. Quando a tela **Questionamento** mostrar "Fronteira vazia", clique em **Confirmar entendimento compartilhado**, em **Portão de confirmação**.
	A entrevista passa a `entendimento_confirmado`. Só nesse estado ela pode ser publicada. Para voltar a perguntar, use **Reabrir questionamento** na tela da entrevista.
12. Leve um requisito até `aprovado`. Abra o requisito em **Requisitos** e use os botões de **Ações**, nesta ordem:
	1. Como Ana, clique em **Enviar para revisão**.
	2. Como Bruno, clique em **Validar**.
	3. Como Carla, clique em **Aprovar**.

	Os botões **Devolver para rascunho**, **Rejeitar** e **Reabrir para revisão** cobrem as outras transições de `REQUISITO`.
13. Aprove todos os requisitos que você quer publicar antes do próximo passo. A publicação leva só os requisitos aprovados naquele momento.
14. Como Carla, abra a entrevista e clique em **Publicar**. Confira o campo **Projeto no rastreador**, clique em **Publicar N requisito(s)** e confirme.
	- A publicação não pode ser cancelada depois de começar, porque o envio ao rastreador e à wiki não volta atrás.
	- O Estúdio envia ao rastreador e à wiki os requisitos aprovados que têm fonte nas transcrições da entrevista ou que alguma decisão dela alterou.
	- Cada requisito publicado passa a `publicado` e guarda os links no campo `publicacoes`. A entrevista passa a `publicada`.
	- Se o workspace tem um remote `origin`, o Estúdio faz push. Sem remote, o resultado da tarefa diz que o repositório ficou só local.
	- Com os conectores fake, os links começam com `memoria://`. Os itens publicados ficam só na memória do processo.

Para incluir outra transcrição depois da análise, carregue o arquivo antes de iniciar o questionamento e analise de novo. A nova análise substitui os requisitos em rascunho e os diagramas que vieram só desta entrevista. As perguntas abertas da análise anterior ficam descartadas.

Para mudar uma resposta já registrada, mesmo depois da publicação, entre como Ana ou Bruno e abra a aba **Árvore de decisão** da entrevista. Selecione a pergunta e clique em **Alterar esta resposta**. Escreva a nova resposta e o motivo e clique em **Avaliar impacto**. Quando a tarefa termina, clique em **Ver o resultado** para ver a prévia: as perguntas que reabrem, as que mantêm a resposta, as que ficam suspensas e as novas. Nada é gravado até você clicar em **Confirmar alteração**. A alteração volta a entrevista a `em_questionamento` e devolve a rascunho os requisitos validados, aprovados ou publicados ligados à resposta.

Enquanto uma tarefa roda num projeto, o Estúdio recusa outra tarefa e as outras gravações no mesmo projeto. A mensagem diz qual tarefa está rodando, quem a iniciou e a que horas. O rascunho das respostas espera a tarefa terminar e tenta de novo sozinho. Na página da tarefa, quem a iniciou e o `admin` podem clicar em **Cancelar**. O cancelamento vale na próxima etapa, e nada é gravado no repositório.

As outras telas do projeto ficam no menu lateral:

- **Requisitos** filtra por tipo, situação, segmento e produto.
- **Não funcionais** agrupa os requisitos não funcionais por categoria e marca os que não têm métrica.
- **Diagramas** desenha cada diagrama no navegador e baixa a fonte em **Baixar fonte**. Uma sequência longa sai em partes, e o menu baixa uma parte ou um `.zip` com todas.
- **Glossário e decisões** lista os termos e as decisões do projeto.
- **Auditoria** lista os eventos do projeto, com filtros por pessoa, ação, entrevista e período. O selo de integridade diz se a cadeia de hash do log confere. Ele acusa uma linha editada, mas não acusa as últimas linhas apagadas nem o arquivo reescrito por inteiro. Veja [Lacunas abertas](docs/ROADMAP.md#o-selo-de-integridade-da-auditoria-não-detecta-a-reescrita-do-arquivo). **Exportar CSV** baixa os eventos filtrados.
- **Custo** soma as chamadas ao LLM por tarefa, por modelo e por entrevista. O valor aparece em US$, e em R$ só com uma taxa de câmbio configurada. Quando o provedor não informa o custo, a tela marca o valor como estimativa.
- **Histórico** lista os commits do workspace e mostra o diff de cada arquivo.

A entrevista tem as abas **Questionamento**, **Árvore de decisão**, **Perguntas e respostas**, **Custo** e **Publicação**. **Perguntas e respostas** mostra cada resposta como o log de auditoria guardou: quem respondeu, quando e de onde veio.

Com o papel `admin`, o menu lateral mostra **Configurações**, com quatro abas: **Modelo de linguagem**, **Fontes e publicação**, **Preços e câmbio** e **Auditoria global**.

## Onde ficam os artefatos

A pasta de dados é `data/` por padrão. A variável `ESTUDIO_DADOS` muda esse caminho.

| Caminho | Conteúdo | Versionado |
| --- | --- | --- |
| `data/workspaces/<projeto>/` | Um repositório Git por projeto, com os artefatos da tabela abaixo. | Sim, no repositório do projeto. |
| `data/raw/<projeto>/<ENT>/<TRN>.<extensão>` | O arquivo original de cada transcrição, com os dados pessoais. | Não. |
| `data/tarefas/<id>.json` | O estado de cada tarefa em segundo plano: etapas, resultado ou falha. Ao subir, o Estúdio marca como falha a tarefa que um reinício interrompeu. | Não. |
| `data/rascunhos/<projeto>/<PRG>.json` | O rascunho salvo na saída da página que passou do limite de um commit forçado por pessoa e pergunta a cada 5 s. O texto já vem redigido. O próximo commit de rascunho o leva para a pergunta e apaga o arquivo. | Não. |
| `data/config/conexoes.json` | A configuração salva pela tela **Configurações**: LLM, conexões, destinos de publicação, preços e câmbio. Os segredos ficam cifrados. No modo dev, sem `ESTUDIO_CHAVE_CONFIG`, a chave da cifra fica em `data/config/.chave`, na mesma pasta. Quem lê a pasta decifra os segredos. | Não. |
| `data/auditoria/app.jsonl` | A auditoria global: entrada, saída, login recusado, mudança de configuração e teste de conexão. | Não. |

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
| `auditoria/eventos.jsonl` | Log de auditoria do projeto, só de acréscimo e encadeado por hash, com os eventos de cada operação e de cada chamada ao LLM. |

O `.md` de cada diagrama traz o título, a figura e a seção **Explicação**, com a mesma numeração da figura. Nos diagramas Mermaid, a figura é um bloco `mermaid`. Uma sequência longa tem um bloco por parte, cada um com o título **Parte k de n**, porque o GitHub e o Azure DevOps desenham um diagrama por bloco. No BPMN, a figura é um link para o `.bpmn`. Quando o verificador do diagrama encontra um problema, a página ganha a seção **Avisos do verificador**.

Para listar os arquivos de um projeto real:

```
git -C data/workspaces/<projeto> ls-files
```

A seção [Workspace versionado](docs/ARCHITECTURE.md#workspace-versionado-fonte-de-verdade-dos-artefatos) da arquitetura descreve a mesma estrutura. O código que grava cada arquivo está em `src/estudio/store/workspace.py`.

## Usar o workspace com Claude Code e outros agentes

Cada workspace traz dois arquivos para agentes:

- `AGENTS.md`: o Estúdio regenera este arquivo em todo commit. Ele explica como ler o repositório, lista as convenções para agentes e indexa entrevistas, requisitos, diagramas, perguntas abertas, perguntas suspensas e decisões. Não edite o arquivo à mão, porque a próxima operação o sobrescreve.
- `CLAUDE.md`: contém só a linha `@AGENTS.md`. O Claude Code lê o `CLAUDE.md` e importa o `AGENTS.md` por essa linha. Outros agentes que seguem a convenção `AGENTS.md` leem o arquivo direto.

Para abrir o Claude Code num projeto, entre no workspace e rode `claude`:

```
cd data/workspaces/credito-pj
claude
```

Troque `credito-pj` pelo id do projeto. Para ver o histórico de um artefato, rode `git log --follow -- requisitos/RF-0001.md` dentro do workspace.

O agente deve seguir as convenções do `AGENTS.md`. Entre elas, a mudança de status de um requisito passa só pelas transições de `estudio.domain.states`, e os marcadores como `[CPF]` ficam como estão.

Se um agente editar arquivos do workspace, faça commit das mudanças antes da próxima operação na interface. Cada operação roda `git add -A` e leva junto o que estiver sem commit, com a pessoa logada como autora. Se a operação falhar, o Estúdio roda `git reset --hard HEAD` e `git clean -fd`, e as mudanças sem commit se perdem.

Não faça commit enquanto uma tarefa de respostas, de alteração ou de publicação roda no projeto. Essas tarefas conferem o último commit antes de gravar. Se ele mudou, a tarefa falha com "O projeto mudou durante a tarefa" e não grava nada. Rode a operação de novo.

## Verificação visual

A verificação visual abre o Microsoft Edge e mede o que a pessoa vê: os diagramas desenhados e as telas da interface. Ela precisa do Edge instalado. O Playwright, das dependências de dev, usa o Edge da máquina e não baixa navegador.

Sem o Edge, o pytest marca como `skipped` cada teste que desenha, com o motivo, e não acusa falha. Numa máquina sem o Edge, uma execução verde não verificou nada no navegador.

A suíte normal pula a verificação visual. Na raiz do repositório, rode:

```
uv run pytest -m visual
```

O comando roda 95 testes, em cerca de 4 minutos:

- Os 86 casos da bateria de diagramas, 5 controles do detector e um teste de cobertura, em `tests/visual/`.
- Três testes de tela, em `tests/web/test_telas_navegador.py`. Eles abrem 21 telas principais em 1440 e 390 px, e a tela **Entrar** em 390 px. Cada tela precisa passar sem violação grave ou crítica do axe-core, sem rolagem horizontal e sem erro de console.

Para recontar os testes, rode `uv run pytest -m visual --collect-only -q`.

O axe-core 4.14.0 fica em `tests/web/vendor/axe-core/`, só para os testes. A bancada injeta o script na página pelo Playwright, e a aplicação nunca o serve.

### Diagramas

A bateria desenha cada diagrama no Edge, como a tela do Estúdio desenha, e mede se figuras, textos e setas se sobrepõem. Para rodar só a bateria, com o relatório por tipo, use o script:

```
uv run python scripts/verificar_visual.py
```

O script roda os mesmos 86 casos do pytest. `--tipo` limita a um tipo: `sequencia`, `workflow`, `jornada` ou `bpmn`. O script imprime, por tipo, o total, os aprovados, as falhas e o maior SVG. Nos BPMN, ele também diz se `verificar_layout` concorda com o navegador. Ele sai com 0 se tudo passa, com 1 se algum caso falha e com 2 sem o Edge.

As saídas ficam em `data/visual/`, fora do Git:

- `data/visual/<tipo>/<caso>.png`: a screenshot do visor de cada caso que falhou. A mensagem da falha cita o caminho. Com `--todas`, o script guarda a screenshot de todos os casos.
- `data/visual/relatorio.json`: o relatório completo do script, com as violações de cada caso.

O desenho da prova está em [Verificação visual, na arquitetura](docs/ARCHITECTURE.md#verificação-visual).

### Telas

Para percorrer a interface inteira e fotografar cada tela, rode:

```
uv run python scripts/verificar_telas.py
```

O script sobe o Estúdio numa pasta temporária, com o LLM fake e 0,25 s de latência por chamada. No Edge, ele percorre o fluxo do login à publicação, com rascunho, árvore de decisão e alteração de resposta. Depois, passa pela auditoria, pelo custo e pelas configurações. Por fim, fotografa cada tela visitada em 1440, 1024, 768 e 390 px. Algumas telas também saem no tema escuro, em 1440 px. A execução leva cerca de 3 minutos.

Em cada tela e largura, o script mede a rolagem horizontal e os erros de console, inclusive os de CSP. Em 1440 e 390 px, ele também roda o axe-core e conta as violações graves e críticas. Ele sai com 1 se alguma medição falha.

As opções são `--saida`, com a pasta das saídas, `--atraso`, com os segundos por chamada ao LLM fake, e `--larguras`, com a lista separada por vírgula. As saídas ficam em `data/telas/`, fora do Git:

- `data/telas/fluxo/<NN>-<tela>.png`: a screenshot de cada tela no momento do fluxo, em 1440 px.
- `data/telas/<tela>-<largura>.png`: a screenshot de cada tela em cada largura. No tema escuro, o nome termina em `-escuro`.
- `data/telas/medicao.json`: as telas visitadas, cada medição e o resumo.

## Variáveis de ambiente

O Estúdio lê a configuração destes lugares, do mais forte para o mais fraco:

1. As variáveis de ambiente.
2. O arquivo `.env` da pasta em que o processo começa. O `.env` está no `.gitignore`.
3. O arquivo `<dados>/config/conexoes.json`, que a tela **Configurações** grava. Ele vale só para o LLM, os conectores, os preços e a taxa de câmbio.

A web monta o LLM, as fontes, o rastreador e a wiki pelo `conexoes.json`, com as variáveis `ESTUDIO_*` por cima, campo a campo. Na tela **Configurações**, um campo que vem de variável fica só para leitura e mostra o nome dela. Sem `conexoes.json` e sem variável, valem os padrões das tabelas abaixo. Uma mudança na tela vale sem reiniciar o servidor. As tarefas que já rodam terminam com a configuração anterior.

### Web

As variáveis da interface estão em `ConfiguracaoWeb`, em `src/estudio/web/config.py`. Elas só vêm do ambiente e do `.env`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_MODO_DEV` | `true` | Modo de desenvolvimento. Com `false`, o cookie de sessão ganha `Secure`, as respostas ganham HSTS, a app exige `ESTUDIO_SECRET_KEY` e o login padrão passa a ser o Entra ID. |
| `ESTUDIO_AUTH` | vazio | Login: `dev` ou `entra`. Vazio usa `dev` no modo dev e `entra` fora dele. `dev` com `ESTUDIO_MODO_DEV=false` impede a app de subir. Nenhuma tela muda este valor. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) traz as variáveis `ESTUDIO_ENTRA_*`. |
| `ESTUDIO_SECRET_KEY` | vazio | Chave que assina o cookie de sessão. Fora do modo dev, é obrigatória e precisa de 32 caracteres ou mais. Vazia no modo dev, a app gera uma chave aleatória a cada início. |
| `ESTUDIO_USUARIOS_DEV` | `ana=analista,bruno=area_negocio,carla=aprovador,admin=admin` | Usuários do login de desenvolvimento, no formato `login=papel[+papel],...`. Só vale no login `dev`. |
| `ESTUDIO_DADOS` | `data` | Pasta que contém `workspaces/`, `raw/`, `tarefas/`, `rascunhos/`, `config/` e `auditoria/`. |
| `ESTUDIO_DOMINIO` | `bancario` | Perfil de domínio dos prompts: o nome de um arquivo de `src/estudio/prompts/dominios/`, sem o `.md`. Vale para todos os projetos da instalação. Um valor sem perfil ou um perfil inválido impede a app de subir. Nenhuma tela muda este valor. O guia [Criar um perfil de domínio](docs/dominios.md) mostra como escrever um perfil. |
| `ESTUDIO_HOST` | `127.0.0.1` | Endereço em que o servidor escuta. |
| `ESTUDIO_PORTA` | `8000` | Porta do servidor. |
| `ESTUDIO_CHAVE_RASTREADOR` | `REQ` | Valor inicial do campo **Projeto no rastreador** na tela **Publicar**. No Jira, é a chave do projeto. No Azure Boards, é o nome do projeto. |
| `ESTUDIO_MAX_ARQUIVOS` | `10` | Máximo de arquivos por envio. O corpo de cada requisição fica limitado a esse número vezes 5 MB, mais 1 MB. |
| `ESTUDIO_SESSAO_HORAS` | `8` | Validade da sessão, em horas. |

### Configuração salva

Estas variáveis acompanham o `conexoes.json`. Elas não estão em `ConfiguracaoWeb`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_CHAVE_CONFIG` | vazio | Chave Fernet que cifra os segredos do `conexoes.json`. Fora do modo dev, salvar ou ler um segredo exige esta variável. Vazia no modo dev, o Estúdio gera a chave em `<dados>/config/.chave`. O Estúdio lê esta variável só do ambiente do processo, não do `.env`. |
| `ESTUDIO_USD_BRL` | vazio | Taxa de câmbio de US$ para R$ nas telas de custo. Vence a taxa salva na tela **Preços e câmbio**. Sem taxa, o custo aparece só em US$. |

### LLM

As variáveis do LLM usam o prefixo `ESTUDIO_LLM_` e valem para o perfil ativo. Elas estão em `ConfiguracaoLLM`, em `src/estudio/llm/fabrica.py`. A tela **Modelo de linguagem** tem os mesmos campos, por perfil.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_LLM_PROVEDOR` | O perfil ativo em **Configurações**. Sem configuração salva, `claude_code` quando o executável `claude` existe, e `fake` quando não existe. | `claude_code`, `anthropic`, `foundry_claude`, `foundry_openai`, `azure_openai`, `openai_compat` ou `fake`. O `claude_code` roda o CLI local do Claude Code em modo headless (`claude -p`) com a conta já logada e devolve o custo de cada chamada. O `fake` roda offline e devolve sempre a mesma saída para a mesma entrada. `foundry_claude` usa o adaptador `anthropic`. `foundry_openai` e `azure_openai` usam o adaptador `openai_compat`. Com a variável definida, a tela não troca o provedor. |
| `ESTUDIO_LLM_MODELO` | vazio | Nome do modelo ou do deployment. No `anthropic` e no `claude_code`, vazio usa `claude-opus-5-5`. No `openai_compat`, é obrigatório. |
| `ESTUDIO_LLM_MODELOS_POR_TAREFA` | vazio | JSON que troca o modelo de tarefas do LLM, como `{"glossario": "claude-haiku-5-5"}`. As tarefas são `requisitos`, `processos`, `sequencias`, `workflows`, `jornadas`, `perguntas`, `glossario`, `resolver_fato`, `incorporar_resposta`, `avaliar_impacto` e `teste_conexao`. Uma tarefa fora da lista impede a app de subir. |
| `ESTUDIO_LLM_BASE_URL` | vazio | URL base da API. No `anthropic`, vazio usa `https://api.anthropic.com`. No `openai_compat`, é obrigatória. |
| `ESTUDIO_LLM_API_KEY` | vazio | Chave ou token da API. No `anthropic`, é obrigatória. |
| `ESTUDIO_LLM_AUTH` | vazio | Cabeçalho de autenticação: `x-api-key`, `api-key` ou `bearer`. Vazio usa `x-api-key` no `anthropic` e `bearer` no `openai_compat`. |
| `ESTUDIO_LLM_TIMEOUT` | `600` | Timeout de cada chamada, em segundos. |
| `ESTUDIO_LLM_TENTATIVAS` | `3` | Total de tentativas por chamada, contando a primeira. O Estúdio repete a chamada em HTTP 429, em HTTP 5xx e em falha de rede. O `claude_code` não usa este valor e não repete a chamada. |
| `ESTUDIO_LLM_MAX_TOKENS` | `16000` | Limite de tokens da resposta. Só o `anthropic` usa este valor. |

O `claude_code` procura o executável `claude` e depois o `claude.cmd`, só nas entradas absolutas do `PATH` e nunca na pasta atual. Para indicar outro executável, defina `ESTUDIO_CLAUDE_CODE_EXECUTAVEL` com o caminho absoluto. Com o `claude_code` ativo, um caminho relativo ou de arquivo que não existe impede a app de subir.

A docstring de `src/estudio/llm/anthropic.py` traz a URL base do Claude no Microsoft Foundry. A de `src/estudio/llm/openai_compat.py` traz as URLs do Foundry, do Azure OpenAI, da OpenAI e do Ollama.

### Conectores

As variáveis dos conectores estão em `ConfiguracaoConectores`, em `src/estudio/connectors/config.py`. Três variáveis escolhem as conexões em uso e vencem a escolha da tela **Fontes e publicação**:

| Variável | Padrão | Valores |
| --- | --- | --- |
| `ESTUDIO_FONTES` | As conexões habilitadas na tela. Sem configuração salva, `fake`. | Lista separada por vírgula com as fontes que respondem perguntas de fato: `fake`, `confluence`, `jira`, `azure_wiki`, `azure_boards` e `databricks`. |
| `ESTUDIO_RASTREADOR` | O rastreador escolhido na tela. Sem escolha, `fake`. | Destino dos requisitos publicados: `fake`, `jira` ou `azure_boards`. |
| `ESTUDIO_WIKI` | A wiki escolhida na tela. Sem escolha, `fake`. | Destino das páginas publicadas: `fake`, `confluence` ou `azure_wiki`. |

Cada conector real pede as próprias variáveis, com os prefixos `ESTUDIO_JIRA_`, `ESTUDIO_CONFLUENCE_`, `ESTUDIO_AZDO_` e `ESTUDIO_DATABRICKS_`. A tela **Fontes e publicação** tem os mesmos campos. O guia [Conectores externos](docs/conectores.md) traz as tabelas dessas variáveis, exemplos de `.env` e as permissões mínimas de cada serviço.

## Segurança no sandbox

Os controles HTTP estão em `src/estudio/web/seguranca.py`, `src/estudio/web/auth.py`, `src/estudio/web/oidc.py` e `src/estudio/web/app.py`.

- **Sessão:** o cookie `estudio_sessao` é assinado e sai com `HttpOnly` e `SameSite=Strict`. Com o login pelo Entra ID, ele sai com `SameSite=Lax`, porque o retorno do provedor é uma navegação vinda de outro site.
- **CSRF:** todo POST confere o token da sessão, no campo `csrf` ou no cabeçalho `X-CSRF-Token`. O login troca o token.
- **CSP:** toda resposta leva esta política:

	```
	default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
	```

	Nenhuma página tem script inline. O `style-src` aceita `'unsafe-inline'` porque o Mermaid e o bpmn-js gravam `<style>` e atributos `style` no SVG que desenham. Sem essa permissão, o diagrama sai sem forma. Com o login pelo Entra ID, `form-action` aceita também `https://login.microsoftonline.com`, porque `POST /sair` redireciona ao fim de sessão do provedor.
- **Sem CDN:** o Mermaid 12.4.0, o bpmn-js 18.33.1 e os ícones do Lucide 1.73.0 ficam em `src/estudio/web/static/vendor/`. O arquivo `VERSIONS.txt` dessa pasta registra as versões. Os ícones são um sprite SVG local, `lucide/icones.svg`, só com os ícones que as telas usam. O script `scripts/gerar_icones.py` gera o sprite a partir do pacote npm `lucide-static`, de licença ISC. A docstring do script diz como trocar a versão ou incluir um ícone.
- **Login:** `ESTUDIO_AUTH` escolhe o login. O login de desenvolvimento, `AutenticacaoDev`, só sobe com `ESTUDIO_MODO_DEV=true`. O login pelo Microsoft Entra ID, `AutenticacaoEntra` em `src/estudio/web/oidc.py`, usa OpenID Connect com PKCE e volta por `GET /auth/callback`. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) cobre o registro do aplicativo, as variáveis e os erros de login.
- **Auditoria de sessão:** a entrada, o login recusado e a saída viram os eventos `auth.login`, `auth.login_falhou` e `auth.logout` na auditoria global, em `<dados>/auditoria/app.jsonl`. Se a gravação do evento falha, o erro vai para o log da aplicação, e o login segue.
- **Configurações:** só o papel `admin` abre as telas. Um segredo salvo nunca volta ao HTML: a tela mostra só se ele está definido. Os segredos ficam cifrados no `conexoes.json`. No modo dev, a chave da cifra fica na mesma pasta, em `data/config/.chave`.
- **Claude Code:** o `claude_code` roda `claude -p` numa pasta temporária vazia, sem ferramentas, sem MCP e sem as configurações do usuário. O processo filho recebe só as variáveis de ambiente de uma lista de nomes exatos, `_AMBIENTE_PERMITIDO` em `src/estudio/llm/claude_code.py`. Nenhuma variável `ESTUDIO_*` chega a ele.

A seção de segurança de [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) cobre os outros controles, como a remoção de PII e o tratamento da saída do LLM.

## Do sandbox para o Azure do banco

A tabela segue a seção [Mapeamento para o banco (Azure)](docs/ARCHITECTURE.md#mapeamento-para-o-banco-azure) e a tabela [Portas e adaptadores](docs/ARCHITECTURE.md#portas-e-adaptadores) da arquitetura. A última coluna diz se a troca é configuração ou se falta código.

| Componente | No sandbox | No banco | Como trocar |
| --- | --- | --- | --- |
| Hospedagem | `uv run estudio` em `127.0.0.1:8000` | App Service ou Container Apps com VNet | Implantação. Rode um processo só por pasta `ESTUDIO_DADOS`, porque a trava do workspace e a fila de tarefas vivem na memória do processo. |
| Porta `Autenticacao` | Usuários de desenvolvimento, em `AutenticacaoDev` | Entra ID OIDC, em `AutenticacaoEntra`, com app roles nos valores de `Papel` | Configuração em `ESTUDIO_AUTH=entra` e `ESTUDIO_ENTRA_*`. Veja [docs/entra-id.md](docs/entra-id.md). |
| Porta `LLM` | Claude Code local ou `fake` | Microsoft Foundry com Private Endpoint atrás de APIM, pelo adaptador `anthropic` ou `openai_compat` | Configuração na tela **Modelo de linguagem** ou em `ESTUDIO_LLM_*`. |
| Porta `Redator` | `RedatorRegexBR`, com expressões regulares para dados brasileiros | Azure AI Language PII | Falta código. |
| Repositório do workspace | Git local, sem remote | Azure Repos como remote `origin` | Adicione o remote no workspace. A publicação faz o push. |
| Porta `FonteConhecimento` | `fake` | Confluence, Azure DevOps Wiki, Jira, Azure Boards e Databricks com Unity Catalog | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_FONTES`. |
| Porta `RastreadorTrabalho` | `fake` | Azure Boards ou Jira | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_RASTREADOR`. |
| Porta `Wiki` | `fake` | Azure DevOps Wiki ou Confluence | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_WIKI`. |
| Segredos | Variável de ambiente, `.env` ou a tela **Configurações**, que cifra o segredo no `conexoes.json` | Key Vault | Entregue os segredos e a `ESTUDIO_CHAVE_CONFIG` como variáveis de ambiente. O Estúdio não lê o Key Vault direto. |

O Estúdio roda o `git` sem a configuração global, sem a configuração do sistema e sem prompt de credencial. Por isso, um helper de credencial configurado só no seu `~/.gitconfig` não vale para o push do workspace.

Os adaptadores do Microsoft Foundry e do Azure OpenAI, o login pelo Entra ID e os conectores só rodaram contra serviço simulado. Confira cada um no primeiro uso. A seção [LLM, login e conectores](docs/ROADMAP.md#llm-login-e-conectores) das lacunas abertas diz o que conferir.

## Mapa do código

| Caminho | Conteúdo |
| --- | --- |
| `src/estudio/domain/` | `models.py` é o contrato de dados de todo artefato. `states.py` tem as máquinas de estado da entrevista e do requisito, com os papéis de cada transição. |
| `src/estudio/llm/` | Porta `LLM`, fábrica `ESTUDIO_LLM_*`, preços por modelo e adaptadores `claude_code`, `fake`, `anthropic` e `openai_compat`. |
| `src/estudio/prompts/` | Prompts de cada tarefa do LLM, em Markdown e com versão. |
| `src/estudio/pipeline/` | Ingestão do upload, remoção de PII, análise, verificação dos trechos citados, questionamento e impacto de uma resposta alterada. |
| `src/estudio/store/` | `workspace.py`: repositório Git do projeto, um commit por operação, leitura e escrita dos artefatos e geração do `AGENTS.md`. `auditoria.py`: logs de auditoria encadeados por hash. `custos.py`: custo de LLM por entrevista e por projeto. `rascunhos.py`: rascunho pendente, fora do Git. |
| `src/estudio/diagrams/` | Gera BPMN 2.0 com DI e Mermaid a partir do modelo, com a explicação numerada e o verificador de sobreposição. |
| `src/estudio/connectors/` | Portas `FonteConhecimento`, `RastreadorTrabalho` e `Wiki`, com Jira, Confluence, Azure DevOps, Databricks e fake. |
| `src/estudio/config/` | Configuração salva pela tela **Configurações**: `store.py` lê e grava o `conexoes.json` e monta o LLM e os conectores, `metadados.py` descreve os campos de cada provedor e conexão, e `cofre.py` cifra os segredos. |
| `src/estudio/servicos.py` | Casos de uso da classe `Estudio`: aplica papéis e transições e grava cada operação num commit. |
| `src/estudio/tarefas.py` | Tarefas em segundo plano: fila, threads, estado de cada tarefa em JSON e cancelamento. |
| `src/estudio/progresso.py` | Aviso da etapa corrente de um caso de uso, que vira a barra de progresso da tarefa. |
| `src/estudio/web/` | FastAPI e Jinja: rotas em `rotas/`, telas em `templates/`, sessão, CSRF e CSP, login Entra ID em `oidc.py`, e CSS, JavaScript e ícones em `static/`. |

Fora de `src/`:

- `samples/transcricoes/` traz as transcrições de exemplo.
- `scripts/demo_diagramas.py` grava diagramas de exemplo em `data/demo_diagramas/`.
- `scripts/verificar_visual.py` e `scripts/verificar_telas.py` rodam as verificações visuais. Veja [Verificação visual](#verificação-visual).
- `scripts/gerar_icones.py` gera o sprite de ícones do Lucide.
- `tests/web/telas.py` é a bancada das telas no Edge: servidor real, cenário de demonstração e medições.
