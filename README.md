# Estúdio de Requisitos

O Estúdio de Requisitos transforma entrevistas com as áreas de negócio do banco em três tipos de artefato. A entrevista chega como transcrição carregada ou como uma conversa por chat com um entrevistador conduzido pelo modelo de linguagem. O entrevistador insiste até a resposta ficar concreta e se apoia nas verdades do projeto, no glossário, nas skills e nas fontes conectadas.

- **Requisitos:** funcionais, não funcionais e regras de negócio, com critérios de aceite em Gherkin.
- **Diagramas:** processo em BPMN, sequência, workflow de estados e jornada do cliente.
- **Decisões:** cada resposta a uma pergunta do Estúdio vira um registro no formato ADR.

Todo requisito cita o trecho da transcrição que o sustenta ou a decisão que o mudou. Cada projeto é um repositório Git. Você cadastra as verdades do projeto na página dele, ou as levanta numa entrevista de fundação, que é opcional, e toda entrevista e toda análise do projeto as respeitam. O Estúdio não tem papéis nem aprovações: quem entra faz tudo. Quando você conclui uma entrevista, o Estúdio aprova os requisitos dela e marca o commit com a tag `aceite/ENT-NNNN`. Claude Code e outros agentes desenvolvem a partir desse repositório.

Este repositório é o sandbox. Ele roda na sua máquina, sem Azure, com conectores fake por padrão. O Estúdio não escolhe o modelo de linguagem por você. Depois de entrar, o primeiro passo é configurar o modelo, e sem essa escolha o Estúdio não cria projeto. O modelo chega por uma API compatível com OpenAI, com chave de API ou com usuário e senha do gateway, ou pelo Claude Code da máquina em modo headless. Para rodar sem custo, `ESTUDIO_LLM_PROVEDOR=fake` no `.env` conta como a escolha. O Claude Code tem custo. Leia [Rodar localmente](#rodar-localmente) antes de subir o servidor.

## O que o Estúdio faz

Estas são as capacidades que o código desta branch entrega:

- **Entrevista por chat.** Você escreve só a intenção, como "Quero que a empresa renove o capital de giro pelo app". O modelo propõe título, área, produto, segmento e os temas próprios da necessidade, que você edita antes de começar. Ele faz uma pergunta aberta e, depois, pergunta em rodadas de até 3 perguntas numeradas, cada uma com uma recomendação: "sim" aceita a recomendação. Ele propõe encerrar quando acha que basta. Com a sua concordância, a conversa vira a transcrição da entrevista. As suas falas valem como fonte, e as perguntas do entrevistador entram só como contexto.
- **Entrevistador que insiste.** A skill `grilling`, na versão 1.1.0, é a base da condução. O entrevistador não aceita o vago, como "rápido" ou "depende": ele insiste uma vez, com outro ângulo, um exemplo real ou o pior caso. Quando a sua fala contradiz uma verdade, um fato achado nas fontes ou o que você disse antes, ele mostra os dois lados e pede a decisão.
- **O que o entrevistador sabe.** A cada fala, ele recebe as verdades vigentes e o glossário do projeto, as skills da entrevista e, num ciclo, os requisitos aprovados. Ele também busca nas fontes conectadas e pergunta só o que as fontes não respondem. O cartão **O que o entrevistador já sabe** mostra o que ele tem, e a **Base da recomendação** mostra em que cada recomendação se apoia: um fato achado, uma verdade ou um requisito. As fontes valem para a instalação inteira, e você as conecta em **Configurações**. Jira, Confluence, Azure DevOps e Databricks só rodaram contra serviços simulados. Veja [LLM, login e conectores](docs/ROADMAP.md#llm-login-e-conectores).
- **Cobertura de negócio.** Os temas da necessidade e o checklist das skills da entrevista formam a lista que o entrevistador cobre. No chat, ele só propõe encerrar quando cada tema tem resposta, um "não sei" ou um "não se aplica", que só ele marca. O cartão **Temas do negócio** mostra "N de M resolvidos". Na análise, o modelo gera uma pergunta para o tema que a transcrição não responde e cuja resposta muda um requisito ou um fluxo.
- **Skills por entrevista.** Cada entrevista escolhe as skills do entrevistador: um perfil, que dá a persona, as normas e o checklist de temas, e as skills de conhecimento que houver, que dão o vocabulário do negócio. A escolha vale até a análise. Depois dela, as skills travam.
- **Verdades e glossário do projeto.** Você cadastra uma verdade, ou um termo do glossário, direto na página do projeto, e ela vale na hora, também nas conversas abertas. Se preferir levantar as verdades numa conversa, abra uma entrevista de fundação, que é opcional, por chat ou por transcrição, e clique em **Adotar as verdades**. Trocar ou encerrar uma verdade devolve a rascunho os requisitos aprovados que se apoiam nela, e a entrevista concluída dona deles volta ao questionamento. Um termo que você cadastrou não é sobrescrito pela análise.
- **Skills do projeto.** Você ensina um assunto ao entrevistador por entrevista: os termos, as regras, as exceções e o que ele sempre deve perguntar. Cada item cita o trecho da transcrição que o sustenta. Depois que você adota a skill, as entrevistas daquele projeto podem escolhê-la. Para mudá-la, você abre um novo ciclo, e a versão sobe.
- **Análise.** O LLM lê as transcrições redigidas e gera requisitos, diagramas, perguntas e termos de glossário. O Estúdio confere cada trecho citado contra a transcrição e descarta o requisito que fica sem fonte.
- **Questionamento por rodadas.** As perguntas formam uma árvore de dependências. Cada rodada traz as perguntas abertas cujas dependências já têm resposta, cada uma com uma recomendação. Uma pergunta de fato passa antes pelas fontes configuradas. Cada resposta vira uma decisão `DEC-NNNN` e uma nova versão dos itens que ela afeta. Uma decisão também pode tirar um requisito do escopo, e ele passa a rejeitado.
- **Lacunas técnicas.** A análise separa as perguntas que só o time técnico responde, como a origem dos dados, a integração e a stack. Elas não entram nas suas rodadas e não travam a conclusão. O cartão **Lacunas técnicas**, na tela **Questionamento**, e a seção de mesmo nome no `AGENTS.md` as listam. No MVP, o time técnico trabalha fora do Estúdio: o Estúdio não tem papel técnico e não recebe a resposta.
- **Confronto das regras.** Quando não resta pergunta para você, o Estúdio compara as regras da entrevista entre si e com as verdades e os requisitos aprovados do projeto. Ele procura duas regras que mandam fazer coisas diferentes no mesmo caso e o caso que nenhuma regra responde. Cada achado vira uma pergunta, com os dois lados e a opção "Não sei", numa rodada nova que trava a conclusão. "Não sei" fica como decisão em aberto e não trava. O caso que as regras já respondem vira critério de aceite num requisito em rascunho, que você lê no desfecho antes de concluir. O Estúdio descarta o achado cuja citação não está no texto. O confronto faz uma passada completa e mais uma só sobre o que mudou, e alterar uma resposta ou concluir libera mais uma. Uma fonte que contradiz um requisito que a pergunta afeta também vai para você, com os dois lados, em vez de resolver a pergunta. O confronto não acha a regra que ninguém disse nem escreveu e pode deixar passar um caso. Uma entrevista com todas as perguntas já respondidas antes desta versão só é confrontada quando alguém altera uma resposta.
- **Requisitos não funcionais sugeridos.** Na análise, o modelo compara os requisitos com a lista base de requisitos não funcionais do domínio e propõe até 5 que faltam. Cada proposta chega a você como uma pergunta, na última rodada. Nada vira requisito sem a sua decisão.
- **Árvore de decisão.** A aba mostra cada pergunta abaixo da pergunta de que depende, com o histórico de respostas. Para alterar uma resposta, o Estúdio mostra antes a prévia do impacto: as perguntas que reabrem, as que mantêm a resposta, as que ficam suspensas, as novas e os requisitos que perdem a aprovação. Nada é gravado antes da confirmação.
- **Rede do projeto.** A tela **Rede** mostra como os requisitos, as decisões, as verdades, os diagramas e as perguntas em aberto do projeto se ligam. Cada ligação vem de uma relação que o Estúdio já guarda. A decisão altera, afeta ou tira do escopo um requisito, e também afeta um diagrama. A verdade sustenta um requisito, e o diagrama o representa. A pergunta em aberto deixa em aberto o que ela afeta, depende de outra pergunta ou de uma decisão e pode questionar uma verdade. Dois requisitos podem ter um possível conflito, e uma decisão ou uma verdade pode substituir outra. Você escolhe um item e vê o que se liga a ele. A tela só lê. Ela não grava, não chama o LLM e não tem custo. Veja [Rede](docs/manual/MANUAL.md#rede).
- **Rascunho e retomada.** A tela do questionamento salva o que a pessoa marca ou escreve antes do envio. O painel lista as entrevistas em questionamento para continuar, primeiro as que têm um rascunho seu.
- **Conclusão.** Quando não resta pendência, você conclui a entrevista. Concluir é concordar com o desfecho, um texto com o que a entrevista decidiu e os requisitos dela. O Estúdio aprova de uma vez os requisitos, gera os diagramas definitivos e marca o commit com uma tag. Não há confirmação em separado nem aprovação por outra pessoa. O estado da entrevista, `aceita`, aparece na tela como **Concluída**.
- **Sem papéis.** Quem entra pode tudo, inclusive mudar as **Configurações**. A pessoa fica registrada como autora de cada commit e em cada evento da auditoria.
- **Ciclos.** Para mudar o que foi concluído, você abre um novo ciclo: uma entrevista por chat ligada à concluída. O entrevistador parte dos requisitos aprovados da cadeia. Cada entrevista tem um ciclo seguinte só, mesmo quando a conversa desse ciclo é descartada ou expira.
- **Envio ao repositório remoto.** A conclusão e a publicação enviam o repositório do projeto e a tag ao Azure Repos, ao GitHub, ao GitLab ou a outro servidor Git por HTTPS.
- **Auditoria.** Cada operação vira um commit no repositório do projeto, com a pessoa como autora, e um evento num log encadeado por hash. Nenhum commit entra sem o evento da operação. As telas filtram os eventos e exportam CSV.
- **Custo por entrevista.** Cada chamada ao LLM guarda os tokens e o custo. As telas somam o custo por tarefa, por modelo, por entrevista, por projeto e por mês. Um selo no menu lateral diz quando o LLM em execução gera custo.
- **Configurações plug'n'play.** Você troca o LLM, as fontes de fatos, o rastreador, a wiki e o repositório Git na tela **Configurações**, sem reiniciar o servidor. Os segredos ficam cifrados.
- **Skills plug'n'play.** A persona, as normas, os exemplos, a lista base de requisitos não funcionais dos prompts e o checklist de temas de negócio vêm de um perfil de domínio, que é uma skill. O padrão é o bancário, e `ESTUDIO_DOMINIO` escolhe outro como padrão da instalação. Uma skill de conhecimento acrescenta o vocabulário de um negócio. O método de condução, a `grilling`, é uma skill versionada do aplicativo.
- **Tarefas em segundo plano.** A análise, as rodadas, a alteração de resposta, a conclusão e a publicação rodam fora da requisição, com barra de progresso, cancelamento e aviso de término.
- **Layout e tema.** O menu **Exibir** troca o layout entre **Cabine**, o padrão, e **TUI**, que imita um programa de terminal. O tema **Escuro** ou **Claro** vale só na **Cabine**, e sem escolha segue o sistema. Na **TUI**, a barra de baixo lista as teclas de atalho. Veja [Layout, tema e celular](docs/manual/MANUAL.md#layout-tema-e-celular).
- **Login pelo Entra ID.** `ESTUDIO_AUTH=entra` troca o login de desenvolvimento pelo Microsoft Entra ID. Entra quem tem um dos grupos ou app roles de `ESTUDIO_ENTRA_ACESSO`.
- **Publicação opcional.** Você envia os requisitos aprovados de uma entrevista concluída ao rastreador e à wiki. A conclusão vale sem publicar.
- **Verificação visual.** Dois scripts abrem o Microsoft Edge e medem os diagramas e as telas como a pessoa os vê. Um terceiro captura as imagens do manual.
- **Régua de construibilidade.** Um script pede a um agente que planeje a construção a partir de um workspace concluído e conta as lacunas que ele achou. A medição chama o Claude Code e tem custo.

## Rodar localmente

Você precisa de:

- Python 3.11 ou mais novo.
- [uv](https://docs.astral.sh/uv/).
- `git` no `PATH`. O Estúdio chama o `git` a cada gravação.
- Um modelo de linguagem, se você quer o LLM real: a URL e a credencial de uma API compatível com OpenAI, ou o [Claude Code](https://code.claude.com/docs/en/headless) instalado e logado. O Estúdio não confere a conta do Claude Code. Sem modelo real, use o LLM fake no passo 1.
- O Microsoft Edge, se você quer rodar a [verificação visual](#verificação-visual).

Rode cada comando na raiz do repositório. O Estúdio procura a pasta `data/` e o arquivo `.env` na pasta em que o processo começa.

1. Para rodar sem custo e sem rede, ponha esta linha no arquivo `.env`. Com um modelo real, pule este passo.

	```
	ESTUDIO_LLM_PROVEDOR=fake
	```

	A linha conta como a escolha do modelo, e o painel não mostra o cartão de setup. O Estúdio usa o LLM fake, que devolve sempre a mesma saída para a mesma entrada. A variável vence o provedor salvo na tela **Configurações**, e a tela não a troca.
2. Instale as dependências:

	```
	uv sync
	```

3. Suba o servidor:

	```
	uv run estudio
	```

	No modo dev, o log mostra `ESTUDIO_SECRET_KEY ausente: chave de sessão aleatória; as sessões caem ao reiniciar`. O aviso é esperado. Depois de reiniciar o servidor, você entra de novo.
4. Abra <http://127.0.0.1:8000> e entre com um dos [usuários de desenvolvimento](#usuários-de-desenvolvimento). Sem `ESTUDIO_USUARIOS_DEV`, a tela **Entrar** oferece só a conta que está logada no seu computador.
5. Configure o modelo de linguagem. Pule este passo se você definiu `ESTUDIO_LLM_PROVEDOR`.
	Sem provedor escolhido, o **Painel** mostra o cartão **Conecte o modelo de linguagem** e esconde o formulário **Novo projeto**. O Estúdio também recusa criar projeto, com o erro 409 "Conecte o modelo de linguagem primeiro". Clique em **Configurar o modelo de linguagem** e escolha um dos dois caminhos na aba **Modelo de linguagem**:
	- **Compatível com OpenAI (OpenAI, Ollama):** preencha **URL base** e **Modelo**. Em **Autenticação**, `bearer` é o padrão e usa a chave de API no campo **Chave de API ou senha**. Com `basic`, preencha **Usuário** e **Chave de API ou senha** com o usuário e a senha do gateway. O Estúdio os envia no cabeçalho `Authorization: Basic`.
	- **Claude Code (local):** o Estúdio roda o `claude` da máquina em modo headless e presume que ele está instalado e logado. Ele não confere a conta. Cada chamada tem custo, e o Estúdio não tem teto de gasto. A seção [Custo com o LLM real](#custo-com-o-llm-real) traz o custo medido.

	Salve o cartão, clique em **Testar conexão** e depois em **Usar este provedor**. O **Painel** passa a mostrar o formulário **Novo projeto**.

	Se o executável `claude` está no `PATH`, o cartão do Claude Code já aparece como **Em uso**, com a origem **Padrão do Estúdio**. Para escolhê-lo, clique em **Usar este provedor** no próprio cartão. O guia [Configurar o modelo de linguagem](docs/manual/MANUAL.md#configurar-o-modelo-de-linguagem) traz o passo a passo.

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

Em 3 de dezembro de 2026, uma rodada com o mesmo provedor e o mesmo modelo mediu as tarefas da conversa por chat, das sugestões de requisito não funcional e da conclusão, que então se chamava aceite. A rodada fez 60 chamadas e custou US$ 7,47 no total, com duas entrevistas por chat, três conclusões e um ciclo. A tabela mostra só as tarefas novas:

| Tarefa | Quando roda | Chamadas | Custo médio por chamada | Tempo por chamada |
| --- | --- | --- | --- | --- |
| `enquadrar` | Início da conversa por chat | 2 | US$ 0,052 | 4 s |
| `entrevistar` | Cada fala sua no chat | 10 | US$ 0,058 | de 4 a 12 s |
| `ilustrar` | Diagrama pedido durante o chat | 1 | US$ 0,127 | 23 s |
| `sugerir_rnf` | Análise | 2 | US$ 0,105 | de 28 a 31 s |
| `materializar_rnf` | Resposta em texto livre a um RNF sugerido | 4 | US$ 0,035 | de 6 a 11 s |
| `aceite_processos` | Conclusão | 3 | US$ 0,295 | de 37 a 60 s |
| `aceite_sequencias` | Conclusão | 3 | US$ 0,298 | de 31 a 71 s |
| `aceite_workflows` | Conclusão | 3 | US$ 0,198 | de 23 a 35 s |
| `aceite_jornadas` | Conclusão | 3 | US$ 0,211 | de 18 a 36 s |

Uma conclusão chama as quatro tarefas `aceite_*`, que mantêm o nome da época do aceite, e custou cerca de US$ 1,00. O registro de decisões guarda a medição na linha `F7-A9` de `2026-12-03T01:05:15Z`.

Estas duas medições são de novembro e de 3 de dezembro de 2026, com versões anteriores dos prompts.

Em 19 de dezembro de 2026, a gravação do [vídeo](docs/video/README.md) mediu o fluxo de hoje, com verdades, glossário, skill e fontes de demonstração no chat. A sessão fez 67 chamadas em cerca de 1 hora e custou US$ 16,07:

| Trabalho | Chamadas | Custo |
| --- | --- | --- |
| Skill de garantias, ensinada por chat | 8 | US$ 0,87 |
| Entrevista principal, da primeira fala à conclusão, com 43 requisitos | 46 | US$ 13,19 |
| Novo ciclo, da primeira fala à análise | 12 | US$ 2,00 |
| Teste de conexão | 1 | US$ 0,01 |

Cada chamada do entrevistador custou US$ 0,20 em média. A tarefa mais cara foi `incorporar_resposta`, que reescreve os requisitos depois de cada resposta: 12 chamadas e US$ 3,94. Com uma fonte conectada, uma fala pode chamar o modelo até 3 vezes: a chamada que gera a pergunta e até 2 voltas depois de cada busca. Nenhuma medição cobre a entrevista de fundação.

A tarefa `confrontar` rodou uma única vez contra o modelo real, o `claude-opus-5-5` pelo `claude_code`, e levou 63 s com 43 requisitos. O `resolver_fato`, agora com os requisitos que a pergunta afeta, levou 12 s numa execução. O custo dessas execuções não foi medido.

O custo cresce com o tamanho das transcrições e com o número de perguntas. Para acompanhar o gasto, abra a tela **Custo** do projeto ou da entrevista. O painel mostra o custo do mês.

A interface avisa, mas não bloqueia. No pé do menu lateral, ao lado de **Sandbox**, um selo mostra o LLM em execução, como "Claude Code · pago". Com o LLM fake, o selo diz **Demonstração offline**, e nenhum aviso aparece. Com um provedor pago, os avisos aparecem em quatro lugares:

- Na entrevista, o passo **Analisar transcrições** mostra quanto uma análise custa em média com esse provedor, pela auditoria de todos os projetos. Sem histórico, o aviso diz que ainda não há análise com o provedor.
- Na conversa por chat, o encerramento avisa que a análise chama o modelo várias vezes.
- Na tela **Questionamento**, o envio das respostas mostra quanto a entrevista custou até agora.
- Na tela de conclusão, o aviso diz que a conclusão chama o modelo quatro vezes.

Iniciar o questionamento, o início da conversa por chat, cada fala do chat, **Pedir um diagrama do que foi dito**, **Propor as verdades**, **Propor a skill** e a alteração de uma resposta também chamam o LLM, sem aviso. Na medição acima, o início da conversa custou cerca de US$ 0,05, e cada diagrama, cerca de US$ 0,13.

### Testes e lint

Para rodar os testes e o lint:

```
uv run pytest -q
uv run ruff check .
```

Os testes ficam em `tests/auditoria`, `tests/config`, `tests/connectors`, `tests/core`, `tests/diagrams`, `tests/visual` e `tests/web`. Para rodar só os testes da interface, use `uv run pytest -q tests/web`.

Para rodar tudo, com a verificação visual e 8 processos em paralelo, como o Alicerce faz antes de cada commit de código:

```
uv run ruff check . && uv run ruff format --check . && uv run pytest -q -n 8 -m "visual or not visual"
```

## Documentação

Estas páginas cobrem o que este README não cobre:

- [Arquitetura do Estúdio](docs/ARCHITECTURE.md): como o código se organiza e por quê. Cobre o fluxo, os formatos de dados, o workspace, as tarefas em segundo plano, a configuração, a camada web, a segurança e o mapeamento para o Azure.
- [Lacunas abertas](docs/ROADMAP.md): o que falta e os riscos que o código aceita hoje.
- [Conectores externos](docs/conectores.md): configuração e operação de Jira, Confluence, Azure DevOps e Databricks.
- [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md): registro do aplicativo, o acesso por app role ou grupo, variáveis e diagnóstico.
- [Criar uma skill de perfil ou de conhecimento](docs/dominios.md): a skill que troca persona, normas, exemplos e checklist de temas, a skill que acrescenta vocabulário de negócio, e a variável `ESTUDIO_DOMINIO`.
- [ADR 0001: comentários e dúvidas ficam no workspace Git](docs/adr/0001-visao-colaborativa.md): a proposta da visão colaborativa, ainda sem código. A revisão de 2026-12-03 registra os papéis, o aceite e os ciclos, e a de 2026-12-19 registra o fim dos papéis e das aprovações.
- [Mapa de SHAs](docs/auditoria/mapa-sha.tsv): o histórico foi reescrito em 2026-11-30 para trocar o e-mail do autor. As trilhas de decisão anteriores a essa data citam SHAs antigos. Procure o prefixo na primeira coluna para achar o commit atual.

Para aprender o uso pela interface, com as telas, comece por estes dois materiais:

- [Manual do Estúdio de Requisitos](docs/manual/MANUAL.md): um tutorial do login à conclusão e à publicação, guias de tarefa e a referência de acesso, estados e telas.
- [Vídeo do tour](docs/video/estudio-de-requisitos-tour.mp4): um tour da interface, com narração. A [página do vídeo](docs/video/README.md) traz os capítulos, a legenda e como regravar.

As imagens do manual e o vídeo ficam no Git LFS. Se um deles abrir como texto, rode `git lfs pull`.

## Usuários de desenvolvimento

No modo dev, a tela **Entrar** lista usuários sem senha. Sem configuração, a lista tem só a conta que está logada no computador, com o nome dessa conta. Quem entra faz tudo: o Estúdio não tem papéis. O nome identifica as suas respostas no histórico e na auditoria, e aparece como autor dos commits.

Para trocar a lista, defina `ESTUDIO_USUARIOS_DEV` no formato `login[=Nome],...`. Sem `=Nome`, o nome na tela é o login com a primeira letra maiúscula:

```
ESTUDIO_USUARIOS_DEV=ana=Ana Souza,bruno,carla=Carla Lima
```

O login usa minúsculas, dígitos e hífen, de 2 a 63 caracteres. A variável substitui a lista inteira, e um login inválido impede a app de subir. O parser é a função `usuarios_dev` em `src/estudio/web/config.py`.

O formato antigo `login=papel`, como `ana=area`, não é recusado: o Estúdio lê o valor depois do `=` como o nome. Se a sua instalação ainda usa esse formato, troque os papéis por nomes.

Fora do modo dev, o login é pelo Microsoft Entra ID, e entra quem tem um dos grupos ou app roles de `ESTUDIO_ENTRA_ACESSO`. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) explica o registro do aplicativo e a variável.

Todo usuário logado vê todas as telas e usa todas as ações, inclusive as **Configurações** e a auditoria global. As máquinas de estado `ENTREVISTA`, `FUNDACAO`, `SKILL` e `REQUISITO` em `src/estudio/domain/states.py` só dizem quais transições existem. Duas regras seguem valendo para todos:

- Só quem iniciou uma tarefa a cancela e vê o resultado, a falha e o link dela. O teste de conexão do LLM, que não tem projeto, também é só de quem o iniciou.
- Só a conclusão aprova um requisito, e a tela oferece só **Rejeitar** num requisito em rascunho. O caso de uso confere a transição de novo.

## Fluxo completo na interface

Neste roteiro, você leva uma entrevista da transcrição até a conclusão e a publicação, com a transcrição de exemplo `samples/transcricoes/a-capital-giro-pj.txt`. O LLM fake e os conectores fake dispensam rede e chave de API. O [manual](docs/manual/MANUAL.md) traz o mesmo percurso com as telas.

O roteiro presume que o modelo de linguagem já foi escolhido. Sem escolha, o **Painel** do passo 2 mostra o cartão **Conecte o modelo de linguagem** no lugar do formulário **Novo projeto**, e o Estúdio não cria o projeto. Para seguir o roteiro com o LLM fake, defina `ESTUDIO_LLM_PROVEDOR=fake` antes de subir o servidor. O Claude Code e uma API compatível com OpenAI chamam o modelo real e têm custo. Para configurá-los, siga o passo 5 de [Rodar localmente](#rodar-localmente).

Uma pessoa só faz o roteiro inteiro, porque o Estúdio não separa funções.

A análise, o início do questionamento, o envio de respostas, a alteração de resposta, a conclusão e a publicação rodam em segundo plano. O botão leva à página da tarefa, que mostra a barra de progresso e as etapas. No fim, a página mostra o resultado e o botão **Ver o resultado**. Você pode sair da página da tarefa. O selo no topo das outras telas mostra as suas tarefas em andamento, e uma notificação avisa quando cada uma termina. Se você volta ao Estúdio depois de várias terminarem, o aviso é um só, o da tarefa mais recente, com "Mais N tarefas terminaram." no fim. Outra pessoa logada abre a página da sua tarefa e vê o tipo, o título, o estado, as etapas e o projeto. O resultado, a falha e o link ficam só para você.

1. Na tela **Entrar**, escolha o seu usuário e clique em **Entrar**.
2. No **Painel**, preencha o formulário **Novo projeto** e clique em **Criar projeto**.
	O Estúdio cria o repositório `data/workspaces/<id>/`. O id vem do nome: "Capital de Giro PJ" vira `capital-de-giro-pj`. O cabeçalho da visão geral do projeto mostra o id depois de "repositório".
3. Na visão geral, clique em **Nova entrevista** e preencha os campos.
	Em **Entrevistados**, escreva o nome de cada pessoa ouvida igual ao falante da transcrição. Cargo, área e contato são opcionais. O contato aceita só e-mail ou login corporativo.
	Em **Skills do entrevistador**, deixe o perfil **Bancário**, que vem marcado.
4. Clique em **Criar entrevista**.
	A entrevista ganha o id `ENT-0001`.
5. Na tela da entrevista, em **Carregar transcrições**, escolha ou arraste o arquivo e clique em **Carregar e redigir**.
	- O Estúdio aceita `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo. O limite é `LIMITE_BYTES` em `src/estudio/pipeline/ingest.py`. Um envio leva até `ESTUDIO_MAX_ARQUIVOS` arquivos.
	- Antes de gravar, o Estúdio troca CPF, CNPJ, e-mail, telefone, cartão, agência e conta por marcadores como `[CPF]`. CPF, CNPJ e cartão só saem quando o dígito verificador confere.
	- Só o texto redigido vai para o Git e para o LLM. O arquivo original vai para `data/raw/`, fora do Git.
	- O aviso lista `TRN-0001` e o total de dados pessoais removidos. A seção **Transcrições redigidas** mostra a transcrição com os segmentos numerados.
6. Em **Próximos passos**, clique em **Analisar transcrições**.
	- A página da tarefa mostra uma etapa por tarefa do LLM, de **Requisitos** a **Glossário**, e a etapa **Gravar no repositório do projeto**.
	- O LLM gera requisitos, diagramas, perguntas, sugestões de requisito não funcional e termos de glossário. Cada requisito cita trechos literais da transcrição.
	- O Estúdio confere cada trecho contra a transcrição redigida e remove o trecho que não aparece nela. Um requisito sem trecho conferido e sem decisão que o sustente é descartado.
	- No fim, a página mostra "Análise concluída", com o total de requisitos, diagramas e perguntas.
7. Clique em **Ver o resultado**.
	O **Relatório da análise** da entrevista resume os itens gerados e os descartados. Em **Relatório completo, como está no repositório**, cada descarte traz o motivo.
8. Em **Próximos passos**, clique em **Iniciar questionamento**.
	- Antes de abrir a rodada, o Estúdio procura a resposta de cada pergunta de fato nas fontes em uso. A resposta encontrada aparece na tela **Questionamento**, em **Fatos resolvidos pelas fontes**, com a evidência, e não chega a você como pergunta.
	- Um fato sem resposta nas fontes vira pergunta de decisão, marcada com "fato não encontrado nas fontes". Sem nenhuma fonte configurada, a marca é "nenhuma fonte de conhecimento configurada; confirme ou corrija a recomendação".
	- No fim, a página da tarefa mostra "Rodada 1 aberta" e o número de perguntas.
9. Abra a entrevista e clique em **Abrir o questionamento**.
	A tela **Questionamento** mostra a rodada atual: todas as perguntas abertas cujas dependências já têm resposta. Cada pergunta traz uma recomendação. As lacunas técnicas ficam fora da rodada, no cartão **Lacunas técnicas**.
10. Em cada pergunta, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**. Depois, clique em **Registrar respostas**.
	- O que você marca ou escreve fica salvo como rascunho antes do envio. Se você sair, o rascunho volta quando você abre a tela de novo.
	- Na tarefa, cada resposta vira uma decisão `DEC-NNNN` e gera uma nova versão dos requisitos e diagramas afetados.
	- Você pode responder parte da rodada. A rodada seguinte abre quando todas as perguntas da rodada atual têm resposta.
	- A última rodada traz as perguntas "RNF sugerido pelo modelo", com o selo **Sugerido pelo modelo**. Adotar cria o requisito não funcional em rascunho, e **Aceitar a recomendação** também adota. Não adotar o deixa de fora. Uma resposta em texto livre passa pelo modelo, que decide se adota e com que valores.
	- Para mandar a rodada a uma pessoa fora do Estúdio, clique em **Exportar questionário (Markdown)**. O Estúdio não importa o arquivo respondido. Registre as respostas recebidas nesta mesma tela.
11. Quando a tela **Questionamento** mostrar "Fronteira vazia", resolva as **Pendências** do cartão **Concluir a entrevista**.
	A conclusão fica bloqueada por pergunta aberta ou suspensa, por conflito entre dois requisitos e por requisito funcional sem critério de aceite. A lacuna técnica aberta não bloqueia. Para resolver um conflito, abra um dos requisitos, clique em **Rejeitar**, em **Ações**, e confirme. A rejeição é definitiva.
12. Clique em **Revisar o desfecho e concluir**. Leia o **Desfecho**, clique em **Concluir entrevista** e confirme no diálogo.
	- O Estúdio calcula o desfecho na hora e o grava em `entrevistas/ENT-0001/desfecho.md` só na conclusão. Se o desfecho mudou depois que você abriu a tela, a conclusão recusa com "O desfecho mudou desde que a tela foi aberta". Abra a tela de novo e leia a diferença.
	- A tarefa gera os diagramas definitivos, aprova os requisitos em rascunho do desfecho e marca o commit com a tag `aceite/ENT-0001`. A entrevista passa a `aceita`, que a tela chama de **Concluída**.
	- A seção **Pronto para desenvolvimento** mostra a tag, quem concluiu, os requisitos aprovados, os diagramas definitivos e o estado do envio ao repositório remoto. Sem repositório remoto configurado, a conclusão fica só no repositório local.
13. Opcional: abra a aba **Publicação**. Confira o campo **Projeto no rastreador**, clique em **Publicar N requisito(s)** e confirme.
	- A publicação não pode ser cancelada depois de começar, porque o envio ao rastreador e à wiki não volta atrás.
	- O Estúdio envia ao rastreador e à wiki os requisitos aprovados de que a entrevista é dona.
	- Cada requisito publicado guarda os links no campo `publicacoes` e continua `aprovado`. A entrevista continua `aceita`. Publicar de novo atualiza os mesmos itens.
	- Com os conectores fake, os links começam com `memoria://`. Os itens publicados ficam só na memória do processo.

Para entrevistar por chat em vez de carregar uma transcrição, clique em **Entrevistar por chat**, na visão geral do projeto. Escreva a intenção e clique em **Começar a conversa**. Confira o enquadramento que o modelo propõe e ajuste os temas da necessidade, um por linha, em **O que esta necessidade pede para descobrir**. Depois, clique em **Confirmar e começar a entrevista**. Responda às perguntas do entrevistador. O cartão **O que o entrevistador já sabe** mostra as verdades, os termos do glossário e as skills que ele recebe, os **Fatos achados nas fontes** e as fontes conectadas. Depois da primeira pergunta, ele pergunta em rodadas numeradas, cada uma com uma recomendação. Quando a recomendação tem apoio, a **Base da recomendação** diz em quê. Responda "sim" para aceitar a recomendação, ou escreva a sua resposta. Se a sua resposta contradiz uma verdade, um fato ou o que você disse antes, o entrevistador mostra os dois lados e pede a decisão. Quando uma fonte não responde, a tela avisa "Sem resposta agora" e diz qual. O cartão **Temas do negócio** mostra "N de M resolvidos": um tema fica resolvido com uma resposta, com um "não sei" ou com um "não se aplica", que só o entrevistador marca. Para ver o fluxo como ele entendeu, clique em **Pedir um diagrama do que foi dito**. Quando ele propuser encerrar, clique em **Concordo: encerrar e analisar**. A análise roda sobre as suas falas e sobre as recomendações que você aceitou, e o fluxo segue do passo 7. Antes de começar a conversa, ou antes da análise de uma entrevista por transcrição, escolha as skills no seletor **Skills do entrevistador**. Sem escolha, vale o perfil padrão da instalação. Sem atividade, a conversa expira em `ESTUDIO_CONVERSA_PRAZO_DIAS` dias, 7 por padrão, e a entrevista volta a `criada`. Para desistir antes, clique em **Descartar a conversa**.

Para registrar as verdades de um projeto, cadastre-as na visão geral, no cartão **Verdades do projeto**. Abra **Cadastrar uma verdade**, escreva uma regra por vez, numa frase completa, de 5 a 500 caracteres, e clique em **Cadastrar verdade**. A verdade vale na hora, também nas conversas abertas, e o entrevistador deixa de perguntar o que ela diz. **Mudar** troca o texto, e **Encerrar** tira a verdade de vigência. Em qualquer dos dois, os requisitos aprovados que se apoiam nela voltam a rascunho, e a entrevista concluída dona deles volta a `em_questionamento`. O Estúdio recusa uma verdade com o texto de outra vigente. O cartão **Glossário** funciona do mesmo jeito: **Cadastrar um termo** guarda o termo, a definição e os sinônimos a evitar, e a análise não sobrescreve o que você cadastrou.

A entrevista de fundação é a outra forma de levantar as verdades, e é opcional. Na visão geral do projeto, abra **Levantar as verdades numa entrevista de fundação (opcional)**, informe quem fala pelo projeto, se não for você, e clique em **Criar a entrevista de fundação**. O projeto aceita uma só entrevista de fundação nova, e as mudanças vêm por ciclo. Conduza a fundação por chat, como a entrevista de negócio, ou carregue a transcrição de uma reunião. O entrevistador de fundação segue um roteiro de 9 temas: o público, a lei e a norma, os canais, os sistemas, as alçadas, os dados vedados, os prazos e as metas, o que fica fora do escopo e quem decide uma mudança. Quando a conversa termina, ou com a transcrição carregada, clique em **Propor as verdades**. O modelo propõe verdades com o trecho que as sustenta, e descarta a que não tem trecho na transcrição. Leia a proposta e clique em **Adotar as verdades**. A adoção grava a tag `aceite/ENT-NNNN`. A partir dela, a visão geral lista as verdades vigentes, e toda entrevista e toda análise do projeto as recebem. Um projeto sem verdades segue entrevistando e analisando. Para trocar uma verdade levantada na fundação, você pode usar **Mudar** na visão geral ou abrir um novo ciclo da fundação. Na adoção do ciclo, cada requisito aprovado que cita a verdade trocada volta a rascunho, e a entrevista concluída dona dele volta a `em_questionamento`.

Para ensinar um assunto do negócio ao entrevistador, crie uma skill do projeto. Na visão geral do projeto, abra **Criar uma skill por entrevista**, dê o nome do assunto e clique em **Criar a entrevista da skill**. Conduza a entrevista por chat ou carregue uma transcrição, e clique em **Propor a skill**. O modelo propõe os itens com o trecho que os sustenta, e o Estúdio descarta o que não tem trecho na transcrição. Leia a proposta e clique em **Adotar a skill**. A partir da adoção, o seletor **Skills do entrevistador** das entrevistas do projeto mostra a skill, com o selo **do projeto**. Para mudá-la, clique em **Mudar** ao lado dela.

Para incluir outra transcrição depois da análise, carregue o arquivo antes de iniciar o questionamento e analise de novo. A nova análise substitui os requisitos em rascunho e os diagramas que vieram só desta entrevista. As perguntas abertas da análise anterior ficam descartadas.

Para mudar uma resposta já registrada, mesmo depois da conclusão, abra a aba **Árvore de decisão** da entrevista. Selecione a pergunta e clique em **Alterar esta resposta**. Escreva a nova resposta e o motivo e clique em **Avaliar impacto**. Quando a tarefa termina, clique em **Ver o resultado** para ver a prévia: as perguntas que reabrem, as que mantêm a resposta, as que ficam suspensas, as novas e os requisitos que perdem a aprovação. Nada é gravado até você clicar em **Confirmar alteração**. A alteração volta a entrevista a `em_questionamento` e devolve a rascunho os requisitos aprovados que citam a decisão substituída. Você conclui a entrevista de novo.

Para mudar ou completar o que foi concluído, abra um novo ciclo. Na tela da entrevista concluída, abra **Abrir novo ciclo**, escreva o que mudou ou faltou e clique em **Começar o ciclo**. O ciclo é uma entrevista por chat ligada à concluída. Ele parte do título, da área, do produto e do segmento da concluída, e o enquadramento confirmado pode mudar esses campos. Se uma decisão do ciclo alterar um requisito aprovado de outra entrevista, o requisito volta a rascunho, e a outra entrevista volta a `em_questionamento`. Você a conclui de novo, e a conclusão seguinte grava uma tag nova, como `aceite/ENT-0001-2`.

Se a conversa do ciclo for descartada ou expirar, o ciclo volta a `criada`. Você começa outra conversa ou carrega uma transcrição na tela do ciclo. O ciclo continua sendo o ciclo seguinte da concluída, e por isso a concluída não abre outro.

Enquanto uma tarefa roda num projeto, o Estúdio recusa outra tarefa e as outras gravações no mesmo projeto, inclusive o cadastro de verdades e de termos. A mensagem diz qual tarefa está rodando, quem a iniciou e a que horas. O rascunho das respostas espera a tarefa terminar e tenta de novo sozinho. A conversa por chat é a exceção: as falas, **Pedir um diagrama do que foi dito** e **Pedir a resposta de novo** seguem durante a tarefa. Na página da tarefa, quem a iniciou pode clicar em **Cancelar**. O cancelamento vale na próxima etapa, e nada é gravado no repositório. A publicação, o envio ao repositório remoto e o teste de conexão do LLM não têm **Cancelar**.

As outras telas do projeto ficam no menu lateral:

- **Requisitos** filtra por tipo, situação, segmento e produto.
- **Não funcionais** agrupa os requisitos não funcionais por categoria e marca os que não têm métrica.
- **Diagramas** desenha cada diagrama no navegador e baixa a fonte em **Baixar fonte**. Uma sequência longa sai em partes, e o menu baixa uma parte ou um `.zip` com todas.
- **Rede** mostra como os requisitos, as decisões, as verdades, os diagramas e as perguntas em aberto se ligam. Clique num item para ver o que se liga a ele. Uma tabela com os mesmos itens funciona sem JavaScript.
- **Glossário e decisões** lista os termos e as decisões do projeto.
- **Auditoria** lista os eventos do projeto, com filtros por pessoa, ação, entrevista e período. O selo de integridade diz se a cadeia de hash do log confere. Ele acusa uma linha editada, mas não acusa as últimas linhas apagadas nem o arquivo reescrito por inteiro. Veja [Lacunas abertas](docs/ROADMAP.md#o-selo-de-integridade-da-auditoria-não-detecta-a-reescrita-do-arquivo). **Exportar CSV** baixa os eventos filtrados.
- **Custo** soma as chamadas ao LLM por tarefa, por modelo e por entrevista. O valor aparece em US$, e em R$ só com uma taxa de câmbio configurada. Quando o provedor não informa o custo, a tela marca o valor como estimativa.
- **Histórico** lista os commits do workspace e mostra o diff de cada arquivo.

A entrevista tem as abas **Visão geral**, **Conversa**, **Questionamento**, **Árvore de decisão**, **Perguntas e respostas**, **Custo** e **Publicação**. **Perguntas e respostas** mostra cada resposta como o log de auditoria guardou: quem respondeu, quando e de onde veio. A entrevista de fundação e a de skill do projeto mostram só **Visão geral**, **Conversa** e **Custo**.

O menu lateral mostra **Configurações**, com cinco abas: **Modelo de linguagem**, **Fontes e publicação**, **Repositório Git**, **Preços e câmbio** e **Auditoria global**.

## Onde ficam os artefatos

A pasta de dados é `data/` por padrão. A variável `ESTUDIO_DADOS` muda esse caminho.

| Caminho | Conteúdo | Versionado |
| --- | --- | --- |
| `data/workspaces/<projeto>/` | Um repositório Git por projeto, com os artefatos da tabela abaixo. | Sim, no repositório do projeto. |
| `data/raw/<projeto>/<ENT>/<TRN>.<extensão>` | O arquivo original de cada transcrição, com os dados pessoais. | Não. |
| `data/tarefas/<id>.json` | O estado de cada tarefa em segundo plano: etapas, resultado ou falha. Ao subir, o Estúdio marca como falha a tarefa que um reinício interrompeu. | Não. |
| `data/conversas/<projeto>/<ENT>.jsonl` | Os turnos de uma conversa por chat, já redigidos. Cada pergunta do entrevistador guarda a cobertura dos temas do checklist e, depois da primeira, a rodada de perguntas com a recomendação de cada uma. O sha256 de cada turno fica no log de auditoria do projeto. O arquivo continua depois da análise, e a tela da conversa o lê. A expiração, o descarte e a abertura de outra conversa sobre um arquivo órfão apagam o arquivo. | Não. |
| `data/rascunhos/<projeto>/<PRG>.json` | O rascunho salvo na saída da página que passou do limite de um commit forçado por pessoa e pergunta a cada 5 s. O texto já vem redigido. O próximo commit de rascunho o leva para a pergunta e apaga o arquivo. | Não. |
| `data/config/conexoes.json` | A configuração salva pela tela **Configurações**: LLM, conexões, destinos de publicação, repositório Git, preços e câmbio. Os segredos ficam cifrados. No modo dev, sem `ESTUDIO_CHAVE_CONFIG`, a chave da cifra fica em `data/config/.chave`, na mesma pasta. Quem lê a pasta decifra os segredos. | Não. |
| `data/auditoria/app.jsonl` | A auditoria global: entrada, saída, login recusado, mudança de configuração e teste de conexão. | Não. |

Cada operação na interface grava um commit no workspace. O autor do commit é a pessoa logada, com o e-mail `<login>@estudio.local`. A mensagem descreve a operação, por exemplo `requisito(RF-0001): rejeitar -> rejeitado`. Se a operação falha, o workspace volta ao último commit.

Um workspace tem esta estrutura:

| Caminho | Conteúdo |
| --- | --- |
| `AGENTS.md` | Índice para agentes, regenerado a cada commit. A tabela de diagramas diz se cada um é definitivo, com a tag da conclusão, ou se não é insumo. A seção **Lacunas técnicas** lista as perguntas que só o time técnico responde. A seção **Quando faltar informação** manda o agente perguntar ao engenheiro o que não está nos arquivos, em vez de inventar. |
| `CLAUDE.md` | Uma linha: `@AGENTS.md`. |
| `projeto.yaml` | Dados do projeto. |
| `GLOSSARY.md` | Termos do glossário, com os sinônimos a evitar. Os que você cadastrou na página do projeto e os que a análise achou. |
| `entrevistas/<ENT>/entrevista.yaml` | Dados e status da entrevista, o tipo (`negocio`, `fundacao` ou `skill`) e as skills que a conduzem. |
| `entrevistas/<ENT>/<TRN>.md` | Transcrição redigida, com um segmento numerado por linha. |
| `entrevistas/<ENT>/analise.md` | Relatório da análise: itens gerados, itens descartados com o motivo, provedor, modelo e versões de prompt. |
| `entrevistas/<ENT>/desfecho.md` | O desfecho da conclusão: o que a entrevista decidiu e os requisitos dela. O Estúdio o grava só ao concluir. |
| `entrevistas/<ENT>/aceite.yaml` | O registro da conclusão, que mantém o nome `aceite`: tag, quem concluiu e quando, sha256 do desfecho, requisitos aprovados, diagramas definitivos e o hash do evento na auditoria. Na adoção das verdades e na de uma skill do projeto, os requisitos e os diagramas ficam vazios, e o sha256 é o de `verdades.yaml` ou o de `skill.yaml`. |
| `entrevistas/<ENT>/verdades.yaml` | Numa entrevista de fundação, a proposta das verdades: as verdades propostas, os ids das verdades vigentes que ela revoga e as propostas descartadas, com o motivo de cada descarte. |
| `verdades/VRD-NNNN.md` | Uma verdade do projeto, cadastrada na página do projeto ou adotada de uma entrevista de fundação. O status diz se ela está vigente ou se foi trocada ou encerrada e não vale mais. O arquivo de uma verdade trocada nunca é apagado. |
| `entrevistas/<ENT>/skill.yaml` | Numa entrevista de skill do projeto, a proposta da skill: cada item com o trecho que o sustenta, os itens retirados da versão anterior e os descartados, com o motivo. |
| `skills/<id>/SKILL.md` | A versão vigente de uma skill do projeto, no formato padrão de skills de agentes. O Estúdio gera o arquivo quando você adota a skill. |
| `requisitos/<id>.md` | Um requisito `RF-`, `RNF-` ou `RN-`. O front matter YAML é o dado canônico, e o corpo é a versão legível. O requisito guarda em `verdades` os ids das verdades do projeto em que se apoia. O requisito publicado guarda os links do rastreador e da wiki em `publicacoes`. |
| `processos/PRC-NNNN.json`, `.bpmn` e `.md` | Processo: modelo, BPMN 2.0 com DI e página. |
| `sequencias/SEQ-NNNN.json`, `.mmd` e `.md` | Diagrama de sequência: modelo, Mermaid e página. |
| `workflows/WFL-NNNN.json`, `.mmd` e `.md` | Workflow de estados: modelo, Mermaid e página. |
| `jornadas/JOR-NNNN.json`, `.mmd` e `.md` | Jornada do cliente: modelo, Mermaid e página. |
| `perguntas/PRG-NNNN.yaml` | Pergunta do questionamento, com status, natureza (`fato`, `decisao` ou `tecnica`), rodada, resposta e, quando um tema do checklist a motivou, o id do tema. Quando uma fala contradiz uma verdade do projeto, guarda o id da verdade. |
| `decisoes/DEC-NNNN.md` | Decisão no formato ADR, ligada à pergunta de origem. Guarda a recomendação da pergunta e os requisitos que a decisão tirou do escopo. |
| `questionarios/<ENT>-rodada-NN.md` | Rodada exportada para resposta assíncrona. |
| `auditoria/eventos.jsonl` | Log de auditoria do projeto, só de acréscimo e encadeado por hash, com os eventos de cada operação e de cada chamada ao LLM. |

O `.md` de cada diagrama traz o título, a figura e a seção **Explicação**, com a mesma numeração da figura. Nos diagramas Mermaid, a figura é um bloco `mermaid`. Uma sequência longa tem um bloco por parte, cada um com o título **Parte k de n**, porque o GitHub e o Azure DevOps desenham um diagrama por bloco. No BPMN, a figura é um link para o `.bpmn`. Quando o verificador do diagrama encontra um problema, a página ganha a seção **Avisos do verificador**.

A tag `aceite/<ENT>` marca o commit de cada conclusão. A partir da segunda conclusão da mesma entrevista, a tag ganha o número, como `aceite/ENT-0001-2`.

Para listar os arquivos e as tags de um projeto real:

```
git -C data/workspaces/<projeto> ls-files
git -C data/workspaces/<projeto> tag --list "aceite/*"
```

A seção [Workspace versionado](docs/ARCHITECTURE.md#workspace-versionado-fonte-de-verdade-dos-artefatos) da arquitetura descreve a mesma estrutura. O código que grava cada arquivo está em `src/estudio/store/workspace.py`.

## Usar o workspace com Claude Code e outros agentes

Cada workspace traz dois arquivos para agentes:

- `AGENTS.md`: o Estúdio regenera este arquivo em todo commit. Ele explica como ler o repositório, lista as convenções para agentes e indexa entrevistas, requisitos, diagramas, perguntas abertas, lacunas técnicas, perguntas suspensas e decisões. A seção **Pronto para desenvolvimento** lista as entrevistas concluídas. Ela diz ao agente que o insumo de desenvolvimento são só essas entrevistas, lidas na tag da conclusão: os requisitos aprovados, o desfecho e os diagramas definitivos. Não edite o arquivo à mão, porque a próxima operação o sobrescreve.
- `CLAUDE.md`: contém só a linha `@AGENTS.md`. O Claude Code lê o `CLAUDE.md` e importa o `AGENTS.md` por essa linha. Outros agentes que seguem a convenção `AGENTS.md` leem o arquivo direto.

Para abrir o Claude Code num projeto, entre no workspace e rode `claude`:

```
cd data/workspaces/credito-pj
claude
```

Troque `credito-pj` pelo id do projeto. Para ver o histórico de um artefato, rode `git log --follow -- requisitos/RF-0001.md` dentro do workspace.

O agente deve seguir as convenções do `AGENTS.md`. Entre elas, a mudança de status de um requisito passa só pelas transições de `estudio.domain.states`, e os marcadores como `[CPF]` ficam como estão.

Se um agente editar arquivos do workspace, faça commit das mudanças antes da próxima operação na interface. Cada operação roda `git add -A` e leva junto o que estiver sem commit, com a pessoa logada como autora. Se a operação falhar, o Estúdio roda `git reset --hard HEAD` e `git clean -fd`, e as mudanças sem commit se perdem.

Não faça commit enquanto uma tarefa de respostas, de alteração, de conclusão ou de publicação roda no projeto. Essas tarefas conferem o último commit antes de gravar. Se ele mudou, a tarefa falha com "O projeto mudou durante a tarefa" e não grava nada. Rode a operação de novo.

## Verificação visual

A verificação visual abre o Microsoft Edge e mede o que a pessoa vê: os diagramas desenhados e as telas da interface. Ela precisa do Edge instalado. O Playwright, das dependências de dev, usa o Edge da máquina e não baixa navegador.

Sem o Edge, o pytest marca como `skipped` cada teste que desenha, com o motivo, e não acusa falha. Numa máquina sem o Edge, uma execução verde não verificou nada no navegador.

A suíte normal pula a verificação visual. Na raiz do repositório, rode:

```
uv run pytest -m visual
```

O comando roda 166 testes, contados por `--collect-only`:

- 92 testes em `tests/visual/`: os 86 casos da bateria de diagramas, 5 controles do detector e um teste de cobertura.
- 74 testes de tela, em `tests/web/test_*_navegador.py`. O principal, em `tests/web/test_telas_navegador.py`, abre as 30 telas da lista `TELAS` em 1440 e 390 px, nos layouts Cabine e TUI. Cada tela precisa passar sem violação grave ou crítica do axe-core, sem rolagem horizontal e sem erro de console. Os outros conferem o acabamento de telas e cartões, o aviso de tarefas terminadas, a conversa, a skill do projeto, a rede do projeto, o menu **Exibir**, o layout TUI e as teclas.

Para recontar os testes, rode `uv run pytest -m visual --collect-only -q`. Para recontar as telas, rode `uv run python -c "import sys; sys.path[:0] = ['tests']; from web.test_telas_navegador import TELAS; print(len(TELAS))"`.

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

O script sobe o Estúdio numa pasta temporária, com o LLM fake e 0,25 s de latência por chamada. No Edge, ele percorre o fluxo do login à conclusão e à publicação, com rascunho, árvore de decisão e alteração de resposta. Depois, percorre a conversa por chat e um novo ciclo, e passa pela auditoria, pelo custo e pelas configurações. Por fim, fotografa cada tela visitada em 1440, 1024, 768 e 390 px. Algumas telas também saem no tema escuro, em 1440 px. A execução leva cerca de 3 minutos.

Em cada tela e largura, o script mede a rolagem horizontal e os erros de console, inclusive os de CSP. Em 1440 e 390 px, ele também roda o axe-core e conta as violações graves e críticas. Ele sai com 1 se alguma medição falha.

As opções são `--saida`, com a pasta das saídas, `--atraso`, com os segundos por chamada ao LLM fake, `--larguras`, com a lista separada por vírgula, e `--layout`, com `cabine` ou `tui`. Sem `--layout`, as telas saem no layout que o app usa por padrão. As saídas ficam em `data/telas/`, fora do Git:

- `data/telas/fluxo/<NN>-<tela>.png`: a screenshot de cada tela no momento do fluxo, em 1440 px.
- `data/telas/<tela>-<largura>.png`: a screenshot de cada tela em cada largura. No tema escuro, o nome termina em `-escuro`.
- `data/telas/medicao.json`: as telas visitadas, cada medição e o resumo.

### Imagens do manual

As imagens do [manual](docs/manual/MANUAL.md) saem do app real, com o LLM fake. Para gerar de novo, rode:

```
uv run python scripts/capturar_manual.py
```

O script sobe o Estúdio com o cenário de `tests/web/telas.py` e percorre no Edge o tutorial e os guias do manual. A ordem do percurso dá o número de cada imagem. Por isso, uma tela nova no meio do percurso muda o número das que vêm depois, e as imagens citadas no manual acompanham o `INDICE.md`. Os temas da necessidade e as rodadas de perguntas, com a recomendação e a base de cada uma, são escritos no script, porque o LLM fake não os propõe. O script apaga os PNG numerados de `docs/manual/img/`, grava as imagens novas e reescreve `docs/manual/img/INDICE.md`, com a rota, a pessoa e a seção do manual de cada imagem. `--saida` troca a pasta. O desktop sai em 3840x2160 pixels, e o celular em 1170x2532. Os PNG ficam no Git LFS.

O log da captura traz três avisos esperados. O primeiro diz que a chave de sessão é aleatória, porque falta `ESTUDIO_SECRET_KEY`. O segundo diz que a chave da configuração foi gerada só para desenvolvimento. O terceiro é um `git push falhou (rede)` para `http://127.0.0.1:9/cartoes-pf.git/`, porque a imagem 61 mostra um envio ao remoto que falhou.

## Variáveis de ambiente

O Estúdio lê a configuração destes lugares, do mais forte para o mais fraco:

1. As variáveis de ambiente.
2. O arquivo `.env` da pasta em que o processo começa. O `.env` está no `.gitignore`.
3. O arquivo `<dados>/config/conexoes.json`, que a tela **Configurações** grava. Ele vale só para o LLM, os conectores, os preços, a taxa de câmbio e o repositório Git. O repositório Git não tem variável de ambiente.

A web monta o LLM, as fontes, o rastreador e a wiki pelo `conexoes.json`, com as variáveis `ESTUDIO_*` por cima, campo a campo. Na tela **Configurações**, um campo que vem de variável fica só para leitura e mostra o nome dela. Sem `conexoes.json` e sem variável, valem os padrões das tabelas abaixo. Uma mudança na tela vale sem reiniciar o servidor. As tarefas que já rodam terminam com a configuração anterior.

### Web

As variáveis da interface estão em `ConfiguracaoWeb`, em `src/estudio/web/config.py`. Elas só vêm do ambiente e do `.env`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `ESTUDIO_MODO_DEV` | `true` | Modo de desenvolvimento. Com `false`, o cookie de sessão ganha `Secure`, as respostas ganham HSTS, a app exige `ESTUDIO_SECRET_KEY` e o login padrão passa a ser o Entra ID. |
| `ESTUDIO_AUTH` | vazio | Login: `dev` ou `entra`. Vazio usa `dev` no modo dev e `entra` fora dele. `dev` com `ESTUDIO_MODO_DEV=false` impede a app de subir. Nenhuma tela muda este valor. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) traz as variáveis `ESTUDIO_ENTRA_*`, entre elas `ESTUDIO_ENTRA_ACESSO`, que diz quem entra. |
| `ESTUDIO_SECRET_KEY` | vazio | Chave que assina o cookie de sessão. Fora do modo dev, é obrigatória e precisa de 32 caracteres ou mais. Vazia no modo dev, a app gera uma chave aleatória a cada início. |
| `ESTUDIO_USUARIOS_DEV` | vazio | Usuários do login de desenvolvimento, no formato `login[=Nome],...`. Vazio deixa entrar só a conta logada no computador. Só vale no login `dev`. Veja [Usuários de desenvolvimento](#usuários-de-desenvolvimento). |
| `ESTUDIO_DADOS` | `data` | Pasta que contém `workspaces/`, `raw/`, `tarefas/`, `conversas/`, `rascunhos/`, `config/` e `auditoria/`. |
| `ESTUDIO_DOMINIO` | `bancario` | Perfil padrão da instalação: o nome de uma pasta de `src/estudio/skills/` que tem um `SKILL.md` de tipo `perfil`. Vale para toda entrevista que não escolheu outro perfil. Um valor sem perfil ou um perfil inválido impede a app de subir. Nenhuma tela muda este valor. O guia [Criar uma skill de perfil ou de conhecimento](docs/dominios.md) mostra como escrever uma skill. |
| `ESTUDIO_HOST` | `127.0.0.1` | Endereço em que o servidor escuta. |
| `ESTUDIO_PORTA` | `8000` | Porta do servidor. |
| `ESTUDIO_CHAVE_RASTREADOR` | `REQ` | Valor inicial do campo **Projeto no rastreador** na tela **Publicar**. No Jira, é a chave do projeto. No Azure Boards, é o nome do projeto. |
| `ESTUDIO_MAX_ARQUIVOS` | `10` | Máximo de arquivos por envio. O corpo de cada requisição fica limitado a esse número vezes 5 MB, mais 1 MB. |
| `ESTUDIO_SESSAO_HORAS` | `8` | Validade da sessão, em horas. |
| `ESTUDIO_CONVERSA_PRAZO_DIAS` | `7` | Dias sem atividade até uma conversa por chat expirar, de 1 a 365. A conversa expirada é apagada, e a entrevista volta a `criada`. |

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
| `ESTUDIO_LLM_PROVEDOR` | O provedor escolhido em **Configurações**. Sem escolha, o provedor em uso é `claude_code` quando o executável `claude` existe, e `fake` quando não existe, mas o Estúdio recusa criar projeto. | `claude_code`, `anthropic`, `foundry_claude`, `foundry_openai`, `azure_openai`, `openai_compat` ou `fake`. O `claude_code` roda o CLI local do Claude Code em modo headless (`claude -p`) com a conta já logada e devolve o custo de cada chamada. O `fake` roda offline e devolve sempre a mesma saída para a mesma entrada. `foundry_claude` usa o adaptador `anthropic`. `foundry_openai` e `azure_openai` usam o adaptador `openai_compat`. Com a variável definida, a tela não troca o provedor, e o Estúdio conta a variável como a escolha do provedor. |
| `ESTUDIO_LLM_MODELO` | vazio | Nome do modelo ou do deployment. No `anthropic` e no `claude_code`, vazio usa `claude-opus-5-5`. No `openai_compat`, é obrigatório. |
| `ESTUDIO_LLM_MODELOS_POR_TAREFA` | vazio | JSON que troca o modelo de tarefas do LLM, como `{"glossario": "claude-haiku-5-5"}`. As tarefas são `requisitos`, `processos`, `sequencias`, `workflows`, `jornadas`, `perguntas`, `sugerir_rnf`, `materializar_rnf`, `glossario`, `incorporar_resposta`, `resolver_fato`, `avaliar_impacto`, `confrontar`, `enquadrar`, `entrevistar`, `entrevistar_fundacao`, `entrevistar_skill`, `ilustrar`, `verdades`, `skill_projeto`, `aceite_processos`, `aceite_sequencias`, `aceite_workflows`, `aceite_jornadas` e `teste_conexao`. Uma tarefa fora da lista impede a app de subir. |
| `ESTUDIO_LLM_BASE_URL` | vazio | URL base da API. No `anthropic`, vazio usa `https://api.anthropic.com`. No `openai_compat`, é obrigatória. |
| `ESTUDIO_LLM_API_KEY` | vazio | Chave ou token da API. No `anthropic`, é obrigatória. No `openai_compat` com `ESTUDIO_LLM_AUTH=basic`, é a senha do gateway. |
| `ESTUDIO_LLM_AUTH` | vazio | Modo de autenticação: `x-api-key`, `api-key`, `bearer` ou `basic`. Vazio usa `x-api-key` no `anthropic` e `bearer` no `openai_compat`. No `openai_compat`, `bearer` envia a chave em `Authorization: Bearer`, e `basic` envia `ESTUDIO_LLM_USUARIO` e a senha em `Authorization: Basic`. Com `basic` e sem usuário ou sem senha, montar o provedor falha com "com autenticação basic, informe o usuário e a senha do gateway". |
| `ESTUDIO_LLM_USUARIO` | vazio | Usuário do gateway. Só vale no `openai_compat` com `ESTUDIO_LLM_AUTH=basic`. |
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
- **Sem CDN:** o Mermaid 12.4.0, o bpmn-js 18.33.1, o Cytoscape.js 3.35.1 e os ícones do Lucide 1.73.0 ficam em `src/estudio/web/static/vendor/`. O arquivo `VERSIONS.txt` dessa pasta registra as versões. O Cytoscape.js, de licença MIT, desenha a tela **Rede**. Os ícones são um sprite SVG local, `lucide/icones.svg`, só com os ícones que as telas usam. O script `scripts/gerar_icones.py` gera o sprite a partir do pacote npm `lucide-static`, de licença ISC. A docstring do script diz como trocar a versão ou incluir um ícone.
- **Login:** `ESTUDIO_AUTH` escolhe o login. O login de desenvolvimento, `AutenticacaoDev`, só sobe com `ESTUDIO_MODO_DEV=true`. O login pelo Microsoft Entra ID, `AutenticacaoEntra` em `src/estudio/web/oidc.py`, usa OpenID Connect com PKCE e volta por `GET /auth/callback`. O guia [Configurar o login pelo Microsoft Entra ID](docs/entra-id.md) cobre o registro do aplicativo, as variáveis e os erros de login.
- **Auditoria de sessão:** a entrada, o login recusado e a saída viram os eventos `auth.login`, `auth.login_falhou` e `auth.logout` na auditoria global, em `<dados>/auditoria/app.jsonl`. Se a gravação do evento falha, o erro vai para o log da aplicação, e o login segue.
- **Configurações:** quem entra abre as telas, porque o único controle de acesso é entrar. No Entra ID, só entra quem tem um dos grupos ou app roles de `ESTUDIO_ENTRA_ACESSO`. Um segredo salvo nunca volta ao HTML: a tela mostra só se ele está definido. Os segredos ficam cifrados no `conexoes.json`. No modo dev, a chave da cifra fica na mesma pasta, em `data/config/.chave`.
- **Claude Code:** o `claude_code` roda `claude -p` numa pasta temporária vazia, sem ferramentas, sem MCP e sem as configurações do usuário. O processo filho recebe só as variáveis de ambiente de uma lista de nomes exatos, `_AMBIENTE_PERMITIDO` em `src/estudio/llm/claude_code.py`. Nenhuma variável `ESTUDIO_*` chega a ele.

A seção de segurança de [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) cobre os outros controles, como a remoção de PII e o tratamento da saída do LLM.

## Do sandbox para o Azure do banco

A tabela segue a seção [Mapeamento para o banco (Azure)](docs/ARCHITECTURE.md#mapeamento-para-o-banco-azure) e a tabela [Portas e adaptadores](docs/ARCHITECTURE.md#portas-e-adaptadores) da arquitetura. A última coluna diz se a troca é configuração ou se falta código.

| Componente | No sandbox | No banco | Como trocar |
| --- | --- | --- | --- |
| Hospedagem | `uv run estudio` em `127.0.0.1:8000` | App Service ou Container Apps com VNet | Implantação. Rode um processo só por pasta `ESTUDIO_DADOS`, porque a trava do workspace e a fila de tarefas vivem na memória do processo. |
| Porta `Autenticacao` | Usuários de desenvolvimento, em `AutenticacaoDev` | Entra ID OIDC, em `AutenticacaoEntra`, com um app role ou um grupo que dá acesso | Configuração em `ESTUDIO_AUTH=entra` e `ESTUDIO_ENTRA_*`, com `ESTUDIO_ENTRA_ACESSO`. Veja [docs/entra-id.md](docs/entra-id.md). |
| Porta `LLM` | Claude Code local ou `fake` | Microsoft Foundry com Private Endpoint atrás de APIM, pelo adaptador `anthropic` ou `openai_compat` | Configuração na tela **Modelo de linguagem** ou em `ESTUDIO_LLM_*`. |
| Porta `Redator` | `RedatorRegexBR`, com expressões regulares para dados brasileiros | Azure AI Language PII | Falta código. |
| Repositório do workspace | Git local, sem remote | Azure Repos como remote `origin` | Configuração na tela **Configurações › Repositório Git**: provedor `azure_repos`, endereço com `{projeto}` e PAT. A conclusão e a publicação enviam o repositório e a tag. O Estúdio não cria o repositório no Azure Repos: cada um precisa existir antes do primeiro envio. |
| Porta `FonteConhecimento` | `fake` | Confluence, Azure DevOps Wiki, Jira, Azure Boards e Databricks com Unity Catalog | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_FONTES`. |
| Porta `RastreadorTrabalho` | `fake` | Azure Boards ou Jira | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_RASTREADOR`. |
| Porta `Wiki` | `fake` | Azure DevOps Wiki ou Confluence | Configuração na tela **Fontes e publicação** ou em `ESTUDIO_WIKI`. |
| Segredos | Variável de ambiente, `.env` ou a tela **Configurações**, que cifra o segredo no `conexoes.json` | Key Vault | Entregue os segredos e a `ESTUDIO_CHAVE_CONFIG` como variáveis de ambiente. O Estúdio não lê o Key Vault direto. |

O Estúdio roda o `git` sem a configuração global, sem a configuração do sistema e sem prompt de credencial. Por isso, um helper de credencial configurado só no seu `~/.gitconfig` não vale para o envio do workspace. A credencial do envio é a da tela **Repositório Git**, que o Estúdio passa ao `git` num cabeçalho HTTP, nunca na URL.

Os adaptadores do Microsoft Foundry e do Azure OpenAI, o login pelo Entra ID, os conectores e o envio ao repositório remoto só rodaram contra serviço simulado ou repositório local. Confira cada um no primeiro uso. A seção [LLM, login e conectores](docs/ROADMAP.md#llm-login-e-conectores) das lacunas abertas diz o que conferir.

## Mapa do código

| Caminho | Conteúdo |
| --- | --- |
| `src/estudio/domain/` | `models.py` é o contrato de dados de todo artefato. `states.py` tem as máquinas de estado da entrevista, das entrevistas de fundação e de skill do projeto, do requisito e da conversa por chat. |
| `src/estudio/llm/` | Porta `LLM`, fábrica `ESTUDIO_LLM_*`, preços por modelo e adaptadores `claude_code`, `fake`, `anthropic` e `openai_compat`. |
| `src/estudio/prompts/` | Prompts de cada tarefa do LLM, em Markdown e com versão, e a composição do prompt com as skills da entrevista. |
| `src/estudio/skills/` | As skills do aplicativo, uma por pasta: `<id>/SKILL.md`. Hoje são o perfil `bancario`, o método `grilling`, com o original e a licença MIT, e os roteiros `fundacao` e `skill-projeto`. |
| `src/estudio/pipeline/` | Ingestão do upload, remoção de PII, conversa por chat, análise, verificação dos trechos citados, questionamento, confronto das regras, impacto de uma resposta alterada, desfecho, diagramas definitivos da conclusão, verdades da entrevista de fundação e skills do projeto. |
| `src/estudio/store/` | `workspace.py`: repositório Git do projeto, um commit por operação, leitura e escrita dos artefatos, envio ao remoto e geração do `AGENTS.md`. `auditoria.py`: logs de auditoria encadeados por hash. `custos.py`: custo de LLM por entrevista e por projeto. `rascunhos.py`: rascunho pendente, fora do Git. `conversas.py`: conversa por chat, fora do Git até a análise. `processos.py`: prazo do `git`, que mata a árvore de processos. |
| `src/estudio/diagrams/` | Gera BPMN 2.0 com DI e Mermaid a partir do modelo, com a explicação numerada e o verificador de sobreposição. |
| `src/estudio/connectors/` | Portas `FonteConhecimento`, `RastreadorTrabalho` e `Wiki`, com Jira, Confluence, Azure DevOps, Databricks e fake. |
| `src/estudio/config/` | Configuração salva pela tela **Configurações**: `store.py` lê e grava o `conexoes.json` e monta o LLM e os conectores, `metadados.py` descreve os campos de cada provedor e conexão, `repositorio.py` descreve os provedores Git, e `cofre.py` cifra os segredos. |
| `src/estudio/servicos.py` | Casos de uso da classe `Estudio`: aplica as transições e grava cada operação num commit. |
| `src/estudio/tarefas.py` | Tarefas em segundo plano: fila, threads, estado de cada tarefa em JSON e cancelamento. |
| `src/estudio/progresso.py` | Aviso da etapa corrente de um caso de uso, que vira a barra de progresso da tarefa. |
| `src/estudio/web/` | FastAPI e Jinja: rotas em `rotas/`, telas em `templates/`, sessão, CSRF e CSP, login Entra ID em `oidc.py`, e CSS, JavaScript e ícones em `static/`. |

Fora de `src/`:

- `samples/transcricoes/` traz as transcrições de exemplo.
- `scripts/demo_diagramas.py` grava diagramas de exemplo em `data/demo_diagramas/`.
- `scripts/verificar_visual.py` e `scripts/verificar_telas.py` rodam as verificações visuais. `scripts/capturar_manual.py` captura as imagens do manual. Veja [Verificação visual](#verificação-visual).
- `scripts/gerar_icones.py` gera o sprite de ícones do Lucide.
- `scripts/regua/medir.py` roda a régua de construibilidade: um agente planeja a construção a partir de um workspace concluído, e o script conta as lacunas do relatório dele. `--repo` e `--saida` chamam o Claude Code e têm custo. `--contar RELATORIO.md` só conta um relatório que já existe. Com `--repo` no workspace medido, a contagem separa as lacunas registradas, que citam uma pergunta ainda aberta no workspace. O prompt fixo do agente fica em `scripts/regua/prompt.md`, e `scripts/regua/gerar.py` gera o workspace a medir. As [medições já feitas](docs/medicoes/README.md) trazem os números e a linha de base.
- `scripts/video/` grava e monta o vídeo do tour. A [página do vídeo](docs/video/README.md) explica como regravar.
- `tests/web/telas.py` é a bancada das telas no Edge: servidor real, cenário de demonstração e medições.
