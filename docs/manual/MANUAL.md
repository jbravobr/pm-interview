# Manual do Estúdio de Requisitos

Este manual é para quem usa o Estúdio de Requisitos no banco. O Estúdio não tem papéis nem aprovações: quem entra faz tudo, de criar o projeto a concluir a entrevista e configurar a instalação. Ele tem três partes:

- O [tutorial](#tutorial-sua-primeira-entrevista-do-login-à-conclusão) leva uma entrevista do login à conclusão e à publicação, passo a passo.
- Os [guias de tarefa](#guias-de-tarefa) resolvem uma tarefa de cada vez, para quem já conhece o fluxo.
- A [referência](#referência) lista o acesso, os estados e as telas.

As imagens vêm da aplicação real, com o modelo de linguagem de demonstração. Por isso, as perguntas, os textos e os números das imagens são os do modelo de demonstração. Esse modelo não propõe os temas da necessidade nem recomenda resposta. Por isso, os temas, as perguntas, as recomendações e a base delas, nas conversas por chat, foram escritos para as imagens, no formato que o modelo real devolve. Com um modelo real, tudo isso muda. O script `scripts/capturar_manual.py` gera as imagens de novo, e o [índice das imagens](img/INDICE.md) traz a rota e a pessoa de cada uma. As imagens ficam no Git LFS. Se uma imagem não abrir, rode `git lfs pull` na raiz do repositório.

## Sumário

- [Tutorial: sua primeira entrevista, do login à conclusão](#tutorial-sua-primeira-entrevista-do-login-à-conclusão)
	- [O que você precisa](#o-que-você-precisa)
	- [1. Entre no Estúdio](#1-entre-no-estúdio)
	- [2. Crie o projeto](#2-crie-o-projeto)
	- [3. Crie a entrevista](#3-crie-a-entrevista)
	- [4. Carregue a transcrição](#4-carregue-a-transcrição)
	- [5. Rode a análise](#5-rode-a-análise)
	- [6. Confira um requisito e a fonte dele](#6-confira-um-requisito-e-a-fonte-dele)
	- [7. Inicie o questionamento](#7-inicie-o-questionamento)
	- [8. Responda às rodadas](#8-responda-às-rodadas)
	- [9. Resolva as pendências](#9-resolva-as-pendências)
	- [10. Conclua a entrevista](#10-conclua-a-entrevista)
	- [11. Publique os requisitos, se quiser](#11-publique-os-requisitos-se-quiser)
- [Guias de tarefa](#guias-de-tarefa)
	- [Entrevistar por chat](#entrevistar-por-chat)
	- [Escolher as skills de uma entrevista](#escolher-as-skills-de-uma-entrevista)
	- [Definir as verdades do projeto](#definir-as-verdades-do-projeto)
	- [Criar uma skill do projeto](#criar-uma-skill-do-projeto)
	- [Abrir um novo ciclo](#abrir-um-novo-ciclo)
	- [Descartar uma conversa](#descartar-uma-conversa)
	- [Decidir um requisito não funcional sugerido](#decidir-um-requisito-não-funcional-sugerido)
	- [Pausar e retomar o questionário](#pausar-e-retomar-o-questionário)
	- [Responder fora do Estúdio com o questionário exportado](#responder-fora-do-estúdio-com-o-questionário-exportado)
	- [Alterar uma resposta pela árvore de decisão](#alterar-uma-resposta-pela-árvore-de-decisão)
	- [Quando a conclusão bloqueia](#quando-a-conclusão-bloqueia)
	- [Reenviar a conclusão ao repositório remoto](#reenviar-a-conclusão-ao-repositório-remoto)
	- [Configurar o modelo de linguagem](#configurar-o-modelo-de-linguagem)
	- [Configurar as fontes de fatos e o destino da publicação](#configurar-as-fontes-de-fatos-e-o-destino-da-publicação)
	- [Configurar o repositório Git](#configurar-o-repositório-git)
	- [Ler o custo do modelo de linguagem](#ler-o-custo-do-modelo-de-linguagem)
	- [Ler a auditoria e o histórico](#ler-a-auditoria-e-o-histórico)
	- [Ver o que depende de uma decisão](#ver-o-que-depende-de-uma-decisão)
	- [Usar o projeto com Claude Code e outros agentes](#usar-o-projeto-com-claude-code-e-outros-agentes)
	- [Levar as lacunas técnicas ao time técnico](#levar-as-lacunas-técnicas-ao-time-técnico)
- [Referência](#referência)
	- [Acesso e identidade](#acesso-e-identidade)
	- [Estados da entrevista](#estados-da-entrevista)
	- [Estados da conversa](#estados-da-conversa)
	- [Estados do requisito](#estados-do-requisito)
	- [Estados da pergunta](#estados-da-pergunta)
	- [Estados da tarefa](#estados-da-tarefa)
	- [Ids dos artefatos](#ids-dos-artefatos)
	- [Termos](#termos)
	- [Diagramas](#diagramas)
	- [Rede](#rede)
	- [Decisões e glossário](#decisões-e-glossário)
	- [Glossário de telas](#glossário-de-telas)
	- [Layout, tema e celular](#layout-tema-e-celular)

## Tutorial: sua primeira entrevista, do login à conclusão

Neste tutorial, você leva a reunião de exemplo sobre a renovação do limite de capital de giro PJ da transcrição até a conclusão. Uma pessoa faz o percurso inteiro, porque o Estúdio não separa funções. Nas imagens, essa pessoa é Ana Souza. No fim, a entrevista está concluída, os requisitos dela estão aprovados, e uma tag no repositório do projeto marca o que vai para o desenvolvimento. A publicação no rastreador e na wiki fica como passo opcional.

### O que você precisa

- O Estúdio rodando. O README explica como [rodar localmente](../../README.md#rodar-localmente).
- O modelo de linguagem escolhido. Sem essa escolha, o Estúdio não cria projeto. O passo 1 mostra como a falta dela aparece na tela.
- O arquivo `samples/transcricoes/a-capital-giro-pj.txt`.
- Tempo para as tarefas do modelo. Na [medição do README](../../README.md#custo-com-o-llm-real), com o Claude Code e o `claude-opus-5-5`, a análise, o início do questionamento e duas rodadas de respostas levaram cerca de 11 minutos e custaram US$ 2,89. Uma conclusão, que na época se chamava aceite, custou cerca de US$ 1,00. Essa medição vem antes do checklist de temas, que a análise usa, e do entrevistador de hoje, que busca nas fontes e confronta contradições. Ela não foi refeita, então os valores de hoje podem ser outros.

Para seguir sem custo, suba o Estúdio com `ESTUDIO_LLM_PROVEDOR=fake`. A variável conta como a escolha do modelo, e o fake é o modelo de demonstração das imagens. Para usar um modelo real, siga o guia [Configurar o modelo de linguagem](#configurar-o-modelo-de-linguagem) antes do passo 2.

### 1. Entre no Estúdio

1. Abra o Estúdio no navegador. Na sua máquina, o endereço é <http://127.0.0.1:8000>.
	A tela **Entrar** lista os usuários de desenvolvimento, sem senha e sem papéis. Uma instalação nova lista só a conta que está logada no computador. No banco, o login é pelo Microsoft Entra ID. O guia [Configurar o login pelo Microsoft Entra ID](../entra-id.md) cobre essa configuração.

	A imagem vem do cenário de demonstração, que tem quatro usuários, sem papéis.

	![Tela Entrar com os quatro usuários do cenário de demonstração, sem papéis](img/01-entrar.png)

2. Escolha o seu usuário e clique em **Entrar**. Na imagem, a pessoa é Ana Souza.
	O **Painel** abre. O que ele mostra depende de o modelo de linguagem já estar escolhido.
	- Sem modelo escolhido, como no primeiro acesso a uma instalação nova, o **Painel** mostra o cartão **Conecte o modelo de linguagem**. O cartão oferece dois caminhos: uma API compatível com OpenAI, ou o Claude Code da máquina. O formulário **Novo projeto** não aparece. Clique em **Configurar o modelo de linguagem** e siga o guia [Configurar o modelo de linguagem](#configurar-o-modelo-de-linguagem). O mesmo guia traz a imagem do cartão.
	- Com o modelo escolhido, uma instalação nova mostra só "Nenhum projeto ainda" e o formulário **Novo projeto**. Com projetos, o **Painel** mostra os indicadores de todos os projetos, as entrevistas por etapa, os requisitos por situação e o custo do modelo no mês. A imagem vem do cenário de demonstração, que já tem o modelo escolhido e dois projetos.

	![Painel com os indicadores de todos os projetos, as entrevistas por etapa e o custo do mês](img/02-painel.png)

### 2. Crie o projeto

1. No **Painel**, vá até o formulário **Novo projeto**.
2. Preencha **Nome**, **Segmento**, **Descrição** e **Produtos**. Separe os produtos por vírgula.

	![Formulário Novo projeto preenchido com o nome Capital de Giro PJ, o segmento, a descrição e dois produtos](img/03-novo-projeto.png)

3. Clique em **Criar projeto**.
	A visão geral do projeto abre. O cabeçalho mostra o id do repositório depois de "repositório". O id vem do nome: "Capital de Giro PJ" vira `capital-de-giro-pj`. No topo, dois botões começam uma entrevista: **Entrevistar por chat** e **Nova entrevista**. Este tutorial usa a transcrição. O guia [Entrevistar por chat](#entrevistar-por-chat) cobre o outro caminho.
	O cartão **Verdades do projeto** diz "Nenhuma verdade ainda" e oferece o cadastro. Este tutorial segue sem verdades. O guia [Definir as verdades do projeto](#definir-as-verdades-do-projeto) explica o que elas mudam.

	![Visão geral do projeto recém-criado, com os botões Entrevistar por chat e Nova entrevista e o cartão Verdades do projeto, sem verdades](img/04-projeto-criado.png)

### 3. Crie a entrevista

1. Na visão geral do projeto, clique em **Nova entrevista**.
2. Preencha **Título**, **Área de negócio**, **Produto**, **Segmento** e **Data da entrevista**.
3. Em **Entrevistados**, escreva o nome de cada pessoa ouvida igual ao falante da transcrição. Na transcrição de exemplo, os entrevistados são Marcelo Tavares, Patrícia Lemos e Fábio Nogueira.
	Cargo, área e contato são opcionais. O contato aceita só e-mail ou login corporativo. Para incluir mais uma pessoa, clique em **Adicionar entrevistado**.

	![Formulário Nova entrevista com título, área, produto, segmento, data e três entrevistados](img/05-nova-entrevista.png)

4. Em **Skills do entrevistador**, deixe o perfil **Bancário** marcado. Ele é o padrão da instalação. O guia [Escolher as skills de uma entrevista](#escolher-as-skills-de-uma-entrevista) mostra as outras escolhas.
5. Clique em **Criar entrevista**.
	A tela da entrevista abre com o id `ENT-0001` e a situação **Criada**. Os passos no topo mostram o ciclo da entrevista. **Próximos passos** mostra a próxima ação.

	![Entrevista ENT-0001 na situação Criada, com o ciclo da entrevista e os próximos passos](img/06-entrevista-criada.png)

### 4. Carregue a transcrição

1. Em **Carregar transcrições**, arraste o arquivo `a-capital-giro-pj.txt` para a área tracejada, ou escolha o arquivo no computador.
	A lista mostra os arquivos escolhidos antes do envio. O Estúdio aceita `.txt`, `.md`, `.vtt` e `.docx`, com até 5 MB por arquivo.

	![Área de envio com o arquivo escolhido, antes do envio](img/07-upload-escolhido.png)

2. Clique em **Carregar e redigir**.
	Um aviso lista `TRN-0001` e o total de dados pessoais removidos. A entrevista passa a **Transcrições carregadas**.

	![Entrevista com a transcrição carregada, o aviso do envio e o passo Analisar transcrições](img/08-transcricao-carregada.png)

3. Em **Transcrições redigidas**, clique em `TRN-0001` para abrir a transcrição.
	Cada trecho tem um número, e o selo no alto mostra o total de dados pessoais removidos. CPF, CNPJ, telefone, e-mail e conta viraram marcadores como `[CPF]`. Só o texto redigido vai para o repositório do projeto e para o modelo.

	![Transcrição redigida, com os trechos numerados e o selo com o total de dados pessoais removidos](img/09-transcricao-redigida.png)

### 5. Rode a análise

1. Em **Próximos passos**, clique em **Analisar transcrições**.
	Com um provedor pago, o passo mostra quanto uma análise custa em média com esse provedor.
2. Acompanhe a página da tarefa.
	A barra mostra o progresso. Cada etapa é uma tarefa do modelo, de **Requisitos** a **Glossário**, mais **Gravar no repositório do projeto**. A etapa **Sugerir RNF para você decidir** propõe requisitos não funcionais que a entrevista não citou. Você pode sair da página. A tarefa continua, e uma notificação avisa quando ela termina.

	![Página da tarefa de análise com a barra de progresso e as etapas](img/10-analise-andamento.png)

3. Espere a mensagem "Análise concluída", com o total de requisitos, diagramas e perguntas. Depois, clique em **Ver o resultado**.

	![Análise concluída, com o resumo e o botão Ver o resultado](img/11-analise-concluida.png)

4. Confira o **Relatório da análise**.
	Os indicadores mostram **Requisitos gerados**, **Diagramas**, **Perguntas para você**, **Descartados** e **Falhas do modelo**. Para ver o motivo de cada descarte, abra **Relatório completo, como está no repositório**.

	![Relatório da análise com os indicadores de requisitos gerados, diagramas, perguntas, descartados e falhas do modelo](img/12-relatorio.png)

### 6. Confira um requisito e a fonte dele

1. No menu lateral, clique em **Requisitos**.
	A lista mostra todos os requisitos do projeto. Depois da análise, todos estão em **Rascunho**.

	![Lista de requisitos do projeto, todos em Rascunho](img/13-requisitos.png)

2. Clique no título de um requisito.
	A tela do requisito mostra **Descrição**, **Critérios de aceite**, **Fontes** e, ao lado, **Dados**, **Ações** e **Publicações**. Em **Ações**, você vê só **Rejeitar**. A aprovação vem da conclusão da entrevista, no passo 10.

	![Tela do requisito RF-0001 em Rascunho, com a descrição, os dados e as ações](img/14-requisito.png)

3. Em **Fontes**, clique no link de um trecho.
	A transcrição abre no trecho citado, destacado. O Estúdio confere cada trecho citado contra a transcrição e descarta o requisito que fica sem fonte.

	![Transcrição aberta no trecho citado pelo requisito, com o trecho destacado](img/15-fonte-no-trecho.png)

### 7. Inicie o questionamento

1. Volte à tela da entrevista. Em **Próximos passos**, clique em **Iniciar questionamento**.
	A tarefa procura nas fontes configuradas a resposta de cada pergunta de fato. Depois, ela abre a rodada 1. No fim, a página mostra "Rodada 1 aberta" e o número de perguntas.

	![Tarefa Iniciar questionamento concluída, com a rodada 1 aberta](img/16-iniciar-questionamento.png)

2. Clique em **Ver o resultado** e abra a aba **Questionamento**.
	Em **Fatos resolvidos pelas fontes**, cada pergunta de fato que uma fonte respondeu aparece com a resposta e a evidência. Essas perguntas não chegam a você.

	![Fatos resolvidos pelas fontes, com a resposta e a evidência de cada um](img/17-fatos-resolvidos.png)

3. Clique no link da evidência.
	Com um conector real, o link abre o documento na fonte. Com a fonte de demonstração, ele abre a página do documento de demonstração.

	![Documento da fonte de demonstração que respondeu à pergunta de fato](img/18-evidencia.png)

### 8. Responda às rodadas

1. Abra a entrevista e clique em **Abrir o questionamento**.
	A aba **Questionamento** abre. **Andamento das perguntas** mostra quantas perguntas estão respondidas, abertas e suspensas. Abaixo, a rodada atual traz as perguntas cujas dependências já têm resposta. O andamento e a rodada deixam de fora as lacunas técnicas, as perguntas que só o time técnico responde.

	![Aba Questionamento com o andamento das perguntas e a rodada 1](img/19-questionamento.png)

2. Leia cada pergunta.
	Cada pergunta traz o contexto, os itens que ela **Afeta**, a **Recomendação** e as opções. Uma pergunta de fato que as fontes não responderam começa com "fato não encontrado nas fontes". Sem nenhuma fonte configurada, a marca é "nenhuma fonte de conhecimento configurada; confirme ou corrija a recomendação". Se uma fala da entrevista contradiz uma verdade do projeto, a pergunta cita a verdade e o trecho, e a recomendação segue a verdade. O guia [Definir as verdades do projeto](#definir-as-verdades-do-projeto) explica como mudar uma verdade.

	![Pergunta com o contexto, os itens afetados, a recomendação e as opções](img/20-pergunta.png)

3. Em cada pergunta, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**. Para **Outra resposta**, escreva em **Resposta em texto livre**.
	O que você marca ou escreve fica salvo como rascunho, sem registrar. O guia [Pausar e retomar o questionário](#pausar-e-retomar-o-questionário) mostra como voltar a ele.
4. Clique em **Registrar respostas**.
	A barra de envio mostra quantas perguntas têm resposta escolhida e, com um provedor pago, quanto a entrevista custou até agora. Você pode responder só parte da rodada. A rodada seguinte abre quando todas as perguntas da rodada atual têm resposta.

	![Barra de envio com o total de perguntas com resposta escolhida e o botão Registrar respostas](img/24-registrar.png)

5. Acompanhe a tarefa.
	Cada resposta vira uma decisão `DEC-NNNN` e uma nova versão dos requisitos e diagramas que a pergunta afeta. Se você sair da página, o selo no topo das outras telas mostra a tarefa em andamento.

	![Tarefa Registrar respostas em andamento, com as etapas](img/25-rodada-andamento.png)

6. Quando a tarefa terminar, clique em **Ver o resultado** e responda à rodada seguinte.
	A última rodada traz as perguntas "RNF sugerido pelo modelo", com o selo **Sugerido pelo modelo**. Nessas perguntas, **Aceitar a recomendação** adota o requisito não funcional sugerido. O guia [Decidir um requisito não funcional sugerido](#decidir-um-requisito-não-funcional-sugerido) explica as opções. Repita até a aba **Questionamento** mostrar "Fronteira vazia". O cartão **Lacunas técnicas**, se aparecer, fica de fora: você não responde a essas perguntas. O guia [Levar as lacunas técnicas ao time técnico](#levar-as-lacunas-técnicas-ao-time-técnico) explica o destino delas.
	Depois da última rodada, o modelo compara as regras da entrevista e pode abrir mais uma rodada. Cada pergunta dela traz a marca "regras que não valem juntas" ou "caso sem resposta", os trechos citados e a opção **Não sei: registrar como ponto em aberto.** Responda como nas outras rodadas. **Não sei** registra o ponto como decisão em aberto, não muda nenhum requisito e não bloqueia a conclusão. O confronto também pode acrescentar critérios de aceite a requisitos em **Rascunho**. Você os lê no desfecho, no passo 9. Com o modelo de demonstração, essa rodada não abre. O termo [Confronto das regras](#termos) explica os limites.

### 9. Resolva as pendências

1. Com a fronteira vazia, vá até o cartão **Concluir a entrevista**.
	O cartão lista as **Pendências**, o que ainda impede a conclusão: pergunta aberta ou suspensa, conflito entre dois requisitos e requisito funcional sem critério de aceite. A lacuna técnica aberta não entra na lista. Na imagem, dois requisitos estão em conflito.

	![Fronteira vazia, o cartão Lacunas técnicas e o cartão de conclusão com um conflito entre RF-0002 e RF-0009 a resolver](img/27-conclusao-pendente.png)

2. Para resolver um conflito, clique no id de um dos requisitos.
	A seção **Possíveis conflitos** mostra o outro requisito. Decida qual dos dois sai. Em **Ações**, clique em **Rejeitar** e confirme no diálogo. A rejeição é definitiva e fica no histórico do requisito.

	![Requisito com a seção Possíveis conflitos e a ação Rejeitar](img/28-requisito-conflito.png)

3. Volte à aba **Questionamento**. Sem pendências, o cartão mostra o botão **Revisar o desfecho e concluir**. Clique nele.

	![Cartão Concluir a entrevista liberado, com o botão Revisar o desfecho e concluir](img/29-conclusao-liberada.png)

4. Leia o **Desfecho** até o fim.
	O desfecho diz o que a entrevista decidiu e lista os requisitos que seguem para o desenvolvimento. Concluir é concordar com esse texto. O Estúdio calcula o desfecho na hora e só o grava na conclusão.

	![Tela do desfecho: o que a entrevista decidiu e os requisitos que seguem para o desenvolvimento](img/30-desfecho.png)

### 10. Conclua a entrevista

Concluir é o fechamento da entrevista. Você concorda com o desfecho, e o Estúdio aprova os requisitos, gera os diagramas definitivos e marca a tag no repositório. Qualquer pessoa logada conclui, inclusive quem respondeu às perguntas. Não há confirmação em separado nem aprovação por outra pessoa.

1. Abra a entrevista.
	**Próximos passos** mostra **Concluir entrevista**.

	![Entrevista com o passo Concluir entrevista em Próximos passos](img/31-entrevista-para-concluir.png)

2. Clique em **Concluir entrevista**.
	A tela **Conclusão da entrevista** mostra o **Desfecho** e, abaixo, a seção **Concluir**. Ela diz a tag que o Estúdio vai gravar, o tempo esperado e, com um provedor pago, quantas chamadas ao modelo a conclusão faz.

	![Seção Concluir, abaixo do Desfecho, com a tag que a conclusão grava e o botão Concluir entrevista](img/32-concluir.png)

3. Em **Concluir**, clique em **Concluir entrevista**. No diálogo **Concluir ENT-0001?**, clique em **Concluir**.

	![Diálogo Concluir ENT-0001?, com o que a conclusão faz](img/33-concluir-dialogo.png)

4. Acompanhe a tarefa.
	O modelo gera os diagramas definitivos, um tipo por etapa: processos, sequências, workflows e jornadas. Depois, o Estúdio grava tudo num commit. Com o modelo real, a conclusão leva cerca de 2 minutos. Se a geração falhar, nada é concluído.

	![Tarefa de conclusão em andamento, com as etapas dos diagramas definitivos e a gravação](img/34-conclusao-andamento.png)

5. Quando a tarefa terminar, clique em **Ver o resultado**.
	A seção **Pronto para desenvolvimento** mostra a tag `aceite/ENT-0001`, **Concluída por** quem concluiu e quando, o número de requisitos aprovados, os diagramas definitivos e o estado do envio ao repositório remoto. Na imagem, o envio automático está desligado, e o botão **Enviar ao repositório remoto** faz o envio. O guia [Reenviar a conclusão ao repositório remoto](#reenviar-a-conclusão-ao-repositório-remoto) cobre os estados do envio.

	![Conclusão gravada: Pronto para desenvolvimento, com a tag, os diagramas definitivos e o estado do envio ao remoto](img/35-conclusao-pronta.png)

6. Abra a tela da entrevista.
	A entrevista está **Concluída**. **Próximos passos** mostra **Publicar**, que é opcional.

	![Entrevista concluída, com os requisitos aprovados e o passo Publicar](img/36-entrevista-concluida.png)

7. Abra um requisito da entrevista.
	A situação é **Aprovado**. A conclusão aprovou de uma vez os requisitos em rascunho do desfecho. Os rejeitados ficaram como estavam.

	![Requisito RF-0001 Aprovado pela conclusão](img/37-requisito-aprovado.png)

### 11. Publique os requisitos, se quiser

Publicar é opcional. A conclusão já vale sem publicar. A publicação envia os requisitos aprovados ao rastreador e à wiki, grava os links em cada requisito e faz um commit no repositório do projeto. Com o envio automático ligado em **Configurações › Repositório Git**, ela também envia o repositório ao remoto.

1. Abra a entrevista e clique na aba **Publicação**.
	A aba mostra o rastreador e a wiki de destino e os requisitos aprovados.

	![Aba Publicação com os destinos, os indicadores e o formulário Enviar](img/38-publicacao.png)

2. Confira o campo **Projeto no rastreador**. No Jira, ele é a chave do projeto. No Azure DevOps, ele é o nome do projeto.
3. Clique em **Publicar N requisito(s)**.
	O diálogo **Publicar agora?** aparece. O envio não pode ser cancelado depois de começar, porque o rastreador e a wiki não voltam atrás.

	![Diálogo Publicar agora, com o aviso de que o envio não pode ser cancelado](img/39-publicar-dialogo.png)

4. No diálogo, clique em **Publicar**. Quando a tarefa terminar, clique em **Ver o resultado**.
	A tabela **Publicados** mostra o link do rastreador e o link da wiki de cada requisito. Com os conectores de demonstração, os links começam com `memoria://`.

	![Tabela Publicados com os links do rastreador e da wiki de cada requisito](img/40-publicados.png)

5. Abra um requisito publicado.
	A situação continua **Aprovado**, e **Publicações** guarda os links. A entrevista continua **Concluída**. Publicar de novo atualiza os mesmos itens, sem duplicar.

	![Requisito aprovado com os links guardados em Publicações](img/41-requisito-publicado.png)

Você levou uma entrevista da transcrição até a conclusão. Para mudar o que foi concluído, siga o guia [Abrir um novo ciclo](#abrir-um-novo-ciclo) ou o guia [Alterar uma resposta pela árvore de decisão](#alterar-uma-resposta-pela-árvore-de-decisão).

## Guias de tarefa

Cada guia resolve uma tarefa. Os guias presumem que você já conhece o fluxo do [tutorial](#tutorial-sua-primeira-entrevista-do-login-à-conclusão).

### Entrevistar por chat

Use este guia para começar uma entrevista só pela intenção, sem transcrição. O entrevistador é o modelo de linguagem. Ele propõe o enquadramento, faz uma primeira pergunta aberta e depois pergunta em rodadas de até 3 perguntas numeradas, cada uma com uma recomendação. Ele insiste até a resposta ser concreta: não aceita "rápido" nem "depende", e mostra os dois lados quando você contradiz uma verdade, um fato achado nas fontes ou o que disse antes. Ele se apoia nas verdades e no glossário do projeto, nas skills e nas fontes conectadas. Ele propõe encerrar quando acha que basta e os temas de negócio têm resposta. Qualquer pessoa logada conversa.

1. Na visão geral do projeto, clique em **Entrevistar por chat**.
2. Em **O que você quer que mude ou passe a existir?**, escreva a intenção. Clique em **Começar a conversa**.
	Dados pessoais, como CPF, e-mail e telefone, saem antes de gravar e antes do modelo. Em **Skills do entrevistador**, o perfil padrão já vem marcado. O guia [Escolher as skills de uma entrevista](#escolher-as-skills-de-uma-entrevista) cobre a escolha.

	![Formulário Entrevistar por chat, com a intenção escrita](img/47-nova-conversa.png)

3. Confira o enquadramento que o entrevistador propõe: **Título**, **Área de negócio**, **Produto**, **Segmento** e **O que esta necessidade pede para descobrir**, a lista dos temas próprios do seu pedido, um por linha. Corrija o que estiver errado. Tire, mude ou acrescente temas: a entrevista só termina quando todos têm resposta. Clique em **Confirmar e começar a entrevista**.

	![Enquadramento proposto pelo modelo: título, área, produto, segmento e os temas próprios da necessidade, para conferir](img/48-conversa-enquadramento.png)

4. Espere a primeira pergunta.
	Cada resposta do entrevistador leva alguns segundos. A tela se atualiza sozinha. A primeira pergunta é aberta: ela convida você a contar o que muda, e não traz recomendação.

	![O entrevistador escreve a primeira pergunta](img/49-conversa-escrevendo.png)

5. Responda em **Sua resposta** e clique em **Enviar**. Ctrl+Enter também envia.
	Ao lado da conversa, o cartão **O que o entrevistador já sabe** mostra quantas verdades e quantos termos do glossário ele recebe, as skills em uso e os **Fatos achados nas fontes**. Logo abaixo, o cartão **Temas do negócio** diz quantos temas já estão resolvidos, no formato "N de M resolvidos", e mostra um selo em cada tema: **falta**, **respondido**, **não sabe** ou **não se aplica**. Mais abaixo, o cartão **O que já foi levantado** resume o que você já afirmou, a cada resposta.

	![Primeira pergunta do entrevistador, ao lado do cartão O que o entrevistador já sabe, com as verdades, os termos, as skills e os fatos achados nas fontes](img/50-conversa-sabe.png)

	Se você não sabe a resposta de um tema, diga isso. O entrevistador marca o tema como **não sabe**. Esse tema conta como resolvido. Se o tema não tem a ver com o seu pedido, ele o marca como **não se aplica**, e ele também conta como resolvido. Só o entrevistador marca esse selo, e na dúvida ele pergunta.

	Depois da sua primeira resposta, o entrevistador pergunta em rodadas. Cada rodada traz até 3 perguntas numeradas, e cada uma termina em **Recomendação:**, com a resposta que ele propõe. Responda a cada pergunta pelo número. Escreva "sim" para aceitar a recomendação, ou escreva a sua resposta. Quando a recomendação tem apoio, a rodada mostra a **Base da recomendação**: o fato achado nas fontes, a verdade ou o requisito em que ela se apoia. Sem apoio, a recomendação é palpite do modelo. Se uma fonte não respondeu, a tela avisa "Sem resposta agora" e diz qual, e o entrevistador segue sem ela.

	![Segunda rodada da conversa, com três perguntas numeradas, a recomendação de cada uma e a Base da recomendação 1, que cita a verdade VRD-0001 e um fato achado no Confluence](img/51-conversa-elicitando.png)

6. Para conferir o fluxo como o entrevistador entendeu, clique em **Pedir um diagrama**, ao lado de **Enviar**.
	O diagrama é só apoio da conversa. Ele não vira diagrama do projeto nem fonte de requisito.

	![Diagrama da conversa: o fluxo como o entrevistador entendeu até aqui](img/52-conversa-ilustracao.png)

7. Quando o entrevistador propuser encerrar, clique em **Concordo: encerrar e analisar**. Se falta algo, responda, e a conversa continua.

	![O entrevistador propõe encerrar, com o botão Concordo: encerrar e analisar](img/53-conversa-encerrar.png)

8. Acompanhe a tarefa de análise e clique em **Ver o resultado**.
	A entrevista já está analisada. A conversa virou a transcrição da entrevista, de formato chat. As suas falas valem como fonte. As perguntas do entrevistador entram só como contexto, com o falante **Entrevistador**, e nunca viram fonte de requisito. Quando você respondeu a uma rodada, a sua fala leva no fim a nota "em resposta a", com as perguntas e as recomendações, para que um "sim" tenha sentido na análise. O **Relatório da análise** é o mesmo do item 4 do passo [5 do tutorial](#5-rode-a-análise). Daqui em diante, o fluxo segue do passo [6 do tutorial](#6-confira-um-requisito-e-a-fonte-dele).

	![Entrevista por chat analisada: a transcrição de formato chat, com as suas falas e as perguntas do entrevistador como contexto](img/54-conversa-transcricao.png)

9. Para reler a conversa, abra a tela da entrevista. Em **Transcrições redigidas**, abra a transcrição de formato chat e clique em **Ver a conversa**.
	A conversa fica guardada como foi, com o link para a entrevista.

	![Conversa encerrada, guardada como foi, com o link para a entrevista](img/55-conversa-encerrada.png)

Estas regras valem para a conversa:

- A conversa fica fora do repositório do projeto até a análise.
- O entrevistador só propõe encerrar quando nenhum tema do cartão **Temas do negócio** está em **falta**. Um tema **não sabe** ou **não se aplica** conta como resolvido.
- O cartão **Temas do negócio** soma os temas próprios da necessidade, que o enquadramento propõe, e os do checklist das skills da entrevista. Ele só aparece quando há algum tema. O perfil `bancario` tem checklist, e as skills de conhecimento escolhidas somam o delas.
- O entrevistador consulta as fontes da instalação, e não as de um projeto. Você as conecta em **Configurações › Fontes e publicação**, como no guia [Configurar as fontes de fatos e o destino da publicação](#configurar-as-fontes-de-fatos-e-o-destino-da-publicação). Sem fonte conectada, o cartão **O que o entrevistador já sabe** diz "Nenhuma fonte conectada", e ele pergunta tudo a você.
- Uma verdade ou um termo que você cadastra na página do projeto vale na fala seguinte, também numa conversa aberta.
- A conversa de uma entrevista de fundação segue o guia [Definir as verdades do projeto](#definir-as-verdades-do-projeto), e a de uma skill, o guia [Criar uma skill do projeto](#criar-uma-skill-do-projeto).
- Sem atividade, a conversa expira depois do prazo da instalação, de 7 dias por padrão. A conversa expirada é apagada, e a entrevista volta a **Criada**.
- Na entrevista que voltou a **Criada**, **Próximos passos** oferece **Entrevistar por chat**, para uma conversa nova, e **Carregar transcrições**.
- Durante a conversa e depois da análise, a entrevista por chat não aceita transcrição carregada.
- Se a resposta do entrevistador falhar, a tela mostra **Pedir a resposta de novo**.

### Escolher as skills de uma entrevista

Use este guia para escolher como o entrevistador pergunta e escreve numa entrevista. A escolha tem duas partes. O **perfil** diz como o entrevistador pergunta e escreve, e traz o checklist de temas do negócio. A skill de **conhecimento** dá a ele o vocabulário do seu negócio. Uma entrevista tem um perfil e zero ou mais skills de conhecimento. Sem escolha, vale o perfil padrão da instalação, que é o **Bancário**.

1. Ache o bloco **Skills do entrevistador** num destes formulários: **Nova entrevista**, **Entrevistar por chat** ou **Abrir novo ciclo**.
2. Marque um perfil. Os perfis são as opções de botão redondo, e só um vale. Cada opção mostra o nome e a descrição dele.
3. Abaixo dos perfis, marque as skills de conhecimento que valem para esta entrevista. Elas são as caixas de seleção, e você pode marcar várias. As que o projeto criou trazem o selo **do projeto**. As caixas só aparecem quando a instalação ou o projeto tem uma skill desse tipo.

	![Formulário Entrevistar por chat com o perfil Bancário e a skill Garantias, do projeto, marcados em Skills do entrevistador](img/107-escolher-skills.png)

4. Termine o formulário como de costume. As skills ficam guardadas na entrevista.

Para trocar as skills de uma entrevista que já existe:

1. Abra a tela da entrevista e abra o bloco **Skills do entrevistador**.
2. Marque as skills e clique em **Salvar as skills**.
	A tela diz "Skills da entrevista atualizadas." A troca fica na auditoria, na ação **Skills da entrevista trocadas**.

Estas regras valem para a escolha:

- A troca só vale antes da análise: com a entrevista **Criada**, **Em conversa** ou **Transcrições carregadas**. Depois da análise, a tela diz "As skills ficam travadas depois da análise, porque os artefatos saíram delas." e mostra as skills da entrevista com a versão de cada uma. Para mudar de perfil depois, abra um [novo ciclo](#abrir-um-novo-ciclo).
- O cartão **Temas do negócio** da conversa soma os temas da necessidade, os do perfil e os das skills de conhecimento.
- O método de condução, a skill `grilling`, é do aplicativo e vale em toda entrevista. O seletor não a mostra.
- As entrevistas de fundação e de skill do projeto não têm escolha. Cada uma segue o roteiro dela e o método de condução do Estúdio.
- Para ensinar ao entrevistador um assunto do seu projeto, siga o guia [Criar uma skill do projeto](#criar-uma-skill-do-projeto).
- Para criar um perfil ou uma skill de conhecimento que valha para todos os projetos, siga o guia [Criar uma skill de perfil ou de conhecimento](../dominios.md).

### Definir as verdades do projeto

Use este guia para fixar as regras e os mandatos que valem para o projeto inteiro, como as alçadas, os canais e as normas. Você tem dois caminhos: cadastrar a verdade direto na página do projeto, ou levantar várias numa entrevista de fundação, que é opcional. Com qualquer um, toda entrevista e toda análise do projeto recebem as verdades vigentes, e o entrevistador as respeita em toda conversa.

Para cadastrar uma verdade direto:

1. Na visão geral do projeto, ache o cartão **Verdades do projeto** e abra **Cadastrar uma verdade**.
2. Em **O que vale para o projeto inteiro**, escreva uma regra por vez, numa frase completa, de 5 a 500 caracteres. Clique em **Cadastrar verdade**.
	A tela diz "Verdade VRD-NNNN cadastrada. O entrevistador já a respeita, também nas conversas abertas." A verdade vale na hora e entra na lista do cartão com o id `VRD-NNNN`. O Estúdio recusa uma verdade com o texto de outra que já vale.

	![Cartão Verdades do projeto com o formulário Cadastrar uma verdade preenchido](img/43-cadastrar-verdade.png)

Para mudar ou encerrar uma verdade:

1. No cartão **Verdades do projeto**, clique em **Mudar** ao lado dela.
2. Escreva o **Novo texto** e clique em **Trocar a verdade**.
	A verdade nova ganha outro id. A antiga deixa de valer e ganha o selo **Trocada** na tela do requisito que a cita.

	![Verdade VRD-0001 com o bloco Mudar aberto: o campo Novo texto e os botões Trocar a verdade e Encerrar](img/44-mudar-verdade.png)

3. Para tirar a verdade de vigência sem substituta, clique em **Encerrar** e confirme. A tela diz "VRD-NNNN deixou de valer. O histórico do projeto a guarda."

Quando você troca ou encerra uma verdade, cada requisito aprovado que se apoia nela volta a **Rascunho**, e a entrevista concluída dona dele volta a **Em questionamento**, à espera de uma conclusão nova. Resolva o que mudou e conclua de novo, como no passo [10 do tutorial](#10-conclua-a-entrevista). Uma verdade só muda quando nenhuma tarefa roda no projeto.

Para levantar as verdades numa entrevista de fundação, que é opcional:

1. Na visão geral do projeto, no cartão **Verdades do projeto**, abra **Levantar as verdades numa entrevista de fundação (opcional)**.
2. Em **Quem fala pelo projeto**, escreva o nome de quem será ouvido. Em branco, a entrevista fica no seu nome. Clique em **Criar a entrevista de fundação**.
	A entrevista abre com o título "Verdades do projeto" e a área "Projeto". Uma segunda fundação nova no mesmo projeto é recusada.

	![Cartão Verdades do projeto com o formulário da entrevista de fundação aberto e quem fala pelo projeto preenchido](img/96-nova-fundacao.png)

3. Levante as verdades por um destes caminhos:
	- Por chat, clique em **Entrevistar por chat** em **Próximos passos**, escreva o que o projeto precisa respeitar e clique em **Começar a conversa**. A conversa de fundação não tem a etapa de enquadramento. O entrevistador segue um roteiro de 9 temas, que o cartão **Temas do negócio** mostra: o público, a lei e a norma, os canais, os sistemas, as alçadas, os dados vedados, os prazos e as metas, o que fica fora do escopo e quem decide uma mudança. Ele pergunta como no guia [Entrevistar por chat](#entrevistar-por-chat).
	- Por transcrição, carregue a transcrição de uma reunião, como no passo [4 do tutorial](#4-carregue-a-transcrição).

	![Conversa da entrevista de fundação na segunda rodada, com três perguntas, as recomendações e os 9 temas ao lado](img/97-fundacao-conversa.png)

4. Na conversa, quando o entrevistador propuser encerrar e você concordar, clique em **Concordo: encerrar e propor as verdades**. Com a transcrição carregada, clique em **Propor as verdades**.
	O passo leva cerca de 1 minuto com o modelo real, roda em segundo plano e chama o modelo, com custo.
5. Confira a seção **Verdades propostas**.
	Cada verdade traz o trecho da transcrição que a sustenta, com o link para o trecho. O Estúdio descarta a verdade que não tem trecho verificável e lista as descartadas em "N descartada(s) por falta de trecho verificável". Quando a proposta troca uma verdade que já vale, a linha diz "Troca VRD-NNNN quando você adotar". Nada vale antes da adoção. Para refazer a proposta, clique em **Propor as verdades** de novo: a nova proposta substitui a anterior.

	![Verdades propostas, cada uma com o trecho da transcrição que a sustenta](img/98-verdades-propostas.png)

6. Clique em **Adotar as verdades**.
	A adoção acontece na hora e não chama o modelo. Qualquer pessoa logada adota, inclusive quem conduziu a fundação. A tela diz "Verdades adotadas, com a tag aceite/ENT-NNNN. Elas valem para as próximas análises do projeto." A entrevista fica **Concluída**, e cada verdade ganha um id `VRD-NNNN`.

	![Entrevista de fundação com o passo de adoção das verdades e as verdades propostas](img/99-verdades-adotar.png)

	![Verdades adotadas, com os ids VRD-0002 a VRD-0005 e o botão Enviar ao repositório remoto](img/100-verdades-adotadas.png)

Depois da adoção, a visão geral do projeto lista as verdades vigentes no cartão **Verdades do projeto**. A tela de um requisito que se apoia numa verdade traz a seção **Verdades do projeto que o sustentam**.

![Visão geral do projeto com as verdades vigentes no cartão Verdades do projeto e a skill Garantias no cartão Skills do projeto](img/106-projeto-verdades-e-skill.png)

Para trocar uma verdade levantada na fundação por uma entrevista, abra um ciclo da fundação:

1. Abra a entrevista de fundação concluída e abra o bloco **Abrir novo ciclo**.
2. Em **O que mudou ou faltou desde a conclusão?**, escreva a mudança. Clique em **Começar o ciclo**.
	O novo ciclo é uma conversa de fundação ligada à anterior. O entrevistador recebe as verdades vigentes e pergunta o que muda.
3. Converse, clique em **Propor as verdades** e adote a proposta.
	A verdade trocada só deixa de valer na adoção do ciclo. Nessa adoção, a verdade antiga ganha o selo **Trocada** na tela da entrevista antiga e na do requisito. Cada requisito aprovado que a citava volta a **Rascunho**, e a entrevista dona dele volta a **Em questionamento**, à espera de uma conclusão nova.

Para cadastrar um termo do glossário:

1. Na visão geral do projeto, no cartão **Glossário**, abra **Cadastrar um termo**.
2. Preencha **Termo** e **Definição**. Em **Sinônimos a evitar**, que é opcional, separe os sinônimos por vírgula. Clique em **Cadastrar termo**.
	O entrevistador usa o termo no sentido da definição, e a análise das entrevistas não a sobrescreve. **Mudar** edita a definição e os sinônimos, e **Remover** tira o termo do glossário.

	![Cartão Glossário com o formulário Cadastrar um termo preenchido: o termo, o sinônimo a evitar e a definição](img/45-cadastrar-termo.png)

Estas regras valem para as verdades:

- Um projeto sem verdades segue entrevistando e analisando. A visão geral diz "Nenhuma verdade ainda. Cadastre as que você já sabe ou levante-as numa entrevista de fundação."
- A análise e o entrevistador recebem as verdades vigentes no momento em que rodam. O entrevistador as lê a cada fala.
- Quando uma fala de uma entrevista de negócio contradiz uma verdade, a análise gera uma pergunta, e você escolhe entre corrigir o que foi dito e pedir a mudança da verdade. A pergunta não troca a verdade: você a troca com **Mudar**, na visão geral, ou num novo ciclo da fundação. No chat, o entrevistador mostra os dois lados na hora e pede a decisão.
- A adoção das verdades envia o repositório e a tag `aceite/ENT-NNNN` ao repositório remoto, como a conclusão de uma entrevista de negócio. A seção **Verdades adotadas** mostra o estado do envio. Se o envio falhou, ou se o envio automático está desligado, clique em **Reenviar ao repositório remoto** ou em **Enviar ao repositório remoto** na mesma seção.

### Criar uma skill do projeto

Use este guia para ensinar ao entrevistador um assunto do seu negócio, como a cobrança ou as garantias. Uma skill do projeto guarda os termos, as regras, as exceções, quem decide, os erros comuns e o que o entrevistador sempre deve perguntar. Você a cria por entrevista, e só as entrevistas do mesmo projeto podem escolhê-la. Um projeto pode ter várias skills, cada uma com a própria entrevista.

Para criar a skill:

1. Na visão geral do projeto, ache o cartão **Skills do projeto** e clique em **Criar uma skill por entrevista**.
2. Em **Nome do assunto**, escreva um nome curto, como as pessoas do negócio falam. O nome não muda depois. Em **Quem conhece o assunto**, escreva o nome de quem será ouvido. Em branco, a entrevista fica no seu nome. Clique em **Criar a entrevista da skill**.
	Se o Estúdio ou o projeto já tem uma skill com esse nome, a tela diz qual é e pede outro nome.

	![Cartão Skills do projeto com o formulário Criar uma skill por entrevista aberto, o nome Garantias e quem conhece o assunto](img/101-nova-skill.png)

3. Ensine o assunto por um destes caminhos:
	- Por chat, clique em **Entrevistar por chat** em **Próximos passos**, escreva o que você quer ensinar e clique em **Começar a conversa**. O entrevistador segue 7 temas: para que assunto a skill serve e quando usá-la, os termos e as siglas, as regras que sempre valem, as exceções, os papéis e quem decide, os erros comuns e o que sempre perguntar. Ele pergunta como no guia [Entrevistar por chat](#entrevistar-por-chat), sem a etapa de enquadramento.
	- Por transcrição, carregue a transcrição de uma reunião, como no passo [4 do tutorial](#4-carregue-a-transcrição).

	![Conversa da entrevista da skill Garantias na segunda rodada, com três perguntas, as recomendações e os 7 temas ao lado](img/102-skill-conversa.png)

4. Na conversa, quando o entrevistador propuser encerrar e você concordar, clique em **Concordo: encerrar e propor a skill**. Com a transcrição carregada, clique em **Propor a skill**.
	O passo leva cerca de 1 minuto com o modelo real, roda em segundo plano e chama o modelo, com custo.
5. Confira a seção **Skill proposta**.
	Cada item traz o trecho da transcrição que o sustenta, com o link para o trecho. O Estúdio descarta o item que não tem trecho verificável e lista os descartados em "N itens descartados por falta de trecho verificável". Nada vale antes da adoção. Para refazer a proposta, clique em **Propor a skill** de novo.

	![Skill proposta Garantias, versão 1.0.0, com os itens por assunto e o trecho que sustenta cada um](img/103-skill-proposta.png)

Para adotar a skill:

1. Abra a entrevista da skill e confira a proposta.

	![Entrevista da skill com o passo de adoção e a skill proposta](img/104-skill-adotar.png)

2. Clique em **Adotar a skill**.
	A adoção acontece na hora e não chama o modelo. A tela diz "Skill adotada, com a tag aceite/ENT-NNNN. As entrevistas deste projeto já podem escolhê-la." Ela grava a tag `aceite/ENT-NNNN` e vai ao repositório remoto, como a adoção das verdades.

	![Skill adotada Garantias, versão 1.0.0, com o botão Enviar ao repositório remoto](img/105-skill-adotada.png)

3. Qualquer pessoa logada adota, inclusive quem conduziu a entrevista.

Depois da adoção, o cartão **Skills do projeto** da visão geral lista a skill e a versão dela, como na imagem [106](img/106-projeto-verdades-e-skill.png).

Para usar a skill, marque-a no seletor **Skills do entrevistador**, como no guia [Escolher as skills de uma entrevista](#escolher-as-skills-de-uma-entrevista). O entrevistador passa a usar os termos e as regras dela, e o que ele sempre deve perguntar entra no cartão **Temas do negócio**.

Para mudar a skill:

1. Clique em **Mudar** ao lado dela, no cartão **Skills do projeto**. A tela abre no bloco **Abrir novo ciclo** da entrevista da skill.
2. Em **O que mudou ou faltou desde a conclusão?**, escreva a mudança. Clique em **Começar o ciclo**.
	O entrevistador recebe o que a skill já ensina e pergunta o que muda. O item que você não citar continua.
3. Converse, clique em **Propor a skill** e adote a nova versão.
	A proposta marca o que é **Novo neste ciclo** e lista o que sai da skill. A versão sobe, como de 1.0.0 para 1.1.0. A versão anterior vale até a adoção. Depois dela, a nova vale na próxima resposta do entrevistador, também nas entrevistas em andamento que já escolheram a skill.

### Abrir um novo ciclo

Use este guia para mudar ou completar o que foi concluído. O novo ciclo é uma entrevista por chat ligada à entrevista concluída. Na entrevista de fundação, o ciclo é uma conversa de fundação, como no guia [Definir as verdades do projeto](#definir-as-verdades-do-projeto). Na de skill do projeto, o ciclo muda a skill, como no guia [Criar uma skill do projeto](#criar-uma-skill-do-projeto). Na entrevista de negócio, ele parte do título, da área, do produto e do segmento da concluída, e o enquadramento que você confirma pode mudar esses campos. O entrevistador recebe os requisitos aprovados de toda a cadeia de ciclos e pergunta o que muda. Cada entrevista tem no máximo um ciclo seguinte.

1. Abra a entrevista concluída. Em **Próximos passos**, clique em **Abrir novo ciclo**.
2. Em **O que mudou ou faltou desde a conclusão?**, escreva a mudança. Clique em **Começar o ciclo**.

	![Formulário Abrir novo ciclo na entrevista concluída, com a mudança escrita](img/56-novo-ciclo.png)

3. Confira o enquadramento e converse como no guia [Entrevistar por chat](#entrevistar-por-chat).
	O entrevistador parte dos requisitos aprovados da cadeia.

	![Conversa do novo ciclo ENT-0003, com o link Ciclo de ENT-0001, o enquadramento confirmado e a primeira pergunta do entrevistador](img/57-ciclo-conversa.png)

4. Abra a tela da entrevista do ciclo.
	O cabeçalho mostra o link **Ciclo de ENT-0001**, para a entrevista de que o ciclo partiu.

	![Entrevista do novo ciclo, ligada à entrevista concluída de que partiu](img/58-ciclo-entrevista.png)

5. Siga o fluxo do tutorial até a conclusão do ciclo.

Se uma decisão do ciclo alterar um requisito aprovado de outra entrevista, o requisito volta a **Rascunho**, e a outra entrevista volta a **Em questionamento**. Ela precisa ser concluída de novo. Para isso:

1. Abra a outra entrevista e, na aba **Questionamento**, resolva as pendências, se houver.
2. Clique em **Revisar o desfecho e concluir**. A tela de conclusão lista, em **O que mudou desde a última conclusão**, o que mudou no conteúdo dos requisitos e das decisões.
3. Clique em **Concluir entrevista**, como no passo [10 do tutorial](#10-conclua-a-entrevista).
	A conclusão grava uma tag nova, como `aceite/ENT-0001-2`.

O guia [Quando a conclusão bloqueia](#quando-a-conclusão-bloqueia) mostra a tela dessa lista.

Se a conversa do ciclo for descartada ou expirar, o ciclo volta a **Criada**. Na tela do ciclo, você começa outra conversa ou carrega uma transcrição. O ciclo continua sendo o ciclo seguinte da entrevista concluída, e por isso a concluída não abre outro.

### Descartar uma conversa

Use este guia para apagar uma conversa por chat e começar de novo. Qualquer pessoa logada descarta, e só uma conversa que ainda não foi analisada.

Com uma tarefa do projeto ou uma resposta do entrevistador em andamento, o Estúdio recusa o descarte e não apaga nada. Enquanto o entrevistador escreve, a tela não mostra a seção **Descartar a conversa**. Espere a tarefa ou a resposta terminar antes de descartar.

1. Abra a conversa.
2. Em **Descartar a conversa**, escreva o **Motivo**.

	![Seção Descartar a conversa, com o motivo](img/59-descartar-conversa.png)

3. Clique em **Descartar a conversa**. No diálogo, clique em **Descartar**.
	O Estúdio apaga o arquivo da conversa, registra o motivo na auditoria e devolve a entrevista a **Criada**. Na tela da entrevista, você começa outra conversa ou carrega uma transcrição.

### Decidir um requisito não funcional sugerido

Na análise, o modelo compara os requisitos da entrevista com a lista base de requisitos não funcionais do domínio. Ele propõe até 5 que a entrevista não citou. Cada proposta vira uma pergunta para você, na última rodada. Nada vira requisito sem a sua decisão.

1. Na aba **Questionamento**, ache as perguntas "RNF sugerido pelo modelo", com o selo **Sugerido pelo modelo**.
	O corpo diz "Sugestão do modelo: não foi dito na entrevista". Ele mostra a categoria, a prioridade sugerida, o ator, a descrição, os critérios de aceite sugeridos e o motivo da sugestão. Um valor que o modelo propôs leva a marca "(valor sugerido, a confirmar com a área)".

	![Pergunta de RNF sugerido pelo modelo, com o selo Sugerido pelo modelo e as opções Adotar e Não adotar](img/26-rnf-sugerido.png)

2. Escolha uma resposta:
	- **Aceitar a recomendação** ou **Opção 1**, "Adotar o requisito não funcional sugerido como está, com os valores sugeridos.": o Estúdio cria o requisito não funcional em **Rascunho**, com os valores sugeridos e sem a marca. A recomendação dessas perguntas é adotar.
	- **Opção 2**, "Não adotar o requisito sugerido.": nada é criado. A análise de um ciclo seguinte recebe a sugestão recusada, e o prompt pede ao modelo que não a proponha de novo. Nenhum filtro do Estúdio confere isso, e o modelo pode sugerir o mesmo requisito outra vez.
	- **Outra resposta**: escreva os valores que valem, como "adotar, com 99,5% de disponibilidade no horário comercial". O modelo lê o texto e decide se adota e com que valores.
3. Clique em **Registrar respostas**.
4. Quando a tarefa terminar, abra **Não funcionais** no menu lateral do projeto.
	O requisito adotado aparece na categoria dele, com o selo **Sugerido pelo modelo**. Até a conclusão da entrevista, ele fica em **Rascunho**. A tela marca o requisito sem métrica, isto é, sem número com unidade.

	![Requisitos não funcionais depois da conclusão: RNF-0004 e RNF-0005, adotados da sugestão do modelo, nas categorias Segurança e Privacidade, com o selo Sugerido pelo modelo e sem métrica](img/42-nao-funcionais.png)

Para mudar a decisão depois, altere a resposta pela árvore de decisão. Uma alteração pode revisar ou rejeitar o requisito não funcional que a resposta criou.

### Pausar e retomar o questionário

O Estúdio salva o que você marca ou escreve em cada pergunta como rascunho, sem registrar a resposta.

1. Na aba **Questionamento**, marque uma opção ou escreva a resposta.
	Abaixo da pergunta, aparece "Rascunho salvo às" e a hora.

	![Pergunta com Outra resposta marcada, o texto livre e a nota de rascunho salvo](img/21-rascunho-salvo.png)

2. Saia da página ou feche o navegador.
	Ao sair, a página envia o texto que falta salvar.
3. Para retomar, abra o **Painel**. Em **Continuar de onde parou**, clique em **Continuar este rascunho**.
	A visão geral do projeto também mostra **Continuar de onde parou**. A lista traz primeiro as entrevistas em que você tem rascunho.

	![Painel com Continuar de onde parou e o último rascunho da pessoa](img/22-continuar.png)

4. Confira a pergunta. A escolha e o texto do rascunho voltaram.

	![A pergunta do rascunho, com a escolha e o texto recuperados](img/23-rascunho-retomado.png)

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
3. Quando a resposta chegar, registre cada resposta na aba **Questionamento**, como no passo [8 do tutorial](#8-responda-às-rodadas).
	O Estúdio não importa o arquivo respondido.

### Alterar uma resposta pela árvore de decisão

Use este guia para trocar uma resposta já registrada. A entrevista precisa estar **Em questionamento** ou **Concluída**. Qualquer pessoa logada altera respostas.

1. Abra a entrevista e clique na aba **Árvore de decisão**.
	Cada pergunta fica abaixo da primeira pergunta de que depende, agrupada por rodada.

	![Árvore de decisão com cada pergunta abaixo da pergunta de que depende](img/84-arvore.png)

2. Clique na pergunta.
	O painel ao lado mostra a resposta vigente, o histórico de respostas, as decisões e os itens afetados.

	![Painel da pergunta selecionada, com a resposta vigente, o histórico e o botão Alterar esta resposta](img/85-arvore-no.png)

3. Clique em **Alterar esta resposta**.
4. Em **Nova resposta**, escolha **Aceitar a recomendação**, uma das opções ou **Outra resposta**.
5. Escreva o **Motivo da alteração**. O motivo fica no histórico da pergunta e na auditoria. Não escreva CPF nem contato pessoal.

	![Tela Alterar a resposta, com a nova resposta e o motivo](img/86-alterar.png)

6. Clique em **Avaliar impacto**. Quando a tarefa terminar, clique em **Ver o resultado**.
	O modelo avalia as perguntas que dependem desta. A avaliação leva até 1 minuto e não grava nada.
7. Confira a prévia.
	Os indicadores mostram **Reabertas**, **Mantidas**, **Suspensas**, **Novas** e **Perdem a aprovação**. **Perdem a aprovação** conta os requisitos aprovados que citam a decisão alterada e voltam a rascunho na confirmação. **Requisitos que voltam a rascunho depois** lista os que citam a decisão de uma pergunta reaberta e voltam a rascunho se ela for respondida de novo. O selo "Prévia: nada foi gravado" confirma que nada mudou ainda.

	![Prévia do impacto com a resposta de hoje e a de depois, os indicadores Reabertas, Mantidas, Suspensas, Novas e Perdem a aprovação, as perguntas reabertas e as novas](img/87-alterar-previa.png)

	- Para trocar a nova resposta, clique em **Mudar a resposta**.
	- Para desistir, clique em **Cancelar**.

8. Em até 30 minutos, clique em **Confirmar alteração**.
	A avaliação vale só para você e só por 30 minutos. Se outra resposta, um requisito ou a entrevista mudar antes da confirmação, avalie de novo.
9. No diálogo **Aplicar a alteração?**, clique em **Confirmar alteração**.

	![Diálogo Aplicar a alteração, com as perguntas que reabrem e os requisitos que perdem a aprovação](img/88-alterar-dialogo.png)

10. Quando a tarefa terminar, clique em **Ver o resultado**.
	A entrevista volta a **Em questionamento**. Os requisitos aprovados que citam a decisão alterada voltam a **Rascunho**.
11. Abra a aba **Questionamento** e responda às perguntas reabertas.
	Cada pergunta reaberta traz o selo **Reaberta**, a resposta anterior e o motivo. O confronto das regras também pode abrir uma pergunta nova. Responda a ela como às outras.

	![Pergunta reaberta pela alteração, na rodada atual](img/89-pergunta-reaberta.png)

12. Resolva as pendências, se houver, e conclua a entrevista de novo, como nos passos [9](#9-resolva-as-pendências) e [10](#10-conclua-a-entrevista) do tutorial.

Você também chega à tela de alteração pelo link **alterar** de cada linha em **Rodadas anteriores**, na aba **Questionamento**. Essa aba lista cada rodada fechada com a resposta vigente, quem respondeu e quando.

![Rodadas anteriores com as perguntas reabertas pela alteração](img/90-rodadas-anteriores.png)

### Quando a conclusão bloqueia

Use este guia quando a tela de conclusão não mostra o botão **Concluir entrevista** liberado, ou quando a conclusão falha. A tabela lista a mensagem de cada caso e o que fazer.

| Mensagem | Causa | O que fazer |
| --- | --- | --- |
| "A entrevista ainda tem pendências" | Há pergunta aberta ou suspensa, inclusive uma do confronto das regras, conflito entre dois requisitos ou requisito funcional sem critério de aceite. A lacuna técnica aberta não conta. | Resolva as **Pendências** do cartão **Concluir a entrevista**, como no passo [9 do tutorial](#9-resolva-as-pendências). |
| "O desfecho mudou desde que a tela foi aberta" | Outra operação mudou o desfecho depois que você abriu a tela. Nada foi gravado. | Recarregue a tela, leia o desfecho de novo e conclua. |

Numa entrevista que já foi concluída e voltou ao questionamento, a tela de conclusão mostra o cartão **O que mudou desde a última conclusão**. Ele lista cada requisito ou decisão que mudou, entrou na entrevista ou saiu dela. A lista só informa, e não bloqueia a conclusão. Leia-a antes de concluir de novo.

![Conclusão com o cartão O que mudou desde a última conclusão, com cada requisito e decisão que mudou](img/60-mudancas-desde-conclusao.png)

A tela também avisa quando há "requisito(s) em rascunho sem entrevista dona". As fontes ou as decisões desses requisitos vêm desta e de outra entrevista. A conclusão segue, mas não aprova esses requisitos.

### Reenviar a conclusão ao repositório remoto

Depois da conclusão, o Estúdio envia o repositório do projeto e a tag ao repositório remoto configurado em **Configurações › Repositório Git**. A seção **Pronto para desenvolvimento**, na tela de conclusão, mostra o estado do envio:

| Mensagem | O que fazer |
| --- | --- |
| "Repositório e tag enviados ao repositório remoto." | Nada. |
| "O envio automático está desligado nas Configurações: a entrega ficou só neste servidor até você clicar em Enviar ao repositório remoto." | Clique em **Enviar ao repositório remoto**. |
| "A entrega ainda não foi enviada ao repositório remoto." | Clique em **Enviar ao repositório remoto**. Isso acontece, por exemplo, depois que alguém troca o endereço dos repositórios. |
| "Entrega gravada; envio ao repositório remoto falhou: …. Tente de novo." | Corrija a causa e clique em **Reenviar ao repositório remoto**. |
| "A entrega ficou só no repositório local: o projeto não tem repositório remoto configurado." | [Configure o repositório Git](#configurar-o-repositório-git). |

Para reenviar depois de uma falha:

1. Abra a tela de conclusão da entrevista.
2. Leia o erro em **Pronto para desenvolvimento**.
	Causas comuns são o repositório que ainda não existe no provedor, a credencial vencida e o servidor fora do ar. O Estúdio não cria o repositório no provedor.

	![Pronto para desenvolvimento com o envio ao remoto que falhou, o erro e o botão de reenvio](img/61-envio-falhou.png)

3. Corrija a causa. Troque a credencial e o endereço em **Configurações › Repositório Git**.
4. Clique em **Reenviar ao repositório remoto**.

Na imagem, o endereço aponta para um servidor local de demonstração que não responde. Por isso, o erro diz "sem conexão com o servidor".

### Configurar o modelo de linguagem

Qualquer pessoa logada abre **Configurações**. Uma mudança vale sem reiniciar o servidor. As tarefas que já rodam terminam com o provedor anterior.

Este é o primeiro passo depois de entrar numa instalação nova. Enquanto ninguém escolhe o provedor, o **Painel** mostra o cartão **Conecte o modelo de linguagem** no lugar do formulário **Novo projeto**, e o Estúdio recusa criar projeto com o aviso "Conecte o modelo de linguagem primeiro". Dois gestos contam como a escolha: o botão **Usar este provedor**, no passo 6, e a variável `ESTUDIO_LLM_PROVEDOR`. Salvar um cartão não conta.

![Painel com o cartão Conecte o modelo de linguagem, os dois caminhos e o botão Configurar o modelo de linguagem](img/112-conectar-modelo.png)

A imagem vem do cenário de demonstração, que já tem projetos. Numa instalação nova, o **Painel** ainda não tem nenhum.

1. No primeiro acesso, clique em **Configurar o modelo de linguagem**, no cartão do **Painel**. Nas outras vezes, clique em **Configurações**, no menu lateral.
	A aba **Modelo de linguagem** abre. **Provedor em uso** mostra o provedor, o modelo em execução e quem fez a escolha. Sem escolha, o selo da origem diz **Padrão do Estúdio**. **De onde vem cada valor** explica a ordem: variável de ambiente, valor salvo na tela e padrão do Estúdio.

	![Aba Modelo de linguagem com o provedor em uso, os provedores e a origem dos valores](img/62-config-llm.png)

2. Em **Provedores**, ache o cartão do provedor.
	A tela lista sete provedores: Claude Code (local), Claude API (Anthropic), Claude no Microsoft Foundry, Modelos OpenAI no Microsoft Foundry, Azure OpenAI, Compatível com OpenAI (OpenAI, Ollama) e Demonstração (offline). Os dois caminhos do cartão de setup são o **Compatível com OpenAI (OpenAI, Ollama)**, para um gateway com API REST no padrão OpenAI, e o **Claude Code (local)**.
3. Abra **Configurar** e preencha os campos.
	Um segredo salvo nunca volta à tela. O campo mostra só se ele está definido. Um campo que vem de variável de ambiente fica só para leitura e mostra o nome da variável. Para usar um modelo diferente numa tarefa, abra **Modelo por tarefa** e escreva o modelo na linha da tarefa.
	- No cartão **Compatível com OpenAI (OpenAI, Ollama)**, preencha **URL base** e **Modelo**. Depois, escolha a autenticação em **Autenticação**: `bearer`, o padrão, ou `basic`. As duas seguem abaixo.
	- No cartão **Claude Code (local)**, o **Modelo** é opcional, e o cartão não pede chave. O Estúdio roda o `claude` da máquina em modo headless e presume que ele está instalado e logado. Ele não confere a conta. Cada chamada tem custo.

	Com `bearer`, preencha **Chave de API ou senha** com a chave de API. O Estúdio a envia no cabeçalho `Authorization: Bearer`. Deixe o campo vazio num servidor que não pede chave, como um Ollama local.

	Com `basic`, preencha **Usuário** com o usuário do gateway e **Chave de API ou senha** com a senha dele. O Estúdio envia os dois no cabeçalho `Authorization: Basic`. A senha fica cifrada, como qualquer segredo salvo. Sem usuário ou sem senha, **Testar conexão** falha com "com autenticação basic, informe o usuário e a senha do gateway".

	As variáveis equivalentes são `ESTUDIO_LLM_AUTH=basic`, `ESTUDIO_LLM_USUARIO` e `ESTUDIO_LLM_API_KEY`, que guarda a senha.
4. Clique em **Salvar**.
	Salvar não troca o provedor em uso.
5. Clique em **Testar conexão**.
	O teste faz uma chamada de poucos tokens. O cartão mostra a latência, os tokens e o custo. O custo entra na auditoria global.

	![Resultado do teste de conexão do provedor, com a latência, os tokens e o custo](img/63-config-llm-teste.png)

6. Clique em **Usar este provedor**.
	O selo no pé do menu lateral passa a mostrar o novo provedor. Com um provedor pago, o selo termina em "pago", como "Claude Code · pago". Com o modelo de demonstração, o selo diz **Demonstração offline**. Se este era o primeiro acesso, o **Painel** deixa de mostrar o cartão **Conecte o modelo de linguagem** e passa a mostrar o formulário **Novo projeto**.

Se `ESTUDIO_LLM_PROVEDOR` está definida, **Usar este provedor** não aparece, e a tela não troca o provedor. Para trocar pela tela, retire a variável do ambiente. A seção [LLM do README](../../README.md#llm) lista as variáveis.

Sem escolha, o cartão do provedor padrão já aparece como **Em uso**, com a origem **Padrão do Estúdio**, mas a jornada só segue depois de **Usar este provedor**. O provedor padrão é o **Claude Code (local)**, se o executável `claude` está no `PATH`, e o **Demonstração (offline)**, se não está. Para escolhê-lo, clique em **Usar este provedor** no cartão dele.

### Configurar as fontes de fatos e o destino da publicação

As fontes respondem às perguntas de fato antes de elas chegarem a você, e o entrevistador do chat as consulta durante a conversa. O rastreador e a wiki recebem os requisitos publicados. A configuração vale para a instalação inteira, e não para um projeto.

1. Em **Configurações**, clique na aba **Fontes e publicação**.
	O topo mostra o fluxo: as fontes de fatos, o Estúdio e o destino da publicação.

	![Aba Fontes e publicação com o fluxo das fontes ao Estúdio e à publicação, e os conectores](img/64-config-fontes.png)

2. Em **Conectores**, ache o cartão do conector: Confluence, Jira, Azure Boards, Azure DevOps Wiki, Databricks ou Dados de demonstração.
3. Ligue **Habilitada**, abra **Configurar** e preencha os campos.
	O guia [Conectores externos](../conectores.md) descreve os campos e as permissões mínimas de cada serviço.
4. Clique em **Salvar**.
	Ligar, desligar e mudar os campos só valem depois de salvar. Um conector habilitado que serve como fonte entra na busca de fatos.
5. Clique em **Testar conexão**.
	O teste usa o que está salvo. O resultado aparece no cartão.
6. Em **Destino da publicação**, escolha o **Rastreador** e a **Wiki** entre os conectores habilitados. Clique em **Salvar o destino**.

	![Seção Destino da publicação com o rastreador e a wiki escolhidos e o botão Salvar o destino](img/65-config-publicacao.png)

7. Confira o efeito no próximo questionamento.
	Ao iniciar o questionamento e a cada rodada, o Estúdio procura nas fontes as perguntas de fato. As que têm resposta aparecem em **Fatos resolvidos pelas fontes**, na aba **Questionamento**, com a evidência. Elas não chegam a você. Para discordar de um fato, clique em **alterar** ao lado da evidência. No chat, o entrevistador consulta as fontes a cada fala, e a conversa mostra o que ele achou em **Fatos achados nas fontes**.

Na visão geral de cada projeto, o cartão **Fontes conectadas** lista as fontes que o entrevistador consulta. O link **Conectar fontes** leva à aba **Fontes e publicação**. Sem fonte conectada, o cartão diz que o entrevistador pergunta tudo a você.

![Cartão Fontes conectadas na visão geral do projeto, com a fonte Dados de demonstração e o link Conectar fontes](img/46-fontes-conectadas.png)

`ESTUDIO_FONTES`, `ESTUDIO_RASTREADOR` e `ESTUDIO_WIKI` vencem a escolha da tela. Com `ESTUDIO_RASTREADOR` ou `ESTUDIO_WIKI` definida, o campo do destino fica só para leitura. Com `ESTUDIO_FONTES` definida, a tela avisa que a variável vence os interruptores **Habilitada**.

Só o conector de demonstração e os serviços simulados dos testes foram verificados. Jira, Confluence e Databricks nunca rodaram contra um serviço real, e o Azure DevOps também só rodou contra transporte simulado. Confira cada conector no primeiro uso. A seção [O que não foi verificado contra serviço real](../conectores.md#o-que-não-foi-verificado-contra-serviço-real) diz o que conferir.

### Configurar o repositório Git

O repositório remoto recebe o repositório de cada projeto e a tag de cada conclusão. Qualquer pessoa logada configura.

1. Em **Configurações**, clique na aba **Repositório Git**.
	**Como está agora** mostra o provedor, se a credencial está configurada, como o envio acontece e o endereço de um projeto.

	![Aba Repositório Git com o provedor, o endereço com o marcador do projeto, a credencial e o envio automático](img/66-config-repositorio.png)

2. Em **Onde ficam os repositórios**, escolha o **Provedor**: Azure Repos, GitHub, GitLab ou Outro servidor (https). **Nenhum** deixa as entregas só neste servidor.
3. Em **Endereço dos repositórios**, escreva o endereço com `{projeto}` onde entra o id de cada projeto. Comece com `https://` e não ponha usuário nem senha no endereço.
	Exemplo para o Azure Repos: `https://dev.azure.com/minha-organizacao/meu-projeto/_git/{projeto}`.
4. Em **Credencial**, cole o token. Com uma credencial já salva, o campo se chama **Trocar a credencial**.
	No Azure Repos, use um token de acesso pessoal com a permissão Code: Read & write. O token fica cifrado e nunca aparece de novo. Ao trocar o provedor ou o servidor do endereço, o Estúdio descarta a credencial salva. Cole a credencial de novo.
5. No GitHub e em outro servidor, preencha **Usuário**. O GitHub exige o usuário dono do token.
6. Decida **Enviar automaticamente depois de concluir**. Desligado, a entrega fica só neste servidor até alguém clicar em **Enviar ao repositório remoto**.
7. Clique em **Salvar o repositório**.
8. Em **Testar o acesso**, escolha um **Projeto** e clique em **Testar**.

O Estúdio não cria o repositório no provedor. Crie um repositório vazio para cada projeto antes do primeiro envio, com o id do projeto no nome.

### Ler o custo do modelo de linguagem

Todo usuário logado vê o custo. Cada chamada ao modelo guarda os tokens e o custo na auditoria. As telas somam esses valores.

1. Para ver o custo de uma entrevista, abra a entrevista e clique na aba **Custo**.
	A tela mostra o total, **Para onde foram os tokens**, **Por tarefa** e **Por modelo**. Cada tarefa aparece pelo nome, como **Propor as verdades do projeto** ou **Conduzir a entrevista de fundação por chat**.

	![Custo da entrevista com o total, os tokens e o número de chamadas](img/67-custo-entrevista.png)

	![Custo da entrevista por tarefa](img/68-custo-tarefas.png)

2. Para ver o custo do projeto, clique em **Custo** no menu lateral do projeto.
	A tela soma todas as entrevistas e acrescenta **Por entrevista**.

	![Custo do projeto com a soma das entrevistas](img/69-custo-projeto.png)

3. Para ver o custo do mês em todos os projetos, abra o **Painel**. O indicador **Custo de LLM no mês** leva ao gráfico por dia e por projeto.
4. Para ver cada chamada, clique em **Ver as chamadas na auditoria**, no topo da tela de custo.
5. Confira o selo de origem ao lado do total:
	- **Informado pelo provedor**: é o valor cobrado.
	- **Estimativa pela tabela de preços**: o provedor não informou o custo, e o Estúdio calculou pela tabela de preços.
	- **Estimativa parcial: há chamadas sem preço**: alguma chamada não tem preço na tabela.

Para ver o custo também em reais, siga estes passos:

1. Em **Configurações**, clique na aba **Preços e câmbio**.
2. Em **Câmbio USD → BRL**, escreva o valor em **Reais por dólar** e clique em **Salvar a taxa**.
	`ESTUDIO_USD_BRL` vence a taxa salva na tela.
3. Para corrigir o preço de um modelo, edite a linha em **Tabela de preços** e clique em **Salvar**. **Voltar ao padrão** desfaz a edição. **Incluir o modelo** acrescenta um modelo novo.

	![Aba Preços e câmbio com a taxa e a tabela de preços](img/70-config-precos.png)

### Ler a auditoria e o histórico

Cada operação vira um evento num log encadeado por hash e um commit no repositório do projeto, com a pessoa como autora.

1. No menu lateral do projeto, clique em **Auditoria**.
	O selo de integridade diz "Cadeia íntegra" e o número de eventos conferidos, ou diz em que linha a cadeia quebra. O selo acusa uma linha editada. Ele não acusa as últimas linhas apagadas nem o arquivo reescrito por inteiro. Veja a [lacuna aberta](../ROADMAP.md#o-selo-de-integridade-da-auditoria-não-detecta-a-reescrita-do-arquivo).

	![Auditoria do projeto com o selo de integridade, os indicadores e a linha do tempo dos eventos](img/71-auditoria.png)

2. Para filtrar, preencha **Pessoa**, **Ação**, **Entrevista**, **Desde** ou **Até** e clique em **Filtrar**.
	A lista **Ação** agrupa as ações por família, como **Entrevista**, **Decisão**, **Verdade do projeto** e **Conversa por chat**. Para ver uma família inteira, escolha a linha "todas as ações" dela, como **Verdade do projeto: todas as ações**. Uma ação sem família conhecida cai em **Outros**.

	![Auditoria filtrada pela família Verdade do projeto, com o evento Verdade passou a valer](img/72-auditoria-filtro.png)

3. Para baixar os eventos filtrados, clique em **Exportar CSV**.
4. Para ver as respostas de uma entrevista como a auditoria guardou, abra a entrevista e clique na aba **Perguntas e respostas**.
	A aba mostra quem respondeu, quando e de onde veio cada resposta: **Resposta registrada**, **Resolvida pelas fontes**, **Resposta alterada** ou **Reaberta**.

	![Aba Perguntas e respostas: cada resposta como a auditoria guardou](img/73-perguntas-e-respostas.png)

5. Para ver o que mudou nos arquivos, clique em **Histórico** no menu lateral do projeto.
	A linha do tempo lista os commits por dia, com o autor e a operação.

	![Histórico Git do projeto: commits por dia, com autor e operação](img/74-historico.png)

6. Clique num commit para ver os arquivos criados, alterados e removidos. Em um arquivo alterado, clique em **Diferença**.

	![Um commit: arquivos criados, alterados e removidos](img/75-commit.png)

A aba **Auditoria global** de **Configurações** mostra os eventos fora dos projetos: entradas, saídas, logins recusados, mudanças de configuração e testes de conexão.

![Auditoria global com entradas, saídas e mudanças de configuração](img/76-auditoria-global.png)

### Ver o que depende de uma decisão

Use este guia para achar o que uma decisão altera, tira do escopo ou afeta, as perguntas em aberto que dependem dela e a decisão que a substituiu. A tela **Rede** só lê. Ela não grava, não chama o modelo de linguagem e não tem custo. O que cada forma, linha e filtro significa está em [Rede](#rede).

1. No menu lateral do projeto, clique em **Rede**.
	O desenho abre sem os itens que não têm ligação, e cada item mostra só o id.
2. Clique no id da decisão, no desenho.
	O desenho esmaece o que não se liga à decisão e mostra o título dela e o dos itens ligados. O cartão **Item escolhido** lista as ligações dela.

	![Decisão DEC-0001 escolhida na rede, ligada ao requisito RF-0001 por altera, com os outros itens esmaecidos e o cartão Item escolhido ao lado](img/114-rede-decisao.png)

3. Se você não acha a decisão no desenho, clique em **Ver na rede**, na linha dela na tabela **Itens e ligações**.
	Uma decisão sem nenhuma ligação não aparece no desenho aberto. O cartão dela diz "Nenhuma", e a rede não registra nada que dependa dela.
4. Leia as ligações no cartão **Item escolhido**.
	Cada ligação começa pelo que a decisão faz com o item:
	- **altera** `RF-0001`: a decisão mudou o requisito. A tela do requisito a lista em **Decisões ligadas**.
	- **tira do escopo** `RF-0003`: o requisito passou a rejeitado por causa da decisão.
	- **afeta** `RF-0002` ou `WFL-0001`: o requisito ou o diagrama consta nos itens afetados da decisão. A decisão não o mudou nem o tirou do escopo.
	- **condiciona** `PRG-0004`: a pergunta em aberto depende da pergunta que esta decisão respondeu.
	- **substitui** `DEC-0001`: a decisão tomou o lugar de outra. A outra ficou fora de vigor.
	- **substituída por** `DEC-0003`: outra decisão tomou o lugar desta. Esta ficou fora de vigor.
5. Para ver o que mais se liga a um requisito da lista, clique no requisito no desenho.
	O cartão mostra as outras decisões, as verdades, os diagramas e as perguntas em aberto ligados a ele. A escolha mostra só as ligações diretas.
6. Para voltar à visão geral, clique em **Limpar a escolha**.

### Usar o projeto com Claude Code e outros agentes

Cada projeto é um repositório Git em `data/workspaces/<projeto>/`. A variável `ESTUDIO_DADOS` muda a pasta `data/`. O repositório traz dois arquivos para agentes:

- `AGENTS.md`: explica como ler o repositório, lista as convenções para agentes e indexa entrevistas, requisitos, diagramas, perguntas abertas, lacunas técnicas, perguntas suspensas e decisões. A seção **Pronto para desenvolvimento** diz que o insumo de desenvolvimento são só as entrevistas concluídas, lidas na tag da conclusão. A tabela de diagramas tem a coluna **Situação**, que diz se cada diagrama é `definitivo`, com a tag da conclusão, ou `não é insumo`. O arquivo também diz que só a verdade com status vigente vale, e lista as skills do projeto, para o agente ler a do assunto antes de construir. O Estúdio regenera o arquivo em todo commit. Não edite o arquivo à mão.
- `CLAUDE.md`: contém só a linha `@AGENTS.md`. O Claude Code importa o `AGENTS.md` por essa linha.

1. Para ler o `AGENTS.md` na tela, clique em **Histórico** e abra um commit. Abra **Todos os arquivos nesta revisão** e clique em `AGENTS.md`.

	![AGENTS.md do projeto na tela, com a seção Pronto para desenvolvimento](img/77-agents-md.png)

2. Para ver o desfecho concluído, abra `entrevistas/<ENT>/desfecho.md`. Para ver o registro da conclusão, abra `entrevistas/<ENT>/aceite.yaml`, que mantém o nome `aceite`. O registro traz a tag, quem concluiu e quando, o sha256 do desfecho, os requisitos aprovados, os diagramas definitivos e o hash do evento da conclusão na auditoria. Para ver as verdades do projeto, abra `verdades/VRD-NNNN.md`. Uma verdade trocada fica no repositório, com o status "substituída: não vale mais". Para ver uma skill do projeto, abra `skills/<id>/SKILL.md`.

	![desfecho.md da entrevista: o desfecho concluído](img/78-desfecho-md.png)

	![aceite.yaml da entrevista: a tag, quem concluiu (campo `aceito_por`), o sha256 do desfecho e os requisitos aprovados](img/79-aceite-yaml.png)

3. Num terminal, na pasta em que o Estúdio roda, entre no repositório do projeto e rode `claude`. Troque `capital-de-giro-pj` pelo id do seu projeto:

	```
	cd data/workspaces/capital-de-giro-pj
	claude
	```

	Para trabalhar só com o que foi concluído, abra uma cópia na tag da conclusão, como `git worktree add ../aceite-ENT-0001 aceite/ENT-0001`.

4. Antes da próxima operação na interface, faça commit do que o agente mudou no repositório do projeto.
	Cada operação na interface roda `git add -A` e leva junto o que estiver sem commit, com a pessoa logada como autora. Se a operação falhar, o Estúdio roda `git reset --hard HEAD` e `git clean -fd`, e as mudanças sem commit se perdem.
5. Não faça commit enquanto uma tarefa de respostas, de alteração, de conclusão ou de publicação roda no projeto.
	Essas tarefas conferem o último commit antes de gravar. Se ele mudou, a tarefa falha com "O projeto mudou durante a tarefa" e não grava nada. Rode a operação de novo.

Para ver o histórico de um artefato, rode `git log --follow -- requisitos/RF-0001.md` dentro do repositório do projeto.

### Levar as lacunas técnicas ao time técnico

Use este guia quando a aba **Questionamento** mostrar o cartão **Lacunas técnicas**. Uma lacuna técnica é uma pergunta que só o time técnico responde, como a origem de um dado, a integração com um sistema, o lugar onde ficam os arquivos, o mecanismo de segurança ou a stack. No MVP, o time técnico trabalha fora do Estúdio.

1. Abra a aba **Questionamento** da entrevista e leia o cartão **Lacunas técnicas**.
	O cartão fica acima do cartão **Concluir a entrevista**, como na imagem [27](img/27-conclusao-pendente.png). Cada lacuna traz o id, o título e a **Proposta do modelo**. O id abre a pergunta na árvore de decisão, com o contexto e os itens que ela afeta.
2. Para reunir as lacunas de todas as entrevistas do projeto, abra o `AGENTS.md` e vá à seção **Lacunas técnicas**. O guia [Usar o projeto com Claude Code e outros agentes](#usar-o-projeto-com-claude-code-e-outros-agentes) mostra como abrir o arquivo.
	A tabela traz **Id**, **Entrevista**, **Título**, **Recomendação** e **Afeta**. O id é um link para `perguntas/<id>.yaml`, que guarda o corpo da pergunta e o segmento da entrevista que revela a lacuna.
3. Entregue ao time técnico o `AGENTS.md` e os arquivos `perguntas/<id>.yaml` das lacunas.
	O time os leva para o próprio ciclo de desenvolvimento com um modelo de linguagem.
4. Diga ao time que a **Recomendação** é a proposta do modelo, ainda não decidida. O time técnico decide.

O Estúdio não recebe a resposta do time técnico. A lacuna continua aberta no cartão e no `AGENTS.md`. Ela não aparece em nenhuma rodada, não conta no **Andamento das perguntas** e não bloqueia a conclusão.

## Referência

### Acesso e identidade

O Estúdio não tem papéis. Quem entra faz tudo: cria projetos, conduz entrevistas, responde, conclui, publica, descarta conversas, cadastra verdades e termos, muda as **Configurações** e lê a **Auditoria global**. O nome da pessoa identifica as respostas no histórico e na auditoria e aparece como autor de cada commit. O Estúdio também não tem papel técnico: no MVP, o time técnico trabalha fora dele, como descreve o guia [Levar as lacunas técnicas ao time técnico](#levar-as-lacunas-técnicas-ao-time-técnico).

Estas regras valem para todos:

| Ação | Quem pode |
| --- | --- |
| Criar projeto | Qualquer pessoa logada, com o provedor do modelo de linguagem escolhido. Sem a escolha, o Estúdio recusa a criação com o erro 409 "Conecte o modelo de linguagem primeiro". O guia [Configurar o modelo de linguagem](#configurar-o-modelo-de-linguagem) mostra como escolher. |
| Concluir a entrevista, adotar as verdades e adotar uma skill do projeto | Qualquer pessoa logada, inclusive quem conduziu a entrevista. |
| Aprovar um requisito | Ninguém diretamente. Só a conclusão da entrevista dona aprova, e a tela do requisito oferece só **Rejeitar**. |
| Cancelar uma tarefa em segundo plano e ver o resultado dela | Só quem a iniciou. Outra pessoa logada vê o tipo, o título, o estado, as etapas e o projeto. |
| Ver o resultado do teste de conexão do modelo de linguagem | Só quem o iniciou. |

No modo de desenvolvimento, os usuários vêm de `ESTUDIO_USUARIOS_DEV`, no formato `login[=Nome],...`. Vazia, a variável deixa entrar só a conta que está logada no computador. Veja [Usuários de desenvolvimento](../../README.md#usuários-de-desenvolvimento). No login pelo Microsoft Entra ID, entra quem tem um dos grupos ou app roles de `ESTUDIO_ENTRA_ACESSO`, e quem tem a conta corporativa mas não tem o acesso recebe a página 403. Veja [Dar acesso ao Estúdio](../entra-id.md#dar-acesso-ao-estúdio).

### Estados da entrevista

A máquina `ENTREVISTA`, em `src/estudio/domain/states.py`, define as transições. O valor entre parênteses é o que fica em `entrevista.yaml`. Qualquer pessoa logada dispara qualquer transição.

| Situação | Ação na tela | Vai para |
| --- | --- | --- |
| Criada (`criada`) | **Carregar e redigir** | Transcrições carregadas |
| Criada (`criada`) | **Começar a conversa** | Em conversa |
| Em conversa (`em_entrevista`) | **Concordo: encerrar e analisar** (na fundação, **Concordo: encerrar e propor as verdades**) | Analisada |
| Em conversa (`em_entrevista`) | **Descartar a conversa**, ou o prazo sem atividade | Criada |
| Transcrições carregadas (`transcricoes_carregadas`) | **Carregar e redigir** | Transcrições carregadas |
| Transcrições carregadas (`transcricoes_carregadas`) | **Analisar transcrições** | Analisada |
| Analisada (`analisada`) | **Carregar e redigir** | Transcrições carregadas |
| Analisada (`analisada`) | **Iniciar questionamento** | Em questionamento |
| Em questionamento (`em_questionamento`) | **Concluir entrevista** | Concluída |
| Em questionamento (`em_questionamento`) | **Confirmar alteração** | Em questionamento |
| Concluída (`aceita`) | **Publicar N requisito(s)** ou **Enviar ao repositório remoto** | Concluída |
| Concluída (`aceita`) | **Começar o ciclo** | Concluída, com o ciclo novo em Em conversa |
| Concluída (`aceita`) | **Confirmar alteração** | Em questionamento |
| Concluída (`aceita`) | Uma decisão de outra entrevista, ou uma verdade trocada, revisa um requisito aprovado desta | Em questionamento |

Regras que valem junto com a tabela:

- **Concluir entrevista** só libera sem pendências: pergunta aberta ou suspensa, conflito entre requisitos ou requisito funcional sem critério de aceite. A lacuna técnica aberta não bloqueia.
- Não há confirmação em separado, devolução nem reabertura. Para voltar a perguntar depois de concluir, altere uma resposta ou abra um novo ciclo.
- Uma transcrição carregada depois da análise pede uma nova análise. A nova análise substitui os requisitos em **Rascunho** que vieram só desta entrevista e descarta as perguntas abertas.
- A entrevista concluída não aceita transcrição nova. Para mudar o que foi concluído, abra um novo ciclo ou altere uma resposta.
- Durante a conversa e depois da análise, a entrevista por chat não aceita transcrição carregada. Depois do descarte ou da expiração da conversa, ela volta a **Criada** e aceita.
- O estado antigo `publicada` é lido como `aceita`, e `entendimento_confirmado`, como `em_questionamento`.
- O estado `aceita` aparece na tela como **Concluída**. O nome antigo ficou no arquivo, na rota `/aceitar` e na tag.

### Estados da entrevista de fundação

A máquina `FUNDACAO`, em `src/estudio/domain/states.py`, controla a entrevista de fundação. Ela usa os mesmos nomes de situação da entrevista de negócio, mas tem outras transições. A fundação não tem questionamento nem publicação, e ela é opcional: você também pode cadastrar as verdades direto na página do projeto, sem passar por esta máquina.

| Situação | Ação na tela | Vai para |
| --- | --- | --- |
| Criada (`criada`) | **Carregar e redigir** | Transcrições carregadas |
| Criada (`criada`) | **Começar a conversa** | Em conversa |
| Em conversa (`em_entrevista`) | **Propor as verdades**, com a conversa encerrada | Analisada |
| Em conversa (`em_entrevista`) | **Descartar a conversa**, ou o prazo sem atividade | Criada |
| Transcrições carregadas (`transcricoes_carregadas`) | **Carregar e redigir** | Transcrições carregadas |
| Transcrições carregadas (`transcricoes_carregadas`) | **Propor as verdades** | Analisada |
| Analisada (`analisada`) | **Carregar e redigir** | Transcrições carregadas |
| Analisada (`analisada`) | **Propor as verdades** | Analisada |
| Analisada (`analisada`) | **Adotar as verdades** | Concluída |
| Concluída (`aceita`) | **Começar o ciclo** | Concluída, com o ciclo novo em Em conversa |

Regras que valem junto com a tabela:

- Na situação **Analisada**, a entrevista tem uma proposta de verdades que ainda não vale. Propor de novo substitui a proposta.
- A entrevista de fundação concluída não aceita transcrição nova. Para mudar uma verdade, use **Mudar** no cartão **Verdades do projeto** ou abra um novo ciclo.
- **Adotar as verdades** não chama o modelo e acontece na hora. O guia [Definir as verdades do projeto](#definir-as-verdades-do-projeto) descreve o passo a passo.
- A entrevista de skill do projeto segue a mesma tabela, na máquina `SKILL`, com **Propor a skill** e **Adotar a skill** no lugar das ações das verdades. O guia [Criar uma skill do projeto](#criar-uma-skill-do-projeto) descreve o passo a passo.

### Estados da conversa

A máquina `CONVERSA`, em `src/estudio/domain/states.py`, controla a entrevista por chat. A tela mostra a situação da conversa ao lado do título **Conversa com o entrevistador**.

| Situação | Valor | O que quer dizer |
| --- | --- | --- |
| Enquadrando | `enquadrando` | O entrevistador propôs título, área, produto, segmento e os temas da necessidade. Você confere e confirma. |
| Em entrevista | `elicitando` | Você responde às perguntas do entrevistador. |
| Encerrada | `suficiente` | Você concordou em encerrar. A análise roda sobre as suas falas, com as perguntas do entrevistador como contexto. Na fundação, a conversa encerrada leva à proposta das verdades, e na entrevista de skill, à proposta da skill. |

### Estados do requisito

A máquina `REQUISITO`, em `src/estudio/domain/states.py`, define as transições. O botão **Rejeitar** aparece em **Ações**, na tela do requisito, enquanto ele está em rascunho.

| Situação | Ação | Vai para |
| --- | --- | --- |
| Rascunho (`rascunho`) | **Rejeitar**, na tela do requisito | Rejeitado |
| Rascunho (`rascunho`) | Uma resposta registrada tira o requisito do escopo | Rejeitado |
| Rascunho (`rascunho`) | **Concluir entrevista**, na tela de conclusão da entrevista dona | Aprovado |
| Aprovado (`aprovado`) | Uma decisão nova altera o requisito, por alteração de resposta ou por um ciclo | Rascunho |
| Aprovado (`aprovado`) | Uma resposta registrada tira o requisito do escopo | Rejeitado, depois de passar por Rascunho |
| Aprovado (`aprovado`) | Uma verdade do projeto que o requisito cita é trocada ou encerrada | Rascunho |
| Rejeitado (`rejeitado`) | Uma resposta alterada substitui a decisão que tirou o requisito do escopo por outra que não o tira | Rascunho |
| Rejeitado (`rejeitado`) | Nenhuma ação na tela | Fica em Rejeitado |

Regras que valem junto com a tabela:

- O requisito só chega a **Aprovado** pela conclusão da entrevista dona. A tela do requisito não tem esse botão.
- Você pode rejeitar um requisito em rascunho em qualquer situação da entrevista. A conclusão não trava a rejeição.
- Uma resposta tira um requisito do escopo quando o modelo, ao incorporar a resposta, marca o requisito como revogado. O arquivo da decisão lista os requisitos que ela tirou do escopo em **Requisitos revogados**. Só alterar essa resposta, de modo que a decisão nova não revogue o requisito, o devolve a **Rascunho**.
- Publicar não muda a situação do requisito. Os links ficam em **Publicações**.
- Os estados antigos `em_revisao` e `validado` são lidos como `rascunho`, e `publicado` como `aprovado`.

### Estados da pergunta

| Situação | Valor | O que quer dizer |
| --- | --- | --- |
| Aberta | `aberta` | Espera resposta. Entra na rodada quando as perguntas de que depende têm resposta. A pergunta de natureza **Técnica** nunca entra na rodada. |
| Respondida | `respondida` | Tem resposta vigente de uma pessoa. A resposta gerou uma decisão `DEC-NNNN`. |
| Resolvida por fonte | `resolvida_por_fonte` | Uma fonte de conhecimento respondeu, com evidência. Não gera decisão. O autor da resposta é `sistema`. |
| Suspensa | `suspensa` | Tem resposta, mas uma pergunta de que ela depende foi reaberta. Quando o pré-requisito tem resposta de novo, o modelo decide se a resposta volta a valer ou se a pergunta reabre. |
| Descartada | `descartada` | Uma nova análise descartou a pergunta aberta. Não aparece na árvore. |

Cada pergunta tem uma natureza:

- **Fato**: o Estúdio procura a resposta nas fontes antes de perguntar a você. Sem resposta nas fontes, a pergunta vira decisão, marcada com "fato não encontrado nas fontes". Quando a fonte respondeu e contradiz um requisito que a pergunta afeta, a pergunta também vira decisão, marcada com "a fonte e o requisito não valem juntos", com os dois lados.
- **Decisão**: só uma pessoa responde. As perguntas "RNF sugerido pelo modelo" e as do confronto das regras são decisões.
- **Técnica**: só o time técnico responde. A pergunta vira uma lacuna técnica e nunca chega a você. Ela não conta no **Andamento das perguntas**, não bloqueia a conclusão e não trava a pergunta que dependa dela. O Estúdio não registra a resposta, então a lacuna fica **Aberta**. O selo **Técnica** aparece no painel da pergunta, na árvore de decisão.

### Estados da tarefa

A análise, a proposta das verdades, a proposta de uma skill do projeto, o início do questionamento, o registro de respostas, a avaliação e a confirmação de uma alteração, a conclusão, a publicação e o envio ao remoto rodam em segundo plano. Cada uma abre a página da tarefa, em `/tarefas/<id>`. A adoção das verdades, a adoção de uma skill do projeto e o cadastro de verdades e de termos do glossário acontecem na própria requisição e não abrem página de tarefa. As falas do chat também não abrem: a tela da conversa espera a resposta do entrevistador.

| Situação da tarefa | O que quer dizer |
| --- | --- |
| Na fila | Espera um trabalhador livre. |
| Em andamento | Roda uma etapa. |
| Concluída | Terminou. A página mostra o resultado e **Ver o resultado**. |
| Falhou | Parou com erro. O repositório do projeto não muda. A página mostra o título e o detalhe da falha. |
| Cancelada | Parou a pedido. O repositório do projeto não muda. As chamadas ao modelo feitas até ali ficam no custo. |

Cada etapa aparece como **A fazer**, **Em andamento**, **Feita**, **Falhou** ou **Não foi preciso**.

Regras que valem junto com a tabela:

- Um projeto roda uma tarefa por vez. Enquanto ela roda, o Estúdio recusa outra tarefa e as outras gravações no mesmo projeto. A mensagem diz qual tarefa roda, quem a iniciou e a que horas. A conversa por chat é a exceção: as falas, o pedido de diagrama e **Pedir a resposta de novo** seguem durante a tarefa.
- **Cancelar** vale na próxima etapa. A publicação, o envio ao repositório remoto e o teste de conexão do modelo não têm **Cancelar**.
- Um reinício do servidor marca como **Falhou** a tarefa que estava rodando, com o título "Tarefa interrompida". Rode a operação de novo.
- O selo no topo das telas mostra as suas tarefas em andamento, e um aviso diz quando uma termina. Se você volta ao Estúdio depois de várias tarefas terminarem, vê um aviso só, o da tarefa mais recente. Ele termina com a contagem das outras: com três tarefas terminadas, "Mais 2 tarefas terminaram."; com duas, "Mais 1 tarefa terminou." O aviso conta as tarefas que terminaram nos últimos 15 minutos.

### Ids dos artefatos

| Prefixo | Artefato | Arquivo no repositório do projeto |
| --- | --- | --- |
| `ENT-` | Entrevista | `entrevistas/<ENT>/entrevista.yaml`, com o desfecho em `desfecho.md` e a conclusão em `aceite.yaml` |
| `TRN-` | Transcrição redigida, carregada ou vinda do chat | `entrevistas/<ENT>/<TRN>.md` |
| `RF-` | Requisito funcional | `requisitos/<id>.md` |
| `RNF-` | Requisito não funcional | `requisitos/<id>.md` |
| `RN-` | Regra de negócio | `requisitos/<id>.md` |
| `PRC-` | Processo em BPMN | `processos/PRC-NNNN.json`, `.bpmn` e `.md` |
| `SEQ-` | Diagrama de sequência | `sequencias/SEQ-NNNN.json`, `.mmd` e `.md` |
| `WFL-` | Workflow de estados | `workflows/WFL-NNNN.json`, `.mmd` e `.md` |
| `JOR-` | Jornada do cliente | `jornadas/JOR-NNNN.json`, `.mmd` e `.md` |
| `PRG-` | Pergunta do questionamento | `perguntas/PRG-NNNN.yaml` |
| `DEC-` | Decisão no formato ADR | `decisoes/DEC-NNNN.md` |
| `VRD-` | Verdade do projeto | `verdades/VRD-NNNN.md`, com a proposta em `entrevistas/<ENT>/verdades.yaml` |

Um trecho de transcrição tem o endereço `<TRN>-<número>`, como `#TRN-0001-12`. As fontes dos requisitos apontam para esse endereço. A tag de uma conclusão é `aceite/<ENT>`, e a partir da segunda conclusão da mesma entrevista, `aceite/<ENT>-<n>`.

### Termos

| Termo | Significado |
| --- | --- |
| Rodada | As perguntas abertas para você cujas dependências já têm resposta, numeradas. A rodada seguinte abre quando nenhuma pergunta da rodada atual está aberta. |
| Fronteira vazia | Nenhuma pergunta aberta nem suspensa para você. O cartão **Concluir a entrevista** passa a listar só as outras pendências, se houver. A lacuna técnica não conta. |
| Lacuna técnica | Uma pergunta que só o time técnico responde, como a origem de um dado, a integração, o lugar dos arquivos, o mecanismo de segurança ou a stack. Aparece no cartão **Lacunas técnicas** e na seção de mesmo nome do `AGENTS.md`. Não vai a você e não bloqueia a conclusão. |
| Confronto das regras | A comparação que o modelo faz, antes da conclusão, entre as regras da entrevista e as verdades e os requisitos aprovados do projeto. Ele procura duas regras que mandam fazer coisas diferentes no mesmo caso e o caso que nenhuma regra responde. Cada achado vira uma pergunta, com a marca "regras que não valem juntas" ou "caso sem resposta". O caso que as regras já respondem vira critério de aceite num requisito em **Rascunho**. O confronto faz uma passada completa e mais uma só sobre o que mudou, e alterar uma resposta ou concluir libera mais uma. Ele descarta o achado cuja citação não está no texto. Ele não acha a regra que ninguém disse nem escreveu, e pode deixar passar um caso. |
| Não sei | A última opção das perguntas do confronto das regras e das perguntas em que a fonte contradiz um requisito: "Não sei: registrar como ponto em aberto." Ela registra uma decisão em aberto, não muda nenhum requisito e não bloqueia a conclusão. A decisão aparece em **Decisões vigentes**, no desfecho. Em outras perguntas, "não sei" é uma resposta em texto livre. |
| Recomendação | A resposta que o modelo sugere para a pergunta. **Aceitar a recomendação** registra a recomendação como decisão. |
| Base da recomendação | O que sustenta uma recomendação do chat: um fato achado nas fontes, uma verdade do projeto ou um requisito vigente. Sem base, a recomendação é palpite do modelo. |
| O que o entrevistador já sabe | O cartão da conversa com as verdades, os termos do glossário, as skills e os fatos achados nas fontes que o entrevistador recebe a cada fala. |
| Decisão | O registro, no formato ADR, de uma resposta de pessoa a uma pergunta. Uma resposta alterada gera uma decisão nova, e a anterior fica marcada como substituída. |
| Desfecho | O texto com o que a entrevista decidiu e os requisitos dela. Você o lê e, ao concluir, concorda com ele. |
| Conclusão | O fechamento da entrevista: você concorda com o desfecho, e o Estúdio aprova os requisitos, gera os diagramas definitivos e marca a tag `aceite/<ENT>`. O arquivo `aceite.yaml`, a rota `/aceitar` e a tag mantêm o nome antigo. Na tela, a entrevista fica **Concluída**. |
| Diagramas definitivos | Os diagramas que a conclusão gera a partir do desfecho. Substituem os da conclusão anterior da mesma entrevista. |
| Entrevista dona | A entrevista de onde vêm as fontes de um requisito ou, sem fonte, as decisões dele. A conclusão e a publicação valem só para os requisitos de que a entrevista é dona. |
| Ciclo | Uma entrevista por chat, ou uma conversa de fundação, ligada a uma concluída, para mudar ou completar o que foi concluído. |
| Entrevista de fundação | A entrevista que levanta as verdades do projeto. Segue um roteiro de 9 temas e termina em uma proposta de verdades, não em requisitos. O projeto tem uma, e os ciclos dela mudam as verdades. |
| Verdade do projeto | Uma regra ou um mandato que vale para o projeto inteiro, como uma alçada ou uma norma. Nasce do cadastro na página do projeto ou da adoção de uma entrevista de fundação, e tem id `VRD-NNNN`. A que vem da fundação cita o trecho da transcrição que a sustenta. Enquanto vigente, toda análise de negócio e todo entrevistador do projeto a recebem. |
| Skill do projeto | Uma skill de conhecimento que você cria por entrevista e que só as entrevistas do mesmo projeto podem escolher. Nasce da adoção da proposta da entrevista dela, tem versão e fica em `skills/<id>/SKILL.md`, no repositório do projeto. |
| Skill | Um conjunto de instruções do entrevistador. As do aplicativo ficam em `src/estudio/skills/`. O **perfil** dá a persona, as normas e o checklist de temas. A skill de **conhecimento** dá o vocabulário de um negócio. O método de condução e os roteiros de fundação e de skill do projeto também são skills, e a pessoa não os escolhe. |
| Grilling | O método de condução do chat, da fundação e do questionamento. Ele manda perguntar em rodadas pela fronteira da árvore de decisões, com uma recomendação em cada pergunta, até a fronteira ficar vazia. Ele também manda não aceitar o vago, procurar a contradição e separar fatos de decisões. |
| Rodada do chat | As até 3 perguntas numeradas que o entrevistador faz de uma vez no chat, cada uma com a **Recomendação** dele. Não confunda com a **Rodada** do questionamento. |
| RNF sugerido | Um requisito não funcional que o modelo propõe e você decide se adota. |
| Tema do negócio | Um item que o entrevistador cobre antes de propor encerrar: os temas próprios da necessidade, que o enquadramento propõe, e o checklist das skills da entrevista, como quem decide cada aprovação. A situação do tema é **falta**, **respondido**, **não sabe** ou **não se aplica**. Só o entrevistador marca **não se aplica**. |
| Rascunho da resposta | O que a pessoa marcou ou escreveu numa pergunta sem registrar. Não confunda com a situação **Rascunho** do requisito. |
| Repositório do projeto | O repositório Git de cada projeto, em `data/workspaces/<projeto>/`. Cada operação na interface grava um commit nele. |
| Selo do LLM | O selo no pé do menu lateral com o provedor em execução, como "Claude Code · pago" ou **Demonstração offline**. |

### Diagramas

A tela **Diagramas** agrupa os diagramas do projeto por tipo: processo, sequência, workflow e jornada. Os diagramas da análise são de trabalho. A conclusão gera os diagramas definitivos, que a seção **Pronto para desenvolvimento** lista.

![Diagramas do projeto agrupados por tipo](img/80-diagramas.png)

A tela de um diagrama tem o visor com **Aproximar**, **Afastar** e **Ajustar à tela**, **Baixar fonte**, a **Explicação numerada** e o **Histórico do modelo**. O processo é desenhado em BPMN, e os outros tipos em Mermaid.

![Diagrama de processo em BPMN no visor, com os passos numerados](img/81-diagrama-bpmn.png)

![Diagrama de sequência no visor](img/82-diagrama-sequencia.png)

### Rede

A tela **Rede**, no menu lateral do projeto, mostra como os requisitos, as decisões, as verdades, os diagramas e as perguntas em aberto do projeto se ligam. Cada ligação vem de uma relação que o Estúdio já guarda. Entrevistas, transcrições, o glossário e as skills não entram na rede. A tela só lê. Ela não grava no repositório, não chama o modelo de linguagem e não tem custo. Para achar o que depende de uma decisão, siga o guia [Ver o que depende de uma decisão](#ver-o-que-depende-de-uma-decisão).

![Rede do projeto com os filtros, o desenho dos itens ligados e o cartão Item escolhido sem escolha](img/113-rede.png)

A tela tem três partes:

- O desenho tem um item para cada requisito, decisão, verdade, diagrama e pergunta em aberto, e uma linha para cada ligação. Na visão geral, cada item mostra só o id. Passe o mouse sobre um item para ler o id e o título em tamanho maior.
- O cartão **Item escolhido** mostra o título, o tipo, a situação e as ligações do item que você escolhe.
- A tabela **Itens e ligações** traz os mesmos itens e ligações do desenho, um item por linha. Ela funciona sem JavaScript. Sem JavaScript, o desenho, os filtros, o cartão e os botões **Ver na rede** não aparecem.

A forma de cada item diz o tipo dele:

| Tipo | Forma |
| --- | --- |
| Requisito | Retângulo de cantos arredondados |
| Decisão | Círculo |
| Verdade | Losango |
| Diagrama | Hexágono |
| Pergunta em aberto | Triângulo |

Cada tipo também tem uma cor, a mesma da marca ao lado do filtro. Um item fora de vigor tem o preenchimento esmaecido e a borda tracejada. Estão fora de vigor o requisito rejeitado, a decisão substituída e a verdade trocada ou encerrada. O diagrama e a pergunta em aberto nunca estão fora de vigor.

Só entram as perguntas com situação **Aberta** ou **Suspensa**. A lacuna técnica entra com a situação **Aberta, lacuna técnica** ou **Suspensa, lacuna técnica**. O diagrama entra com a situação **Atual**.

A pergunta respondida não entra na rede. Ela aparece pela decisão dela: quem dependia da pergunta liga-se à decisão. Se a pergunta respondida não gerou decisão, a ligação some.

A seta de uma linha vai do item que age para o item que sofre o efeito. A exceção é **depende de**: a seta vai da pergunta para o item de que ela depende. As linhas do item escolhido mostram o nome da ligação, sempre lido da origem. O cartão lê a ligação pelos dois lados:

| Lida na origem | Lida no destino | Origem → destino | Linha |
| --- | --- | --- | --- |
| **altera** | **alterado por** | Decisão → requisito | Contínua, com seta |
| **tira do escopo** | **tirado do escopo por** | Decisão → requisito | Contínua, com seta |
| **afeta** | **afetado por** | Decisão → requisito ou diagrama | Contínua, com seta |
| **sustenta** | **apoia-se em** | Verdade → requisito | Contínua, com seta |
| **substitui** | **substituída por** | Decisão nova → decisão anterior, ou verdade nova → verdade anterior | Pontilhada, com seta |
| **possível conflito com** | **possível conflito com** | Requisito e requisito, sem direção | Tracejada, vermelha, sem seta |
| **representa** | **representado em** | Diagrama → requisito | Contínua, com seta |
| **deixa em aberto** | **em aberto por** | Pergunta em aberto → requisito ou diagrama | Contínua, com seta |
| **depende de** | **condiciona** | Pergunta em aberto → outra pergunta em aberto ou decisão | Contínua, com seta |
| **questiona** | **questionada por** | Pergunta em aberto → verdade | Contínua, com seta |

Quando a mesma decisão tem mais de uma ligação com o mesmo requisito, a rede mostra só a mais forte, nesta ordem: **tira do escopo**, **altera** e **afeta**. Um possível conflito anotado nos dois requisitos vira uma linha só. A rede descarta a ligação para um item que ela não tem, como um requisito em rascunho ou um diagrama que a reanálise removeu.

Os filtros ficam acima do desenho. Cada um mostra, ao lado do nome, quantos itens do projeto ele cobre:

- **Requisitos**, **Decisões**, **Verdades**, **Diagramas** e **Perguntas em aberto** mostram ou escondem os itens de um tipo.
- **Fora de vigor** mostra ou esconde os itens fora de vigor.
- **Sem ligação** mostra ou esconde os itens sem nenhuma ligação. Ele abre desmarcado, para o desenho abrir só com o que tem ligação. Num projeto sem nenhuma ligação, ele abre marcado.

Um item aparece só quando todos os filtros que valem para ele estão marcados. Um requisito rejeitado e sem ligação, por exemplo, só aparece com **Requisitos**, **Fora de vigor** e **Sem ligação** marcados. Mudar **Sem ligação** arruma o desenho de novo. Os outros filtros não mexem nas posições. Se um filtro esconde o item escolhido, a escolha se desfaz.

Para escolher um item, clique nele no desenho ou clique em **Ver na rede**, na linha dele na tabela. O desenho esmaece os itens que não se ligam ao escolhido, engrossa a borda dele e mostra o título dele e o dos itens ligados. O desenho corta um título longo, e o cartão e a tabela trazem o título inteiro. A escolha mostra só as ligações diretas. **Ver na rede** também marca os filtros que escondem o item, ajusta a vista ao item e aos itens ligados e rola a página até o desenho. **Limpar a escolha**, ou um clique num ponto vazio do desenho, desfaz a escolha. A escolha e os filtros ficam no endereço da página, como em `/rede?no=DEC-0001`: copie o endereço para mostrar a mesma rede a outra pessoa.

**Aproximar**, **Afastar** e **Ajustar à tela** mudam o zoom. **Ajustar à tela** enquadra os itens visíveis. As cores seguem o tema do menu **Exibir** e mudam sem recarregar a página.

Na tabela, o id de um requisito abre a tela do requisito, e o id de uma decisão abre a tela da decisão. O id de uma verdade vigente leva à seção **Verdades do projeto**, na visão geral do projeto. Uma verdade fora de vigor não tem tela, e o id dela não é um link. Num projeto sem requisito, decisão nem verdade, a tela mostra **Nada para ligar ainda** e o botão **Voltar ao projeto**.

### Decisões e glossário

A tela de uma decisão mostra **Decisão**, **Contexto**, **Alternativas consideradas**, **Consequências**, os requisitos alterados e **Dados**. Uma decisão substituída aponta para a que a substituiu. **Glossário e decisões**, no menu lateral do projeto, lista os termos e as decisões.

![Decisão no formato ADR, com a pergunta de origem e os requisitos afetados](img/83-decisao.png)

### Glossário de telas

As rotas usam `<projeto>` para o id do projeto e `<ENT>` para o id da entrevista. As abas da entrevista são **Visão geral**, **Conversa**, **Questionamento**, **Árvore de decisão**, **Perguntas e respostas**, **Custo** e **Publicação**. A entrevista de fundação e a de skill mostram só **Visão geral**, **Conversa** e **Custo**, porque não têm questionamento nem publicação. A régua de etapas delas tem 4 etapas: **Criada**, **Transcrições carregadas**, **Analisada** e **Concluída**.

| Tela | Rota | O que mostra | Imagens |
| --- | --- | --- | --- |
| Entrar | `/entrar` | Os usuários de desenvolvimento, sem senha e sem papéis. No login pelo Entra ID, leva à Microsoft. | [01](img/01-entrar.png) |
| Painel | `/projetos` | O cartão **Conecte o modelo de linguagem**, enquanto ninguém escolhe o provedor. Indicadores de todos os projetos, **Continuar de onde parou**, entrevistas por etapa, requisitos por situação, custo do mês, cartões dos projetos e **Novo projeto**. O formulário **Novo projeto** só aparece depois da escolha do provedor. | [02](img/02-painel.png), [22](img/22-continuar.png), [112](img/112-conectar-modelo.png) |
| Visão geral do projeto | `/projetos/<projeto>` | Indicadores, **Verdades do projeto**, com o cadastro de verdades e a fundação opcional, **Skills do projeto**, **Fontes conectadas**, entrevistas, conversas em andamento, **Entrevistar por chat**, **Nova entrevista**, requisitos, diagramas, **Glossário**, com o cadastro de termos, decisões e histórico recente. | [04](img/04-projeto-criado.png), [43](img/43-cadastrar-verdade.png), [44](img/44-mudar-verdade.png), [45](img/45-cadastrar-termo.png), [46](img/46-fontes-conectadas.png), [47](img/47-nova-conversa.png), [96](img/96-nova-fundacao.png), [101](img/101-nova-skill.png), [106](img/106-projeto-verdades-e-skill.png), [107](img/107-escolher-skills.png), [109](img/109-projeto-tui.png) |
| Entrevista, aba **Visão geral** | `/projetos/<projeto>/entrevistas/<ENT>` | Ciclo da entrevista, **Próximos passos**, entrevistados, envio de transcrições, **Skills do entrevistador**, **Abrir novo ciclo**, **Relatório da análise** e **Transcrições redigidas**. Na entrevista de fundação, **Verdades propostas** ou **Verdades adotadas** ocupam o lugar do **Relatório da análise**. Na de skill do projeto, **Skill proposta** ou **Skill adotada**. | [06](img/06-entrevista-criada.png), [08](img/08-transcricao-carregada.png), [12](img/12-relatorio.png), [36](img/36-entrevista-concluida.png), [56](img/56-novo-ciclo.png), [98](img/98-verdades-propostas.png), [99](img/99-verdades-adotar.png), [100](img/100-verdades-adotadas.png), [103](img/103-skill-proposta.png), [104](img/104-skill-adotar.png), [105](img/105-skill-adotada.png) |
| Conversa | `/projetos/<projeto>/entrevistas/<ENT>/conversa` | Enquadramento, falas, as rodadas de perguntas com **Recomendação** e **Base da recomendação**, o aviso **Sem resposta agora**, **O que o entrevistador já sabe**, **Temas do negócio**, **O que já foi levantado**, o diagrama da conversa, **Propor as verdades** na fundação, **Propor a skill** na entrevista de skill e **Descartar a conversa**. | [48](img/48-conversa-enquadramento.png), [50](img/50-conversa-sabe.png), [51](img/51-conversa-elicitando.png), [52](img/52-conversa-ilustracao.png), [53](img/53-conversa-encerrar.png), [59](img/59-descartar-conversa.png), [97](img/97-fundacao-conversa.png), [102](img/102-skill-conversa.png), [110](img/110-conversa-tui.png) |
| Questionamento | `/projetos/<projeto>/entrevistas/<ENT>/questionamento` | **Andamento das perguntas**, **Rodada atual**, com as perguntas do confronto das regras quando há, **Rodadas anteriores**, suspensas, **Lacunas técnicas**, o cartão **Concluir a entrevista**, com as **Pendências**, e **Fatos resolvidos pelas fontes**. | [19](img/19-questionamento.png), [17](img/17-fatos-resolvidos.png), [27](img/27-conclusao-pendente.png), [90](img/90-rodadas-anteriores.png), [111](img/111-questionamento-tui.png) |
| Conclusão | `/projetos/<projeto>/entrevistas/<ENT>/aceitar` | O **Desfecho**, com os critérios de aceite de cada requisito, inclusive os que o confronto das regras acrescentou, **O que mudou desde a última conclusão**, **Concluir** e, depois da conclusão, **Pronto para desenvolvimento**. | [30](img/30-desfecho.png), [32](img/32-concluir.png), [35](img/35-conclusao-pronta.png), [60](img/60-mudancas-desde-conclusao.png), [61](img/61-envio-falhou.png) |
| Árvore de decisão | `/projetos/<projeto>/entrevistas/<ENT>/arvore` | Perguntas por rodada e por dependência. O painel da pergunta selecionada mostra a resposta vigente, o histórico, as decisões e os itens afetados. | [84](img/84-arvore.png), [85](img/85-arvore-no.png) |
| Alterar resposta | `/projetos/<projeto>/entrevistas/<ENT>/perguntas/<PRG>/alterar` | Nova resposta, motivo e prévia do impacto. | [86](img/86-alterar.png), [87](img/87-alterar-previa.png) |
| Perguntas e respostas | `/projetos/<projeto>/entrevistas/<ENT>/respostas` | Cada resposta como a auditoria guardou: quem, quando e de onde. | [73](img/73-perguntas-e-respostas.png) |
| Custo da entrevista | `/projetos/<projeto>/entrevistas/<ENT>/custo` | Total, tokens, custo por tarefa e por modelo. | [67](img/67-custo-entrevista.png), [68](img/68-custo-tarefas.png) |
| Publicação | `/projetos/<projeto>/entrevistas/<ENT>/publicar` | Destinos, requisitos aprovados, envio e **Publicados**. | [38](img/38-publicacao.png), [40](img/40-publicados.png) |
| Tarefa | `/tarefas/<id>` | Barra de progresso, etapas, tempo decorrido, resultado e **Cancelar**. | [10](img/10-analise-andamento.png), [11](img/11-analise-concluida.png), [34](img/34-conclusao-andamento.png) |
| Requisitos | `/projetos/<projeto>/requisitos` | Lista com filtros por tipo, situação, segmento e produto. | [13](img/13-requisitos.png) |
| Requisito | `/projetos/<projeto>/requisitos/<id>` | **Descrição**, **Critérios de aceite** em Gherkin, **Fontes**, **Verdades do projeto que o sustentam**, **Decisões ligadas**, **Possíveis conflitos**, **Histórico de versões**, **Dados**, **Ações** e **Publicações**. | [14](img/14-requisito.png), [28](img/28-requisito-conflito.png), [37](img/37-requisito-aprovado.png), [41](img/41-requisito-publicado.png) |
| Não funcionais | `/projetos/<projeto>/requisitos/nao-funcionais` | Requisitos não funcionais por categoria. Marca os que não têm métrica. | [42](img/42-nao-funcionais.png) |
| Diagramas | `/projetos/<projeto>/diagramas` | Diagramas por tipo: processo, sequência, workflow e jornada. | [80](img/80-diagramas.png) |
| Diagrama | `/projetos/<projeto>/diagramas/<id>` | Visor, **Baixar fonte**, **Explicação numerada** e **Histórico do modelo**. | [81](img/81-diagrama-bpmn.png), [82](img/82-diagrama-sequencia.png) |
| Rede | `/projetos/<projeto>/rede` | Os requisitos, as decisões, as verdades, os diagramas e as perguntas em aberto como itens, e as ligações entre eles. Filtros por tipo, **Fora de vigor** e **Sem ligação**, o cartão **Item escolhido** e a tabela **Itens e ligações**. A tela só lê. | [113](img/113-rede.png), [114](img/114-rede-decisao.png) |
| Decisão | `/projetos/<projeto>/decisoes/<DEC>` | **Decisão**, **Contexto**, **Alternativas consideradas**, **Consequências**, requisitos alterados e **Dados**. | [83](img/83-decisao.png) |
| Evidência | `/projetos/<projeto>/evidencias?url=<url>` | O documento da fonte de demonstração que respondeu a um fato. Só existe para links `memoria://`. | [18](img/18-evidencia.png) |
| Auditoria do projeto | `/projetos/<projeto>/auditoria` | Selo de integridade, indicadores, filtros, linha do tempo e **Exportar CSV**. | [71](img/71-auditoria.png), [72](img/72-auditoria-filtro.png) |
| Custo do projeto | `/projetos/<projeto>/custo` | Soma de todas as entrevistas, com a tabela por entrevista. | [69](img/69-custo-projeto.png) |
| Histórico | `/projetos/<projeto>/historico` | Commits por dia, com autor e operação. | [74](img/74-historico.png) |
| Commit | `/projetos/<projeto>/historico/<sha>` | Arquivos criados, alterados e removidos. | [75](img/75-commit.png) |
| Arquivo | `/projetos/<projeto>/arquivo?caminho=<caminho>` | Conteúdo de um arquivo do repositório, as versões e a diferença entre duas versões. | [77](img/77-agents-md.png), [78](img/78-desfecho-md.png), [79](img/79-aceite-yaml.png) |
| Configurações, aba **Modelo de linguagem** | `/configuracoes/llm` | Provedor em uso, provedores, autenticação do `openai_compat` por chave de API ou por usuário e senha, teste de conexão e modelo por tarefa. | [62](img/62-config-llm.png), [63](img/63-config-llm-teste.png) |
| Configurações, aba **Fontes e publicação** | `/configuracoes/conexoes` | Conectores, teste de conexão e **Destino da publicação**. | [64](img/64-config-fontes.png), [65](img/65-config-publicacao.png) |
| Configurações, aba **Repositório Git** | `/configuracoes/repositorio` | Provedor, endereço dos repositórios, credencial, envio automático e teste de acesso. | [66](img/66-config-repositorio.png) |
| Configurações, aba **Preços e câmbio** | `/configuracoes/custos` | Câmbio, comparativo de preços e **Tabela de preços**. | [70](img/70-config-precos.png) |
| Configurações, aba **Auditoria global** | `/configuracoes/auditoria` | Entradas, saídas, logins recusados, mudanças de configuração e testes de conexão. | [76](img/76-auditoria-global.png) |

O índice das imagens, com a rota e a pessoa de cada uma, está em [img/INDICE.md](img/INDICE.md).

### Layout, tema e celular

O menu **Exibir**, no topo de toda tela depois do login, muda a aparência do Estúdio. As telas, os textos e as ações são os mesmos em qualquer escolha.

![Menu Exibir aberto, com os layouts Cabine e TUI e os temas Escuro e Claro](img/108-menu-exibir.png)

| Escolha | Opções | Sem escolha |
| --- | --- | --- |
| **Layout** | **Cabine** é o layout das outras imagens deste manual. **TUI** imita um programa de terminal, com fundo azul e letra de largura fixa. | **Cabine** |
| **Tema** | **Escuro** ou **Claro**. Só vale na **Cabine**, porque a **TUI** tem um tema só. | O tema do sistema operacional |

A mudança vale na hora e fica guardada só neste navegador. Em outro navegador ou computador, escolha de novo.

Na **TUI**, a barra de baixo lista as teclas de atalho da tela. **F1** abre a ajuda com a lista das teclas, e **F10** vai para o menu de navegação. As teclas também funcionam com um clique na barra.

![Visão geral do projeto no layout TUI, com as teclas F1 e F10 na barra de baixo](img/109-projeto-tui.png)

| Tecla | Na conversa | No questionamento |
| --- | --- | --- |
| **F2** | Vai para o campo da sua resposta | Grava agora o rascunho das perguntas que você mudou |
| **F4** | Vai para os temas do negócio | Vai para as lacunas técnicas |
| **F8** | Vai para a pergunta em aberto | Vai para a próxima pergunta aberta. Shift+F8 volta |
| **F9** | Envia a sua resposta | Registra as respostas marcadas |

Uma tecla só aparece na barra quando a tela tem o que ela aciona. No alto de cada tela da entrevista, uma linha mostra as etapas, da **Criada** à **Concluída**, com a etapa atual em destaque.

![Conversa por chat no layout TUI, com a linha das etapas no alto, a pergunta em aberto em destaque e as teclas na barra de baixo](img/110-conversa-tui.png)

![Questionamento no layout TUI, com o andamento, uma pergunta respondida e a seguinte em aberto](img/111-questionamento-tui.png)

Na **Cabine**, o tema escuro fica assim:

![Painel no tema escuro](img/91-painel-escuro.png)

A conversa por chat no tema escuro está na imagem [92](img/92-conversa-escuro.png).

Em telas estreitas, como a do celular, o menu lateral vira uma gaveta. O botão de menu, no topo, abre a gaveta. As tabelas viram cartões.

<img src="img/94-gaveta-celular.png" alt="Gaveta de navegação aberta no celular, com o Painel e o menu do projeto" width="320">

O painel e os requisitos no celular estão nas imagens [93](img/93-painel-celular.png) e [95](img/95-requisitos-celular.png).
