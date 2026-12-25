# Arquitetura do Estúdio de Requisitos

O Estúdio transforma entrevistas com áreas de negócio do banco (PF e PJ, todos os produtos) em requisitos funcionais, requisitos não funcionais e regras de negócio. A entrevista chega como transcrição carregada ou como conversa por chat com um entrevistador que o LLM conduz. O entrevistador insiste até a resposta ser concreta e se apoia nas verdades, no glossário, nas skills e nas fontes conectadas do projeto. O Estúdio também gera processos BPMN, diagramas de sequência, workflows de estados e jornadas do cliente. Cada requisito aponta para o trecho da entrevista que o sustenta ou para a decisão que o mudou. As verdades e os mandatos do projeto, junto com o glossário, guiam toda entrevista e toda análise. Você os cadastra direto na página do projeto ou os levanta numa entrevista de fundação, que é opcional e única por projeto. Uma entrevista de skill ensina ao entrevistador um assunto do negócio, e as outras entrevistas do projeto podem escolher essa skill. Cada projeto é um repositório Git que Claude Code e outros agentes leem direto. Concluir uma entrevista marca nesse repositório, com uma tag, o que está pronto para desenvolvimento. O Estúdio não tem papéis nem aprovações: quem entra faz tudo.

Este documento explica como o código em `src/estudio/` se organiza e por quê. Para rodar o sandbox, leia o [README](../README.md). Para configurar Jira, Confluence, Azure DevOps e Databricks, leia [Conectores externos](conectores.md). Para ligar o login pelo Entra ID, leia [Configurar o login pelo Microsoft Entra ID](entra-id.md). O que ainda falta está em [Lacunas abertas](ROADMAP.md).

## Princípio do desenho

O LLM produz só dados tipados. Código determinístico faz o resto: confere as fontes, atribui os ids, desenha os diagramas, aplica as transições de estado e grava. A saída do LLM é entrada não confiável. A função `gerar_validado`, em `src/estudio/llm/porta.py`, valida cada resposta contra o modelo pydantic da tarefa. Se a validação falha, ela reenvia o pedido uma vez com a lista de erros e depois levanta `SaidaInvalida`.

O sandbox roda sem Azure. Cada dependência externa fica atrás de uma porta, com uma implementação fake e pelo menos uma real. Para o LLM, os conectores e a autenticação, trocar do sandbox para o banco é configuração. Para a remoção de PII, falta código. A seção [Portas e adaptadores](#portas-e-adaptadores) mostra o estado de cada porta.

## Pacotes e dependências

Nenhum pacote importa um pacote de uma linha abaixo dele na tabela.

| Pacote | Importa | Papel |
| --- | --- | --- |
| `domain` | nada | `models.py` é o contrato de dados. `states.py` tem as máquinas de estado. |
| `progresso.py` | nada | `notificar` avisa a etapa corrente a quem roda o caso de uso em segundo plano. |
| `prompts` | `domain` | Um `.md` por tarefa do LLM, com versão no cabeçalho YAML, mais o `_comum.md`. As skills do aplicativo ficam fora desta pasta, em `src/estudio/skills/<id>/SKILL.md`, e as de um projeto ficam no repositório dele, em `skills/<id>/SKILL.md`. O perfil de uma entrevista traz os trechos que preenchem os marcadores `{{chave}}` dos prompts. As skills de conhecimento, o método de condução e o roteiro de cada tipo de entrevista também saem daqui. |
| `llm` | `domain`, `prompts` | Porta `LLM`, fábrica `criar_llm`, preços por modelo e adaptadores. Só o `fake` lê o texto dos prompts. |
| `store` | `domain` | `workspace.py`: o repositório Git de cada projeto, com as tags de aceite e o envio ao remoto. `conversas.py`: os turnos das conversas por chat, fora do Git. `auditoria.py`: os logs de auditoria. `custos.py`: o custo de LLM somado do log. `rascunhos.py`: o rascunho pendente, fora do Git. `processos.py`: o processo com prazo que, no prazo, morre com toda a árvore, usado pelo `git`. |
| `diagrams` | `domain` | Funções puras: modelo entra, notação e explicação numerada saem. |
| `connectors` | `domain` | Portas `FonteConhecimento`, `RastreadorTrabalho` e `Wiki`, com os adaptadores. |
| `pipeline` | `domain`, `llm`, `prompts`, `store`, `connectors` | Ingestão, remoção de PII, conversa por chat, análise, verificação de fontes, questionamento, confronto das regras, impacto de uma resposta alterada, desfecho, diagramas definitivos da conclusão, as verdades da entrevista de fundação e as skills do projeto. |
| `config` | `domain`, `llm`, `store`, `connectors` | `ConfiguracaoStore`: a configuração salva pela tela **Configurações**, com o repositório Git, e a montagem do LLM e dos conectores. |
| `servicos.py` | `domain`, `progresso.py`, `prompts`, `llm`, `store`, `connectors`, `pipeline`, `config` | Classe `Estudio`: um método por caso de uso, com transição e commit. |
| `tarefas.py` | `progresso.py` | `Executor`: fila, threads e estado em JSON das tarefas em segundo plano. |
| `web` | todos | FastAPI e Jinja sobre `Estudio`. De `prompts`, a web importa só `ACEITE`, para as etapas da tarefa de conclusão. |

`servicos.py` não importa `diagrams`. `Estudio` recebe o renderizador por injeção, tipado pelo protocolo `Renderizador` de `src/estudio/pipeline/analisar.py`. `criar_app` passa `estudio.diagrams.renderizar`.

## Fluxo de uma entrevista

A máquina `ENTREVISTA`, em `src/estudio/domain/states.py`, controla a ordem dos passos. A entrevista chega por upload ou por chat, e os dois caminhos se juntam na análise:

```
criada -> transcricoes_carregadas -> analisada -> em_questionamento -> aceita
criada -> em_entrevista ----------> analisada
```

O estado `aceita` é o que a tela chama de **Concluída**. O nome `aceita`, a rota `/aceitar`, o arquivo `aceite.yaml` e a tag `aceite/<ENT>` ficaram, para não quebrar os projetos que já existem.

1. Você cria o projeto e a entrevista. Pelo upload, informa título, área, produto, segmento, data e entrevistados. Cada entrevistado tem nome, cargo, área e contato, e o nome casa com o falante dos segmentos da transcrição. Pelo chat, escreve só a intenção, e o modelo propõe o enquadramento. Veja [Entrevista por chat](#entrevista-por-chat).
2. Pelo upload, você envia uma ou várias transcrições (`.txt`, `.md`, `.vtt` ou `.docx`). `ingest.ler` normaliza cada arquivo em segmentos numerados, com falante e horário quando existem. `redact` troca os dados pessoais por marcadores antes de qualquer gravação no Git e de qualquer chamada ao LLM.
3. Você dispara a análise. Pelo chat, a análise roda quando você concorda em encerrar a conversa. O Estúdio gera requisitos, diagramas, perguntas, sugestões de requisito não funcional e termos de glossário, como descreve [Análise em duas fases](#análise-em-duas-fases).
4. Você inicia o questionamento e responde às perguntas em rodadas. Cada resposta vira uma decisão. Veja [Questionamento](#questionamento).
5. Sem pendências, você conclui a entrevista. Concluir é concordar com o desfecho: o Estúdio o calcula na hora, aprova de uma vez os requisitos da entrevista, gera os diagramas definitivos e marca o commit com uma tag. Veja [Conclusão da entrevista](#conclusão-da-entrevista).
6. Publicar no rastreador e na wiki é opcional e pode se repetir. Veja [Publicação](#publicação).
7. Para mudar o que foi concluído, você abre um novo ciclo. Veja [Ciclos de entrevista](#ciclos-de-entrevista).

Estas transições saem do caminho principal:

- `alterar_resposta` leva a entrevista a `em_questionamento` a partir de `em_questionamento` ou `aceita`.
- `requisito_revisado` volta uma entrevista `aceita` a `em_questionamento` quando uma decisão de outra entrevista, ou uma verdade trocada, revisa um requisito aprovado dela. O requisito voltou a rascunho, então a entrevista precisa ser concluída de novo. A conclusão seguinte grava uma tag nova.
- `expirar_conversa` e `descartar_conversa` voltam `em_entrevista` a `criada`. Qualquer pessoa logada descarta uma conversa.
- `publicar`, `enviar` e `novo_ciclo` saem de `aceita` e voltam a `aceita`.
- O estado antigo `publicada` é lido como `aceita`, e `entendimento_confirmado`, como `em_questionamento`.
- A entrevista de fundação segue outra máquina, `FUNDACAO`, sem questionamento nem requisitos. Veja [Verdades e entrevista de fundação](#verdades-e-entrevista-de-fundação).
- A entrevista de skill do projeto segue a máquina `SKILL`, com o mesmo caminho da fundação. Veja [Skills do projeto](#skills-do-projeto).

A análise, o início do questionamento, cada rodada de respostas, a alteração de resposta, a conclusão e a publicação rodam fora da requisição HTTP. Veja [Tarefas em segundo plano](#tarefas-em-segundo-plano).

Depois da análise e antes do questionamento, você pode carregar outra transcrição e analisar de novo. Veja [Reanálise](#reanálise). Fora da análise, duas etapas criam pergunta nova. A avaliação de impacto roda na alteração de resposta e na nova resposta a uma pergunta reaberta. O confronto das regras roda quando não resta pergunta para você. Veja **Alteração de resposta** e **Confronto das regras**, em [Questionamento](#questionamento).

## Identidade, sem papéis

O Estúdio não tem papéis, aprovações nem separação de funções. Quem entra faz tudo: cria projetos, conduz entrevistas, responde, conclui, publica, descarta conversas, cadastra verdades e muda as **Configurações**. A identidade serve a três coisas:

- A auditoria registra a pessoa em cada evento.
- Cada commit do workspace leva a pessoa como autora, com o e-mail `<login>@estudio.local`.
- Algumas telas mostram só o que a pessoa iniciou. Só quem iniciou uma tarefa cancela e vê o resultado dela, e o teste de LLM, que não tem projeto, é só de quem o iniciou.

`Usuario`, em `src/estudio/domain/models.py`, tem só `login` e `nome`. A porta `Autenticacao` devolve o `Usuario` de uma identidade guardada na sessão, e `usuario_da_sessao` a consulta a cada requisição. Quem pode entrar depende do login:

- No login de desenvolvimento, entram os usuários de `ESTUDIO_USUARIOS_DEV`, no formato `login[=Nome]`. Vazia, a variável deixa entrar só a conta logada no computador.
- No Entra ID, entra quem tem um grupo ou um app role de `ESTUDIO_ENTRA_ACESSO`. Veja [Configurar o login pelo Microsoft Entra ID](entra-id.md).

Não existe papel técnico. No MVP, o time técnico trabalha fora do Estúdio. Veja **Lacunas técnicas**, em [Questionamento](#questionamento).

## Entrevista por chat

Você começa uma entrevista só pela intenção, como "Quero que a empresa renove o capital de giro pelo app". O código fica em `src/estudio/pipeline/conversa.py`, `src/estudio/store/conversas.py` e `src/estudio/web/rotas/conversas.py`. A máquina `CONVERSA` controla a conversa:

```
enquadrando -> elicitando -> suficiente
```

1. `iniciar_conversa` cria a entrevista com o título "Entrevista por chat", o usuário como entrevistado e as skills que você escolheu, e a leva a `em_entrevista`. A tarefa `enquadrar` propõe título, área de negócio, produto, segmento e os temas próprios da necessidade. Ela recebe as verdades e o glossário, mas não busca nas fontes. Veja **Temas da necessidade**, adiante nesta seção.
2. Você corrige o enquadramento, edita os temas e confirma. A conversa passa a `elicitando`.
3. A cada fala sua, a tarefa `entrevistar` devolve a próxima pergunta, a lista do que já foi levantado e a cobertura dos temas. A primeira pergunta é aberta. Depois dela, o entrevistador pergunta em rodadas, como descreve **Rodadas com recomendação**, adiante nesta seção. Antes de perguntar, ele usa o que o projeto já sabe e busca nas fontes, como descreve **O que o entrevistador sabe**. Quando o modelo acha que a conversa basta e nenhum tema fica pendente, ele propõe encerrar. Veja **Cobertura de temas**, adiante nesta seção.
4. Durante a conversa, a tarefa `ilustrar` desenha o fluxo como o entrevistador entendeu. Só o seu clique em **Pedir um diagrama do que foi dito** dispara a tarefa. O modelo pode sugerir o diagrama pelo campo `ilustrar` da resposta de `entrevistar`, e a tela mostra a sugestão ao lado do botão. O diagrama é contexto da conversa, não base da análise.
5. Você concorda em encerrar. A conversa passa a `suficiente`, e a tarefa `analisar_conversa` roda a mesma análise do upload.

**O que o entrevistador sabe.** A cada turno, `entrevistar` recebe estes dados no contexto:

- `Conhecimento`, em `src/estudio/pipeline/conversa.py`, com as verdades vigentes (`verdades_vigentes`, com id e texto) e o glossário do projeto (termo, definição e o que evitar). Uma verdade ou um termo que você cadastra vale no turno seguinte, também numa conversa aberta.
- Os requisitos aprovados da cadeia de ciclos (`requisitos_vigentes`), só na entrevista de negócio.
- A `Pesquisa`, com os fatos que as fontes conectadas já devolveram e as fontes que não responderam.

As skills da entrevista entram no texto de sistema, e não no contexto: o perfil, o método `grilling` e as skills de conhecimento. Veja [Skills e perfil de domínio](#skills-e-perfil-de-domínio). As conversas de fundação (`entrevistar_fundacao`) e de skill (`entrevistar_skill`) recebem o `Conhecimento` e a `Pesquisa` do mesmo jeito.

**Busca nas fontes.** As fontes são as da instalação, as mesmas do questionamento (`Estudio._fontes`). Nenhum projeto tem fontes próprias. `Pesquisa` guarda só o que é novo em relação aos fatos da conversa. Cada turno segue estas regras:

- Na primeira pergunta, o Estúdio busca sozinho, com o título e o produto do enquadramento.
- O modelo pede buscas no campo `consultas` da saída: até 3, cada uma de 2 a 200 caracteres. O Estúdio faz as buscas e chama o modelo de novo com os fatos. Isso se repete até 2 vezes por turno (`MAX_BUSCAS`), e só enquanto a busca traz algo novo.
- `buscar_em_todas` devolve até 5 resultados por consulta (`Pesquisa.limite`). Cada fato é um `FatoConsultado`, com fonte, título, trecho e evidência, gravado no campo `fatos` do `TurnoPergunta`. O contexto leva os 30 mais recentes (`MAX_FATOS`).
- Uma fonte que falha não derruba o turno. O nome dela vai para `fontes_sem_resposta`, e a tela avisa "Sem resposta agora".
- Sem nenhuma fonte conectada, a busca não faz nada, e o entrevistador pergunta tudo a você.

**Rodadas com recomendação.** O método de condução é a skill `grilling`, descrita em [Skills e perfil de domínio](#skills-e-perfil-de-domínio). Ele manda perguntar a fronteira das decisões em rodadas, com uma recomendação em cada pergunta. No chat, as regras são estas:

- A saída `SaidaEntrevistar` tem o campo `rodada`, com até 3 itens `ItemRodada`. Cada item traz `titulo` (3 a 300 caracteres), `corpo` (até 1500), `recomendacao` (3 a 600) e `evidencias`. A primeira pergunta do chat fica sem rodada.
- `evidencias` diz em que a recomendação se apoia: a evidência de um fato consultado, o id de uma verdade ou o id de um requisito vigente. `_conduzir` descarta o que não está entre os fatos, as verdades e os requisitos que o entrevistador conhecia, então uma evidência inventada não chega à tela. Recomendação sem apoio fica com `evidencias` vazia, e a tela não mostra a **Base da recomendação**. O prompt manda não apresentar palpite como fato.
- Quando a fala contradiz uma verdade, um fato ou o que a própria pessoa disse antes, o prompt `entrevistar.md` manda confrontar: o entrevistador mostra os dois lados, com o texto de cada um, e pede a decisão.
- `texto_da_rodada`, em `src/estudio/domain/models.py`, monta o que a pessoa lê: a abertura e cada pergunta numerada, com a linha **Recomendação**. O `TurnoPergunta` guarda a lista no campo `rodada`.
- A pessoa responde a rodada numa fala só. "Sim" aceita a recomendação, e "não" a recusa. Por isso a análise não pode ler "sim" sozinho.
- Na transcrição, `anotacao_da_rodada` junta ao fim da fala da pessoa a nota `[em resposta a: 1) <título> → recomendação: "<texto>"; ...]`. Só a recomendação que a pessoa aceitou vale como afirmação e como fonte de requisito. O `_comum.md` diz isso ao modelo.
- Cada título, corpo e recomendação da rodada passa pelo redator antes de virar turno.

**Temas da necessidade.** Na entrevista de negócio, a tarefa `enquadrar` propõe de 3 a 8 temas que só este pedido levanta (`Enquadramento.temas`, até 12, cada um de 5 a 300 caracteres). Você os edita no enquadramento, um por linha, antes de confirmar. `temas_da` põe esses temas, com o id `necessidade#<n>`, na frente do checklist das skills. A cobertura e o `basta` valem para a lista inteira. A fundação e a skill do projeto não têm enquadramento e usam só o roteiro delas.

**Cobertura de temas.** O entrevistador cobre os temas da necessidade e os da seção `## checklist` das skills da entrevista. Veja **Checklist de temas**, em [Skills e perfil de domínio](#skills-e-perfil-de-domínio). A cobertura segue estas regras:

- O contexto de `entrevistar` leva `checklist`, uma lista com `id`, `tema` e `situacao` de cada item. A situação é `pendente`, `coberto`, `nao_sabe` ou `nao_se_aplica`. `situacao_dos_temas`, em `src/estudio/pipeline/conversa.py`, calcula a situação pelo último turno de pergunta. A tela da conversa usa a mesma função.
- A saída `SaidaEntrevistar` tem o campo `cobertura`: uma lista de `{item, situacao}` com os temas que a fala respondeu (`coberto`), os que a pessoa disse não saber ou não quis responder (`nao_sabe`) e os que a intenção e as respostas excluem claramente (`nao_se_aplica`). Só o entrevistador marca `nao_se_aplica`, e o prompt manda perguntar na dúvida. A tela não tem botão para a pessoa marcar um tema.
- `cobertura_somada` junta essa lista à cobertura do turno anterior. O `TurnoPergunta` grava o resultado no campo `cobertura`, um mapa do id do tema para a situação. Um tema fora do mapa é `pendente`. Um tema não volta a `pendente`.
- A checagem que `entrevistar` passa a `gerar_validado` recusa a saída em dois casos: `cobertura` cita um id que não está no checklist, ou `basta` é verdadeiro e ainda sobra tema pendente depois da soma. A recusa pede uma nova tentativa com a lista de erros. Se a segunda saída também falha, a tarefa levanta `SaidaInvalida`.
- Sem temas da necessidade e sem a seção `## checklist` nas skills da entrevista, a lista de temas fica vazia e nada trava o `basta`.

O código confere que cada tema tem uma situação. Ele não confere que a fala respondeu o tema. Quem julga isso é o modelo.

**Fora do Git até a análise.** Os turnos ficam em `<dados>/conversas/<projeto>/<ENT>.jsonl`, só de acréscimo, com cada fala já redigida. O sha256 de cada turno entra no log de auditoria do projeto, no evento `conversa.turno`. Na análise, o Estúdio confere a cadeia contra o arquivo e transforma a conversa numa `Transcricao` de formato `chat`. Essa transcrição tem as falas da pessoa e, entre elas, as perguntas do entrevistador. Cada pergunta é um segmento de contexto (`SegmentoTranscricao.contexto`), com o rótulo ` · contexto` depois do falante. Ela explica a resposta que vem depois e nunca vale como fonte: `verificar_requisitos` ignora esses segmentos. Todo texto do entrevistador passa pelo redator antes de virar turno. Uma entrevista por chat recusa upload.

**Fila própria.** A resposta do entrevistador roda numa fila separada das tarefas do projeto, `FilaTurnos`, com 2 trabalhadores. A tela consulta o estado a cada 2 segundos até a resposta chegar.

**Prazo.** Sem atividade, a conversa expira 7 dias depois do último turno. `ESTUDIO_CONVERSA_PRAZO_DIAS` muda o prazo, de 1 a 365 dias. Uma thread confere os prazos a cada hora. A conversa expirada é apagada, e a entrevista volta a `criada`, com o evento `entrevista.conversa_expirada`. Qualquer pessoa logada também descarta uma conversa, com motivo, no evento `entrevista.conversa_descartada`.

## Ciclos de entrevista

Um ciclo é uma entrevista por chat nova, ligada a uma entrevista concluída pelo campo `Entrevista.ciclo_de`. Ele serve para mudar ou completar o que foi concluído. A entrevista concluída pode ter vindo do upload ou do chat. Cada entrevista tem no máximo um ciclo seguinte, e a rota é `POST /projetos/{projeto_id}/entrevistas/{entrevista_id}/ciclos`.

- O ciclo parte do título, da área, do produto e do segmento da entrevista anterior. O enquadramento que você confirma pode mudar esses campos.
- `vigentes_da_cadeia` reúne os requisitos aprovados de toda a cadeia de ciclos. As tarefas `enquadrar`, `entrevistar`, `requisitos` e `perguntas` recebem essa lista. O entrevistador pergunta o que muda em relação a ela.
- A análise do ciclo renumera os ids provisórios que colidem com os dos vigentes (`renumerar_provisorios`). Uma ligação de pergunta a requisito vigente que não vale sai, com aviso.
- Uma decisão do ciclo que altera um requisito aprovado de outra entrevista o devolve a `rascunho`. Se a dona estava `aceita`, ela volta a `em_questionamento`, com o evento `entrevista.requisito_revisado`, e precisa ser concluída de novo.
- Um requisito já rejeitado de outra entrevista fica fora da incorporação, com o evento `requisito.rejeitado_ignorado`.
- O `AGENTS.md` mostra a linha **Ciclo de** em cada entrevista de ciclo.
- Quando a conversa do ciclo é descartada ou expira, o ciclo volta a `criada`. Nesse estado, ele aceita outra conversa ou uma transcrição carregada. O ciclo continua ligado pelo `ciclo_de`, então `ciclo_seguinte` ainda o acha, e a entrevista concluída não abre outro ciclo.

## Verdades e entrevista de fundação

Uma verdade é uma regra ou um mandato que toda entrevista do projeto respeita, como "toda renovação acima do limite passa pelo comitê". Você a cadastra direto na página do projeto ou a levanta numa entrevista de fundação. A fundação é opcional: um projeto sem verdades continua entrevistando e analisando. Ela é uma `Entrevista` com `tipo` igual a `fundacao` (`TipoEntrevista`), e o projeto tem uma só. O código fica em `src/estudio/pipeline/fundacao.py`, em `src/estudio/servicos.py` e em `src/estudio/domain/states.py`. As rotas ficam em `src/estudio/web/rotas/`.

**Modelos.** `Verdade` tem `id` (`VRD-0001`), `texto`, `fontes`, `entrevista_id` (a fundação que a propôs, ou `None` quando você a cadastrou), `substitui` e `vigente`. `VerdadeProposta` é a mesma verdade antes da adoção, sem id. `PropostaVerdades` reúne as `verdades` propostas, as `revogadas` (ids de verdades vigentes que deixam de valer sem substituta) e os `descartes`. A proposta fica em `entrevistas/<ENT>/verdades.yaml`, e cada verdade vigente ou trocada fica em `verdades/VRD-NNNN.md`, com o status "vigente" ou "substituída: não vale mais". O arquivo de uma verdade trocada nunca é apagado.

**Cadastro direto.** O cartão **Verdades do projeto**, na página do projeto, tem o formulário **Cadastrar uma verdade**. Em cada verdade, **Mudar** troca o texto e **Encerrar** a tira de vigência. O cartão **Glossário** cadastra, muda e remove termos. Os casos de uso são `Estudio.cadastrar_verdade`, `encerrar_verdade`, `cadastrar_termo` e `remover_termo`, e as rotas ficam em `src/estudio/web/rotas/projetos.py`:

| Caminho | O que faz |
| --- | --- |
| `POST /projetos/{projeto_id}/verdades` | Cadastra uma verdade. Com `substitui`, troca uma verdade vigente por outra, que ganha um id novo. |
| `POST /projetos/{projeto_id}/verdades/{verdade_id}/encerrar` | A verdade deixa de valer, sem substituta. |
| `POST /projetos/{projeto_id}/glossario` | Cadastra um termo ou muda a definição de um que existe. |
| `POST /projetos/{projeto_id}/glossario/remover` | Tira um termo do glossário. |

- A verdade vale na hora, também nas conversas abertas, porque o entrevistador lê as verdades vigentes a cada turno.
- `cadastrar_verdade` e `encerrar_verdade` passam por `_mudar_verdades`, que usa `fundacao.trocar`, a mesma função que a adoção da fundação usa. Cada requisito aprovado que cita uma verdade trocada ou encerrada volta a `rascunho`, e a entrevista dona dele, se estava `aceita`, volta a `em_questionamento`. Uma verdade com o texto de outra vigente, sem diferenciar caixa, é recusada. Trocar ou encerrar um id que não é vigente levanta `NaoEncontrado`.
- O texto passa pelo redator antes de gravar.
- `TermoGlossario.cadastrado` marca o termo que você escreveu. `Workspace.atualizar_glossario` mescla por termo, sem diferenciar caixa, e a análise não sobrescreve um termo cadastrado.
- Cada operação é um commit só. Os eventos são `verdade.vigente`, `verdade.encerrada`, `glossario.cadastrar` e `glossario.remover`, mais `requisito.revisado` e `entrevista.requisito_revisado` quando um requisito volta a rascunho. As quatro rotas recusam com `TarefaEmAndamento` se o projeto tem uma tarefa rodando.

**Máquina `FUNDACAO`.** O caminho é mais curto que o da entrevista de negócio. A fundação não tem questionamento, desfecho nem análise de requisitos:

```
criada -> transcricoes_carregadas -> analisada -> aceita
criada -> em_entrevista ----------> analisada
```

- `carregar_transcricao` leva `criada` a `transcricoes_carregadas`. Com a fundação já `analisada`, o mesmo evento a leva de volta a `transcricoes_carregadas`.
- `conversar` leva `criada` a `em_entrevista`. `expirar_conversa` e `descartar_conversa` a levam de volta a `criada`.
- `propor_verdades_da_conversa` leva `em_entrevista` a `analisada`. `propor_verdades` leva `transcricoes_carregadas` a `analisada` e também repropõe a partir de `analisada`.
- `aceitar_verdades` leva `analisada` a `aceita`. A tela chama o passo de **Adotar as verdades**.
- `novo_ciclo` sai de `aceita` e volta a `aceita`.

**Como a fundação se conduz.** Você cria a fundação com `Estudio.criar_fundacao`. O título é "Verdades do projeto", a área é "Projeto", e os entrevistados são os que a tela informa ou, em branco, a pessoa que criou. Um segundo `criar_fundacao` sem `ciclo_de` levanta `TransicaoInvalida`, que vira 409. Mudar as verdades por entrevista é abrir um ciclo da fundação existente.

- **Por chat.** A conversa pula a tarefa `enquadrar`, porque a fundação já nasce com título, área e produto. A tarefa `entrevistar_fundacao` conduz a conversa, com o método `grilling`, as verdades vigentes e o glossário no contexto e a busca nas fontes. O checklist vem do roteiro `fundacao`, que tem 9 temas: o público, a lei e a norma, os canais, os sistemas, as alçadas, os dados vedados, os prazos e metas, o que fica fora do escopo e quem decide uma mudança. A tarefa nunca sugere diagrama (`ilustrar` fica falso). Quando a conversa acaba, a rota `POST /conversa/analisar` despacha por tipo e propõe as verdades, em vez de analisar requisitos.
- **Por transcrição.** Você carrega a transcrição da reunião de fundação como em qualquer entrevista.
- **Proposta.** `Estudio.propor_verdades` roda a tarefa `verdades` (prompt `verdades.md`), com as verdades vigentes no contexto. `erros_da_troca` recusa uma saída que troque (`substitui`) ou revogue um id que não é vigente, ou que troque o mesmo id mais de uma vez, e pede nova tentativa. Depois, o Estúdio confere o trecho de cada fonte na transcrição. Uma verdade sem nenhum trecho verificado sai da proposta e vai para `descartes`, com o texto "nenhum trecho citado existe na transcrição". O commit leva a mensagem `propor_verdades(ENT-0001): N verdades, M revogadas, K descartadas` e o evento `entrevista.propor_verdades`. A tarefa em segundo plano tem as etapas `verdades` e `gravar`.

**Adoção das verdades.** `Estudio.aceitar_verdades` exige a fundação em `analisada`, e qualquer pessoa logada a adota. A adoção roda na própria requisição, porque não chama o LLM. Num único commit:

1. `fundacao.aplicar` dá a cada verdade proposta o próximo `VRD-NNNN`, e as verdades trocadas ou revogadas passam a `vigente: false`.
2. Cada requisito aprovado que cita uma verdade trocada volta a `rascunho` pela transição `revisar`, que só o caso de uso dispara. Só os requisitos que citam a verdade trocada voltam.
3. `_devolver_donas_aceitas` leva a `em_questionamento` cada entrevista concluída dona de um desses requisitos, com o evento `entrevista.requisito_revisado`. Ela precisa ser concluída de novo.
4. A tag `aceite/<ENT>` marca o commit, e `aceite.yaml` guarda `requisitos` vazio, `desfecho_sha256` igual ao sha256 de `verdades.yaml` e o `auditoria_hash` do evento.

Os eventos de auditoria são `verdade.vigente`, `verdade.encerrada`, `requisito.revisado`, com o `verdade_id` nos detalhes, e `entrevista.aceitar`, com as verdades novas, as encerradas, os requisitos revisados e a tag. A adoção envia o repositório e a tag ao remoto como a conclusão da entrevista de negócio, pelo mesmo `_enviar`, e respeita o envio automático das Configurações. A máquina `FUNDACAO` tem o evento `enviar` em `aceita`, para o reenvio.

**Como as verdades chegam às análises e ao entrevistador.** `Workspace.verdades_vigentes` lista as verdades com `vigente` verdadeiro.

- A análise de uma entrevista de negócio recebe as vigentes no contexto das tarefas `requisitos` e `perguntas`. O Estúdio só aceita em `Requisito.verdades` o id de uma verdade vigente, e o `.md` do requisito ganha a seção **Verdades do projeto**, com um link para cada uma.
- O entrevistador do chat recebe as vigentes em todo turno, como descreve [Entrevista por chat](#entrevista-por-chat).
- O prompt `perguntas.md` manda gerar uma pergunta de `decisao` quando uma fala contradiz uma verdade. `Pergunta.verdade` guarda o id. A pergunta deixa você escolher entre corrigir o que disse e mudar a verdade. Ela não troca a verdade: você a troca na página do projeto ou num ciclo da fundação.
- Um projeto sem verdades continua analisando. A página do projeto diz "Nenhuma verdade ainda" e oferece o cadastro e a fundação opcional.

**Ciclo da fundação.** `POST /ciclos` numa fundação concluída cria outra fundação com `ciclo_de` e abre a conversa, com as verdades vigentes no contexto. Uma verdade trocada só deixa de valer na adoção do ciclo novo.

## Skills do projeto

Uma skill do projeto ensina ao entrevistador um assunto do negócio: os termos, as regras, as exceções, quem decide e o que ele sempre deve perguntar. A pessoa de negócio a cria por entrevista, sem escrever arquivo. A entrevista de skill é uma `Entrevista` com `tipo` igual a `skill` e com `skill_alvo`, o id e o nome da skill que ela escreve. Um projeto tem quantas skills quiser, cada uma com a própria entrevista. O código fica em `src/estudio/pipeline/skill_projeto.py` e em `src/estudio/servicos.py`.

O mecanismo é o da [fundação](#verdades-e-entrevista-de-fundação): a máquina `SKILL` tem os mesmos estados, com os eventos `propor_skill`, `propor_skill_da_conversa` e `aceitar_skill`. Propor e aceitar usam os mesmos passos de conferência, de gravação e de envio ao remoto. Esta seção descreve o que muda.

**Modelos.** `SkillProjeto` tem `id`, `nome`, `versao`, `entrevista_id` e `itens`. Cada `ItemSkill` tem a `secao` (`uso`, `termo`, `regra`, `excecao`, `papel`, `erro_comum` ou `pergunta`), o `texto` numa linha só e as `fontes`. Os itens de `pergunta` são os temas do checklist. `PropostaSkill` guarda a skill inteira, como ela fica depois do aceite, os itens `retirados` da versão anterior e os `descartes`. A proposta fica em `entrevistas/<ENT>/skill.yaml`.

**Nome e id.** A pessoa dá o nome do assunto, e o id sai dele, por `slug`. Os dois valem para todas as versões. `Estudio.criar_skill` recusa o nome cujo id já existe no Estúdio (400) ou em outra entrevista de skill do projeto (409). Se uma versão nova do Estúdio trouxer uma skill de mesmo id, no projeto vale a do projeto.

**Conversa.** A tarefa `entrevistar_skill` conduz a conversa, com o método `grilling` e com os 7 temas do roteiro `skill-projeto`: para que assunto a skill serve, os termos e as siglas, as regras que sempre valem, as exceções, os papéis e quem decide, os erros comuns e o que sempre perguntar. A conversa pula a tarefa `enquadrar`, como na fundação.

**Proposta.** A tarefa `skill_projeto` devolve só o que muda sobre a versão vigente. O item vigente que a fala não cita continua. O Estúdio confere o trecho de cada item na transcrição. O item ou o tema sem trecho verificado vai para `descartes`. Se ele trocaria um item vigente, a troca não acontece, e o vigente fica.

**Adoção.** `Estudio.aceitar_skill` gera `skills/<id>/SKILL.md` por código, a partir da proposta, e nunca de Markdown escrito pelo modelo. O arquivo é uma skill de tipo `conhecimento`, com a seção `## checklist`. O evento `skill.vigente` guarda a versão e o sha256 do arquivo, e o evento `entrevista.aceitar` guarda a skill, a versão, a tag e o sha256 de `skill.yaml`. A adoção recusa uma proposta sem nenhum item.

**Uso nas entrevistas.** `Estudio.skills_para_escolher` junta as skills do aplicativo e as do projeto. Só as entrevistas do mesmo projeto veem as dele.

- `ler_skills_do_projeto` lê as skills do repositório do projeto a cada chamada. `SelecaoSkills` leva a `Skill` já lida, e não só o id. Por isso o conteúdo é parte da chave do cache de `carregar`: a versão nova vale na chamada seguinte, sem reiniciar o servidor, e duas skills de mesmo id em projetos diferentes não se misturam.
- O id de um tema do checklist leva a versão, como `cobranca@1.1.0#2`. Assim, uma conversa em andamento não dá por respondido um tema novo que ficou na posição de um antigo.
- A versão do prompt na auditoria traz a skill como as outras, em `+skills:<id>@<versao>`. O Estúdio lê a versão antes da chamada ao modelo, porque uma adoção no meio da chamada trocaria a versão registrada.

**Ciclo.** Mudar uma skill é abrir um ciclo da entrevista dela. O id e o nome ficam, e a versão sobe de 1.0.0 para 1.1.0. A conversa recebe os itens vigentes e pergunta o que muda. A versão anterior vale até a adoção.

## Análise em duas fases

`Estudio.analisar_entrevista` chama `executar_tarefas` e depois `consolidar`, ambas em `src/estudio/pipeline/analisar.py`. A divisão existe por causa da trava do workspace. Segurar a trava durante as chamadas ao LLM bloquearia o projeto por minutos. Alocar ids fora da trava deixaria duas operações do mesmo projeto pegarem o mesmo id. A rodada de respostas, a alteração, a conclusão e a publicação seguem a mesma ideia, com uma conferência a mais antes de gravar. Veja **Fase longa fora da trava**, em [Tarefas em segundo plano](#tarefas-em-segundo-plano).

**Fase 1, fora da trava.** `executar_tarefas` chama o LLM por tarefa, nesta ordem: `requisitos`, `processos`, `sequencias`, `workflows`, `jornadas`, `perguntas`, `sugerir_rnf` e `glossario`. Os itens saem com ids provisórios. Cada tarefa do LLM vira uma etapa da barra de progresso.

- Só a tarefa `requisitos` é obrigatória. Se ela falha a validação duas vezes, a análise para com `SaidaInvalida`. A falha de validação de qualquer outra tarefa vai para a seção **Falhas de tarefa** do relatório, e a análise segue.
- Um `ErroProvedor` (rede, HTTP, recusa ou resposta truncada) para a análise em qualquer tarefa.
- As tarefas de diagrama e de perguntas recebem a lista dos requisitos aceitos, para ligar os itens a eles.
- A tarefa `perguntas` também recebe o `checklist` das skills da entrevista, com `id` e `tema` de cada item. Para um tema que a transcrição não responde e cuja resposta muda um requisito ou um fluxo, o modelo gera uma pergunta e grava o id do tema no campo `tema` de `Pergunta`. Uma pergunta que não nasce de um tema fica sem `tema`. O Estúdio troca por vazio o `tema` que não está no checklist. O prompt não limita a quantidade: pede todas as perguntas de que a construção depende e que a transcrição não responde, com as que travam o começo da construção primeiro e sem repetir a mesma dúvida. A ordem vira a ordem dos ids e da rodada. Ele também pede uma dúvida por pergunta e o conteúdo da regra, não o nome do documento em que ela está: sem o conteúdo, a recomendação registra a pendência e quem tem a resposta.
- A tarefa `perguntas` separa o detalhe técnico das perguntas de negócio. O que só o time técnico responde sai como pergunta de natureza `tecnica`. Veja **Lacunas técnicas**, em [Questionamento](#questionamento).
- A tarefa `sugerir_rnf` recebe os requisitos aceitos, os RNF vigentes da cadeia de ciclos, as sugestões já recusadas na cadeia e os títulos das perguntas. Ela propõe requisitos não funcionais que a entrevista não citou, a partir da lista base da seção `rnf_base` do perfil de domínio. Nada vira requisito sem uma decisão sua. Veja **RNF sugerido**, em [Questionamento](#questionamento).
- O Estúdio zera o que o LLM não decide: o status do requisito volta a `rascunho`, `publicacoes` volta vazio, e os campos de resposta das perguntas ficam vazios.

**Verificação das fontes, por trecho.** `verificar_requisitos`, em `src/estudio/pipeline/fontes.py`, confere cada `Fonte` de cada requisito contra as transcrições redigidas:

- O trecho é normalizado (caixa, acentos e espaços) e precisa casar em fronteira de palavra.
- Se o trecho não está no segmento indicado, o Estúdio procura em todos os segmentos, primeiro os da mesma transcrição, e corrige a referência.
- Se o trecho não aparece em lugar nenhum, só aquela fonte sai. A remoção vai para a seção **Correções de fonte** do relatório.
- A verificação falha fechada. Um trecho que normaliza para menos de 8 caracteres ou menos de 3 palavras não vale como fonte.
- O requisito só é descartado quando não sobra nenhuma fonte e nenhuma decisão válida o sustenta. O descarte vai para a seção **Descartados** do relatório, com o motivo.

Diagramas e perguntas não têm fontes próprias. A rastreabilidade deles passa pelos requisitos ligados.

**Fase 2, sob a trava.** `consolidar` é determinística:

1. Transforma cada sugestão de RNF numa pergunta de decisão, até 5 (`MAX_SUGESTOES`). As sugestões além do limite saem, com aviso.
2. Troca os ids provisórios pelos definitivos, um prefixo por tipo (`RF`, `RNF`, `RN`, `PRC`, `SEQ`, `WFL`, `JOR`, `PRG`), e remapeia as referências cruzadas. Uma referência a item descartado ou inexistente sai e vira aviso.
3. Remove a dependência entre perguntas que fecha um ciclo. Sem isso, a fronteira nunca esvaziaria.
4. Marca candidatos a conflito: mesmo produto, mesmo ator e títulos com semelhança de 0,8 ou mais. Contra requisitos já gravados, só o requisito novo recebe a marca.
5. Renderiza cada diagrama. Só uma exceção do renderizador descarta o diagrama.
6. Escreve o relatório `entrevistas/<ENT>/analise.md`, com provedor, modelo e versão de cada prompt.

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

O questionamento adapta as skills `grilling`, `to-questionnaire` e `domain-modeling` de [mattpocock/skills](https://github.com/mattpocock/skills), de licença MIT. A `grilling` é a única que vive no repositório como skill: `src/estudio/skills/grilling/` guarda a versão adaptada, o original em `ORIGINAL.md` e a licença em `LICENSE`. Veja [Skills e perfil de domínio](#skills-e-perfil-de-domínio). O código do questionamento fica em `src/estudio/pipeline/questionamento.py`.

**Árvore e rodadas.** As perguntas formam uma árvore pelo campo `depende_de`. A fronteira é o conjunto das perguntas abertas para você cujas dependências não estão abertas nem suspensas. A lacuna técnica fica fora da fronteira e não conta como dependência pendente. Cada rodada pega a fronteira inteira, numerada, e cada pergunta traz uma recomendação. A próxima rodada abre quando nenhuma pergunta da rodada atual está aberta. Você pode responder parte da rodada.

**Natureza da pergunta.** A natureza diz quem responde. Uma pergunta de natureza `fato` passa pelas fontes antes de chegar a você. Só uma pessoa responde a uma pergunta de natureza `decisao`. Só o time técnico responde a uma pergunta de natureza `tecnica`, e ela nunca chega a você. Veja **Lacunas técnicas**, adiante.

**Busca de fatos nos conectores.** O caminho entre a configuração e a resposta é este:

1. `Estudio.configurado` chama `ConfiguracaoStore.montar_conectores`, em `src/estudio/config/store.py`. O método monta as fontes habilitadas, o rastreador e a wiki escolhidos na tela **Configurações**, com `ESTUDIO_FONTES`, `ESTUDIO_RASTREADOR` e `ESTUDIO_WIKI` por cima. Cada conector sai de `montar_conector`, em `src/estudio/connectors/registry.py`. Sem configuração salva, os três são `fake`. Veja [Configuração salva](#configuração-salva). As fontes valem para a instalação, e não para um projeto. O chat usa as mesmas, como descreve **Busca nas fontes**, em [Entrevista por chat](#entrevista-por-chat).
2. `iniciar_questionamento` chama `resolver_fatos` antes de abrir a rodada 1. `responder_perguntas` chama de novo quando a rodada atual fecha. `confirmar_alteracao` chama quando a alteração reabre ou cria perguntas.
3. Para cada pergunta de fato da fronteira, `buscar_em_todas` consulta todas as fontes em paralelo com o título da pergunta. Ela intercala os resultados e corta o total em 5.
4. Com resultados, o LLM recebe a tarefa `resolver_fato`, com os resultados e os requisitos que a pergunta afeta. A resposta só vale se `resolvida` é verdadeiro, a resposta não é vazia, e a `evidencia` é a URL ou a ref de um dos resultados. A pergunta passa a `resolvida_por_fonte`, com `respondida_por` igual a `sistema`, a menos que o código confirme uma contradição entre a fonte e um requisito. Veja **Fonte que contradiz um requisito**, adiante.
5. Sem resultado válido, a pergunta vira `decisao`. O corpo ganha o prefixo "fato não encontrado nas fontes". Se uma fonte falhou com `ErroConector`, o prefixo também diz "sem resposta de", com o nome da fonte e a causa. Assim você sabe que a resposta pode estar numa fonte fora do ar.
   Sem nenhuma fonte, como com `ESTUDIO_FONTES=` vazia, a pergunta de fato também vira `decisao`, e o corpo ganha a marca `**[nenhuma fonte de conhecimento configurada; confirme ou corrija a recomendação]**` (`MARCA_SEM_FONTE`, em `src/estudio/pipeline/questionamento.py`). Você recebe a pergunta com a recomendação do modelo e confirma ou corrige. O teste `test_sem_fonte_configurada_o_fato_vai_a_area_com_a_recomendacao_e_sem_dizer_que_buscou`, em `tests/core/test_questionamento.py`, cobre o caso: a pergunta não diz que buscou em fonte nenhuma.
6. O laço repete enquanto a fronteira tiver fatos, porque resolver um fato pode liberar outro.

Uma exceção de fonte que não é `ErroConector` é defeito e sobe.

**Fonte que contradiz um requisito.** `resolver_fatos` recebe `requisitos`, um mapa de id para requisito. A tarefa `resolver_fato` vê, em `requisitos`, os que a pergunta afeta (`Pergunta.afeta`) e que não estão rejeitados, com `id`, `titulo`, `descricao` e `criterios_aceite`. O prompt pede, em `contradicoes`, cada caso concreto em que a fonte e um requisito mandam fazer coisas diferentes. `_contradicoes_confirmadas`, em `src/estudio/pipeline/questionamento.py`, aceita só a contradição cujos dois trechos estão no texto. O `trecho_requisito` precisa estar no título, na descrição ou nos critérios do requisito citado, e o `trecho_fonte`, no resultado que respondeu. A conferência é a de `trecho_presente`, com fronteira de palavra, pelo menos 8 caracteres e pelo menos 3 palavras.

Com uma contradição confirmada, a pergunta não vira `resolvida_por_fonte`. Ela vira `decisao` e segue `aberta`. O corpo ganha a marca `**[a fonte e o requisito não valem juntos]**` (`MARCA_FONTE_CONTRADIZ`), os dois trechos, o caso e a fonte. As opções são "Vale o que a fonte diz: …", "Vale o que está em <ids>, e a fonte está desatualizada." e `NAO_SEI`. A recomendação é a primeira opção. O código descarta sem registro a contradição que não se confirma, e a pergunta fica resolvida pela fonte.

**Lacunas técnicas.** Uma lacuna técnica é uma pergunta de natureza `tecnica`: algo que quem vai construir precisa saber e só o time técnico sabe. Ela cobre, por exemplo, de qual sistema vem um dado, como é a integração, onde o arquivo fica guardado, qual o mecanismo de segurança e qual a stack. O prompt `perguntas.md`, desde a versão 1.5.0, manda gerar essa natureza. O prompt manda gerar uma para cada sistema, integração, base de dados, planilha ou política que o time técnico precisa e que a transcrição não detalha. O `corpo` cita o segmento que revela a lacuna, e a `recomendacao` é a solução técnica mais provável. O prompt também proíbe a pergunta de negócio de depender de uma `tecnica`.

A lacuna é uma `Pergunta` com id `PRG-NNNN`, `afeta` e o arquivo `perguntas/<id>.yaml`. Não existe modelo novo. Duas funções de `src/estudio/pipeline/questionamento.py` concentram a regra:

- `da_area` devolve as perguntas que você responde: todas, menos as `tecnica`. `fronteira`, `progresso` e a contagem de pendentes do painel partem dela. A lacuna nunca entra numa rodada, no questionário exportado nem no andamento das perguntas.
- `trava` diz se uma pergunta trava: ela está `aberta` ou `suspensa` e não é `tecnica`. `bloqueios`, `fronteira`, a cascata do impacto, a árvore de decisão e a tela do questionamento usam essa função. Uma lacuna aberta não bloqueia a conclusão, e não trava a pergunta de negócio que dependa dela.

A lacuna aparece em três lugares:

- Na seção **Lacunas técnicas** do `AGENTS.md`, a porta de entrada do agente que constrói. Veja [Workspace versionado](#workspace-versionado-fonte-de-verdade-dos-artefatos).
- No cartão **Lacunas técnicas** da tela **Questionamento**, com o selo **Técnica** e o ícone `plug`.
- Na árvore de decisão. A lacuna não tem rodada, então, quando não depende de outra pergunta, fica no grupo **Sem rodada**.

**O técnico fica fora do Estúdio no MVP.** A decisão do MVP é não criar uma entrevista técnica. O técnico leva o `AGENTS.md` e as lacunas para o próprio ciclo de desenvolvimento com um modelo de linguagem. O artefato já entrega o valor que importa, que é chegar a quem constrói, sem uma máquina de estados nova. O custo é que o Estúdio não recebe a resposta. Depois que o questionamento começa, nenhum caso de uso responde, fecha ou descarta uma lacuna. Ela continua `aberta` no `AGENTS.md` e na tela. Veja [Lacunas abertas](ROADMAP.md#o-time-técnico-não-responde-às-lacunas-técnicas-dentro-do-estúdio).

**Respostas.** `responder` aceita três formas. "sim" e variantes como "ok" e "de acordo" aceitam a recomendação. Um número escolhe a opção. Qualquer outro texto é a resposta. Cada resposta vira uma `Decisao` no formato ADR, em `decisoes/DEC-NNNN.md`.

**Incorporação.** Para cada decisão, `incorporar` chama o LLM com os itens que a pergunta afeta e recebe as novas versões. A função aplica estas regras na fronteira:

- Só voltam itens que estavam entre os afetados.
- O requisito mantém `id`, `tipo`, `categoria_rnf`, `status`, `fontes` e `publicacoes` originais.
- O id da decisão entra em `decisoes` de cada requisito alterado.
- Conflitos só podem sair, nunca entrar. Os requisitos ligados a um diagrama também só podem sair.
- A saída ganha `revogados`: os ids dos requisitos afetados que a decisão tira do escopo. Um id fora dos afetados não vale. O serviço leva cada um a `rejeitado` pelas transições que já existem: `revisar`, se o requisito estava aprovado, e depois `rejeitar`. A decisão guarda os ids em `Decisao.revoga`. Não existe transição direta de `aprovado` a `rejeitado`, porque ela daria um jeito de rejeitar um requisito aprovado sem registrar decisão. Se a entrevista dona estava `aceita`, ela volta a `em_questionamento`.
- Quando uma decisão nova substitui a que revogou e já não revoga o requisito, ele volta a `rascunho` pela transição `restaurar`, que só o caso de uso dispara. O evento de auditoria é `requisito.restaurado`. A função pura `eventos_da_decisao` decide a ordem dos eventos.
- A `Decisao` guarda a recomendação da pergunta em `recomendacao`. O LLM da incorporação passa a ver o valor que "confirmo a recomendação" quer dizer.

As decisões, as perguntas, as novas versões e os termos de glossário entram num único commit.

**RNF sugerido.** Cada sugestão da tarefa `sugerir_rnf` vira uma pergunta de decisão com o título "RNF sugerido pelo modelo: …?". O corpo diz "Sugestão do modelo: não foi dito na entrevista". As opções são adotar o requisito como está, com os valores sugeridos, ou não adotar. A pergunta depende de todas as perguntas do LLM, então cai na última rodada. Um valor sugerido leva a marca "(valor sugerido, a confirmar com a área)", e adotar como está retira a marca. A prioridade fica em `should` ou `could`. Na resposta, `materializar_rnf`, em `src/estudio/pipeline/questionamento.py`, cria o RNF com a decisão em `decisoes`, revisa um RNF já aprovado ou o rejeita. Numa resposta em texto livre, a tarefa do LLM `materializar_rnf` lê o texto e decide se adota e com que valores. No questionário exportado, essas perguntas ficam no tema "RNF sugeridos pelo modelo".

**Rascunho.** A tela grava o que a pessoa marca ou escreve como rascunho da pergunta, sem responder. `salvar_rascunho` passa o texto pelo redator e grava no máximo um commit por pergunta a cada 30 segundos (`INTERVALO_RASCUNHO`). O rascunho volta à tela para quem continuar a rodada. O commit do rascunho também grava um evento, porque nenhum commit entra sem trilha. Quando o rascunho ganha um autor novo, o evento é `pergunta.rascunho`. Quando o mesmo autor salva de novo ou apaga o texto, o evento é `pergunta.rascunho_gravado`, com a ação e o número de caracteres, sem o texto. As duas ações ficam separadas.

Quando a pessoa sai da página, `rascunho.js` manda o texto pendente por `sendBeacon`, com `forcar`, e o rascunho grava sem esperar os 30 segundos. Cada pessoa faz no máximo um commit forçado por pergunta a cada 5 segundos (`INTERVALO_FORCADO`). Acima disso, `Pendentes`, em `src/estudio/store/rascunhos.py`, grava o texto já redigido em `<dados>/rascunhos/<projeto>/<PRG>.json`, fora do Git, com troca atômica do arquivo. A tela do questionamento, a árvore, a página da entrevista e a retomada mostram esse pendente por cima do rascunho gravado. O próximo commit de rascunho leva o texto para a pergunta, com o autor certo, e apaga o pendente. O envio da resposta também o apaga. Assim, o excesso nunca entra no commit de outra pessoa nem some quando a transação de outra pessoa falha.

**Alteração de resposta.** Você pode trocar uma resposta registrada, com a entrevista em `em_questionamento` ou `aceita`. O código do impacto fica em `src/estudio/pipeline/impacto.py`. A alteração tem duas fases:

1. `avaliar_alteracao` pede ao LLM um veredicto, `manter` ou `reabrir`, para cada pergunta com resposta que depende da alterada. O LLM pode propor até 3 perguntas novas. Uma pergunta sem veredicto reabre, porque falhar fechado é mais seguro. A função simula a cascata sem gravar e guarda a avaliação na memória do processo por 30 minutos.
2. `confirmar_alteracao` aplica exatamente a avaliação, se as perguntas não mudaram desde ela. A decisão nova substitui a anterior. O que o veredicto manda reabrir reabre. Uma resposta abaixo de uma pergunta pendente fica `suspensa`: ela guarda a resposta e só volta a valer quando o pré-requisito tem resposta de novo. Os requisitos aprovados que citam a decisão substituída voltam a rascunho pela transição `revisar`. A prévia conta esses requisitos no indicador **Perdem a aprovação**. Numa pergunta de RNF sugerido, a confirmação também pode rejeitar o RNF. A entrevista volta a `em_questionamento`.

**Confronto das regras.** Antes da conclusão, o Estúdio procura o que faria duas pessoas construírem versões diferentes a partir do mesmo texto: duas regras que mandam fazer coisas diferentes no mesmo caso, e um caso que nenhuma regra responde. Uma passada é uma chamada da tarefa `confrontar`. O código fica em `src/estudio/pipeline/confronto.py`, o prompt é `confrontar.md`, e `Estudio._confrontar` monta as regras e chama `confrontar`.

- `_confrontar` só chama o LLM quando nenhuma pergunta da área trava (`trava`). Ele roda em três pontos: `iniciar_questionamento`, `responder_perguntas` quando a rodada atual fecha, e `confirmar_alteracao`.
- O LLM lê os requisitos da entrevista que não estão rejeitados, as decisões vigentes dela, os fatos que as fontes resolveram, os diagramas ligados a esses requisitos, o glossário e as perguntas que a área já recebeu, com a resposta. Os requisitos aprovados da cadeia de ciclos e as verdades vigentes entram só como contraste, e esta etapa não os muda.
- O LLM devolve `SaidaConfrontar`, em `src/estudio/pipeline/tarefas.py`: até 6 `achados` e até 20 `cenarios`. O contrato recusa uma contradição com menos de duas citações distintas.

Cada item que o LLM devolve segue um destino:

- Um achado de `tipo` `contradicao` ou `lacuna` vira uma `Pergunta` de natureza `decisao`. O corpo traz a marca "[regras que não valem juntas]" ou "[caso sem resposta]", o caso e o que cada item citado diz hoje. O campo `afeta` lista os requisitos citados e os que as decisões citadas afetam. As opções são as do LLM e `NAO_SEI`.
- As perguntas novas abrem uma rodada nova. Nenhuma tem `depende_de`. Por isso `bloqueios` as lista como `PerguntaPendente`, e `aceitar` recusa até alguém responder.
- Um cenário vira um critério de aceite em Gherkin, com `Dado`, `Quando` e `Então`, num requisito em `rascunho` da entrevista. Ele não gera pergunta. A pessoa o lê no desfecho, em **Conteúdo dos requisitos**, antes de concluir. Um critério que o requisito já tem não entra de novo.

O código descarta, com o motivo, o item que:

- cita um id que não está no contexto;
- cita um trecho que não está no texto do item (`trecho_presente`);
- não cita nenhum requisito, decisão ou fato que a passada confere: todos na primeira passada, e só os que mudaram na segunda;
- é um achado cujo título, sem acento nem caixa, repete o de uma pergunta da entrevista;
- é um cenário cujo requisito não está em rascunho na entrevista, ou cujo critério não tem `Dado`, `Quando` e `Então`.

**Limite de passadas.** O confronto faz uma passada completa e mais uma só sobre o que mudou. `Entrevista.confronto`, um `Confronto`, guarda `passadas` e `impressao`. A impressão é o sha256 de cada requisito da entrevista (sem `status`, `publicacoes`, `fontes` nem `conflitos`), de cada decisão vigente e da resposta de cada fato. O Estúdio a grava no fim da passada, já com os critérios que a passada acrescentou. Por isso esses critérios não contam como mudança.

- Sem `confronto`, a passada olha tudo.
- Com `passadas` abaixo de `MAX_PASSADAS`, que vale 2, a passada olha só os itens cuja impressão mudou, e o contexto traz `mudaram`. Sem mudança, nada roda.
- Com `passadas` igual a `MAX_PASSADAS`, nada roda.
- `liberar_passada` volta `passadas` a `MAX_PASSADAS - 1`. `confirmar_alteracao` a chama antes de confrontar, e a conclusão a chama ao gravar. Assim, depois de alterar uma resposta ou de concluir, vale mais uma passada sobre o que mudou.
- A reanálise apaga `confronto`, e o limite volta ao começo.

O campo é opcional. Uma entrevista gravada antes dele é lida sem `confronto`.

**"Não sei".** `NAO_SEI`, o texto "Não sei: registrar como ponto em aberto.", é a última opção de toda pergunta do confronto e de toda pergunta em que a fonte contradiz um requisito. Nessas perguntas, `interpretar` também trata "não sei" digitado como essa opção, com ou sem ponto final. A resposta grava uma `Decisao`, e a pergunta passa a `respondida`. Por isso ela não trava a conclusão. Numa resposta nova, `_incorporar` devolve antes de chamar a incorporação, e nenhum requisito muda. A decisão aparece em **Decisões vigentes** do desfecho. Uma alteração que troca uma resposta por "Não sei" ainda pode chamar a incorporação, porque a decisão anterior pode ter mudado requisitos.

**Auditoria do confronto.** Cada passada que roda grava o evento `questionamento.confrontar`, com o rótulo "Regras confrontadas" na tela. Os detalhes são `passada`, `perguntas` (os ids das perguntas novas), `criterios_em` (os ids dos requisitos que ganharam critério) e `descartes` (um texto por item descartado, com o motivo).

**O que o confronto não faz.** Ele só compara o que a entrevista já tem por escrito. Não acha a regra que ninguém disse nem escreveu, e pode deixar passar um caso. A conferência das citações garante que o item cita texto que existe, e não que a lista está completa. Uma entrevista que já tinha todas as perguntas respondidas antes desta versão só é confrontada quando alguém altera uma resposta.

**Questionário.** Ao abrir uma rodada com perguntas, o Estúdio grava `questionarios/<ENT>-rodada-NN.md` no workspace. A tela oferece o download para resposta assíncrona. O Estúdio não importa o arquivo respondido.

**Pendências para concluir.** `bloqueios`, em `src/estudio/pipeline/questionamento.py`, lista o que impede a conclusão: pergunta aberta ou suspensa, conflito entre dois requisitos que não estão rejeitados e requisito funcional sem critério de aceite. Só a pergunta que `trava` conta, então a lacuna técnica aberta não bloqueia. A tela mostra a lista como **Pendências**, e `Estudio.aceitar` recusa com `ConfirmacaoBloqueada` enquanto ela não está vazia. Não há confirmação em separado nem trava de rejeição: você pode rejeitar um requisito em rascunho em qualquer situação da entrevista. Veja [Conclusão da entrevista](#conclusão-da-entrevista).

**Dona do requisito.** A conclusão e a publicação valem só para os requisitos de que a entrevista é dona. `entrevista_dona`, em `src/estudio/servicos.py`, decide a dona pelas fontes. Sem fonte, pelas decisões da sugestão de RNF e, por último, pelas outras decisões. Um rascunho que vem desta e de outra entrevista fica sem dona, e nenhuma conclusão o aprova. A tela da entrevista avisa esses casos.

## Conclusão da entrevista

Concluir é o fechamento da entrevista de negócio. `Estudio.aceitar` exige a entrevista em `em_questionamento` e sem pendências. Qualquer pessoa logada conclui, inclusive quem respondeu às perguntas. Não há confirmação em separado, devolução nem aprovação por outra pessoa. O nome `aceitar` ficou no código, na rota `/aceitar` e na tag `aceite/<ENT>`. A tela diz **Concluir entrevista**.

A conclusão recusa nestes casos:

- `ConfirmacaoBloqueada`: `bloqueios` ainda lista uma pendência. A página diz "A entrevista ainda tem pendências".
- `DesfechoDesatualizado`: o desfecho que você leu na tela não é mais o de agora. A tela manda o sha256 do desfecho que leu, e o Estúdio o compara com o de agora.

O desfecho não é gravado antes de concluir. `Estudio.desfecho` o calcula na hora, a partir das decisões e dos requisitos da entrevista, e a tela o mostra. A conclusão grava o texto em `entrevistas/<ENT>/desfecho.md`. O evento `entrevista.aceitar` guarda uma impressão digital do conteúdo de cada requisito, inclusive dos rejeitados, e de cada decisão. Numa conclusão seguinte da mesma entrevista, `mudancas_desde_o_aceite` compara a impressão de agora com a gravada, e a tela lista a diferença em **O que mudou desde a última conclusão**.

A conclusão roda como tarefa, com as etapas `aceite_processos`, `aceite_sequencias`, `aceite_workflows`, `aceite_jornadas` e `gravar`:

1. O LLM gera os diagramas definitivos a partir do desfecho e dos diagramas do projeto ligados aos requisitos dele, pelo prompt `aceite.md`. Os diagramas da conversa por chat não entram. O código fica em `src/estudio/pipeline/definitivos.py`.
2. Sob a trava, o Estúdio confere que os requisitos, as decisões e os diagramas não mudaram durante a geração. Se mudaram, nada é concluído.
3. Num único commit, os rascunhos da entrevista dona passam a `aprovado` pela transição `aprovar`, os diagramas definitivos substituem os da conclusão anterior, e o Estúdio grava `entrevistas/<ENT>/desfecho.md` e `entrevistas/<ENT>/aceite.yaml`. A entrevista passa a `aceita`.
4. A tag `aceite/<ENT>` marca o commit. A partir da segunda conclusão da mesma entrevista, a tag ganha o número: `aceite/<ENT>-2`.
5. Com o envio automático ligado, o Estúdio envia o repositório e a tag ao remoto. Veja **Envio ao remoto**, abaixo.

O modelo `Aceite`, em `src/estudio/domain/models.py`, guarda a tag, quem concluiu (`aceito_por`) e quando, o sha256 do desfecho, os requisitos e os diagramas definitivos. O campo `auditoria_hash` guarda o hash do evento `entrevista.aceitar` e ancora a conclusão na cadeia da auditoria. As conclusões gravadas antes dele ficam sem o campo. A transição `aprovar` do requisito só roda dentro da conclusão. `transicionar_requisito` recusa `aprovar` e `revisar`, os eventos de `SO_NO_CASO_DE_USO`, e a tela só oferece **Rejeitar**.

**Envio ao remoto.** A tela **Configurações › Repositório Git** define o provedor (`azure_repos`, `github`, `gitlab` ou `generico`), um modelo de URL com `{projeto}`, a credencial e o envio automático na conclusão. O modelo exige `https`. O `http` só vale para `localhost`, em testes. A credencial fica cifrada no cofre e vai ao `git` por `http.extraHeader`, nunca na URL. O Estúdio mantém o `origin` de cada projeto igual ao modelo. Quando ele troca um `origin` posto à mão, grava o evento `projeto.trocar_origin`. Cada envio grava `entrevista.enviar`, e o estado do envio da tag é `enviado`, `falhou`, `sem_remote` ou `pendente`. Você reenvia pela tela de conclusão, com `POST /enviar`. O `git` roda com prazo, e no prazo o Estúdio mata a árvore inteira de processos, com `src/estudio/store/processos.py`.

## Publicação

A publicação é opcional e pode se repetir. `Estudio.publicar` exige a entrevista em `aceita`. O método publica os requisitos em `aprovado` de que a entrevista é dona. Diagramas não são publicados.

Para cada requisito:

1. O rastreador cria ou atualiza o item. O rótulo `req-<ID>` torna a operação idempotente.
2. A wiki cria ou atualiza a página `<projeto>/requisitos/<ID>`, com o corpo Markdown do requisito sem o front matter.
3. O requisito guarda os links no campo `Requisito.publicacoes`. A situação dele não muda.

O campo `publicacoes` é um `dict[str, str]` de destino para URL. A publicação grava as chaves `rastreador` e `wiki`. Com os conectores fake, as URLs começam com `memoria://`. A análise zera o campo. A incorporação e a transição `revisar` o mantêm. O corpo do `.md` do requisito mostra os links na seção **Publicações**.

O Estúdio chama o rastreador e a wiki antes do commit, sem segurar a trava do workspace. Se uma chamada falha no meio, o workspace não muda. Se outra operação gravou no projeto durante o envio, a publicação recusa com `ProjetoMudou` e também não grava. Nos dois casos, os itens já enviados ficam no destino, e a próxima tentativa os atualiza, porque as duas portas são idempotentes.

A publicação não muda o estado da entrevista. Depois do commit, ela envia o repositório ao remoto pelo mesmo caminho da conclusão.

## Tarefas em segundo plano

As telas estimam cerca de 5 minutos para uma análise com o modelo real e de 1 a 4 minutos para uma rodada de respostas. Na medição com o `claude-opus-5-5`, a análise de uma transcrição levou 281 s, e as respostas da rodada 1 levaram 278 s, acima da estimativa da tela. Uma requisição HTTP presa esse tempo deixa a pessoa sem retorno e sem poder sair da página. Por isso, os casos de uso longos rodam numa fila do processo, e uma página acompanha o progresso. O código fica em `src/estudio/tarefas.py`, `src/estudio/progresso.py` e `src/estudio/web/rotas/tarefas.py`.

**O que roda fora da requisição.** Estas ações submetem uma tarefa e redirecionam com 303 para `/tarefas/{id}`. As etapas previstas de cada tipo estão em `ETAPAS`, em `src/estudio/web/rotas/entrevistas.py`.

| Tipo | Ação | Etapas previstas |
| --- | --- | --- |
| `analisar` | Analisar as transcrições. | `requisitos`, `processos`, `sequencias`, `workflows`, `jornadas`, `perguntas`, `sugerir_rnf`, `glossario` e `gravar`. |
| `analisar_conversa` | Analisar a conversa por chat encerrada. | As mesmas de `analisar`. |
| `propor_verdades` | Propor as verdades de uma entrevista de fundação, de uma transcrição ou de uma conversa encerrada. | `verdades` e `gravar`. |
| `propor_skill` | Propor a skill de uma entrevista de skill do projeto, de uma transcrição ou de uma conversa encerrada. | `skill_projeto` e `gravar`. |
| `iniciar_questionamento` | Resolver os fatos, confrontar as regras e abrir a rodada 1. | `resolver_fato`, `confrontar` e `gravar`. |
| `responder` | Registrar as respostas de uma rodada. | `incorporar_resposta`, `materializar_rnf`, `avaliar_impacto`, `resolver_fato`, `confrontar` e `gravar`. |
| `avaliar_alteracao` | Avaliar o impacto de uma resposta alterada, sem gravar. | `avaliar_impacto`. |
| `confirmar_alteracao` | Aplicar a alteração avaliada. | `incorporar_resposta`, `materializar_rnf`, `resolver_fato`, `confrontar` e `gravar`. |
| `aceitar` | Concluir a entrevista. | `aceite_processos`, `aceite_sequencias`, `aceite_workflows`, `aceite_jornadas` e `gravar`. |
| `publicar` | Publicar a entrevista. | `publicar` e `gravar`. |
| `enviar` | Reenviar a conclusão ao remoto. | `enviar`. |
| `testar_llm:<perfil>` | Testar um perfil de LLM, na tela **Configurações**. | `teste_conexao`. |

O teste de uma conexão de fonte, rastreador ou wiki roda na própria requisição, porque é uma busca curta que só lê. As falas da conversa por chat também não passam por esta fila. Elas têm a fila própria descrita em [Entrevista por chat](#entrevista-por-chat).

**Estado e progresso.** Uma `Tarefa` é imutável e só muda pelo reducer `aplicar`, com os eventos `Iniciou`, `EtapaIniciou`, `PediuCancelamento`, `Concluiu`, `Falhou` e `Cancelou`. Os estados são `na_fila`, `rodando`, `concluida`, `falhou` e `cancelada`. Um evento que não vale no estado atual levanta `ValueError`.

Os casos de uso não conhecem a web. Eles chamam `progresso.notificar(etapa)` antes de cada chamada ao LLM e antes de gravar. `LLMAuditado`, em `src/estudio/servicos.py`, avisa o nome da tarefa do LLM, e os casos de uso avisam `gravar` e `publicar`. O `Executor` instala um ouvinte com `progresso.ouvindo`, guardado num `ContextVar`, e traduz cada aviso num `EtapaIniciou`. Uma etapa fora da lista prevista entra no fim. O campo `chamadas` conta os avisos de cada etapa, inclusive a nova tentativa do LLM.

O `Executor` tem uma fila e 2 threads daemon. Uma thread presa numa chamada ao LLM não segura a saída do processo. Cada evento grava `<dados>/tarefas/<id>.json` num arquivo temporário, trocado por `os.replace`. As leituras vêm da memória. Se a gravação falha, o estado em memória continua valendo, e a falha vai para o log.

**Página da tarefa.** `/tarefas/{id}` desenha `tarefa.html`, com a barra, as etapas, o tempo decorrido e o resultado. `?formato=json` devolve o mesmo estado, e `tarefas.js` consulta essa URL para atualizar a página sem recarregar. No fim, a página mostra a mensagem do `Resultado` e o botão **Ver o resultado**, que leva ao link do resultado. `/tarefas/ativas` devolve as tarefas da pessoa, ativas ou terminadas há até 15 minutos. Com ela, `tarefas.js` desenha o selo no topo das telas e mostra a notificação de término, mesmo depois de a pessoa trocar de página. O `sessionStorage` do navegador evita avisar duas vezes a mesma tarefa. Na primeira consulta de cada página, as tarefas terminadas que ainda não foram avisadas viram um aviso só, o da mais recente, com o sufixo "Mais N tarefas terminaram." (no singular, "Mais 1 tarefa terminou."). Nas consultas seguintes, cada término novo gera o seu aviso.

Todo usuário logado abre uma tarefa de projeto, como abre o projeto. Só quem a iniciou vê o desfecho: a mensagem, o link, a falha e o resultado. Para os outros, `_obter`, em `src/estudio/web/rotas/tarefas.py`, apaga esses campos, e a página mostra o tipo, o título, o estado, as etapas e o projeto, com uma nota de que os detalhes são restritos. O teste de LLM, sem projeto, só aparece para quem o iniciou.

**Uma tarefa por projeto.** `Executor.submeter` recusa com `TarefaEmAndamento`, que vira 409, quando o projeto já tem uma tarefa ativa. A fase do LLM roda fora da trava do workspace. Uma segunda tarefa no mesmo projeto pagaria as chamadas ao LLM para depois esbarrar na primeira, com `ProjetoMudou` ou com uma transição que já não vale.

As escritas síncronas no projeto chamam `exigir_projeto_livre`, em `src/estudio/web/base.py`: upload, nova entrevista, nova entrevista de fundação, nova entrevista de skill do projeto, troca de skills, transição de requisito, cadastro e encerramento de verdade, cadastro e remoção de termo do glossário, nova conversa, novo ciclo, início da conversa, confirmação do enquadramento, descarte da conversa, adoção das verdades e adoção da skill. Em vez de esperar minutos pela trava, elas recusam com a mesma `TarefaEmAndamento`. A mensagem diz qual tarefa roda, quem a iniciou e a que horas. `/conversa/falas`, `/conversa/ilustrar` e `/conversa/responder` não chamam a função, e a conversa segue durante uma tarefa do projeto. O rascunho automático não vira erro: a rota responde `gravado: false`, e a tela tenta de novo em 15 segundos. As telas da entrevista mostram o aviso da tarefa em andamento e desabilitam os botões de envio.

**Fase longa fora da trava.** `responder_perguntas`, `confirmar_alteracao` e `publicar` fazem as chamadas ao LLM, às fontes e ao rastreador sem segurar `Workspace.exclusivo`. Toda leitura de arquivo do projeto também toma essa trava. Com a trava presa durante o LLM, a página de progresso e as telas do projeto ficariam paradas por minutos.

O context manager `_fase_longa`, em `src/estudio/servicos.py`, guarda o HEAD do workspace no início. Antes de gravar, o caso de uso chama `travar_se_inalterado`, que pega a trava e compara o HEAD. Se outra operação fez commit no meio, a função levanta `ProjetoMudou`, e nada desta operação é gravado. A página da tarefa mostra "O projeto mudou durante a tarefa", com status 409. Os rascunhos continuam salvos. Sem essa conferência, a gravação escreveria perguntas e requisitos calculados sobre um estado velho.

`analisar_entrevista` e `iniciar_questionamento` também chamam o LLM fora da trava. Elas não comparam o HEAD. Em vez disso, conferem a transição da entrevista de novo dentro da transação. A conclusão (`aceitar`) confere a transição e também que os requisitos, as decisões e os diagramas da entrevista não mudaram durante a geração dos diagramas definitivos.

**Cancelamento.** Só quem iniciou a tarefa cancela. Na fila, a tarefa cancela na hora. Rodando, o pedido marca `cancelamento_pedido`, e o ouvinte levanta `progresso.Cancelada` no próximo aviso de etapa. Como os casos de uso avisam antes de chamar o LLM e antes de gravar, o cancelamento nunca interrompe uma gravação, e a tarefa cancelada não faz commit. As chamadas já feitas ao LLM ficam no log de auditoria e no custo. A publicação não cancela, porque o envio ao rastreador e à wiki não volta atrás. O envio ao remoto também não cancela, porque o `push` não volta atrás. O teste de LLM também não cancela. As três rotas submetem a tarefa com `cancelavel=False`.

**Falha e reinício.** Uma exceção no trabalho vira `FalhaTarefa` por `erros.descrever`, a mesma tradução das páginas de erro: status, título e detalhe, sem stack trace. Nenhuma thread sobrevive a um reinício. Ao abrir, `ArmazemTarefas` marca como `falhou` toda tarefa que ficou ativa no disco, com o título "Tarefa interrompida". A pessoa roda a operação de novo.

## Formatos de dados

- `src/estudio/domain/models.py` é o contrato. Não duplique formatos em outro lugar. Os modelos são imutáveis e recusam campo extra.
- `src/estudio/pipeline/tarefas.py` só embrulha os tipos do contrato na saída de cada tarefa do LLM.
- `src/estudio/domain/states.py` tem as únicas transições válidas.

## Workspace versionado (fonte de verdade dos artefatos)

Cada projeto é um repositório Git em `data/workspaces/<projeto>/`. A variável `ESTUDIO_DADOS` troca a pasta `data`. Cada caso de uso grava num único commit, com a pessoa logada como autora e o e-mail `<login>@estudio.local`. O histórico e o diff de cada artefato vêm do Git.

Um workspace depois de concluir uma entrevista de negócio e de adotar uma de fundação e uma de skill tem esta forma. A árvore mostra um arquivo de cada tipo, com o primeiro id. `verdades.yaml` fica na pasta da entrevista de fundação, e `skill.yaml`, na da entrevista de skill. `analise.md`, `desfecho.md` e `aceite.yaml` ficam na da entrevista de negócio.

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
			desfecho.md
			aceite.yaml
			verdades.yaml
			skill.yaml
	verdades/
		VRD-0001.md
	skills/
		cobranca/
			SKILL.md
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
	auditoria/
		eventos.jsonl
```

Para listar os arquivos de um workspace real, rode `git -C data/workspaces/<projeto> ls-files`.

- `AGENTS.md` é o índice para agentes. `transacao` o regenera em todo commit. Ele lista as perguntas abertas, as lacunas técnicas abertas e as suspensas. A seção **Lacunas técnicas** traz, de cada lacuna, o id com link para `perguntas/<id>.yaml`, a entrevista, o título, a recomendação e o que ela afeta. A tabela **Perguntas abertas** não repete as lacunas. Uma pergunta suspensa tem resposta guardada, mas um pré-requisito dela foi reaberto. A tabela de diagramas tem a coluna **Situação**: `definitivo`, com a tag do aceite, ou `não é insumo`, para o diagrama da análise ou de um aceite anterior. O arquivo também diz que só a verdade de `verdades/<VRD>.md` com status vigente vale, e a tabela **Skills do projeto** lista cada skill aceita, com a versão e quando usá-la. A seção **Quando faltar informação** manda o agente procurar nos arquivos e, se a resposta não estiver lá, perguntar ao engenheiro em vez de inventar. `CLAUDE.md` tem só a linha `@AGENTS.md`.
- `desfecho.md` é o desfecho concluído, gravado na conclusão. `aceite.yaml` é o registro da conclusão, com a tag. Veja [Conclusão da entrevista](#conclusão-da-entrevista).
- As tags `aceite/<ENT>` marcam os commits de conclusão. Para listar, rode `git -C data/workspaces/<projeto> tag --list "aceite/*"`.
- `TRN-NNNN.md` é a transcrição redigida, um segmento numerado por linha. O front matter traz os metadados.
- `requisitos/<id>.md` guarda um requisito `RF-`, `RNF-` ou `RN-`. O front matter YAML é o dado canônico. O corpo é a versão legível, gerada a partir dele.
- Nos diagramas, o `.json` é o modelo canônico, e o `.bpmn` ou `.mmd` é a notação gerada. O `.md` traz a figura e a seção **Explicação**. No Mermaid, a figura é um bloco cercado `mermaid`, que o GitHub e o Azure DevOps desenham. Uma sequência longa vem em partes, e o `.md` ganha um bloco por parte, com o título **Parte k de n**, porque esses sites desenham um diagrama por bloco. `partes_mermaid` separa as partes pela linha `%% Parte k de n` do `.mmd`. No BPMN, a figura é um link para o `.bpmn`. Se o verificador acusa algo, o `.md` ganha a seção **Avisos do verificador**.
- `entrevista.yaml` guarda também o `tipo` da entrevista (`negocio`, `fundacao` ou `skill`) e as `skills` que a conduzem. Na de skill, `skill_alvo` traz o id e o nome da skill que ela escreve. Uma entrevista sem `skills` usa o perfil da instalação. O campo opcional `confronto` guarda o estado do confronto das regras. Veja **Confronto das regras**, em [Questionamento](#questionamento).
- `verdades/VRD-NNNN.md` guarda uma verdade do projeto, com o front matter YAML como dado canônico. `entrevistas/<ENT>/verdades.yaml` guarda a proposta da entrevista de fundação até a adoção. O primeiro só aparece depois do primeiro cadastro ou da primeira adoção de verdades, e o segundo, depois da primeira proposta. Veja [Verdades e entrevista de fundação](#verdades-e-entrevista-de-fundação).
- `skills/<id>/SKILL.md` guarda a versão vigente de uma skill do projeto, no formato padrão de skills de agentes. O trecho que sustenta cada item fica em `entrevistas/<ENT>/skill.yaml`, da entrevista que o cabeçalho da skill cita. Veja [Skills do projeto](#skills-do-projeto).
- `requisitos/<id>.md` ganha a seção **Verdades do projeto** quando o requisito cita verdades, e `perguntas/<id>.yaml` guarda o `tema` do checklist e a `verdade` que a pergunta levanta.
- `decisoes/` e `questionarios/` só aparecem depois da primeira resposta e da primeira rodada. Uma decisão guarda `recomendacao` e, quando revogou requisitos, `revoga`, com a seção **Requisitos revogados** no `.md`.
- `auditoria/eventos.jsonl` é o log de auditoria do projeto, só de acréscimo e encadeado por hash. Os eventos gravados fora de uma transação, como as chamadas ao LLM, entram no commit seguinte. Veja **Auditoria**, em [Segurança](#segurança).
- `Workspace.proximo_id` nunca devolve um id removido. Ele conta os arquivos do diretório, os do HEAD e os removidos em qualquer commit. Assim, a URL de um artefato removido nunca abre outro artefato.

O arquivo original de cada transcrição vai para `data/raw/<projeto>/<ENT>/<TRN>.<extensão>`. Essa pasta fica fora do Git, e o conteúdo dela não vai para o LLM. O rascunho que passa do limite de commits forçados fica em `data/rascunhos/<projeto>/<PRG>.json`, também fora do Git. A conversa por chat fica em `data/conversas/<projeto>/<ENT>.jsonl`, também fora do Git. A análise não apaga o arquivo. Só a expiração, o descarte e a abertura de outra conversa sobre um arquivo órfão o apagam. Veja **Rascunho**, em [Questionamento](#questionamento).

**Transação.** `Workspace.transacao`, em `src/estudio/store/workspace.py`, abre a trava, deixa o caso de uso escrever, regenera o `AGENTS.md`, roda `git add -A` e faz o commit. Uma exceção dentro do bloco roda `git reset --hard HEAD` e `git clean -fd`. O desfazer preserva as linhas do log de auditoria gravadas antes da transação, como as chamadas ao LLM. Escrita fora de transação levanta `ErroWorkspace`. Nenhuma transação grava um commit sem trilha: se as linhas que o log do projeto ganhou na transação não incluem um evento além de `llm.chamada`, ou incluem uma linha que não é evento válido, `transacao` levanta `SemAuditoria` e desfaz tudo. `Workspace.criar` faz a mesma checagem com o evento `projeto.criar` e apaga a pasta se a criação falha.

**Trava.** `Workspace.exclusivo` devolve um `threading.RLock` por diretório, guardado em memória. A trava só protege dentro de um processo. As gravações, a alocação de ids e as leituras de arquivo do projeto tomam a trava. `responder_perguntas`, `confirmar_alteracao` e `publicar` não seguram a trava durante as chamadas externas, como descreve **Fase longa fora da trava**, em [Tarefas em segundo plano](#tarefas-em-segundo-plano).

**Git.** O Estúdio chama o `git` por subprocess, com argumentos em lista e sem shell. Ele ignora a configuração global e a do sistema e desliga o prompt de credencial. O envio ao remoto está em **Envio ao remoto**, em [Conclusão da entrevista](#conclusão-da-entrevista). Cada caminho passa por `_relativo`, que recusa caminho absoluto, `..`, `:` e a pasta `.git`. Cada revisão passa por uma expressão regular.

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

**Sem o Edge.** A bancada levanta `EdgeAusente`, e o pytest marca como `skipped` cada teste que desenha. A suíte padrão, sem `-m visual`, nem coleta esses testes. Numa máquina sem o Edge, uma suíte verde não prova nada sobre o desenho.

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

**Telas.** A mesma ideia vale para a interface. `tests/web/telas.py` sobe o Estúdio real numa pasta temporária, monta um cenário de demonstração com o LLM fake e mede cada tela no Edge: rolagem horizontal, erros de console, inclusive violações de CSP, `pageerror` e as violações do axe-core 4.14.0. O axe-core vem de `tests/web/vendor/axe-core/` e entra na página por `page.evaluate`, que a CSP não bloqueia. A aplicação nunca o serve. `tests/web/test_telas_navegador.py` exige zero violação grave ou crítica, zero rolagem e zero erro nas 30 telas da lista `TELAS`, em 1440 e 390 px, nos layouts Cabine e TUI. `scripts/verificar_telas.py` percorre o fluxo inteiro e fotografa cada tela em quatro larguras. O cenário precifica os tokens do fake pela tabela do `claude-opus-5-5`, então o custo das telas de demonstração é uma estimativa.

## Portas e adaptadores

| Porta | Onde | Implementações | Como trocar |
| --- | --- | --- | --- |
| `LLM` | `src/estudio/llm/porta.py` | `claude_code` (CLI local do Claude Code), `fake` (determinística e offline), `anthropic` (Anthropic API ou Claude no Microsoft Foundry) e `openai_compat` (Foundry `/openai/v1`, Azure OpenAI, OpenAI e Ollama) | Configuração: tela **Configurações** ou `ESTUDIO_LLM_PROVEDOR`. |
| `FonteConhecimento` | `src/estudio/connectors/base.py` | `fake`, `confluence`, `jira`, `azure_wiki`, `azure_boards` e `databricks` (Unity Catalog e SQL Statement API) | Configuração: tela **Configurações** ou `ESTUDIO_FONTES`, uma lista separada por vírgula. |
| `RastreadorTrabalho` | `src/estudio/connectors/base.py` | `fake`, `jira` e `azure_boards` | Configuração: tela **Configurações** ou `ESTUDIO_RASTREADOR`. |
| `Wiki` | `src/estudio/connectors/base.py` | `fake`, `confluence` e `azure_wiki` | Configuração: tela **Configurações** ou `ESTUDIO_WIKI`. |
| `Autenticacao` | `src/estudio/web/auth.py` | `AutenticacaoDev`, com usuários de desenvolvimento, e `AutenticacaoEntra`, em `src/estudio/web/oidc.py`, com Microsoft Entra ID por OpenID Connect | Configuração: `ESTUDIO_AUTH`. Com `ESTUDIO_MODO_DEV=false`, o padrão é `entra`, e `ESTUDIO_AUTH=dev` faz `criar_app` levantar `ConfiguracaoInvalida`. |
| `Redator` | `src/estudio/pipeline/redact.py` | `RedatorRegexBR`, com expressões regulares para dados brasileiros | Falta código. `Estudio` usa `RedatorRegexBR` como padrão, e nenhuma variável escolhe outro redator. Azure AI Language PII não existe. |
| `Renderizador` | `src/estudio/pipeline/analisar.py` | `estudio.diagrams.renderizar` | Não muda entre sandbox e banco. |

Três classes pydantic-settings leem a configuração `ESTUDIO_*` das variáveis de ambiente e do `.env`: `ConfiguracaoWeb`, `ConfiguracaoLLM` e `ConfiguracaoConectores`. As três usam `hide_input_in_errors`, para que um erro de validação não ecoe um segredo. A web não monta o LLM e os conectores direto dessas classes. Ela passa pela configuração salva, descrita em [Configuração salva](#configuração-salva). O domínio vem direto de `ConfiguracaoWeb`, que lê `ESTUDIO_DOMINIO`, e `criar_app` passa o valor a `Estudio.configurado`. Veja [Skills e perfil de domínio](#skills-e-perfil-de-domínio). O [README](../README.md#variáveis-de-ambiente) traz as tabelas de variáveis.

Algumas decisões dos adaptadores explicam comportamentos que parecem estranhos:

- O adaptador `claude_code` roda `claude -p` numa pasta temporária vazia, sem ferramentas, sem MCP, sem as configurações do usuário e sem gravar a sessão. O prompt do usuário vai por stdin, e o CLI valida a saída contra o schema da tarefa. O processo filho recebe só as variáveis de ambiente de `_AMBIENTE_PERMITIDO`, uma lista de nomes exatos: sistema, perfil, proxy, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CONFIG_DIR` e `CLAUDE_CODE_GIT_BASH_PATH`. As variáveis do Bedrock e do Vertex não estão na lista e não passam. Nenhuma `ESTUDIO_*` chega ao filho, porque ali ficam a chave da configuração e os tokens dos conectores. Também não chegam as variáveis da sessão do Claude Code que roda o Estúdio, se houver uma. O custo vem do próprio CLI, em `total_cost_usd`.
- O adaptador `anthropic` usa uma ferramenta com o schema da tarefa e `tool_choice` em `auto`. Os modelos Opus 5.5, Sonnet 5.5 e Fable a partir do 5.1 recusam `tool_choice` forçado com HTTP 400. A falta da chamada à ferramenta conta como erro de validação.
- O adaptador `openai_compat` usa `json_schema` com `strict` desligado. O modo estrito exige todos os campos em `required`, e o contrato tem valores padrão.
- Os conectores só repetem uma chamada que falhou quando a repetição não duplica nada: HTTP 429 sempre, e 5xx ou timeout só em operação idempotente.
- O Confluence acha a página pelo rótulo `estudio-<caminho>`, não pelo título. Renomear um requisito não deixa página órfã.
- O Databricks só roda SQL que passa pelo tipo `SqlSomenteLeitura`. Na dúvida, o parser bloqueia.

O registro dessas decisões está em `.audit/nucleo.tsv` e `.audit/conectores.tsv`.

## Configuração salva

Qualquer pessoa logada configura o LLM, as fontes, o rastreador, a wiki, os preços, a taxa de câmbio e o repositório Git na tela **Configurações**, sem reiniciar o servidor. A configuração vale para a instalação inteira, e não para um projeto. `ConfiguracaoStore`, em `src/estudio/config/store.py`, guarda essa configuração em `<dados>/config/conexoes.json`, fora do Git dos workspaces.

**Precedência.** Uma variável `ESTUDIO_*` vence o arquivo, campo a campo. A produção recebe os segredos do Key Vault por variável de ambiente, e a tela mostra o campo como definido por ambiente, só para leitura. As variáveis são as mesmas das classes pydantic-settings: `ESTUDIO_LLM_*` para o perfil de LLM ativo, `ESTUDIO_<SECAO>_*` para cada conexão, e `ESTUDIO_FONTES`, `ESTUDIO_RASTREADOR` e `ESTUDIO_WIKI` para as conexões em uso.

**Montagem.** `criar_app` chama `Estudio.configurado(dados, renderizar)` sem `ConfiguracaoLLM` e sem `ConfiguracaoConectores`. Assim, `Estudio.configurado` monta o LLM por `ConfiguracaoStore.montar_llm` e os conectores por `ConfiguracaoStore.montar_conectores`. Os dois resolvem o arquivo com as variáveis por cima e chamam as fábricas `criar_llm` e `montar_conector`. Não há fábrica duplicada. Os testes podem passar uma configuração explícita a `criar_app`, que vence as duas fontes. Os destinos que a tela **Publicar** mostra vêm de `ConfiguracaoStore.visao()`.

**Recarga.** Toda mudança na tela chama `Estudio.recarregar_configuracao`. O método monta o LLM e os conectores novos antes de trocar os dois. Se a montagem falha, a mudança fica salva, a tela avisa o motivo, e o Estúdio segue com a configuração anterior. As chamadas em curso terminam com os objetos antigos.

**Telas a partir de metadados.** `estudio.config.metadados()` descreve cada provedor de LLM e cada conexão: rótulo, descrição, link da documentação e campos, com tipo, obrigatoriedade, ajuda e exemplo. As rotas de `src/estudio/web/rotas/configuracoes.py` cruzam esses metadados com `ConfiguracaoStore.visao()` e desenham um formulário por descritor. Um descritor novo aparece na tela sem template novo.

**Segredos.** O `Cofre`, em `src/estudio/config/cofre.py`, cifra cada segredo com Fernet, pela chave de `ESTUDIO_CHAVE_CONFIG`. No modo dev, sem a variável, o Estúdio gera a chave em `<dados>/config/.chave` e avisa no log. Esse arquivo fica na mesma pasta do `conexoes.json`, então quem lê a pasta decifra os segredos. Veja [Lacunas abertas](ROADMAP.md#no-modo-dev-a-chave-dos-segredos-fica-ao-lado-deles). A visão nunca traz um segredo em claro, só se ele está definido e uma máscara. Por isso, o segredo nunca volta ao HTML. Um campo de variável de ambiente sai na tela sem `name`, e o formulário não o envia. O segredo fica preso ao servidor para o qual foi dado: trocar o esquema, o host ou a porta da URL descarta o segredo salvo, e a auditoria registra o descarte. Um segredo do ambiente só aceita URL do ambiente.

**Sem permissões.** A configuração não guarda quem pode o quê. Um `conexoes.json` antigo, com a chave `permissoes`, continua abrindo, e o Estúdio descarta a chave.

**Trilha.** Cada mudança grava um evento `config.alterar` na auditoria global. Cada teste grava `config.testar_llm`, `config.testar_conexao` ou `config.testar_repositorio`. Os testes chamam o provedor com as credenciais salvas e podem custar, então cada usuário tem até 10 testes por minuto. `ESTUDIO_AUTH` só vem de variável de ambiente, porque trocar o login pela interface seria uma escalada de privilégio.

## Skills e perfil de domínio

O texto de sistema de cada tarefa do LLM junta `_comum.md` e `<tarefa>.md`, em `src/estudio/prompts/`. A persona, as normas e os exemplos do domínio não ficam nesses arquivos. No lugar deles, os prompts têm marcadores `{{chave}}`, e o perfil de domínio traz o trecho de cada marcador. `compor`, em `src/estudio/prompts/__init__.py`, troca cada marcador pelo trecho do perfil. Outras skills acrescentam conhecimento, um método de condução ou os temas de um tipo de entrevista.

**Formato.** Uma skill segue o formato padrão de skills de agentes: o arquivo `src/estudio/skills/<id>/SKILL.md`. O `<id>` é o nome da pasta. As [skills do projeto](#skills-do-projeto) usam o mesmo formato, em `skills/<id>/SKILL.md` do repositório do projeto, e o Estúdio as gera.

- O arquivo começa com um cabeçalho YAML entre duas linhas `---`. O cabeçalho tem quatro campos obrigatórios:
	- `name`: igual ao nome da pasta.
	- `description`: o que a skill cobre e quando usá-la. O Estúdio confere que o campo não está vazio. O texto não entra em nenhum prompt, e o seletor de skills o mostra ao lado do nome.
	- `metadata.versao`: a versão da skill.
	- `metadata.nome`: o nome da skill para leitura. O seletor de skills mostra esse nome.
- O campo `metadata.tipo` é opcional e diz o tipo da skill. Sem ele, o tipo é `perfil`.
- Num perfil, depois do cabeçalho vem uma seção `## <chave>` para cada marcador `{{chave}}`. O trecho é o texto entre a linha `## <chave>` e a próxima linha que começa com `## `. A seção `## checklist` é a única que não é marcador. Veja **Checklist de temas**.
- A chave usa letras minúsculas sem acento, dígitos e `_`, e começa por letra.
- O Estúdio tira só as quebras de linha do começo e do fim do trecho. Os recuos, os espaços e as quebras do meio entram no texto composto.

**Tipos de skill.** `TIPOS_SKILL` tem quatro valores:

| Tipo | O que faz | Quem escolhe | Instaladas hoje |
| --- | --- | --- | --- |
| `perfil` | Preenche os marcadores `{{chave}}` dos prompts e traz o checklist de temas do negócio. | A entrevista escolhe um. O padrão é `ESTUDIO_DOMINIO`. | `bancario` |
| `conhecimento` | Vira a seção **Conhecimento das skills desta entrevista**, no fim do prompt, e soma os temas dela ao checklist. | A entrevista escolhe zero ou mais. | Nenhuma no aplicativo. Cada projeto tem as dele. |
| `metodo` | Vira a seção **Método de condução**, no fim do prompt das tarefas `entrevistar`, `entrevistar_fundacao`, `entrevistar_skill` e `perguntas` (`METODOS`). | Ninguém escolhe: ele entra sozinho. | `grilling` |
| `roteiro` | Traz os temas de um tipo de entrevista. A entrevista de fundação usa o roteiro `fundacao`, e a de skill do projeto usa o `skill-projeto` (`ROTEIROS`). | Ninguém escolhe: ele entra sozinho. | `fundacao` e `skill-projeto` |

Este comando lista as skills do aplicativo, com o tipo e a versão de cada uma:

```
uv run python -c "from estudio.prompts import skills_disponiveis; [print(s.id, s.tipo, s.versao) for s in skills_disponiveis()]"
```

**Escolha por entrevista.** `Entrevista.skills` guarda a escolha, um `SkillsEntrevista` com o `perfil` e a lista de `conhecimento`. Uma entrevista sem `skills` usa o perfil da instalação, `Estudio.dominio`, que vem de `ESTUDIO_DOMINIO`. As telas oferecem o seletor **Skills do entrevistador** na nova conversa, na nova entrevista, no novo ciclo e, antes da análise, na página da entrevista. A macro `escolha_skills`, em `src/estudio/web/templates/_macros.html`, desenha o seletor. Ela mostra o grupo **Perfil**, com um botão de opção por perfil, e o grupo **Conhecimento**, com uma caixa de seleção por skill. O grupo **Conhecimento** só aparece quando o aplicativo ou o projeto tem uma skill de conhecimento. O selo **do projeto** marca as do projeto. O helper `skills`, em `src/estudio/web/formularios.py`, lê o campo `skills` do formulário. O novo ciclo parte das skills da entrevista anterior. As entrevistas de fundação e de skill do projeto não têm escolha.

- `Estudio.definir_skills` troca as skills. Ele grava o commit e o evento `entrevista.skills`, com a escolha de antes e a de depois.
- A troca só vale antes da análise (`ANTES_DA_ANALISE`: `criada`, `em_entrevista` e `transcricoes_carregadas`). Depois dela, `definir_skills` levanta `TransicaoInvalida`, porque os artefatos já saíram da escolha anterior.
- `_escolher_skills` recusa a escolha que repete uma skill, que cita uma skill que não existe no aplicativo nem no projeto, que inclui uma skill de `metodo` ou de `roteiro` ou que traz mais de um perfil.
- Toda tarefa do LLM de uma entrevista compõe o prompt com as skills dela, e o log do projeto guarda a versão composta de cada chamada.

**Checklist de temas.** Uma skill de perfil, de conhecimento ou de roteiro pode ter a seção `## checklist`. Uma entrevista usa um perfil e as skills de conhecimento que a pessoa escolhe, reunidos em `SelecaoSkills`. As entrevistas de fundação e de skill do projeto usam o roteiro delas.

- Cada linha da seção é um item `- <tema>`: um tema de negócio que a entrevista precisa cobrir. As linhas em branco não contam.
- `_separar_checklist`, em `src/estudio/prompts/__init__.py`, tira a seção do corpo da skill antes de ler os marcadores. Por isso a seção não vira marcador, não conta como seção sem marcador e não entra no texto do prompt.
- O id do item é `<skill>#<posição>`, com a posição a partir de 1, como `bancario#3`. Inserir ou apagar um item no meio da lista muda o id dos itens seguintes. Numa skill do projeto, o id leva também a versão, como `cobranca@1.1.0#2`.
- Na entrevista de negócio, `temas_da` põe na frente os temas da necessidade que o enquadramento propôs, com id `necessidade#<n>`. Veja **Temas da necessidade**, em [Entrevista por chat](#entrevista-por-chat).
- `checklist(dominio)` devolve os itens como `ItemChecklist`, com `id` e `texto`. Primeiro vêm os do perfil, depois os de cada skill de conhecimento, na ordem da escolha. Uma skill sem a seção não soma item. `checklist_do_roteiro` devolve os temas de um roteiro.
- O checklist chega ao modelo no contexto JSON de duas tarefas: `entrevistar`, na conversa, e `perguntas`, na análise. A conversa de fundação o recebe em `entrevistar_fundacao`, e a de skill do projeto, em `entrevistar_skill`. O checklist não muda o texto composto do prompt. Por isso, a `metadata.versao` da skill é o único rastro de uma mudança do checklist na versão composta.

Hoje o perfil `bancario` tem 14 temas, o roteiro `fundacao` tem 9, e o `skill-projeto` tem 7.

**Método de condução.** A skill `grilling` é a base do método de condução do entrevistador, e a versão 1.1.0 é a que roda hoje. Ela é a adaptação, para o Estúdio, da skill de mesmo nome do repositório [mattpocock/skills](https://github.com/mattpocock/skills), de licença MIT. A pasta `src/estudio/skills/grilling/` guarda a adaptação em `SKILL.md`, o texto original em `ORIGINAL.md` e a licença em `LICENSE`. O método manda:

- entrevistar em rodadas pela fronteira da árvore de decisões, com uma recomendação em cada pergunta;
- não aceitar o vago: "rápido", "normalmente" e "depende" não são respostas, e o entrevistador insiste uma vez com outro ângulo, um exemplo real ou o pior caso;
- procurar a contradição entre a resposta de agora, as anteriores e o que o sistema já sabe, e mostrar os dois lados;
- separar fatos de decisões: o sistema busca os fatos nas fontes, e a decisão é da pessoa. Sem fonte, ou quando ela não responde, o entrevistador discute o assunto, propõe o que é mais provável e deixa a pessoa confirmar ou corrigir.

O método é do aplicativo, e não da instalação: ele fica na pasta `skills/` do pacote mesmo que a pasta das skills de perfil mude. O seletor de skills não o mostra.

Hoje os prompts usam 23 chaves. Este comando lista as chaves:

```
grep -oh "{{[a-z0-9_]*}}" src/estudio/prompts/*.md | sort -u
```

**Falha fechada.** Na dúvida, o Estúdio recusa a skill, em vez de mandar ao LLM um prompt com marcador sem trecho. `ler_perfil`, `compor` e `carregar` levantam `DominioInvalido` nestes casos:

- O `<id>` não tem pasta com um `SKILL.md` em `src/estudio/skills/`.
- O `name` do cabeçalho é diferente do nome da pasta.
- O cabeçalho não tem `description`, ou ela está vazia.
- O `metadata.tipo` não é um dos quatro valores de `TIPOS_SKILL`.
- Uma skill que não é de perfil ocupa o lugar do perfil, ou uma skill que não é de conhecimento entra como conhecimento.
- Um marcador dos prompts não tem seção no perfil.
- Uma seção do perfil não tem marcador em nenhum prompt.
- A mesma seção aparece duas vezes.
- Há texto entre o cabeçalho e a primeira seção.
- Uma linha da seção `## checklist` não começa com `- `. Um item que ocupa duas linhas cai neste caso.
- O texto composto ainda tem `{{`, como quando um trecho contém um marcador.

Um cabeçalho sem `metadata.versao` ou sem `metadata.nome` levanta `KeyError`. Um arquivo sem cabeçalho levanta `ValueError`. Uma linha que começa com `## ` dentro de um trecho abre uma seção nova. Como essa seção não tem marcador, o perfil falha.

`Estudio.__post_init__`, em `src/estudio/servicos.py`, compõe cada tarefa de `TAREFAS` com `Estudio.dominio`. Assim, um domínio desconhecido ou um perfil inválido falha na montagem do `Estudio`, e a app não sobe. O erro aparece na partida, não na primeira chamada ao LLM. A escolha de skills de uma entrevista só falha na hora em que a pessoa a faz, porque `_escolher_skills` a confere antes de gravar.

**Versão composta.** `compor` devolve a versão no formato `<tarefa>@<v>+comum@<v>+dominio:<id>@<v>`. Cada `<v>` é a `versao` do cabeçalho do arquivo correspondente. Nos prompts, ela fica no topo do cabeçalho. Na skill, ela fica em `metadata`. Duas partes opcionais fecham a versão:

- `+metodo:<id>@<v>`, nas tarefas que têm método de condução.
- `+skills:<id>@<v>,<id>@<v>`, quando a entrevista escolheu skills de conhecimento.

Estes dois exemplos vêm de `carregar('requisitos', 'bancario').versao` e de `carregar('entrevistar', 'bancario').versao`:

```
requisitos@1.3.0+comum@1.3.0+dominio:bancario@1.2.0
entrevistar@2.1.0+comum@1.3.0+dominio:bancario@1.2.0+metodo:grilling@1.1.0
```

A versão composta vai para dois lugares:

- A linha **Versões de prompt** do `entrevistas/<ENT>/analise.md`.
- O campo `uso_llm.prompt_versao` de cada evento `llm.chamada` no log do projeto, `auditoria/eventos.jsonl`.

**Alcance.** O perfil de `ESTUDIO_DOMINIO` é o padrão da instalação. Cada entrevista pode escolher outro perfil e skills de conhecimento, e a escolha vale só para ela. Trocar `ESTUDIO_DOMINIO` e reiniciar o servidor muda o perfil das entrevistas que não escolheram, de todos os projetos. As análises anteriores guardam a versão antiga no `analise.md`. Nenhum campo do projeto escolhe o perfil.

O perfil troca só o texto dos prompts. O enum `Segmento` (`PF`, `PJ` e `AMBOS`), em `src/estudio/domain/models.py`, e o `RedatorRegexBR`, em `src/estudio/pipeline/redact.py`, continuam fixos no código. Num domínio fora do banco, a entrevista ainda pede o segmento PF, PJ ou AMBOS. A remoção de PII ainda procura dados brasileiros, como CPF, CNPJ, agência e conta.

**Quebras de linha do `bancario`.** Os trechos do perfil `bancario` guardam as quebras e os recuos de linha do texto que estava nos prompts antes do perfil existir. Por causa dessas quebras, trechos como `exemplo_nome_tarefa_bpmn` mudam de linha no meio da frase. Com os trechos assim, o texto composto de cada tarefa ficou idêntico byte a byte ao de antes. O objetivo era não mudar o que o LLM recebe, porque um texto diferente pediria uma rodada nova com o modelo real. Um perfil novo não precisa imitar essas quebras.

Para criar um perfil novo ou uma skill de conhecimento, siga o guia [Criar uma skill de perfil ou de conhecimento](dominios.md).

## Camada web

A camada web, em `src/estudio/web/`, é uma casca fina sobre `Estudio`. Uma rota POST lê o formulário já conferido pela proteção CSRF em `request.state.form`, valida os campos e chama um caso de uso. Os formulários simples usam os modelos de `formularios.py`. Uma ação curta grava um aviso na sessão e redireciona com 303 para a tela. Uma ação longa submete uma tarefa e redireciona com 303 para `/tarefas/{id}`, como descreve [Tarefas em segundo plano](#tarefas-em-segundo-plano). Os parâmetros de caminho são validados por expressão regular em `base.py`, como `^ENT-\d{4}$`.

`erros.py` transforma cada exceção de domínio numa página com status. Por exemplo, `AcessoNegado` vira 403, `TransicaoInvalida`, `TarefaEmAndamento` e `ProjetoMudou` viram 409, `NaoEncontrado` vira 404, e `ErroConector` e `ErroLLM` viram 502. A falha de uma tarefa passa pela mesma tradução, `erros.descrever`, e aparece na página da tarefa. O detalhe técnico vai só para o log. Sem sessão, a rota redireciona para `/entrar`.

As telas de entrada, o painel e as tarefas ficam na raiz:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/entrar` | `login.html` | Escolha de um usuário de desenvolvimento, que só identifica você. Com o Entra ID, redireciona ao provedor. `POST /entrar` abre a sessão, e `POST /sair` fecha. |
| `/auth/callback` | nenhuma | Retorno do Entra ID. Com `ESTUDIO_AUTH=dev`, responde 404. |
| `/projetos` | `projetos.html` | Painel: indicadores, entrevistas por etapa, requisitos por situação, por tipo e por projeto, custo de LLM do mês com o gráfico por dia, as entrevistas para continuar, os projetos em cartões e o formulário de novo projeto. |
| `/projetos/{projeto_id}` | `projeto.html` | Visão geral: indicadores com o custo de LLM, entrevistas em cartões com o ciclo de vida, conversas em andamento, requisitos por situação e por tipo, diagramas, decisões e os 8 últimos commits. O cartão **Verdades do projeto** lista as verdades vigentes e tem o formulário **Cadastrar uma verdade** e, em cada verdade, **Mudar** e **Encerrar**. O formulário **Levantar as verdades numa entrevista de fundação (opcional)** aparece enquanto o projeto não tem fundação. O cartão **Glossário** cadastra, muda e remove termos. O cartão **Skills do projeto** lista as skills aceitas, com a versão e a descrição, e tem o botão **Mudar** e o formulário **Criar uma skill por entrevista**. O cartão **Fontes conectadas** lista as fontes da instalação e leva a **Configurações**. O formulário de nova entrevista tem uma linha por entrevistado, com nome, cargo, área e contato, e o seletor **Skills do entrevistador**, igual ao da nova conversa. `POST /projetos/{projeto_id}/entrevistas` cria a entrevista, `POST /projetos/{projeto_id}/conversas` começa uma entrevista por chat, `POST /projetos/{projeto_id}/fundacao` cria a entrevista de fundação, e `POST /projetos/{projeto_id}/skills` cria a entrevista de uma skill do projeto. As rotas de verdades e de glossário estão em [Verdades e entrevista de fundação](#verdades-e-entrevista-de-fundação). |
| `/tarefas/{id}` | `tarefa.html` | Progresso de uma tarefa: barra, etapas, tempo decorrido, resultado e o botão **Cancelar**. Com `formato=json`, devolve o estado que `tarefas.js` consulta. `POST /tarefas/{id}/cancelar` pede o cancelamento. |
| `/tarefas/ativas` | nenhuma | JSON com as tarefas da pessoa, ativas ou terminadas há até 15 minutos, para o selo do topo e a notificação de término. |

As telas de **Configurações** abrem para qualquer pessoa logada. Os caminhos começam em `/configuracoes`:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/llm` | `configuracoes_llm.html` | Um cartão por provedor de LLM, com os campos, a origem de cada valor, o modelo por tarefa e o botão **Usar este provedor**. `POST /llm/{tipo}/testar` roda o teste em segundo plano, e `GET /llm/testes/{tarefa_id}` devolve o resultado já desenhado, para a tela pôr no cartão. |
| `/conexoes` | `configuracoes_conexoes.html` | Um cartão por conexão, com os campos e o teste. A seção de publicação escolhe o rastreador e a wiki entre as conexões habilitadas, e `POST /publicacao` salva a escolha. |
| `/custos` | `configuracoes_custos.html` | Preço por modelo, com o padrão de cada um, e a taxa de câmbio de US$ para R$. |
| `/repositorio` | `configuracoes_repositorio.html` | Provedor Git, modelo de URL, credencial e envio automático na conclusão. `POST /repositorio/testar` testa o acesso a um projeto. |
| `/auditoria` e `/auditoria.csv` | `auditoria.html` | Auditoria global: entradas, saídas, logins recusados, mudanças de configuração e testes. Tem o selo e a exportação da auditoria do projeto e os filtros por pessoa, ação e período. |

Dentro de um projeto, os caminhos começam em `/projetos/{projeto_id}`:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/entrevistas/{entrevista_id}` | `entrevista.html` | Próximos passos com o tempo esperado de cada um, entrevistados, indicadores, upload com arrastar e soltar, o formulário de novo ciclo, relatório da análise e transcrições redigidas. Antes da análise, o bloco **Skills do entrevistador** mostra o seletor, e `POST /skills` grava a escolha. Depois da análise, o bloco só lista as skills e diz que elas travaram. Numa entrevista de fundação, o bloco diz que o roteiro de fundação e o método `grilling` conduzem a entrevista, sem escolha. A fundação também não tem indicadores nem relatório da análise, e a seção **Verdades propostas** ou **Verdades adotadas** traz cada verdade com o trecho-fonte. Os passos **Propor as verdades** (`POST /verdades/propor`) e **Adotar as verdades** (`POST /verdades/aceitar`) levam a proposta a valer. Numa entrevista de skill do projeto, a seção **Skill proposta** ou **Skill adotada** ocupa esse lugar, com os passos **Propor a skill** (`POST /skill/propor`) e **Adotar a skill** (`POST /skill/aceitar`). |
| `/requisitos` | `requisitos.html` | Lista com filtro por tipo, status, segmento e produto. |
| `/requisitos/nao-funcionais` | `nao_funcionais.html` | Requisitos não funcionais por categoria. Marca o requisito sem métrica, isto é, sem número com unidade. |
| `/requisitos/{requisito_id}` | `requisito.html` | Detalhe, critérios de aceite com um passo Gherkin por linha, fontes com link ao segmento, decisões, conflitos, as verdades do projeto que o sustentam, ações de `REQUISITO`, publicações e diff entre versões. |
| `/diagramas` | `diagramas.html` | Diagramas agrupados por tipo. |
| `/diagramas/{diagrama_id}` | `diagrama.html` | Visor, explicação numerada, download da fonte e diff do `.json` entre versões. Numa sequência em partes, o download oferece cada parte e o `.zip`. |
| `/diagramas/{diagrama_id}/fonte` | nenhuma | Texto do `.bpmn` ou do `.mmd`. Com `baixar=true`, baixa o arquivo. Numa sequência em partes, `parte=k` devolve só a parte k, um diagrama completo, e `formato=zip` devolve um `.zip` com um arquivo por parte. |
| `/rede` | `rede.html` | Os requisitos, as decisões, as verdades, os diagramas e as perguntas em aberto como itens, e as ligações entre eles. Traz o desenho do Cytoscape.js, os filtros, o cartão do item escolhido e a tabela com os mesmos itens e ligações. O `rede.js` guarda na URL o item escolhido, em `no=<id>`, e os filtros marcados, em `ver=<lista>`. A rota só lê: não grava, não chama o LLM e não tem custo. |
| `/perguntas/{pergunta_id}` | nenhuma | URL estável da pergunta. Redireciona à árvore de decisão da entrevista dela, com a pergunta selecionada. |
| `/decisoes/{decisao_id}` | `decisao.html` | Decisão, pergunta de origem, requisitos afetados e a decisão que a substituiu, se houver. |
| `/evidencias` | `evidencia.html` | Documento da fonte fake que respondeu a um fato. Só aceita URL `memoria://`. |
| `/auditoria` | `auditoria.html` | Linha do tempo do log do projeto, com filtros por pessoa, ação, entrevista e período, contagem por tipo de ação e por pessoa, e o selo de integridade da cadeia de hash. Um log ilegível aparece no selo, não como erro 500. |
| `/auditoria.csv` | nenhuma | Os eventos filtrados em CSV, com `;` como separador e BOM, para o Excel em pt-BR abrir com os acentos certos e já em colunas. |
| `/custo` | `custo.html` | Custo de LLM do projeto por tarefa, por modelo e por entrevista, com os tokens. |
| `/historico` e `/historico/{sha}` | `historico.html` e `commit.html` | Commits do workspace e os arquivos de cada commit. |
| `/arquivo` | `arquivo.html` | Um arquivo numa revisão, ou o diff dele com `diff=true`. |

Dentro de uma entrevista, os caminhos começam em `/projetos/{projeto_id}/entrevistas/{entrevista_id}`:

| Caminho | Tela | Conteúdo |
| --- | --- | --- |
| `/questionamento` | `questionamento.html` | Rodada atual com recomendação, opções e rascunho, perguntas suspensas, lacunas técnicas, fatos resolvidos por fonte com a evidência e o cartão **Concluir a entrevista**, com as **Pendências**. Com `aba=anteriores`, as rodadas anteriores. |
| `/questionamento/rodadas/{numero}` | nenhuma | Download do questionário Markdown da rodada. |
| `/arvore` | `arvore.html` | Árvore de decisão: cada pergunta abaixo da primeira de que depende. Com `no=PRG-NNNN`, o painel da pergunta mostra o histórico de respostas, as decisões, os itens afetados e o link para alterar a resposta. |
| `/perguntas/{pergunta_id}/alterar` | `alterar.html` | Formulário da nova resposta e do motivo. Com `avaliacao=<token>`, a prévia do impacto, sem nada gravado, e o botão **Confirmar alteração**. |
| `/respostas` | `respostas.html` | Perguntas e respostas reconstruídas só pelo log de auditoria: quem respondeu, quando, de onde veio a resposta e a resposta anterior de uma alteração. |
| `/custo` | `custo.html` | Custo de LLM da entrevista por tarefa e por modelo, com os tokens. |
| `/conversa` | `conversa.html` | A conversa com o entrevistador: o enquadramento, as falas, **O que já foi levantado**, **Temas do negócio**, o cartão **O que o entrevistador já sabe**, o diagrama da conversa e **Descartar a conversa**. Cada pergunta de rodada mostra a **Recomendação** e, quando há apoio, a **Base da recomendação**. O aviso **Sem resposta agora** diz qual fonte não respondeu. O cartão **O que o entrevistador já sabe** mostra quantas verdades e quantos termos ele recebe, as skills em uso e os **Fatos achados nas fontes**, ou "Nenhuma fonte conectada". O cartão **Temas do negócio** mostra "N de M resolvidos" e um selo por tema: **falta**, **respondido**, **não sabe** ou **não se aplica**. Ele só aparece quando há temas, da necessidade ou das skills. No enquadramento, o campo **O que esta necessidade pede para descobrir** edita os temas da necessidade. Numa fundação, o checklist é o do roteiro `fundacao`, e o botão do fim é **Propor as verdades**. Numa entrevista de skill, o roteiro é o `skill-projeto`, e o botão é **Propor a skill**. |
| `/conversa/ilustracoes/{numero}/fonte` | nenhuma | Texto do `.bpmn` ou do `.mmd` do diagrama número `numero` da conversa, que o visor da conversa busca. |
| `/aceitar` | `aceitar.html` | A conclusão: o desfecho, **O que mudou desde a última conclusão**, as **Pendências**, o botão **Concluir entrevista** e, depois da conclusão, **Pronto para desenvolvimento**, com a tag e o estado do envio. |
| `/publicar` | `publicar.html` | Requisitos aprovados, em rascunho e já publicados, o rastreador e a wiki em uso e o campo do projeto no rastreador. |

As telas de custo mostram o valor em US$. O valor em R$ só aparece com uma taxa de câmbio, salva em **Configurações** ou em `ESTUDIO_USD_BRL`. O custo de uma chamada vem do provedor, da tabela de preços ou fica desconhecido. Só o valor do provedor é cobrado de fato. Nos outros casos, a tela marca o total como estimativa, e com uma chamada sem preço o total é um piso. O Estúdio não tem teto de custo. As telas mostram o gasto depois de cada chamada.

**Selo do LLM.** `pagina`, em `src/estudio/web/base.py`, passa a toda tela logada o `SeloLLM` do LLM em execução, montado por `selo_llm` em `src/estudio/web/apresentacao.py`. O mapa `PROVEDORES_LLM` dá o rótulo pelo adaptador e diz se ele gera custo. Por isso, o Claude no Foundry aparece como **Claude API**, e o Foundry OpenAI e o Azure OpenAI aparecem como **API compatível com OpenAI**. Só o `fake` é gratuito, com o rótulo **Demonstração offline** e sem aviso. "Pago" é uma classificação fixa por adaptador: o `openai_compat` e um provedor fora do mapa contam como pagos, mesmo quando o `openai_compat` aponta para um Ollama local. O selo fica no pé do menu lateral, ao lado de **Sandbox**, como em "Claude Code · pago". Ele leva a `/configuracoes/llm`.

Com um provedor pago, a macro `aviso_custo` põe um aviso em quatro lugares:

- Na entrevista, ao lado do passo **Analisar transcrições**, o aviso traz `media_por_analise`, de `src/estudio/store/custos.py`. A média soma as chamadas das tarefas de análise do provedor em todos os projetos e divide pelas análises concluídas. As chamadas de uma análise que falhou entram no custo e não na contagem, então a média erra para cima. Sem análise do provedor na auditoria, o aviso diz que ainda não há histórico para estimar o custo.
- Na conversa por chat, ao lado do encerramento, o aviso diz que a análise chama o modelo várias vezes.
- No questionamento, ao lado do envio das respostas, o aviso traz o custo da entrevista até agora.
- Na conclusão, o aviso diz que ela chama o modelo quatro vezes, uma por tipo de diagrama.

Os avisos são texto e não bloqueiam a ação. O início da conversa (`enquadrar`), cada fala do chat (`entrevistar`) e **Pedir um diagrama do que foi dito** (`ilustrar`) também chamam o modelo, sem aviso.

As ações da entrevista são POST nestes caminhos:

- Em segundo plano: `/analisar`, `/questionamento/iniciar`, `/questionamento/responder`, `/perguntas/{pergunta_id}/alterar/avaliar`, `/perguntas/{pergunta_id}/alterar/confirmar`, `/aceitar`, `/publicar`, `/enviar`, `/verdades/propor`, `/skill/propor`, `/conversa/encerrar` e `/conversa/analisar`. Numa entrevista de fundação, `/conversa/encerrar` e `/conversa/analisar` propõem as verdades em vez de rodar a análise de negócio. Numa entrevista de skill, eles propõem a skill.
- Com a resposta do entrevistador na fila das conversas: `/ciclos`, `/conversa/iniciar`, `/conversa/enquadramento`, `/conversa/falas`, `/conversa/ilustrar` e `/conversa/responder`. A rota grava a fala ou cria a entrevista na própria requisição e põe a resposta na fila. `POST /projetos/{projeto_id}/conversas` faz o mesmo no nível do projeto.
- Na própria requisição: `/transcricoes`, `/skills`, `/verdades/aceitar`, `/skill/aceitar` e `/conversa/descartar`. As rotas de verdades e de glossário do projeto também rodam na própria requisição.
- `/perguntas/{pergunta_id}/rascunho` grava o rascunho e responde JSON, sem redirecionar. A tela chama a rota por `fetch` e, na saída da página, por `sendBeacon`.

As ações do requisito são POST em `/requisitos/{requisito_id}/transicoes`. Uma exceção vira a tela `erro.html`. Todo usuário logado vê todas as telas e usa todas as ações. A tela esconde o botão que a situação do artefato não permite, e o caso de uso confere a transição de novo.

**URLs estáveis.** Cada artefato tem uma URL que não muda, e cada seção endereçável tem uma âncora fixa, como `#criterio-2` num requisito e `#TRN-0001-12` num segmento de transcrição. O estado que muda o que a pessoa vê fica na URL, como a pergunta selecionada na árvore e os filtros de **Requisitos**. A tabela das âncoras e as regras que as telas respeitam estão no [ADR 0001](adr/0001-visao-colaborativa.md).

**Sistema visual.** `static/css/estudio.css` define os tokens de cor, espaço e tipo e os componentes comuns. Os arquivos `telas-*.css` trazem o que é de cada grupo de telas. O menu **Exibir** troca o layout, **Cabine** ou **TUI**, e o tema, **Escuro** ou **Claro**. O `static/js/estudio.js` guarda a escolha no `localStorage`, nas chaves `estudio.layout` e `estudio.tema`. O `static/js/cedo.js` roda no `<head>` e põe `data-layout` e `data-tema` no `<html>` antes da pintura. Sem escolha, o layout é a Cabine e o tema segue `prefers-color-scheme`. O `static/css/layout-tui.css` traz a TUI, escopada em `[data-layout="tui"]`, e a TUI ignora o tema. O visor de diagrama fica claro nos dois temas, porque o bpmn-js e o Mermaid desenham sobre fundo branco. Os ícones vêm do sprite local `static/vendor/lucide/icones.svg`, do Lucide 1.73.0, de licença ISC. `scripts/gerar_icones.py` gera o sprite só com os ícones da lista `ICONES`, e as telas usam `<svg><use href="...">`, sem CDN e sem script. Os ícones e as folhas de estilo vêm da própria origem, dentro da CSP descrita em [Segurança](#segurança). Sem JavaScript, cada página continua funcionando: os avisos aparecem no topo, e os formulários enviam.

O visor de diagramas, em `src/estudio/web/static/js/diagrama.js`, busca a fonte na rota `/fonte` e desenha com o bpmn-js ou o Mermaid. O Mermaid roda com `securityLevel` igual a `strict`. O SVG que ele devolve é o único `innerHTML` do código. Depois de desenhar, o visor põe um retângulo opaco atrás de cada rótulo, para que nenhuma linha passe por cima do texto. Esse fundo só existe na tela. No GitHub e na wiki, só o diagrama de sequência protege os rótulos, com um halo branco na diretiva `%%{init}%%`.

A tela **Rede** monta a rede com `montar_rede`, uma função pura em `src/estudio/web/rede.py`. A rota lê os requisitos, as decisões, as verdades, os diagramas e as perguntas sob `Workspace.exclusivo`, para que as cinco listas sejam do mesmo commit. Cada ligação vem de um campo que o domínio já guarda:

- `altera`: `Requisito.decisoes`, da decisão para o requisito.
- `revoga`: `Decisao.revoga`, da decisão para o requisito que ela tirou do escopo.
- `afeta`: `Decisao.afeta`, da decisão para o requisito ou o diagrama afetado.
- `sustenta`: `Requisito.verdades`, da verdade para o requisito.
- `conflita`: `Requisito.conflitos`, entre dois requisitos. Um par anotado dos dois lados dá uma ligação só.
- `substitui`: `Decisao.substitui` e `Verdade.substitui`, do item novo para o anterior.
- `representa`: `Diagrama.requisitos`, do diagrama para o requisito.
- `indefine`: `Pergunta.afeta`, da pergunta para o requisito ou o diagrama que ela deixa em aberto.
- `depende`: `Pergunta.depende_de`, da pergunta para a pergunta de que ela depende. Se essa pergunta já foi respondida, a ligação vai para a decisão dela, em `Pergunta.decisao_id`.
- `questiona`: `Pergunta.verdade`, da pergunta para a verdade do projeto que a fala da entrevista contradiz.

Só entram as perguntas em `PENDENTES`, de `estudio.pipeline.questionamento`: a aberta e a suspensa, inclusive a lacuna técnica, que a situação do item identifica. A pergunta respondida aparece pela decisão dela. Se ela não gerou decisão, a ligação de quem dependia dela some. Entrevistas, transcrições, o glossário e as skills não entram.

Um par decisão-requisito tem uma ligação só, a mais forte: `revoga`, depois `altera`, depois `afeta`. Um item pode faltar na rede: a reanálise remove os requisitos em rascunho e os diagramas que outro item ainda cita. O Estúdio descarta a ligação que cita um item ausente. Os dados vão em JSON no atributo `data-rede`, e o `rede.js` os lê dali. A página faz uma leitura só do workspace, o desenho e a tabela saem dela, e não há script inline, que a CSP recusa. Sem JavaScript, ou se o desenho falha, fica a tabela. O Cytoscape.js não entende `light-dark()`, que os tokens de cor usam, e por isso o `rede.js` resolve cada cor no navegador e refaz o estilo quando o menu **Exibir** troca o tema.

## Segurança

Os controles valem no sandbox. Fora do modo dev, o cookie ganha `Secure` e as respostas ganham HSTS.

**PII.** `RedatorRegexBR` troca por marcador o e-mail, o CNPJ e o CPF com dígito verificador válido, o cartão que passa no Luhn, o telefone, a agência e a conta. Ele redige o texto de cada segmento, o nome do falante e o nome do arquivo. Nomes de pessoa e de empresa não saem. Na amostra `samples/transcricoes/a-capital-giro-pj.txt`, o nome do sócio fica no texto que vai ao Git e ao LLM.

**Upload.** O Estúdio aceita só `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo (`LIMITE_BYTES`). Um `.docx` passa por checagem de bomba de descompressão: até 500 entradas, até 20 MB descomprimidos e razão de compressão de até 100. O middleware `LimiteCorpo` recusa com 413 o corpo acima de `ESTUDIO_MAX_ARQUIVOS` vezes 5 MB, mais 1 MB.

**Saída do LLM.** O pydantic valida o schema, e `verificar_requisitos` confere os trechos. Jinja escapa o HTML de todo template, e o Markdown passa pelo markdown-it com `html=False`. Os diagramas escapam o texto no Mermaid e no XML.

**Sessão.** O `SessionMiddleware` do Starlette guarda a sessão no cookie `estudio_sessao`. O cookie é assinado, não cifrado, e sai com `HttpOnly` e `SameSite=Strict`. Com o login pelo Entra ID, ele sai com `SameSite=Lax`, porque o retorno do provedor é uma navegação vinda de outro site, e com `Strict` o cookie não chegaria. A sessão vale `ESTUDIO_SESSAO_HORAS` horas. Sem `ESTUDIO_SECRET_KEY` no modo dev, a chave é aleatória a cada início. Fora do modo dev, a chave é obrigatória e precisa ter pelo menos 32 caracteres.

**CSRF.** A dependência global `protegida`, em `src/estudio/web/seguranca.py`, roda em todo método que não é GET, HEAD ou OPTIONS. Ela lê o formulário com limite de arquivos e de 200 campos e confere o token da sessão no campo `csrf` ou no cabeçalho `X-CSRF-Token`. O login limpa a sessão e troca o token.

**Cabeçalhos.** O middleware `CabecalhosSeguranca` põe os cabeçalhos em toda resposta, inclusive estáticos, 413 e 500. A CSP é esta:

```
default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
```

Nenhuma página tem script inline. O `style-src` aceita `'unsafe-inline'` porque o Mermaid e o bpmn-js gravam `<style>` e atributos `style` no SVG. Com o login pelo Entra ID, `politica_csp` acrescenta a origem do provedor a `form-action`, porque o `POST /sair` responde 303 ao fim de sessão do provedor, e o navegador aplica `form-action` também a esse redirecionamento. O Mermaid 12.4.0, o bpmn-js 18.33.1, o Cytoscape.js 3.35.1 e o sprite de ícones do Lucide 1.73.0 ficam em `src/estudio/web/static/vendor/`, sem CDN. O axe-core 4.14.0 fica em `tests/web/vendor/`, só para os testes, e a aplicação não o serve. Os outros cabeçalhos são `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy` e `Cross-Origin-Resource-Policy`. Página dinâmica sai com `Cache-Control: no-store`.

**Erros.** Um erro inesperado vira uma página 500 genérica dentro do `CabecalhosSeguranca`, para a resposta levar a CSP. O stack trace vai só para o log. A app desliga `/docs`, `/redoc` e `/openapi.json`, e `main()` desliga o cabeçalho `Server`.

**Logs.** O logger `estudio.connectors` registra método, host e caminho, sem cabeçalho e sem query string. `main()` põe o logger `httpx` em WARNING, porque a URL de busca leva a pergunta na query string.

**Auditoria.** Cada commit do workspace tem a pessoa como autora. O `analise.md` registra o provedor, o modelo e a versão de cada prompt. `src/estudio/store/auditoria.py` mantém dois logs só de acréscimo, em JSONL. Cada linha guarda o próprio sha256 e o da linha anterior. Alterar uma linha quebra a cadeia dali em diante, e o mesmo vale para remover ou reordenar uma linha que tem outra depois. O hash não usa chave. Por isso, apagar as últimas linhas ou reescrever o arquivo inteiro com os hashes recalculados deixa a cadeia válida, e o selo de integridade continua verde. Veja [Lacunas abertas](ROADMAP.md#o-selo-de-integridade-da-auditoria-não-detecta-a-reescrita-do-arquivo).

- O log do projeto, `auditoria/eventos.jsonl` no workspace, recebe os eventos de cada caso de uso e de cada chamada ao LLM, com o uso de tokens e o custo. Ele entra no Git do workspace no commit seguinte.
- O log global, `<dados>/auditoria/app.jsonl`, fica fora do Git. Ele recebe `auth.login`, `auth.login_falhou`, `auth.logout`, `config.alterar`, `config.testar_llm`, `config.testar_conexao` e `config.testar_repositorio`.

`src/estudio/web/auditoria_visao.py` dá a cada ação um rótulo em português e a agrupa numa família, que define o ícone e a cor da linha na tela. As famílias são `projeto`, `entrevista`, `transcricao`, `questionamento`, `pergunta`, `decisao`, `requisito`, `verdade`, `skill`, `conversa`, `llm`, `config` e `auth`. Uma ação sem rótulo aparece com o nome cru, na família **Outros**. O teste `tests/web/test_rotulos_auditoria.py` varre `servicos.py` e exige um rótulo e uma família para cada ação que o serviço grava. A tela agrupa o filtro de ação por família.

As rotas de sessão gravam os eventos `auth.*` pelo gancho `registrar_evento` de `criar_app`. Sem outro gancho, `criar_app` grava na auditoria global. Uma falha ao gravar um evento de sessão vai para o log da aplicação e não derruba o login nem a saída. Os detalhes de um evento levam contagens, ids e textos curtos, nunca segredo nem a transcrição.

**Acesso.** O controle de acesso é um só: entrar. No Entra ID, só entra quem tem um grupo ou um app role de `ESTUDIO_ENTRA_ACESSO`. Quem entra vê e muda a configuração e a auditoria global, inclusive a credencial do repositório e as do LLM e dos conectores. Os segredos ficam cifrados em repouso e nunca voltam ao HTML. Veja [Configuração salva](#configuração-salva).

## Mapeamento para o banco (Azure)

- **Hospedagem:** App Service ou Container Apps com VNet. A trava do workspace, a fila de tarefas, a regra de uma tarefa por projeto, as avaliações de alteração, os intervalos do rascunho e o limite de testes de conexão vivem na memória do processo. Rode só um processo por pasta `ESTUDIO_DADOS`, num disco persistente. Um reinício marca como `falhou` a tarefa que estava rodando.
- **Identidade:** Entra ID OIDC, com um app role ou um grupo que dá acesso, em `ESTUDIO_ENTRA_ACESSO`. É configuração: `ESTUDIO_AUTH=entra` e as variáveis `ESTUDIO_ENTRA_*`. O guia é [Configurar o login pelo Microsoft Entra ID](entra-id.md).
- **LLM:** Microsoft Foundry com Private Endpoint atrás do APIM, pelo adaptador `anthropic` ou `openai_compat`. É configuração, na tela **Configurações** ou em `ESTUDIO_LLM_*`.
- **Workspace:** Azure Repos como remote `origin` de cada workspace. É configuração, na tela **Configurações › Repositório Git**: o provedor `azure_repos`, o modelo de URL e o PAT. O Estúdio não cria o repositório no Azure Repos. Cada repositório precisa existir antes do primeiro envio.
- **Segredos:** o Estúdio lê variáveis de ambiente, o `.env` e o `conexoes.json`, que guarda os segredos da tela **Configurações** cifrados com `ESTUDIO_CHAVE_CONFIG`. No Azure, o Key Vault precisa chegar como variável de ambiente, inclusive a `ESTUDIO_CHAVE_CONFIG`.
- **PII:** Azure AI Language PII. Falta código.
- **Rastreador e wiki:** Azure Boards e Azure DevOps Wiki, ou Jira e Confluence. É configuração.
- **Fatos:** as mesmas fontes, mais Databricks com Unity Catalog. É configuração.

"É configuração" quer dizer que não falta código. Não quer dizer que a troca foi testada: o Foundry, o Azure OpenAI, o Entra ID e os conectores só rodaram contra serviço simulado. [Lacunas abertas](ROADMAP.md) detalha o que falta em cada item e o que conferir no primeiro uso.
