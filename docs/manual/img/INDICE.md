# Índice das imagens do manual

O `scripts/capturar_manual.py` captura estas imagens no percurso do manual, na aplicação real com o LLM de demonstração (`fake`). Para gerar de novo, rode na raiz do repositório:

```
uv run python scripts/capturar_manual.py
```

O script apaga os PNG numerados desta pasta, captura tudo de novo e reescreve este índice. Ele precisa do Microsoft Edge instalado, para o Playwright.

As imagens seguem estas convenções:

- Desktop: 3840x2160 pixels. O viewport é de 1920x1080, com escala 2.
- Celular: 1170x2532 pixels. O viewport é de 390x844, com escala 3. O nome termina em `-celular`.
- Tema escuro: o nome termina em `-escuro`.
- Layout TUI: o nome termina em `-tui`. As outras imagens usam o layout Cabine.
- Notificações passageiras: ficam fora, salvo nas imagens que as mostram de propósito.
- Textos, perguntas e números vêm do LLM de demonstração. Com um modelo real, eles mudam.
- Conversa: o LLM de demonstração não propõe temas da necessidade nem recomenda resposta. Os temas, as perguntas, as recomendações e a base delas estão escritos no script, no formato que o modelo real devolve.
- Armazenamento: os PNG ficam no Git LFS. Se um PNG abrir como texto, rode `git lfs pull`.

São 114 imagens.

| Arquivo | O que mostra | Rota | Pessoa | Seção do manual |
| --- | --- | --- | --- | --- |
| [`01-entrar.png`](01-entrar.png) | Tela Entrar com os usuários do cenário de demonstração. | `/entrar` | sem login | Tutorial, passo 1 |
| [`02-painel.png`](02-painel.png) | Painel com os indicadores de todos os projetos, as entrevistas por etapa e o custo do mês. | `/projetos` | ana | Tutorial, passo 1 |
| [`03-novo-projeto.png`](03-novo-projeto.png) | Formulário Novo projeto preenchido. | `/projetos` | ana | Tutorial, passo 2 |
| [`04-projeto-criado.png`](04-projeto-criado.png) | Visão geral do projeto recém-criado, com os botões Entrevistar por chat e Nova entrevista. | `/projetos/capital-de-giro-pj` | ana | Tutorial, passo 2 |
| [`05-nova-entrevista.png`](05-nova-entrevista.png) | Formulário Nova entrevista com três entrevistados. | `/projetos/capital-de-giro-pj` | ana | Tutorial, passo 3 |
| [`06-entrevista-criada.png`](06-entrevista-criada.png) | Entrevista ENT-0001 criada, com o ciclo da entrevista e os próximos passos. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana | Tutorial, passo 3 |
| [`07-upload-escolhido.png`](07-upload-escolhido.png) | Área de envio com o arquivo escolhido, antes do envio. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana | Tutorial, passo 4 |
| [`08-transcricao-carregada.png`](08-transcricao-carregada.png) | Entrevista com a transcrição carregada e o passo Analisar transcrições. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana | Tutorial, passo 4 |
| [`09-transcricao-redigida.png`](09-transcricao-redigida.png) | Transcrição redigida, com os trechos numerados e os dados pessoais trocados por marcadores. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana | Tutorial, passo 4 |
| [`10-analise-andamento.png`](10-analise-andamento.png) | Página da tarefa de análise, com a barra de progresso e as etapas. | `/tarefas/<id>` | ana | Tutorial, passo 5 |
| [`11-analise-concluida.png`](11-analise-concluida.png) | Análise concluída, com o resumo e o botão Ver o resultado. | `/tarefas/<id>` | ana | Tutorial, passo 5 |
| [`12-relatorio.png`](12-relatorio.png) | Relatório da análise com os indicadores de requisitos, diagramas, perguntas, descartes e falhas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#relatorio` | ana | Tutorial, passo 5 |
| [`13-requisitos.png`](13-requisitos.png) | Lista de requisitos do projeto, todos em Rascunho depois da análise. | `/projetos/capital-de-giro-pj/requisitos` | ana | Tutorial, passo 6 |
| [`14-requisito.png`](14-requisito.png) | Tela do requisito RF-0001 em Rascunho, com a descrição, os dados e as ações. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | ana | Tutorial, passo 6 |
| [`15-fonte-no-trecho.png`](15-fonte-no-trecho.png) | Transcrição aberta no trecho citado pelo requisito, com o trecho destacado. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#TRN-0001-10` | ana | Tutorial, passo 6 |
| [`16-iniciar-questionamento.png`](16-iniciar-questionamento.png) | Tarefa Iniciar questionamento concluída, com a rodada 1 aberta. | `/tarefas/<id>` | ana | Tutorial, passo 7 |
| [`17-fatos-resolvidos.png`](17-fatos-resolvidos.png) | Fatos resolvidos pelas fontes, com a resposta e a evidência de cada um. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Tutorial, passo 7 |
| [`18-evidencia.png`](18-evidencia.png) | Documento da fonte de demonstração que respondeu à pergunta de fato. | `/projetos/capital-de-giro-pj/evidencias?url=memoria%3A%2F%2Fjira%2Fbrowse%2FCRED-101` | ana | Tutorial, passo 7 |
| [`19-questionamento.png`](19-questionamento.png) | Aba Questionamento com o andamento das perguntas e a rodada 1. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Tutorial, passo 8 |
| [`20-pergunta.png`](20-pergunta.png) | Pergunta com o contexto, os itens afetados, a recomendação e as opções. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Tutorial, passo 8 |
| [`21-rascunho-salvo.png`](21-rascunho-salvo.png) | Pergunta com Outra resposta marcada, o texto livre e a nota de rascunho salvo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Pausar e retomar o questionário |
| [`22-continuar.png`](22-continuar.png) | Painel com Continuar de onde parou e o último rascunho da pessoa. | `/projetos` | ana | Pausar e retomar o questionário |
| [`23-rascunho-retomado.png`](23-rascunho-retomado.png) | A pergunta do rascunho, com a escolha e o texto recuperados. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0002` | ana | Pausar e retomar o questionário |
| [`24-registrar.png`](24-registrar.png) | Barra de envio com o total de perguntas com resposta escolhida e o botão Registrar respostas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0002` | ana | Tutorial, passo 8 |
| [`25-rodada-andamento.png`](25-rodada-andamento.png) | Tarefa Registrar respostas em andamento, com as etapas. | `/tarefas/<id>` | ana | Tutorial, passo 8 |
| [`26-rnf-sugerido.png`](26-rnf-sugerido.png) | Pergunta de RNF sugerido pelo modelo, com o selo Sugerido pelo modelo e as opções Adotar e Não adotar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Decidir um requisito não funcional sugerido |
| [`27-conclusao-pendente.png`](27-conclusao-pendente.png) | Fronteira vazia, as Lacunas técnicas e o cartão Concluir a entrevista com o conflito que falta resolver. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Tutorial, passo 9 |
| [`28-requisito-conflito.png`](28-requisito-conflito.png) | Requisito com a seção Possíveis conflitos e a ação Rejeitar. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | ana | Tutorial, passo 9 |
| [`29-conclusao-liberada.png`](29-conclusao-liberada.png) | Cartão Concluir a entrevista liberado, com o botão Revisar o desfecho e concluir. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana | Tutorial, passo 9 |
| [`30-desfecho.png`](30-desfecho.png) | Tela Conclusão da entrevista com o Desfecho: o que a entrevista decidiu e os requisitos que seguem. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | ana | Tutorial, passo 9 |
| [`31-entrevista-para-concluir.png`](31-entrevista-para-concluir.png) | Entrevista com o passo Concluir entrevista em Próximos passos. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana | Tutorial, passo 10 |
| [`32-concluir.png`](32-concluir.png) | Seção Concluir, abaixo do Desfecho, com a tag que a conclusão grava e o botão Concluir entrevista. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | ana | Tutorial, passo 10 |
| [`33-concluir-dialogo.png`](33-concluir-dialogo.png) | Diálogo Concluir ENT-0001, com o que a conclusão faz. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | ana | Tutorial, passo 10 |
| [`34-conclusao-andamento.png`](34-conclusao-andamento.png) | Tarefa de conclusão em andamento, com as etapas dos diagramas definitivos e a gravação. | `/tarefas/<id>` | ana | Tutorial, passo 10 |
| [`35-conclusao-pronta.png`](35-conclusao-pronta.png) | Conclusão gravada: Pronto para desenvolvimento, com a tag e o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | ana | Tutorial, passo 10 |
| [`36-entrevista-concluida.png`](36-entrevista-concluida.png) | Entrevista Concluída, com os requisitos aprovados e o passo Publicar (opcional). | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana | Tutorial, passo 10 |
| [`37-requisito-aprovado.png`](37-requisito-aprovado.png) | Requisito RF-0001 Aprovado pela conclusão. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | ana | Tutorial, passo 10 |
| [`38-publicacao.png`](38-publicacao.png) | Aba Publicação com os destinos, os indicadores e o formulário Enviar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | ana | Tutorial, passo 11 |
| [`39-publicar-dialogo.png`](39-publicar-dialogo.png) | Diálogo Publicar agora, com o aviso de que o envio não pode ser cancelado. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | ana | Tutorial, passo 11 |
| [`40-publicados.png`](40-publicados.png) | Tabela Publicados com os links do rastreador e da wiki de cada requisito. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | ana | Tutorial, passo 11 |
| [`41-requisito-publicado.png`](41-requisito-publicado.png) | Requisito aprovado com os links guardados em Publicações. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | ana | Tutorial, passo 11 |
| [`42-nao-funcionais.png`](42-nao-funcionais.png) | RNF adotados da sugestão do modelo, cada um na sua categoria, com o selo Sugerido pelo modelo e sem métrica. | `/projetos/capital-de-giro-pj/requisitos/nao-funcionais` | ana | Decidir um requisito não funcional sugerido |
| [`43-cadastrar-verdade.png`](43-cadastrar-verdade.png) | Cartão Verdades do projeto com o formulário Cadastrar uma verdade preenchido. | `/projetos/capital-de-giro-pj` | ana | Definir as verdades do projeto |
| [`44-mudar-verdade.png`](44-mudar-verdade.png) | Verdade VRD-0001 cadastrada, com Mudar aberto: Trocar a verdade e Encerrar. | `/projetos/capital-de-giro-pj#verdades` | ana | Definir as verdades do projeto |
| [`45-cadastrar-termo.png`](45-cadastrar-termo.png) | Glossário do projeto com o formulário Cadastrar um termo preenchido. | `/projetos/capital-de-giro-pj` | ana | Definir as verdades do projeto |
| [`46-fontes-conectadas.png`](46-fontes-conectadas.png) | Cartão Fontes conectadas na visão geral do projeto, com o link Conectar fontes. | `/projetos/capital-de-giro-pj` | ana | Configurar as fontes de fatos e o destino da publicação |
| [`47-nova-conversa.png`](47-nova-conversa.png) | Formulário Entrevistar por chat, com a intenção escrita. | `/projetos/capital-de-giro-pj` | ana | Entrevistar por chat |
| [`48-conversa-enquadramento.png`](48-conversa-enquadramento.png) | Enquadramento proposto pelo modelo: título, área, produto, segmento e os temas próprios da necessidade. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`49-conversa-escrevendo.png`](49-conversa-escrevendo.png) | O entrevistador escreve a primeira pergunta. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`50-conversa-sabe.png`](50-conversa-sabe.png) | Primeira pergunta, ao lado do cartão O que o entrevistador já sabe: verdades, termos, skills e os fatos achados nas fontes. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`51-conversa-elicitando.png`](51-conversa-elicitando.png) | Rodada 2 da conversa, com três perguntas numeradas, a recomendação de cada uma e a Base da recomendação 1. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`52-conversa-ilustracao.png`](52-conversa-ilustracao.png) | Diagrama da conversa: o fluxo como o entrevistador entendeu até aqui. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`53-conversa-encerrar.png`](53-conversa-encerrar.png) | O entrevistador propõe encerrar, com o botão Concordo: encerrar e analisar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana | Entrevistar por chat |
| [`54-conversa-transcricao.png`](54-conversa-transcricao.png) | Entrevista por chat analisada: a transcrição de formato chat, com as falas da pessoa e as perguntas do entrevistador como contexto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002` | ana | Entrevistar por chat |
| [`55-conversa-encerrada.png`](55-conversa-encerrada.png) | Conversa encerrada, guardada como foi, com o link para a entrevista. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa` | ana | Entrevistar por chat |
| [`56-novo-ciclo.png`](56-novo-ciclo.png) | Formulário Abrir novo ciclo na entrevista concluída. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#novo-ciclo` | ana | Abrir um novo ciclo |
| [`57-ciclo-conversa.png`](57-ciclo-conversa.png) | Conversa do novo ciclo ENT-0003, com o link Ciclo de ENT-0001, o enquadramento confirmado e a primeira pergunta do entrevistador. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003/conversa#fala` | ana | Abrir um novo ciclo |
| [`58-ciclo-entrevista.png`](58-ciclo-entrevista.png) | Entrevista do novo ciclo, ligada à entrevista concluída de que partiu. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003` | ana | Abrir um novo ciclo |
| [`59-descartar-conversa.png`](59-descartar-conversa.png) | Seção Descartar a conversa, com o motivo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003/conversa` | ana | Descartar uma conversa |
| [`60-mudancas-desde-conclusao.png`](60-mudancas-desde-conclusao.png) | Entrevista reaberta: O que mudou desde a última conclusão, com cada requisito e decisão que mudou. | `/projetos/cartoes-pf/entrevistas/ENT-0003/aceitar` | ana | Quando a conclusão bloqueia |
| [`61-envio-falhou.png`](61-envio-falhou.png) | Pronto para desenvolvimento com o envio ao remoto que falhou, o erro e o botão de reenvio. | `/projetos/cartoes-pf/entrevistas/ENT-0001/aceitar` | ana | Reenviar a conclusão ao repositório remoto |
| [`62-config-llm.png`](62-config-llm.png) | Aba Modelo de linguagem com o provedor em uso, os provedores e a origem dos valores. | `/configuracoes/llm` | ana | Configurar o modelo de linguagem |
| [`63-config-llm-teste.png`](63-config-llm-teste.png) | Resultado do teste de conexão, com a latência, os tokens e o custo. | `/configuracoes/llm` | ana | Configurar o modelo de linguagem |
| [`64-config-fontes.png`](64-config-fontes.png) | Aba Fontes e publicação com o fluxo das fontes ao Estúdio e à publicação. | `/configuracoes/conexoes` | ana | Configurar as fontes de fatos e o destino da publicação |
| [`65-config-publicacao.png`](65-config-publicacao.png) | Seção Destino da publicação com o rastreador e a wiki. | `/configuracoes/conexoes` | ana | Configurar as fontes de fatos e o destino da publicação |
| [`66-config-repositorio.png`](66-config-repositorio.png) | Aba Repositório Git com o provedor, o modelo de URL, a credencial e o envio na conclusão. | `/configuracoes/repositorio` | ana | Configurar o repositório Git |
| [`67-custo-entrevista.png`](67-custo-entrevista.png) | Custo da entrevista com o total, os tokens e o número de chamadas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | ana | Ler o custo do modelo de linguagem |
| [`68-custo-tarefas.png`](68-custo-tarefas.png) | Custo da entrevista por tarefa. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | ana | Ler o custo do modelo de linguagem |
| [`69-custo-projeto.png`](69-custo-projeto.png) | Custo do projeto com a soma das entrevistas. | `/projetos/capital-de-giro-pj/custo` | ana | Ler o custo do modelo de linguagem |
| [`70-config-precos.png`](70-config-precos.png) | Aba Preços e câmbio com a taxa e a tabela de preços. | `/configuracoes/custos` | ana | Ler o custo do modelo de linguagem |
| [`71-auditoria.png`](71-auditoria.png) | Auditoria do projeto com o selo de integridade, os indicadores e a linha do tempo. | `/projetos/capital-de-giro-pj/auditoria` | ana | Ler a auditoria e o histórico |
| [`72-auditoria-filtro.png`](72-auditoria-filtro.png) | Auditoria filtrada por Verdade do projeto: todas as ações. | `/projetos/capital-de-giro-pj/auditoria?acao=verdade` | ana | Ler a auditoria e o histórico |
| [`73-perguntas-e-respostas.png`](73-perguntas-e-respostas.png) | Aba Perguntas e respostas: cada resposta como a auditoria guardou. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/respostas` | ana | Ler a auditoria e o histórico |
| [`74-historico.png`](74-historico.png) | Histórico Git do projeto: commits por dia, com autor e operação. | `/projetos/capital-de-giro-pj/historico` | ana | Ler a auditoria e o histórico |
| [`75-commit.png`](75-commit.png) | Um commit: arquivos criados, alterados e removidos. | `/projetos/capital-de-giro-pj/historico/<sha>` | ana | Ler a auditoria e o histórico |
| [`76-auditoria-global.png`](76-auditoria-global.png) | Auditoria global com entradas, saídas e mudanças de configuração. | `/configuracoes/auditoria` | ana | Ler a auditoria e o histórico |
| [`77-agents-md.png`](77-agents-md.png) | AGENTS.md do projeto: como ler o repositório, convenções para agentes e índice. | `/projetos/capital-de-giro-pj/arquivo?caminho=AGENTS.md` | ana | Usar o projeto com Claude Code e outros agentes |
| [`78-desfecho-md.png`](78-desfecho-md.png) | desfecho.md da entrevista: o que a entrevista decidiu. | `/projetos/capital-de-giro-pj/arquivo?caminho=entrevistas/ENT-0001/desfecho.md` | ana | Usar o projeto com Claude Code e outros agentes |
| [`79-aceite-yaml.png`](79-aceite-yaml.png) | aceite.yaml da entrevista: quem concluiu, quando, os requisitos e os diagramas definitivos. | `/projetos/capital-de-giro-pj/arquivo?caminho=entrevistas/ENT-0001/aceite.yaml` | ana | Usar o projeto com Claude Code e outros agentes |
| [`80-diagramas.png`](80-diagramas.png) | Diagramas do projeto por tipo: processos, sequências, workflows e jornadas. | `/projetos/capital-de-giro-pj/diagramas` | ana | Diagramas |
| [`81-diagrama-bpmn.png`](81-diagrama-bpmn.png) | Processo em BPMN no visor, com os passos numerados e os controles de zoom. | `/projetos/capital-de-giro-pj/diagramas/PRC-0001` | ana | Diagramas |
| [`82-diagrama-sequencia.png`](82-diagrama-sequencia.png) | Diagrama de sequência no visor. | `/projetos/capital-de-giro-pj/diagramas/SEQ-0001` | ana | Diagramas |
| [`83-decisao.png`](83-decisao.png) | Uma decisão no formato ADR, com o contexto, as alternativas e os requisitos alterados. | `/projetos/capital-de-giro-pj/decisoes/DEC-0001` | ana | Decisões e glossário |
| [`84-arvore.png`](84-arvore.png) | Árvore de decisão com as perguntas por rodada, cada uma abaixo da pergunta de que depende. | `/projetos/cartoes-pf/entrevistas/ENT-0001/arvore` | ana | Alterar uma resposta pela árvore de decisão |
| [`85-arvore-no.png`](85-arvore-no.png) | Painel da pergunta PRG-0002: resposta vigente, Alterar esta resposta, histórico e itens afetados. | `/projetos/cartoes-pf/entrevistas/ENT-0001/arvore?no=PRG-0002#painel` | ana | Alterar uma resposta pela árvore de decisão |
| [`86-alterar.png`](86-alterar.png) | Tela Alterar a resposta de PRG-0002, com a nova resposta e o motivo. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar` | ana | Alterar uma resposta pela árvore de decisão |
| [`87-alterar-previa.png`](87-alterar-previa.png) | Prévia do impacto com os indicadores, entre eles Perdem a aprovação, e o selo Prévia: nada foi gravado. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=<token>` | ana | Alterar uma resposta pela árvore de decisão |
| [`88-alterar-dialogo.png`](88-alterar-dialogo.png) | Diálogo Aplicar a alteração, com as perguntas que voltam a abrir e os requisitos que voltam a rascunho. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=<token>` | ana | Alterar uma resposta pela árvore de decisão |
| [`89-pergunta-reaberta.png`](89-pergunta-reaberta.png) | Pergunta reaberta pela alteração, com o selo Reaberta, a resposta anterior e o motivo. | `/projetos/cartoes-pf/entrevistas/ENT-0001/questionamento` | ana | Alterar uma resposta pela árvore de decisão |
| [`90-rodadas-anteriores.png`](90-rodadas-anteriores.png) | Rodadas anteriores com a resposta vigente, quem respondeu, quando e o link alterar. | `/projetos/cartoes-pf/entrevistas/ENT-0001/questionamento?aba=anteriores` | ana | Alterar uma resposta pela árvore de decisão |
| [`91-painel-escuro.png`](91-painel-escuro.png) | Painel no tema escuro. | `/projetos` | ana | Layout, tema e celular |
| [`92-conversa-escuro.png`](92-conversa-escuro.png) | Conversa encerrada no tema escuro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa` | ana | Layout, tema e celular |
| [`93-painel-celular.png`](93-painel-celular.png) | Painel no celular, a 390 px. | `/projetos` | ana | Layout, tema e celular |
| [`94-gaveta-celular.png`](94-gaveta-celular.png) | Gaveta de navegação aberta no celular. | `/projetos/capital-de-giro-pj` | ana | Layout, tema e celular |
| [`95-requisitos-celular.png`](95-requisitos-celular.png) | Requisitos no celular: a tabela vira cartões. | `/projetos/capital-de-giro-pj/requisitos` | ana | Layout, tema e celular |
| [`96-nova-fundacao.png`](96-nova-fundacao.png) | Cartão Verdades do projeto com o formulário da entrevista de fundação aberto. | `/projetos/capital-de-giro-pj` | ana | Definir as verdades do projeto |
| [`97-fundacao-conversa.png`](97-fundacao-conversa.png) | Conversa de fundação na rodada 2, com a recomendação em cada pergunta e os 9 temas do roteiro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004/conversa#fala` | ana | Definir as verdades do projeto |
| [`98-verdades-propostas.png`](98-verdades-propostas.png) | Verdades propostas, cada uma com o trecho da transcrição que a sustenta. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004#verdades` | ana | Definir as verdades do projeto |
| [`99-verdades-adotar.png`](99-verdades-adotar.png) | Entrevista de fundação com o passo Adotar as verdades. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004` | ana | Definir as verdades do projeto |
| [`100-verdades-adotadas.png`](100-verdades-adotadas.png) | Verdades adotadas, cada uma com o id VRD-NNNN, e o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004` | ana | Definir as verdades do projeto |
| [`101-nova-skill.png`](101-nova-skill.png) | Cartão Skills do projeto com o formulário Criar uma skill por entrevista aberto. | `/projetos/capital-de-giro-pj` | ana | Criar uma skill do projeto |
| [`102-skill-conversa.png`](102-skill-conversa.png) | Conversa da skill na rodada 2, com a recomendação em cada pergunta e os 7 temas do roteiro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005/conversa#fala` | ana | Criar uma skill do projeto |
| [`103-skill-proposta.png`](103-skill-proposta.png) | Skill proposta, com os itens por seção e o trecho da transcrição de cada um. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005#skill` | ana | Criar uma skill do projeto |
| [`104-skill-adotar.png`](104-skill-adotar.png) | Entrevista da skill com o passo Adotar a skill. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005` | ana | Criar uma skill do projeto |
| [`105-skill-adotada.png`](105-skill-adotada.png) | Skill adotada, na versão 1.0.0, com o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005#skill` | ana | Criar uma skill do projeto |
| [`106-projeto-verdades-e-skill.png`](106-projeto-verdades-e-skill.png) | Visão geral do projeto com as verdades vigentes e a skill adotada, cada uma com o botão Mudar. | `/projetos/capital-de-giro-pj` | ana | Criar uma skill do projeto |
| [`107-escolher-skills.png`](107-escolher-skills.png) | Skills do entrevistador com o perfil Bancário e a skill Garantias, do projeto, marcados. | `/projetos/capital-de-giro-pj` | ana | Escolher as skills de uma entrevista |
| [`108-menu-exibir.png`](108-menu-exibir.png) | Menu Exibir aberto, com a escolha do layout e do tema. | `/projetos/capital-de-giro-pj` | ana | Layout, tema e celular |
| [`109-projeto-tui.png`](109-projeto-tui.png) | Visão geral do projeto no layout TUI, com as teclas F na barra de baixo. | `/projetos/capital-de-giro-pj` | ana | Layout, tema e celular |
| [`110-conversa-tui.png`](110-conversa-tui.png) | Conversa no layout TUI, com a régua de etapas no topo e a rodada com recomendação. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0006/conversa` | ana | Layout, tema e celular |
| [`111-questionamento-tui.png`](111-questionamento-tui.png) | Questionamento no layout TUI, com a régua de etapas e o andamento das perguntas. | `/projetos/credito-pj/entrevistas/ENT-0001/questionamento` | ana | Layout, tema e celular |
| [`112-conectar-modelo.png`](112-conectar-modelo.png) | Painel sem provedor escolhido, com o cartão Conecte o modelo de linguagem no topo. | `/projetos` | ana | Configurar o modelo de linguagem |
| [`113-rede.png`](113-rede.png) | Rede do projeto: requisitos, decisões, verdades, diagramas e perguntas em aberto, com os filtros. | `/projetos/capital-de-giro-pj/rede` | ana | Rede |
| [`114-rede-decisao.png`](114-rede-decisao.png) | Uma decisão escolhida na rede, com os itens ligados em destaque e as ligações no cartão Item escolhido. | `/projetos/capital-de-giro-pj/rede?no=DEC-0001` | ana | Ver o que depende de uma decisão |
