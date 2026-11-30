# Manual do Estúdio de Requisitos

Este manual é para quem usa o Estúdio de Requisitos no banco: o analista de requisitos, a área de negócio, o aprovador e o admin. Ele tem três partes:

- O [tutorial](#tutorial-sua-primeira-entrevista-do-login-à-publicação) leva uma entrevista do login à publicação, passo a passo.
- Os [guias de tarefa](#guias-de-tarefa) resolvem uma tarefa de cada vez, para quem já conhece o fluxo.
- A [referência](#referência) lista os papéis, os estados e as telas.

As imagens vêm de uma gravação da aplicação real, com o Claude Opus. O [vídeo do tour](../video/estudio-de-requisitos-tour.mp4) mostra o mesmo percurso em 16 minutos, com narração. A [página do vídeo](../video/README.md) traz os capítulos. As imagens e o vídeo ficam no Git LFS. Se uma imagem não abrir, rode `git lfs pull` na raiz do repositório.

## Sumário

- [Tutorial: sua primeira entrevista, do login à publicação](#tutorial-sua-primeira-entrevista-do-login-à-publicação)
	- [O que você precisa](#o-que-você-precisa)
	- [1. Entre como analista](#1-entre-como-analista)
	- [2. Crie o projeto](#2-crie-o-projeto)
	- [3. Crie a entrevista](#3-crie-a-entrevista)
	- [4. Carregue a transcrição](#4-carregue-a-transcrição)
	- [5. Rode a análise](#5-rode-a-análise)
	- [6. Confira um requisito e a fonte dele](#6-confira-um-requisito-e-a-fonte-dele)
	- [7. Inicie o questionamento](#7-inicie-o-questionamento)
	- [8. Responda às rodadas como área de negócio](#8-responda-às-rodadas-como-área-de-negócio)
	- [9. Confirme o entendimento](#9-confirme-o-entendimento)
	- [10. Aprove um requisito com os três papéis](#10-aprove-um-requisito-com-os-três-papéis)
	- [11. Publique a entrevista](#11-publique-a-entrevista)
- [Guias de tarefa](#guias-de-tarefa)
	- [Alterar uma resposta pela árvore de decisão](#alterar-uma-resposta-pela-árvore-de-decisão)
	- [Pausar e retomar o questionário](#pausar-e-retomar-o-questionário)
	- [Responder fora do Estúdio com o questionário exportado](#responder-fora-do-estúdio-com-o-questionário-exportado)
	- [Configurar o modelo de linguagem](#configurar-o-modelo-de-linguagem)
	- [Configurar as fontes de fatos e o destino da publicação](#configurar-as-fontes-de-fatos-e-o-destino-da-publicação)
	- [Ler o custo do modelo de linguagem](#ler-o-custo-do-modelo-de-linguagem)
	- [Ler a auditoria e o histórico](#ler-a-auditoria-e-o-histórico)
	- [Usar o projeto com Claude Code e outros agentes](#usar-o-projeto-com-claude-code-e-outros-agentes)
- [Referência](#referência)
	- [Papéis](#papéis)
	- [Estados da entrevista](#estados-da-entrevista)
	- [Estados do requisito](#estados-do-requisito)
	- [Estados da pergunta](#estados-da-pergunta)
	- [Estados da tarefa](#estados-da-tarefa)
	- [Ids dos artefatos](#ids-dos-artefatos)
	- [Termos](#termos)
	- [Glossário de telas](#glossário-de-telas)
	- [Tema escuro e celular](#tema-escuro-e-celular)

## Tutorial: sua primeira entrevista, do login à publicação

Neste tutorial, você leva a reunião de exemplo sobre a renovação do limite de capital de giro PJ da transcrição até a publicação. Você entra com três pessoas: Ana Analista, Bruno Negócio e Carla Aprovadora. No fim, a entrevista está publicada, e os requisitos aprovados têm um item no rastreador e uma página na wiki.

### O que você precisa

- O Estúdio rodando, com os usuários de desenvolvimento. O README explica como [rodar localmente](../../README.md#rodar-localmente).
- O arquivo `samples/transcricoes/a-capital-giro-pj.txt`.
- Tempo para as tarefas do modelo. Na [medição do README](../../README.md#custo-com-o-llm-real), com o Claude Code e o `claude-opus-5-5`, a análise, o início do questionamento e duas rodadas de respostas levaram cerca de 11 minutos e custaram US$ 2,89.

Para seguir sem custo, suba o Estúdio com `ESTUDIO_LLM_PROVEDOR=fake`. Com o LLM de demonstração, as perguntas, os textos e os números diferem das imagens.

### 1. Entre como analista

1. Abra o Estúdio no navegador. Na sua máquina, o endereço é <http://127.0.0.1:8000>.
	A tela **Entrar** lista os usuários de desenvolvimento e os papéis de cada um. No banco, o login é pelo Microsoft Entra ID. O guia [Configurar o login pelo Microsoft Entra ID](../entra-id.md) cobre essa configuração.

	![Tela Entrar com os quatro usuários de desenvolvimento: Ana Analista, Bruno Negócio, Carla Aprovadora e Administração, cada um com o selo do papel](img/01-entrar.png)

2. Escolha **Ana Analista** e clique em **Entrar**.
	O **Painel** abre. Ele mostra os indicadores de todos os projetos, as entrevistas por etapa, os requisitos por situação e o custo do modelo no mês.

	![Painel com os indicadores de projetos, entrevistas, requisitos, perguntas abertas e custo do mês, e os gráficos por etapa e por situação](img/02-painel.png)

### 2. Crie o projeto

1. No **Painel**, clique em **Novo projeto**.
	O formulário **Novo projeto** aparece no fim da página.
2. Preencha **Nome**, **Segmento**, **Descrição** e **Produtos**. Separe os produtos por vírgula.

	![Formulário Novo projeto preenchido com o nome Capital de Giro PJ, o segmento Pessoa jurídica, a descrição e dois produtos](img/12-novo-projeto.png)

3. Clique em **Criar projeto**.
	A visão geral do projeto abre. O cabeçalho mostra o id do repositório depois de "repositório". O id vem do nome: "Capital de Giro PJ" vira `capital-de-giro-pj`.

	![Visão geral do projeto Capital de Giro PJ recém-criado, com o id capital-de-giro-pj no cabeçalho e o formulário Nova entrevista aberto](img/13-projeto-criado.png)

### 3. Crie a entrevista

1. Na visão geral do projeto, clique em **Nova entrevista**.
2. Preencha **Título**, **Área de negócio**, **Produto**, **Segmento** e **Data da entrevista**.
3. Em **Entrevistados**, escreva o nome de cada pessoa ouvida igual ao falante da transcrição. Na transcrição de exemplo, os entrevistados são Marcelo Tavares, Patrícia Lemos e Fábio Nogueira.
	Cargo, área e contato são opcionais. O contato aceita só e-mail ou login corporativo. Para incluir mais uma pessoa, clique em **Adicionar entrevistado**.

	![Formulário Nova entrevista com título, área, produto, segmento, data e três entrevistados com cargo, área e contato](img/14-nova-entrevista.png)

4. Clique em **Criar entrevista**.
	A tela da entrevista abre com o id `ENT-0001` e a situação **Criada**. Os seis passos no topo mostram o ciclo da entrevista. **Próximos passos** mostra a próxima ação do seu papel.

	![Tela da entrevista ENT-0001 na situação Criada, com o ciclo de seis passos, as abas, o passo Carregar transcrições e os três entrevistados](img/15-entrevista-criada.png)

### 4. Carregue a transcrição

1. Em **Carregar transcrições**, arraste o arquivo `a-capital-giro-pj.txt` para a área tracejada, ou escolha o arquivo no computador.
	A lista mostra os arquivos escolhidos antes do envio. O Estúdio aceita `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo.

	![Área de envio com dois arquivos escolhidos e conferidos antes do envio](img/16-upload-escolhidos.png)

	Na gravação, a mesma reunião entrou dividida em dois arquivos. Com um arquivo só, o resultado é o mesmo fluxo.

2. Clique em **Carregar e redigir**.
	Um aviso lista `TRN-0001` e o total de dados pessoais removidos. A entrevista passa a **Transcrições carregadas**.

	![Entrevista com as transcrições carregadas, os indicadores de transcrições e de dados pessoais removidos e o passo Analisar transcrições](img/17-transcricoes-carregadas.png)

3. Em **Transcrições redigidas**, clique em `TRN-0001` para abrir a transcrição.
	Cada trecho tem um número. CPF, CNPJ, telefone, e-mail e conta viraram marcadores como `[CPF]`. Só o texto redigido vai para o repositório do projeto e para o modelo.

	![Transcrição redigida com os trechos numerados e os dados pessoais trocados por marcadores como CPF, CNPJ e telefone](img/18-transcricao-redigida.png)

### 5. Rode a análise

1. Em **Próximos passos**, clique em **Analisar transcrições**.
	Com um provedor pago, o passo mostra quanto uma análise custa em média com esse provedor.

	![Passo Analisar transcrições com a estimativa de tempo e o aviso de custo do provedor em uso](img/19-analisar.png)

2. Acompanhe a página da tarefa.
	A barra mostra o progresso. Cada etapa é uma tarefa do modelo, de **Requisitos** a **Glossário**, mais **Gravar no repositório do projeto**. Você pode sair da página. A tarefa continua, e uma notificação avisa quando ela termina.

	![Página da tarefa de análise com a barra de progresso e as etapas Requisitos, Processos, Sequências, Workflows, Jornadas, Perguntas, Glossário e Gravar](img/20-analise-andamento.png)

3. Espere a mensagem "Análise concluída", com o total de requisitos, diagramas e perguntas. Depois, clique em **Ver o resultado**.

	![Análise concluída, com todas as etapas feitas, a mensagem de resultado, o botão Ver o resultado e a notificação de término](img/21-analise-concluida.png)

4. Confira o **Relatório da análise**.
	Os indicadores mostram **Requisitos gerados**, **Diagramas**, **Perguntas para a área**, **Descartados** e **Falhas do modelo**. Para ver o motivo de cada descarte, abra **Relatório completo, como está no repositório**.

	![Relatório da análise com os indicadores de requisitos gerados, diagramas, perguntas para a área, descartados e falhas do modelo](img/22-relatorio.png)

### 6. Confira um requisito e a fonte dele

1. No menu lateral, clique em **Requisitos**.
	A lista mostra todos os requisitos do projeto. Depois da análise, todos estão em **Rascunho**.

	![Lista de requisitos com a barra de situação, os filtros por tipo, situação, segmento e produto, e a tabela](img/25-requisitos.png)

2. Clique no título de um requisito.
	A tela do requisito mostra **Descrição**, **Critérios de aceite**, **Fontes** e, ao lado, **Dados**, **Ações** e **Publicações**.

	![Tela do requisito RF-0002 com a descrição, os dados, a situação Rascunho e as ações do papel logado](img/27-requisito.png)

3. Em **Fontes**, clique no link de um trecho, como "TRN-0001, segmento 19".
	A transcrição abre no trecho citado, destacado. O Estúdio confere cada trecho citado contra a transcrição e descarta o requisito que fica sem fonte.

	![Transcrição aberta no trecho citado pelo requisito, com o trecho destacado](img/29-fonte-no-trecho.png)

### 7. Inicie o questionamento

1. O link da fonte abriu a tela da entrevista. Volte ao topo dessa tela.
2. Em **Próximos passos**, clique em **Iniciar questionamento**.
	A tarefa procura nas fontes configuradas a resposta de cada pergunta de fato. Depois, ela abre a rodada 1. No fim, a página mostra "Rodada 1 aberta" e o número de perguntas.

	![Tarefa Iniciar questionamento com a etapa de busca dos fatos nas fontes e a etapa de gravação](img/24-iniciar-questionamento.png)

### 8. Responda às rodadas como área de negócio

1. Clique em **Sair**, no topo da página. Entre como **Bruno Negócio**.
2. No **Painel**, em **Continuar de onde parou**, clique na entrevista.
	A aba **Questionamento** abre. **Andamento das perguntas** mostra quantas perguntas estão respondidas, abertas e suspensas. Abaixo, a rodada atual traz as perguntas cujas dependências já têm resposta.

	![Aba Questionamento com o andamento das perguntas, as abas Rodada atual e Rodadas anteriores e a rodada 1](img/39-questionamento.png)

3. Leia cada pergunta.
	Cada pergunta traz o contexto, os itens que ela **Afeta**, a **Recomendação** e as opções. Uma pergunta de fato que as fontes não responderam começa com "fato não encontrado nas fontes".

	![Pergunta PRG-0001 com o contexto, os itens afetados, a recomendação e as opções Aceitar a recomendação, Opção 1, Opção 2 e Outra resposta](img/40-pergunta.png)

4. Em cada pergunta, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**. Para **Outra resposta**, escreva em **Resposta em texto livre**.
	O que você marca ou escreve fica salvo como rascunho, sem registrar.
5. Clique em **Registrar respostas**.
	A barra de envio mostra quanto a entrevista custou até agora. Você pode responder só parte da rodada. A rodada seguinte abre quando todas as perguntas da rodada atual têm resposta.

	![Barra de envio com o total de perguntas com resposta escolhida, o custo da entrevista até agora e o botão Registrar respostas](img/45-registrar.png)

6. Acompanhe a tarefa.
	Cada resposta vira uma decisão `DEC-NNNN` e uma nova versão dos requisitos e diagramas que a pergunta afeta. Se você sair da página, o selo no topo das outras telas mostra a tarefa em andamento.

	![Tarefa Registrar respostas com as etapas de incorporação das respostas, avaliação de impacto, busca de fatos e gravação](img/46-rodada-andamento.png)

	![Selo no topo do Painel com a tarefa em andamento e a porcentagem concluída](img/47-tarefa-no-topo.png)

7. Quando a tarefa terminar, clique em **Ver o resultado** e responda à rodada seguinte.
	Repita até a aba **Questionamento** mostrar "Fronteira vazia".

### 9. Confirme o entendimento

1. Quando a aba **Questionamento** mostrar "Fronteira vazia: não há pergunta aberta nem suspensa", vá até **Portão de confirmação**.

	![Aba Questionamento com a fronteira vazia e o Portão de confirmação liberado, com o botão Confirmar entendimento compartilhado](img/60-portao.png)

2. Clique em **Confirmar entendimento compartilhado**.
	A tela da entrevista abre com a situação **Entendimento confirmado**. Só nessa situação a entrevista pode ser publicada.

	![Tela da entrevista na situação Entendimento confirmado, com o aviso de que os requisitos seguem para aprovação](img/61-entendimento-confirmado.png)

### 10. Aprove um requisito com os três papéis

Cada requisito passa por três pessoas: a analista envia para revisão, a área de negócio valida e a aprovadora aprova. Use **Sair** para trocar de pessoa entre os passos.

1. Entre como **Ana Analista**. Abra **Requisitos** e clique num requisito em **Rascunho**. Em **Ações**, clique em **Enviar para revisão**.
	O requisito passa a **Em revisão**.

	![Requisito RF-0001 na situação Em revisão, depois do envio pela analista](img/62-requisito-em-revisao.png)

2. Entre como **Bruno Negócio**. Abra o mesmo requisito e clique em **Validar**.
	O requisito passa a **Validado**.

	![Requisito RF-0001 na situação Validado, com a ação feita pela área de negócio](img/63-requisito-validado.png)

3. Entre como **Carla Aprovadora**. Abra o mesmo requisito e clique em **Aprovar**.
	O requisito passa a **Aprovado**.

	![Requisito RF-0001 na situação Aprovado, com a ação feita pela aprovadora](img/64-requisito-aprovado.png)

4. Repita os passos de 1 a 3 para cada requisito que você quer publicar.
	A publicação leva só os requisitos que estão em **Aprovado** no momento do envio.

### 11. Publique a entrevista

1. Como **Carla Aprovadora**, abra a entrevista e clique na aba **Publicação**.
	A aba mostra o rastreador e a wiki de destino, os requisitos aprovados e os que ainda estão em aprovação.

	![Aba Publicação com os destinos rastreador, wiki e repositório, os indicadores de aprovados, em aprovação e publicados, e o formulário Enviar](img/65-publicacao.png)

2. Confira o campo **Projeto no rastreador**. No Jira, ele é a chave do projeto. No Azure DevOps, ele é o nome do projeto.
3. Clique em **Publicar**. O botão mostra quantos requisitos vão.
	O diálogo **Publicar agora?** aparece. O envio não pode ser cancelado depois de começar, porque o rastreador e a wiki não voltam atrás.

	![Diálogo Publicar agora com o número de requisitos, os destinos e o aviso de que o envio não pode ser cancelado](img/66-publicar-confirmar.png)

4. No diálogo, clique em **Publicar**. Quando a tarefa terminar, clique em **Ver o resultado**.
	A tabela **Publicados** mostra o link do rastreador e o link da wiki de cada requisito. Com os conectores de demonstração, os links começam com `memoria://`.

	![Tabela Publicados com três requisitos e os links do rastreador e da wiki de cada um](img/67-publicados.png)

5. Abra um requisito publicado.
	A situação é **Publicado**, e **Publicações** guarda os links. A entrevista passa a **Publicada**.

	![Requisito RF-0001 na situação Publicado, com os links do rastreador e da wiki em Publicações](img/68-requisito-publicado.png)

Você levou uma entrevista da transcrição até a publicação. Para mudar uma resposta depois disso, siga o guia [Alterar uma resposta pela árvore de decisão](#alterar-uma-resposta-pela-árvore-de-decisão).

## Guias de tarefa

Cada guia resolve uma tarefa. Os guias presumem que você já conhece o fluxo do [tutorial](#tutorial-sua-primeira-entrevista-do-login-à-publicação).

### Alterar uma resposta pela árvore de decisão

Use este guia para trocar uma resposta já registrada. A entrevista precisa estar em **Em questionamento**, **Entendimento confirmado** ou **Publicada**. Analista, área de negócio e admin alteram respostas. No vídeo, o capítulo "Alterar uma resposta" começa em 10:11.

1. Abra a entrevista e clique na aba **Árvore de decisão**.
	Cada pergunta fica abaixo da primeira pergunta de que depende, agrupada por rodada.

	![Árvore de decisão com as perguntas agrupadas por rodada, cada uma abaixo da pergunta de que depende, com a situação e a resposta](img/49-arvore.png)

2. Clique na pergunta.
	O painel ao lado mostra **Resposta vigente**, **Histórico de respostas**, **Decisões** e **Itens afetados**.

	![Painel da pergunta PRG-0002 selecionada, com a resposta vigente, o botão Alterar esta resposta, o histórico, as decisões e os itens afetados](img/50-arvore-no.png)

3. Clique em **Alterar esta resposta**.
4. Em **Nova resposta**, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**.
5. Escreva o **Motivo da alteração**. O motivo fica no histórico da pergunta e na auditoria. Não escreva CPF nem contato pessoal.

	![Tela Alterar a resposta de PRG-0002 com a resposta vigente, as opções da nova resposta e o campo Motivo da alteração](img/51-alterar.png)

6. Clique em **Avaliar impacto**. Quando a tarefa terminar, clique em **Ver o resultado**.
	O modelo avalia as perguntas que dependem desta. A avaliação leva até 1 minuto e não grava nada.
7. Confira a prévia.
	Os indicadores mostram **Reabertas**, **Mantidas**, **Suspensas**, **Novas** e **Requisitos a revisar**. O selo "Prévia: nada foi gravado" confirma que nada mudou ainda.

	![Prévia do impacto com a resposta de hoje e a resposta depois da confirmação, os indicadores e a pergunta PRG-0003 que será reaberta, com a justificativa do modelo](img/52-alterar-previa.png)

	- Para trocar a nova resposta, clique em **Mudar a resposta**.
	- Para desistir, clique em **Cancelar**.

8. Em até 30 minutos, clique em **Confirmar alteração**.
	A avaliação vale só para você e só por 30 minutos. Se outra resposta mudar antes da confirmação, avalie de novo.
9. No diálogo **Aplicar a alteração?**, clique em **Confirmar alteração**.

	![Diálogo Aplicar a alteração com a nova resposta, o número de perguntas que voltam para a área e de requisitos que voltam a rascunho](img/53-alterar-confirmar.png)

10. Quando a tarefa terminar, clique em **Ver o resultado**.
	A árvore abre com a pergunta selecionada. A entrevista volta a **Em questionamento**. Os requisitos validados, aprovados ou publicados ligados à resposta voltam a **Rascunho**.
11. Abra a aba **Questionamento** e responda às perguntas reabertas.
	Cada pergunta reaberta traz o selo **Reaberta**, a resposta anterior e o motivo.

	![Pergunta reaberta pela alteração, com o selo Reaberta, a resposta anterior e o motivo](img/54-pergunta-reaberta.png)

12. Confirme o entendimento de novo, como no passo [9 do tutorial](#9-confirme-o-entendimento).

Você também chega à tela de alteração pelo link **alterar** de cada linha em **Rodadas anteriores**, na aba **Questionamento**. Essa aba lista cada rodada fechada com a resposta vigente, quem respondeu e quando.

![Rodadas anteriores com as rodadas fechadas, a situação, a resposta vigente, o autor, a data e o link alterar de cada pergunta](img/55-rodadas-anteriores.png)

### Pausar e retomar o questionário

O Estúdio salva o que você marca ou escreve em cada pergunta como rascunho, sem registrar a resposta. No vídeo, o capítulo "Rascunho e retomada" começa em 08:12.

1. Na aba **Questionamento**, marque uma opção ou escreva a resposta.
	Abaixo da pergunta, aparece "Rascunho salvo às" e a hora.

	![Pergunta com Outra resposta marcada, o texto livre preenchido e a nota de rascunho salvo](img/41-rascunho-salvo.png)

2. Saia da página ou feche o navegador.
	Ao sair, a página envia o texto que falta salvar.
3. Para retomar, abra o **Painel**. Em **Continuar de onde parou**, clique em **Continuar este rascunho**.
	A visão geral do projeto também mostra **Continuar de onde parou**. A lista traz primeiro as entrevistas em que você tem rascunho.

	![Painel com a seção Continuar de onde parou, o último rascunho da pessoa logada e o botão Continuar este rascunho](img/42-continuar.png)

4. Confira a pergunta. A escolha e o texto do rascunho voltaram.

	![Aba Questionamento aberta na pergunta do rascunho, com a escolha e o texto recuperados](img/43-rascunho-retomado.png)

5. Clique em **Registrar respostas** quando terminar.

Estas situações mudam o comportamento do rascunho:

- Se outra pessoa continuar a rodada, ela vê o seu rascunho, com o seu login e a hora.
- Se uma tarefa roda no projeto, a tela mostra "Rascunho não salvo ainda" e tenta de novo em 15 segundos. O texto continua na página.
- Na **Árvore de decisão**, a pergunta aberta com rascunho leva o selo **Rascunho**.

### Responder fora do Estúdio com o questionário exportado

Use este guia quando quem responde não tem acesso ao Estúdio.

1. Na aba **Questionamento**, clique em **Exportar questionário (Markdown)**.
	O navegador baixa o arquivo `ENT-NNNN-rodada-NN.md`, com as perguntas da rodada atual.
2. Mande o arquivo para a pessoa.
3. Quando a resposta chegar, registre cada resposta na aba **Questionamento**, como no passo [8 do tutorial](#8-responda-às-rodadas-como-área-de-negócio).
	O Estúdio não importa o arquivo respondido.

### Configurar o modelo de linguagem

Só o papel `admin` abre **Configurações**. Uma mudança vale sem reiniciar o servidor. As tarefas que já rodam terminam com o provedor anterior. No vídeo, o capítulo "Configurações: modelo de linguagem" começa em 01:38.

1. Entre como admin. No menu lateral, clique em **Configurações**.
	A aba **Modelo de linguagem** abre. **Provedor em uso** mostra o provedor, o modelo em execução e quem fez a escolha. **De onde vem cada valor** explica a ordem: variável de ambiente, valor salvo na tela e padrão do Estúdio.

	![Aba Modelo de linguagem com o provedor em uso Claude Code, o modelo em execução, os provedores prontos para usar e a ordem de origem dos valores](img/04-config-llm.png)

2. Em **Provedores**, ache o cartão do provedor.
	A tela lista sete provedores: Claude Code (local), Claude API (Anthropic), Claude no Microsoft Foundry, Modelos OpenAI no Microsoft Foundry, Azure OpenAI, Compatível com OpenAI (OpenAI, Ollama) e Demonstração (offline).
3. Abra **Configurar** e preencha os campos.
	Um segredo salvo nunca volta à tela. O campo mostra só se ele está definido. Um campo que vem de variável de ambiente fica só para leitura e mostra o nome da variável. Para usar um modelo diferente numa tarefa, abra **Modelo por tarefa** e escreva o modelo na linha da tarefa.
4. Clique em **Salvar**.
	Salvar não troca o provedor em uso.
5. Clique em **Testar conexão**.
	O teste faz uma chamada de poucos tokens. O cartão mostra a latência, os tokens e o custo. O custo entra na auditoria global.

	![Resultado do teste de conexão do provedor em uso, com a latência, os tokens e o custo da chamada](img/05-config-llm-teste.png)

6. Clique em **Usar este provedor**.
	O selo no pé do menu lateral passa a mostrar o novo provedor. Com um provedor pago, o selo termina em "pago", como "Claude Code · pago". Com o LLM de demonstração, o selo diz **Demonstração offline**.

Se `ESTUDIO_LLM_PROVEDOR` está definida, **Usar este provedor** não aparece, e a tela não troca o provedor. Para trocar pela tela, retire a variável do ambiente. A seção [LLM do README](../../README.md#llm) lista as variáveis.

### Configurar as fontes de fatos e o destino da publicação

As fontes respondem às perguntas de fato antes de elas chegarem à área. O rastreador e a wiki recebem os requisitos publicados. No vídeo, o capítulo "Configurações: fontes e publicação" começa em 02:14.

1. Em **Configurações**, clique na aba **Fontes e publicação**.
	O topo mostra o fluxo: as fontes de fatos, o Estúdio e o destino da publicação.

	![Aba Fontes e publicação com o fluxo das fontes de fatos ao Estúdio e à publicação, e a lista de conectores](img/06-config-fontes.png)

2. Em **Conectores**, ache o cartão do conector: Confluence, Jira, Azure Boards, Azure DevOps Wiki, Databricks ou Dados de demonstração.
3. Ligue **Habilitada**, abra **Configurar** e preencha os campos.
	O guia [Conectores externos](../conectores.md) descreve os campos e as permissões mínimas de cada serviço.
4. Clique em **Salvar**.
	Ligar, desligar e mudar os campos só valem depois de salvar. Um conector habilitado que serve como fonte entra na busca de fatos.
5. Clique em **Testar conexão**.
	O teste usa o que está salvo. O resultado aparece no cartão.

	![Cartão da fonte de demonstração com o resultado do teste de conexão](img/07-config-fontes-teste.png)

6. Em **Destino da publicação**, escolha o **Rastreador** e a **Wiki** entre os conectores habilitados. Clique em **Salvar o destino**.

	![Seção Destino da publicação com o rastreador e a wiki escolhidos entre os conectores habilitados e o botão Salvar o destino](img/08-config-publicacao.png)

7. Confira o efeito no próximo questionamento.
	Ao iniciar o questionamento e a cada rodada, o Estúdio procura nas fontes as perguntas de fato. As que têm resposta aparecem em **Fatos resolvidos pelas fontes**, na aba **Questionamento**, com a evidência. Elas não chegam à área. Para discordar de um fato, clique em **alterar** ao lado da evidência.

	![Seção Fatos resolvidos pelas fontes com a pergunta PRG-0001, a resposta da fonte, o link da evidência e o link alterar](img/92-fatos-resolvidos.png)

8. Clique no link da evidência.
	Com um conector real, o link abre o documento na fonte. Com a fonte de demonstração, ele abre a página do documento de demonstração.

	![Página da evidência com o documento da fonte de demonstração que respondeu à pergunta de fato](img/93-evidencia.png)

As imagens 92 e 93 vêm do projeto Investimentos PF, preparado antes da gravação com o LLM de demonstração e a fonte de demonstração. Por isso, a resposta fala de crédito PJ. Na gravação com o modelo real, nenhuma fonte respondeu às perguntas de fato, e a seção ficou vazia.

`ESTUDIO_FONTES`, `ESTUDIO_RASTREADOR` e `ESTUDIO_WIKI` vencem a escolha da tela. Com `ESTUDIO_RASTREADOR` ou `ESTUDIO_WIKI` definida, o campo do destino fica só para leitura. Com `ESTUDIO_FONTES` definida, a tela avisa que a variável vence os interruptores **Habilitada**.

### Ler o custo do modelo de linguagem

Todo usuário logado vê o custo. Cada chamada ao modelo guarda os tokens e o custo na auditoria. As telas somam esses valores. No vídeo, o capítulo "Custo" começa em 14:23.

1. Para ver o custo de uma entrevista, abra a entrevista e clique na aba **Custo**.
	A tela mostra o total, **Para onde foram os tokens**, **Por tarefa** e **Por modelo**.

	![Custo da entrevista com o total informado pelo provedor, os tokens e o número de chamadas](img/72-custo-entrevista.png)

	![Custo da entrevista por tarefa e por modelo, em dólar e em reais](img/73-custo-tarefas.png)

2. Para ver o custo do projeto, clique em **Custo** no menu lateral do projeto.
	A tela soma todas as entrevistas e acrescenta **Por entrevista**.

	![Custo do projeto com a soma de todas as entrevistas e a tabela por entrevista](img/74-custo-projeto.png)

3. Para ver o custo do mês em todos os projetos, abra o **Painel**. O indicador **Custo de LLM no mês** leva ao gráfico por dia e por projeto.
4. Para ver cada chamada, clique em **Ver as chamadas na auditoria**, no topo da tela de custo.
5. Confira o selo de origem ao lado do total:
	- **Informado pelo provedor**: é o valor cobrado.
	- **Estimativa pela tabela de preços**: o provedor não informou o custo, e o Estúdio calculou pela tabela de preços.
	- **Estimativa parcial: há chamadas sem preço**: alguma chamada não tem preço na tabela.

Para ver o custo também em reais, entre como admin e siga estes passos:

1. Em **Configurações**, clique na aba **Preços e câmbio**.
2. Em **Câmbio USD → BRL**, escreva o valor em **Reais por dólar** e clique em **Salvar a taxa**.
	`ESTUDIO_USD_BRL` vence a taxa salva na tela.

	![Seção Câmbio USD para BRL com a taxa salva](img/10-config-cambio.png)

3. Para corrigir o preço de um modelo, edite a linha em **Tabela de preços** e clique em **Salvar**. **Voltar ao padrão** desfaz a edição. **Incluir o modelo** acrescenta um modelo novo.

	![Tabela de preços com o preço por milhão de tokens de cada modelo](img/09-config-precos.png)

### Ler a auditoria e o histórico

Cada operação vira um evento num log encadeado por hash e um commit no repositório do projeto, com a pessoa como autora. No vídeo, os capítulos "Auditoria" e "Histórico Git" começam em 13:56 e 14:44.

1. No menu lateral do projeto, clique em **Auditoria**.
	O selo de integridade diz "Cadeia íntegra" e o número de eventos conferidos, ou diz em que linha a cadeia quebra. O selo acusa uma linha editada. Ele não acusa as últimas linhas apagadas nem o arquivo reescrito por inteiro. Veja a [lacuna aberta](../ROADMAP.md#o-selo-de-integridade-da-auditoria-não-detecta-a-reescrita-do-arquivo).

	![Auditoria do projeto com o selo de cadeia íntegra, os indicadores e a linha do tempo dos eventos](img/69-auditoria.png)

2. Para filtrar, preencha **Pessoa**, **Ação**, **Entrevista**, **Desde** ou **Até** e clique em **Filtrar**.

	![Auditoria filtrada pela pessoa bruno, com a linha do tempo dos eventos dela](img/70-auditoria-filtro.png)

3. Para baixar os eventos filtrados, clique em **Exportar CSV**.
4. Para ver as respostas de uma entrevista como a auditoria guardou, abra a entrevista e clique na aba **Perguntas e respostas**.
	A aba mostra quem respondeu, quando e de onde veio cada resposta.

	![Aba Perguntas e respostas com cada pergunta, a resposta, quem respondeu e quando](img/71-perguntas-e-respostas.png)

5. Para ver o que mudou nos arquivos, clique em **Histórico** no menu lateral do projeto.
	A linha do tempo lista os commits por dia, com o autor e a operação.

	![Histórico do repositório com os commits por dia, o autor e a operação de cada um](img/75-historico.png)

6. Clique num commit para ver os arquivos criados, alterados e removidos. Em um arquivo alterado, clique em **Diferença**.

	![Commit com a lista de arquivos criados, alterados e removidos](img/76-commit.png)

	![Diferença linha a linha do arquivo AGENTS.md entre duas versões](img/77-diff.png)

Com o papel `admin`, a aba **Auditoria global** de **Configurações** mostra os eventos fora dos projetos: entradas, saídas, logins recusados, mudanças de configuração e testes de conexão.

![Auditoria global com entradas, saídas, mudanças de configuração e testes de conexão](img/11-auditoria-global.png)

### Usar o projeto com Claude Code e outros agentes

Cada projeto é um repositório Git em `data/workspaces/<projeto>/`. A variável `ESTUDIO_DADOS` muda a pasta `data/`. O repositório traz dois arquivos para agentes:

- `AGENTS.md`: explica como ler o repositório, lista as convenções para agentes e indexa entrevistas, requisitos, diagramas, perguntas abertas, perguntas suspensas e decisões. O Estúdio regenera o arquivo em todo commit. Não edite o arquivo à mão.
- `CLAUDE.md`: contém só a linha `@AGENTS.md`. O Claude Code importa o `AGENTS.md` por essa linha.

No vídeo, o capítulo "AGENTS.md e agentes" começa em 15:00.

1. Para ler o `AGENTS.md` na tela, clique em **Histórico** e abra um commit. Abra **Todos os arquivos nesta revisão** e clique em `AGENTS.md`.

	![AGENTS.md do projeto Capital de Giro PJ na tela, com as seções Como ler este repositório, Convenções para agentes e Índice](img/78-agents-md.png)

	![CLAUDE.md do projeto com a única linha @AGENTS.md](img/79-claude-md.png)

2. Num terminal, na pasta em que o Estúdio roda, entre no repositório do projeto e rode `claude`. Troque `capital-de-giro-pj` pelo id do seu projeto:

	```
	cd data/workspaces/capital-de-giro-pj
	claude
	```

3. Antes da próxima operação na interface, faça commit do que o agente mudou.
	Cada operação na interface roda `git add -A` e leva junto o que estiver sem commit, com a pessoa logada como autora. Se a operação falhar, o Estúdio roda `git reset --hard HEAD` e `git clean -fd`, e as mudanças sem commit se perdem.
4. Não faça commit enquanto uma tarefa de respostas, de alteração ou de publicação roda no projeto.
	Essas tarefas conferem o último commit antes de gravar. Se ele mudou, a tarefa falha com "O projeto mudou durante a tarefa" e não grava nada. Rode a operação de novo.

Para ver o histórico de um artefato, rode `git log --follow -- requisitos/RF-0001.md` dentro do repositório do projeto.

## Referência

### Papéis

Todo usuário logado vê todas as telas dos projetos. As ações dependem do papel. As máquinas de estado de `src/estudio/domain/states.py` e as constantes `CRIAR` e `RESPONDER` de `src/estudio/servicos.py` definem as permissões. Uma pessoa pode ter mais de um papel.

| Ação | Analista | Área de negócio | Aprovador | Admin |
| --- | --- | --- | --- | --- |
| Criar projeto e entrevista | Sim | Não | Não | Sim |
| Carregar transcrições, analisar e iniciar o questionamento | Sim | Não | Não | Sim |
| Responder às perguntas da rodada | Sim | Sim | Não | Sim |
| Alterar uma resposta registrada | Sim | Sim | Não | Sim |
| Confirmar o entendimento e reabrir o questionamento | Sim | Sim | Não | Sim |
| Publicar a entrevista | Não | Não | Sim | Sim |
| Enviar um requisito para revisão | Sim | Não | Não | Sim |
| Validar um requisito | Não | Sim | Não | Sim |
| Aprovar um requisito | Não | Não | Sim | Sim |
| Cancelar uma tarefa em segundo plano | Só a própria | Só a própria | Só a própria | Qualquer uma |
| Ver o resultado de uma tarefa | Só a própria | Só a própria | Só a própria | Qualquer uma |
| Abrir **Configurações** e a **Auditoria global** | Não | Não | Não | Sim |

As outras ações sobre o requisito, como devolver, rejeitar e reabrir, estão em [Estados do requisito](#estados-do-requisito).

No modo de desenvolvimento, os usuários vêm de `ESTUDIO_USUARIOS_DEV`. A lista padrão é `ana` como analista, `bruno` como área de negócio, `carla` como aprovadora e `admin` como admin. Veja [Usuários de desenvolvimento e papéis](../../README.md#usuários-de-desenvolvimento-e-papéis). No login pelo Microsoft Entra ID, os papéis vêm dos app roles ou dos grupos da pessoa. Veja [Dar os papéis do Estúdio](../entra-id.md#dar-os-papéis-do-estúdio).

### Estados da entrevista

A máquina `ENTREVISTA`, em `src/estudio/domain/states.py`, define as transições. O valor entre parênteses é o que fica em `entrevista.yaml`. O admin dispara qualquer transição.

| Situação | Ação na tela | Vai para | Quem dispara |
| --- | --- | --- | --- |
| Criada (`criada`) | **Carregar e redigir** | Transcrições carregadas | Analista |
| Transcrições carregadas (`transcricoes_carregadas`) | **Carregar e redigir** | Transcrições carregadas | Analista |
| Transcrições carregadas (`transcricoes_carregadas`) | **Analisar transcrições** | Analisada | Analista |
| Analisada (`analisada`) | **Carregar e redigir** | Transcrições carregadas | Analista |
| Analisada (`analisada`) | **Iniciar questionamento** | Em questionamento | Analista |
| Em questionamento (`em_questionamento`) | **Confirmar entendimento compartilhado** | Entendimento confirmado | Analista, área de negócio |
| Em questionamento (`em_questionamento`) | **Confirmar alteração** | Em questionamento | Analista, área de negócio |
| Entendimento confirmado (`entendimento_confirmado`) | **Publicar** | Publicada | Aprovador |
| Entendimento confirmado (`entendimento_confirmado`) | **Reabrir questionamento** | Em questionamento | Analista, área de negócio |
| Entendimento confirmado (`entendimento_confirmado`) | **Confirmar alteração** | Em questionamento | Analista, área de negócio |
| Publicada (`publicada`) | **Confirmar alteração** | Em questionamento | Analista, área de negócio |

Regras que valem junto com a tabela:

- **Confirmar entendimento compartilhado** só libera sem pergunta aberta nem suspensa na entrevista.
- Uma transcrição carregada depois da análise pede uma nova análise. A nova análise substitui os requisitos em **Rascunho** que vieram só desta entrevista e descarta as perguntas abertas.
- A entrevista publicada não aceita transcrição nova.

### Estados do requisito

A máquina `REQUISITO`, em `src/estudio/domain/states.py`, define as transições. O botão aparece em **Ações**, na tela do requisito, só para quem pode dispará-lo. O admin dispara qualquer transição.

| Situação | Ação na tela | Vai para | Quem dispara |
| --- | --- | --- | --- |
| Rascunho (`rascunho`) | **Enviar para revisão** | Em revisão | Analista |
| Rascunho (`rascunho`) | **Rejeitar** | Rejeitado | Analista, área de negócio, aprovador |
| Em revisão (`em_revisao`) | **Validar** | Validado | Área de negócio |
| Em revisão (`em_revisao`) | **Devolver para rascunho** | Rascunho | Analista, área de negócio |
| Em revisão (`em_revisao`) | **Rejeitar** | Rejeitado | Área de negócio, aprovador |
| Em revisão (`em_revisao`) | **Reabrir para revisão** | Rascunho | Analista, área de negócio |
| Validado (`validado`) | **Aprovar** | Aprovado | Aprovador |
| Validado (`validado`) | **Devolver para rascunho** | Rascunho | Aprovador |
| Validado (`validado`) | **Reabrir para revisão** | Rascunho | Analista, área de negócio |
| Aprovado (`aprovado`) | **Publicar**, na aba **Publicação** da entrevista | Publicado | Aprovador |
| Aprovado (`aprovado`) | **Reabrir para revisão** | Rascunho | Analista, área de negócio |
| Publicado (`publicado`) | **Reabrir para revisão** | Rascunho | Analista, área de negócio |
| Rejeitado (`rejeitado`) | Nenhuma | Fica em Rejeitado | Ninguém |

Regras que valem junto com a tabela:

- **Reabrir para revisão** leva o requisito a **Rascunho**, não a **Em revisão**.
- O requisito só chega a **Publicado** pela publicação da entrevista. A tela do requisito não tem esse botão.
- A confirmação de uma resposta alterada devolve a **Rascunho** os requisitos validados, aprovados ou publicados ligados à resposta.
- As ações do requisito não dependem da situação da entrevista. A publicação, sim: ela exige a entrevista em **Entendimento confirmado**.

### Estados da pergunta

| Situação | Valor | O que quer dizer |
| --- | --- | --- |
| Aberta | `aberta` | Espera resposta. Entra na rodada quando as perguntas de que depende têm resposta. |
| Respondida | `respondida` | Tem resposta vigente de uma pessoa. A resposta gerou uma decisão `DEC-NNNN`. |
| Resolvida por fonte | `resolvida_por_fonte` | Uma fonte de conhecimento respondeu, com evidência. Não gera decisão. O autor da resposta é `sistema`. |
| Suspensa | `suspensa` | Tem resposta, mas uma pergunta de que ela depende foi reaberta. Quando o pré-requisito tem resposta de novo, o modelo decide se a resposta volta a valer ou se a pergunta reabre. |
| Descartada | `descartada` | Uma nova análise descartou a pergunta aberta. Não aparece na árvore. |

Cada pergunta tem uma natureza:

- **Fato**: o Estúdio procura a resposta nas fontes antes de perguntar à área. Sem resposta nas fontes, a pergunta vira decisão, marcada com "fato não encontrado nas fontes".
- **Decisão**: só uma pessoa responde.

### Estados da tarefa

A análise, o início do questionamento, o registro de respostas, a avaliação e a confirmação de uma alteração e a publicação rodam em segundo plano. Cada uma abre a página da tarefa, em `/tarefas/<id>`.

| Situação da tarefa | O que quer dizer |
| --- | --- |
| Na fila | Espera um trabalhador livre. |
| Em andamento | Roda uma etapa. |
| Concluída | Terminou. A página mostra o resultado e **Ver o resultado**. |
| Falhou | Parou com erro. O repositório do projeto não muda. A página mostra o título e o detalhe da falha. |
| Cancelada | Parou a pedido. O repositório do projeto não muda. As chamadas ao modelo feitas até ali ficam no custo. |

Cada etapa aparece como **A fazer**, **Em andamento**, **Feita**, **Falhou** ou **Não foi preciso**.

Regras que valem junto com a tabela:

- Um projeto roda uma tarefa por vez. Enquanto ela roda, o Estúdio recusa outra tarefa e as outras gravações no mesmo projeto. A mensagem diz qual tarefa roda, quem a iniciou e a que horas.
- **Cancelar** vale na próxima etapa. A publicação não tem **Cancelar**.
- Um reinício do servidor marca como **Falhou** a tarefa que estava rodando, com o título "Tarefa interrompida". Rode a operação de novo.

### Ids dos artefatos

| Prefixo | Artefato | Arquivo no repositório do projeto |
| --- | --- | --- |
| `ENT-` | Entrevista | `entrevistas/<ENT>/entrevista.yaml` |
| `TRN-` | Transcrição redigida | `entrevistas/<ENT>/<TRN>.md` |
| `RF-` | Requisito funcional | `requisitos/<id>.md` |
| `RNF-` | Requisito não funcional | `requisitos/<id>.md` |
| `RN-` | Regra de negócio | `requisitos/<id>.md` |
| `PRC-` | Processo em BPMN | `processos/PRC-NNNN.json`, `.bpmn` e `.md` |
| `SEQ-` | Diagrama de sequência | `sequencias/SEQ-NNNN.json`, `.mmd` e `.md` |
| `WFL-` | Workflow de estados | `workflows/WFL-NNNN.json`, `.mmd` e `.md` |
| `JOR-` | Jornada do cliente | `jornadas/JOR-NNNN.json`, `.mmd` e `.md` |
| `PRG-` | Pergunta do questionamento | `perguntas/PRG-NNNN.yaml` |
| `DEC-` | Decisão no formato ADR | `decisoes/DEC-NNNN.md` |

Um trecho de transcrição tem o endereço `<TRN>-<número>`, como `#TRN-0001-12`. As fontes dos requisitos apontam para esse endereço.

### Termos

| Termo | Significado |
| --- | --- |
| Rodada | As perguntas abertas cujas dependências já têm resposta, numeradas. A rodada seguinte abre quando nenhuma pergunta da rodada atual está aberta. |
| Fronteira vazia | Nenhuma pergunta aberta nem suspensa. Libera o **Portão de confirmação**. |
| Recomendação | A resposta que o modelo sugere para a pergunta. **Aceitar a recomendação** registra a recomendação como decisão. |
| Decisão | O registro, no formato ADR, de uma resposta de pessoa a uma pergunta. Uma resposta alterada gera uma decisão nova, e a anterior fica marcada como substituída. |
| Rascunho da resposta | O que a pessoa marcou ou escreveu numa pergunta sem registrar. Não confunda com a situação **Rascunho** do requisito. |
| Repositório do projeto | O repositório Git de cada projeto, em `data/workspaces/<projeto>/`. Cada operação na interface grava um commit nele. |
| Selo do LLM | O selo no pé do menu lateral com o provedor em execução, como "Claude Code · pago" ou **Demonstração offline**. |

### Glossário de telas

As rotas usam `<projeto>` para o id do projeto e `<ENT>` para o id da entrevista. As abas da entrevista são **Visão geral**, **Questionamento**, **Árvore de decisão**, **Perguntas e respostas**, **Custo** e **Publicação**.

| Tela | Rota | O que mostra | Imagens |
| --- | --- | --- | --- |
| Entrar | `/entrar` | Os usuários de desenvolvimento e os papéis. No login pelo Entra ID, leva à Microsoft. | [01](img/01-entrar.png) |
| Painel | `/projetos` | Indicadores de todos os projetos, **Continuar de onde parou**, entrevistas por etapa, requisitos por situação, custo do mês, cartões dos projetos e **Novo projeto**. | [02](img/02-painel.png), [03](img/03-painel-projetos.png), [91](img/91-painel-final.png) |
| Visão geral do projeto | `/projetos/<projeto>` | Indicadores, entrevistas, **Nova entrevista**, requisitos, diagramas, glossário, decisões e histórico recente. | [13](img/13-projeto-criado.png) |
| Entrevista, aba **Visão geral** | `/projetos/<projeto>/entrevistas/<ENT>` | Ciclo da entrevista, **Próximos passos**, entrevistados, envio de transcrições, **Relatório da análise** e **Transcrições redigidas**. | [15](img/15-entrevista-criada.png), [17](img/17-transcricoes-carregadas.png), [22](img/22-relatorio.png), [23](img/23-relatorio-completo.png) |
| Questionamento | `/projetos/<projeto>/entrevistas/<ENT>/questionamento` | **Andamento das perguntas**, **Rodada atual**, **Rodadas anteriores**, suspensas, **Portão de confirmação** e **Fatos resolvidos pelas fontes**. | [39](img/39-questionamento.png), [44](img/44-fatos.png), [55](img/55-rodadas-anteriores.png) |
| Árvore de decisão | `/projetos/<projeto>/entrevistas/<ENT>/arvore` | Perguntas por rodada e por dependência. O painel da pergunta selecionada mostra a resposta vigente, o histórico, as decisões e os itens afetados. | [49](img/49-arvore.png), [50](img/50-arvore-no.png) |
| Alterar resposta | `/projetos/<projeto>/entrevistas/<ENT>/perguntas/<PRG>/alterar` | Nova resposta, motivo e prévia do impacto. | [51](img/51-alterar.png), [52](img/52-alterar-previa.png) |
| Perguntas e respostas | `/projetos/<projeto>/entrevistas/<ENT>/respostas` | Cada resposta como a auditoria guardou: quem, quando e de onde. | [71](img/71-perguntas-e-respostas.png) |
| Custo da entrevista | `/projetos/<projeto>/entrevistas/<ENT>/custo` | Total, tokens, custo por tarefa e por modelo. | [72](img/72-custo-entrevista.png), [73](img/73-custo-tarefas.png) |
| Publicação | `/projetos/<projeto>/entrevistas/<ENT>/publicar` | Destinos, requisitos aprovados, requisitos em aprovação, envio e **Publicados**. | [65](img/65-publicacao.png), [67](img/67-publicados.png) |
| Tarefa | `/tarefas/<id>` | Barra de progresso, etapas, tempo decorrido, resultado e **Cancelar**. | [20](img/20-analise-andamento.png), [21](img/21-analise-concluida.png) |
| Requisitos | `/projetos/<projeto>/requisitos` | Lista com filtros por tipo, situação, segmento e produto. | [25](img/25-requisitos.png), [26](img/26-requisitos-filtro.png) |
| Requisito | `/projetos/<projeto>/requisitos/<id>` | **Descrição**, **Critérios de aceite** em Gherkin, **Fontes**, **Decisões ligadas**, **Possíveis conflitos**, **Histórico de versões**, **Dados**, **Ações** e **Publicações**. | [27](img/27-requisito.png), [28](img/28-requisito-gherkin.png), [30](img/30-requisito-conflitos.png), [59](img/59-requisito-versoes.png) |
| Não funcionais | `/projetos/<projeto>/requisitos/nao-funcionais` | Requisitos não funcionais por categoria. Marca os que não têm métrica. | [31](img/31-nao-funcionais.png) |
| Diagramas | `/projetos/<projeto>/diagramas` | Diagramas por tipo: processo, sequência, workflow e jornada. | [32](img/32-diagramas.png) |
| Diagrama | `/projetos/<projeto>/diagramas/<id>` | Visor com **Aproximar**, **Afastar** e **Ajustar à tela**, **Baixar fonte**, **Explicação numerada** e **Histórico do modelo**. | [33](img/33-diagrama-bpmn.png), [34](img/34-diagrama-explicacao.png), [35](img/35-diagrama-sequencia.png), [36](img/36-sequencia-partes.png), [37](img/37-diagrama-workflow.png), [38](img/38-diagrama-jornada.png) |
| Glossário e decisões | `/projetos/<projeto>#glossario` | As seções **Glossário** e **Decisões** da visão geral do projeto. | [56](img/56-decisoes.png), [58](img/58-glossario.png) |
| Decisão | `/projetos/<projeto>/decisoes/<DEC>` | **Decisão**, **Contexto**, **Alternativas consideradas**, **Consequências**, requisitos alterados e **Dados**. | [57](img/57-decisao.png) |
| Evidência | `/projetos/<projeto>/evidencias?url=<url>` | O documento da fonte de demonstração que respondeu a um fato. Só existe para links `memoria://`. | [93](img/93-evidencia.png) |
| Auditoria do projeto | `/projetos/<projeto>/auditoria` | Selo de integridade, indicadores, filtros, linha do tempo e **Exportar CSV**. | [69](img/69-auditoria.png), [70](img/70-auditoria-filtro.png) |
| Custo do projeto | `/projetos/<projeto>/custo` | Soma de todas as entrevistas, com a tabela por entrevista. | [74](img/74-custo-projeto.png) |
| Histórico | `/projetos/<projeto>/historico` | Commits por dia, com autor e operação. | [75](img/75-historico.png) |
| Commit | `/projetos/<projeto>/historico/<sha>` | Arquivos criados, alterados e removidos. | [76](img/76-commit.png) |
| Arquivo | `/projetos/<projeto>/arquivo?caminho=<caminho>` | Conteúdo de um arquivo do repositório, as versões e a diferença entre duas versões. | [77](img/77-diff.png), [78](img/78-agents-md.png), [79](img/79-claude-md.png) |
| Configurações, aba **Modelo de linguagem** | `/configuracoes/llm` | Provedor em uso, provedores, teste de conexão e modelo por tarefa. | [04](img/04-config-llm.png), [05](img/05-config-llm-teste.png) |
| Configurações, aba **Fontes e publicação** | `/configuracoes/conexoes` | Conectores, teste de conexão e **Destino da publicação**. | [06](img/06-config-fontes.png), [07](img/07-config-fontes-teste.png), [08](img/08-config-publicacao.png) |
| Configurações, aba **Preços e câmbio** | `/configuracoes/custos` | Câmbio, comparativo de preços e **Tabela de preços**. | [09](img/09-config-precos.png), [10](img/10-config-cambio.png) |
| Configurações, aba **Auditoria global** | `/configuracoes/auditoria` | Entradas, saídas, logins recusados, mudanças de configuração e testes de conexão. | [11](img/11-auditoria-global.png) |

A imagem 44 mostra a seção **Fatos resolvidos pelas fontes** vazia, como ficou na gravação com o modelo real. O índice das imagens, com a rota e o papel de cada uma, está em [img/INDICE.md](img/INDICE.md).

### Tema escuro e celular

O tema segue a preferência de cor do sistema operacional. A tela não tem botão de tema.

![Painel no tema escuro](img/84-painel-escuro.png)

As outras telas no tema escuro estão nas imagens [80](img/80-projeto-escuro.png), [81](img/81-requisitos-escuro.png), [82](img/82-diagrama-escuro.png) e [83](img/83-arvore-escuro.png).

Em telas estreitas, como a do celular, o menu lateral vira uma gaveta. O botão de menu, no topo, abre a gaveta. As tabelas viram cartões.

<img src="img/86-gaveta-celular.png" alt="Gaveta de navegação aberta no celular, com o Painel e o menu do projeto" width="320">

As outras telas no celular estão nas imagens [85](img/85-painel-celular.png), [87](img/87-requisitos-celular.png), [88](img/88-questionamento-celular.png), [89](img/89-arvore-celular.png) e [90](img/90-painel-celular-escuro.png).
