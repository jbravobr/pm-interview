# Índice das imagens do manual

O `scripts/video/gravar.py` captura estas imagens no mesmo percurso que grava o vídeo `docs/video/estudio-de-requisitos-tour.mp4`. O percurso usa a aplicação real e o Claude Opus.

As imagens seguem estas convenções:

- Desktop: 3840x2160 pixels. O viewport é de 1920x1080, com escala 2.
- Celular: 1170x2532 pixels. O viewport é de 390x844, com escala 3. O nome termina em `-celular`.
- Tema escuro: o nome termina em `-escuro`.
- Cursor: nunca aparece.
- Notificações passageiras: ficam fora, salvo nas imagens que as mostram de propósito.
- Armazenamento: os PNG ficam no Git LFS. Se um PNG abrir como texto, rode `git lfs pull`.

| Arquivo | O que mostra | Tela ou rota | Papel logado | Passo do fluxo |
| --- | --- | --- | --- | --- |
| [`01-entrar.png`](01-entrar.png) | Tela Entrar do modo de desenvolvimento, com os quatro usuários e os papéis. | `/entrar` | sem login | Abertura |
| [`02-painel.png`](02-painel.png) | Painel com os indicadores, as entrevistas por etapa e os requisitos por situação. | `/projetos` | admin | Painel |
| [`03-painel-projetos.png`](03-painel-projetos.png) | Cartões dos projetos no painel, com entrevistas, requisitos e custo do mês. | `/projetos` | admin | Painel |
| [`04-config-llm.png`](04-config-llm.png) | Configurações, aba Modelo de linguagem: o provedor em uso e de onde vem cada valor. | `/configuracoes/llm` | admin | Configurações: modelo de linguagem |
| [`05-config-llm-teste.png`](05-config-llm-teste.png) | Teste de conexão do provedor em uso: latência, tokens e custo da chamada. | `/configuracoes/llm` | admin | Configurações: modelo de linguagem |
| [`06-config-fontes.png`](06-config-fontes.png) | Aba Fontes e publicação: fontes de fatos, o Estúdio e os destinos da publicação. | `/configuracoes/conexoes` | admin | Configurações: fontes e publicação |
| [`07-config-fontes-teste.png`](07-config-fontes-teste.png) | Teste de conexão da fonte de demonstração, com o resultado no cartão. | `/configuracoes/conexoes` | admin | Configurações: fontes e publicação |
| [`08-config-publicacao.png`](08-config-publicacao.png) | Destino da publicação: rastreador e wiki escolhidos entre os conectores habilitados. | `/configuracoes/conexoes` | admin | Configurações: fontes e publicação |
| [`09-config-precos.png`](09-config-precos.png) | Tabela de preços por milhão de tokens de cada modelo. | `/configuracoes/custos` | admin | Configurações: preços e câmbio |
| [`10-config-cambio.png`](10-config-cambio.png) | Câmbio USD para BRL salvo: a partir dele, os custos aparecem também em reais. | `/configuracoes/custos#cambio` | admin | Configurações: preços e câmbio |
| [`11-auditoria-global.png`](11-auditoria-global.png) | Auditoria global: entradas, saídas, mudanças de configuração e testes de conexão. | `/configuracoes/auditoria` | admin | Configurações: preços e câmbio |
| [`12-novo-projeto.png`](12-novo-projeto.png) | Formulário Novo projeto preenchido: nome, segmento, descrição e produtos. | `/projetos#novo-projeto` | ana (analista) | Criar projeto |
| [`13-projeto-criado.png`](13-projeto-criado.png) | Visão geral do projeto recém-criado, com o id do repositório no cabeçalho. | `/projetos/capital-de-giro-pj` | ana (analista) | Criar projeto |
| [`14-nova-entrevista.png`](14-nova-entrevista.png) | Formulário Nova entrevista com três entrevistados estruturados. | `/projetos/capital-de-giro-pj` | ana (analista) | Criar entrevista |
| [`15-entrevista-criada.png`](15-entrevista-criada.png) | Entrevista criada: próximos passos, entrevistados e a área de carregar transcrições. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana (analista) | Criar entrevista |
| [`16-upload-escolhidos.png`](16-upload-escolhidos.png) | Área de envio com os dois arquivos soltos, conferidos antes do envio. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana (analista) | Carregar transcrições |
| [`17-transcricoes-carregadas.png`](17-transcricoes-carregadas.png) | Entrevista com as transcrições carregadas e o total de dados pessoais removidos. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana (analista) | Carregar transcrições |
| [`18-transcricao-redigida.png`](18-transcricao-redigida.png) | Transcrição redigida: CPF, CNPJ, telefone, e-mail e conta viraram marcadores. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana (analista) | Carregar transcrições |
| [`19-analisar.png`](19-analisar.png) | Passo Analisar transcrições, com o aviso de custo do provedor em uso. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana (analista) | Análise em segundo plano |
| [`20-analise-andamento.png`](20-analise-andamento.png) | Tarefa de análise em segundo plano: barra de progresso e uma etapa por tarefa do modelo. | `/tarefas/c63eaad069401f711063ddd46b0fed49` | ana (analista) | Análise em segundo plano |
| [`21-analise-concluida.png`](21-analise-concluida.png) | Análise concluída: resultado, etapas feitas e a notificação de término. | `/tarefas/c63eaad069401f711063ddd46b0fed49` | ana (analista) | Análise em segundo plano |
| [`22-relatorio.png`](22-relatorio.png) | Relatório da análise: requisitos, diagramas, perguntas, descartes e falhas do modelo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#relatorio` | ana (analista) | Relatório da análise |
| [`23-relatorio-completo.png`](23-relatorio-completo.png) | Relatório completo, como está no repositório, com os descartes e o motivo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#relatorio` | ana (analista) | Relatório da análise |
| [`24-iniciar-questionamento.png`](24-iniciar-questionamento.png) | Tarefa Iniciar questionamento: busca dos fatos nas fontes antes da rodada 1. | `/tarefas/48476c9d5a7cf360563a599585f4673a` | ana (analista) | Relatório da análise |
| [`25-requisitos.png`](25-requisitos.png) | Lista de requisitos com a situação de todos e os filtros. | `/projetos/capital-de-giro-pj/requisitos` | ana (analista) | Requisitos |
| [`26-requisitos-filtro.png`](26-requisitos-filtro.png) | Requisitos filtrados por tipo funcional. | `/projetos/capital-de-giro-pj/requisitos?tipo=funcional&status=&segmento=&produto=` | ana (analista) | Requisitos |
| [`27-requisito.png`](27-requisito.png) | Detalhe do requisito: descrição, dados, situação e ações do papel logado. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | ana (analista) | Requisitos |
| [`28-requisito-gherkin.png`](28-requisito-gherkin.png) | Critérios de aceite em Gherkin: dado, quando, então. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | ana (analista) | Requisitos |
| [`29-fonte-no-trecho.png`](29-fonte-no-trecho.png) | O link da fonte abre a transcrição no trecho citado, destacado. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#TRN-0001-19` | ana (analista) | Requisitos |
| [`30-requisito-conflitos.png`](30-requisito-conflitos.png) | Decisões ligadas e possíveis conflitos do requisito. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | ana (analista) | Requisitos |
| [`31-nao-funcionais.png`](31-nao-funcionais.png) | Requisitos não funcionais agrupados por categoria, com e sem métrica. | `/projetos/capital-de-giro-pj/requisitos/nao-funcionais` | ana (analista) | Requisitos não funcionais |
| [`32-diagramas.png`](32-diagramas.png) | Diagramas do projeto por tipo: processo, sequência, workflow e jornada. | `/projetos/capital-de-giro-pj/diagramas` | ana (analista) | Diagramas |
| [`33-diagrama-bpmn.png`](33-diagrama-bpmn.png) | Processo em BPMN no visor, com zoom e a explicação numerada. | `/projetos/capital-de-giro-pj/diagramas/PRC-0001` | ana (analista) | Diagramas |
| [`34-diagrama-explicacao.png`](34-diagrama-explicacao.png) | Explicação numerada do diagrama, com a mesma numeração do desenho. | `/projetos/capital-de-giro-pj/diagramas/PRC-0001` | ana (analista) | Diagramas |
| [`35-diagrama-sequencia.png`](35-diagrama-sequencia.png) | Diagrama de sequência desenhado no navegador. | `/projetos/capital-de-giro-pj/diagramas/SEQ-0002` | ana (analista) | Diagramas |
| [`36-sequencia-partes.png`](36-sequencia-partes.png) | Menu Baixar fonte de uma sequência longa: arquivo completo, cada parte ou o zip. | `/projetos/capital-de-giro-pj/diagramas/SEQ-0002` | ana (analista) | Diagramas |
| [`37-diagrama-workflow.png`](37-diagrama-workflow.png) | Workflow de estados do processo. | `/projetos/capital-de-giro-pj/diagramas/WFL-0001` | ana (analista) | Diagramas |
| [`38-diagrama-jornada.png`](38-diagrama-jornada.png) | Jornada do cliente. | `/projetos/capital-de-giro-pj/diagramas/JOR-0001` | ana (analista) | Diagramas |
| [`39-questionamento.png`](39-questionamento.png) | Questionamento: andamento das perguntas e a rodada atual. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área de negócio) | Questionamento por rodadas |
| [`40-pergunta.png`](40-pergunta.png) | Uma pergunta da rodada: contexto, itens afetados, recomendação e opções de resposta. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área de negócio) | Questionamento por rodadas |
| [`41-rascunho-salvo.png`](41-rascunho-salvo.png) | Resposta em texto livre salva como rascunho, sem registrar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área de negócio) | Rascunho e retomada |
| [`42-continuar.png`](42-continuar.png) | Painel: Continuar de onde parou, com o último rascunho da pessoa logada. | `/projetos` | bruno (área de negócio) | Rascunho e retomada |
| [`43-rascunho-retomado.png`](43-rascunho-retomado.png) | De volta ao questionamento: as escolhas e o texto do rascunho voltaram. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0004` | bruno (área de negócio) | Rascunho e retomada |
| [`44-fatos.png`](44-fatos.png) | Seção Fatos resolvidos pelas fontes vazia: nenhuma fonte respondeu às perguntas de fato. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0004` | bruno (área de negócio) | Fatos das fontes e exportação |
| [`45-registrar.png`](45-registrar.png) | Envio das respostas, com o aviso de quanto a entrevista custou até agora. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0004` | bruno (área de negócio) | Registrar respostas |
| [`46-rodada-andamento.png`](46-rodada-andamento.png) | Tarefa Registrar respostas: cada resposta vira decisão e nova versão dos itens. | `/tarefas/f8b31fce4f2ce6091e375511b03f5815` | bruno (área de negócio) | Registrar respostas |
| [`47-tarefa-no-topo.png`](47-tarefa-no-topo.png) | Selo no topo: a tarefa em andamento acompanha a pessoa em outras telas. | `/projetos` | bruno (área de negócio) | Registrar respostas |
| [`48-notificacao.png`](48-notificacao.png) | Notificação de término da tarefa, com o link para o resultado. | `/projetos` | bruno (área de negócio) | Registrar respostas |
| [`49-arvore.png`](49-arvore.png) | Árvore de decisão: cada pergunta abaixo da pergunta de que depende, por rodada. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/arvore` | bruno (área de negócio) | Árvore de decisão |
| [`50-arvore-no.png`](50-arvore-no.png) | Nó selecionado: resposta vigente, histórico, decisões e itens afetados. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/arvore?no=PRG-0002#painel` | bruno (área de negócio) | Árvore de decisão |
| [`51-alterar.png`](51-alterar.png) | Alterar uma resposta: nova resposta e motivo, antes de avaliar o impacto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/perguntas/PRG-0002/alterar` | bruno (área de negócio) | Alterar uma resposta |
| [`52-alterar-previa.png`](52-alterar-previa.png) | Prévia do impacto avaliada pelo modelo: reabertas, mantidas, suspensas e requisitos. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=lEuA9YWe0pfHetLpH6xFrNxWftkTtqvL` | bruno (área de negócio) | Alterar uma resposta |
| [`53-alterar-confirmar.png`](53-alterar-confirmar.png) | Diálogo de confirmação da alteração, com o que muda. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=lEuA9YWe0pfHetLpH6xFrNxWftkTtqvL` | bruno (área de negócio) | Alterar uma resposta |
| [`54-pergunta-reaberta.png`](54-pergunta-reaberta.png) | Pergunta reaberta pela alteração, com a resposta anterior e o motivo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área de negócio) | Rodadas anteriores |
| [`55-rodadas-anteriores.png`](55-rodadas-anteriores.png) | Rodadas anteriores: cada rodada fechada com a resposta vigente e o autor. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento?aba=anteriores` | bruno (área de negócio) | Rodadas anteriores |
| [`56-decisoes.png`](56-decisoes.png) | Lista de decisões do projeto, com as substituídas marcadas. | `/projetos/capital-de-giro-pj#glossario` | bruno (área de negócio) | Glossário e decisões |
| [`57-decisao.png`](57-decisao.png) | Uma decisão no formato ADR: contexto, decisão, consequências e itens afetados. | `/projetos/capital-de-giro-pj/decisoes/DEC-0009` | bruno (área de negócio) | Glossário e decisões |
| [`58-glossario.png`](58-glossario.png) | Glossário do projeto: termos preferidos, definições e sinônimos a evitar. | `/projetos/capital-de-giro-pj#glossario` | bruno (área de negócio) | Glossário e decisões |
| [`59-requisito-versoes.png`](59-requisito-versoes.png) | Requisito com as decisões ligadas e a diferença entre duas versões. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | bruno (área de negócio) | Glossário e decisões |
| [`60-portao.png`](60-portao.png) | Portão de confirmação liberado: fronteira vazia, sem pergunta aberta nem suspensa. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área de negócio) | Confirmar entendimento |
| [`61-entendimento-confirmado.png`](61-entendimento-confirmado.png) | Entrevista com o entendimento confirmado: segue para aprovação. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | bruno (área de negócio) | Confirmar entendimento |
| [`62-requisito-em-revisao.png`](62-requisito-em-revisao.png) | Requisito enviado para revisão pela analista. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | ana (analista) | Aprovação por papéis |
| [`63-requisito-validado.png`](63-requisito-validado.png) | Requisito validado pela área de negócio. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | bruno (área de negócio) | Aprovação por papéis |
| [`64-requisito-aprovado.png`](64-requisito-aprovado.png) | Requisito aprovado pela aprovadora. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | carla (aprovadora) | Aprovação por papéis |
| [`65-publicacao.png`](65-publicacao.png) | Aba Publicação: destinos, requisitos aprovados e os que ainda estão em aprovação. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Publicação |
| [`66-publicar-confirmar.png`](66-publicar-confirmar.png) | Confirmação da publicação: o envio não pode ser cancelado depois de começar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Publicação |
| [`67-publicados.png`](67-publicados.png) | Requisitos publicados, com os links do rastreador e da wiki. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Publicação |
| [`68-requisito-publicado.png`](68-requisito-publicado.png) | Requisito publicado com os links guardados em Publicações. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | carla (aprovadora) | Publicação |
| [`69-auditoria.png`](69-auditoria.png) | Auditoria do projeto: selo de integridade da cadeia, indicadores e linha do tempo. | `/projetos/capital-de-giro-pj/auditoria` | carla (aprovadora) | Auditoria |
| [`70-auditoria-filtro.png`](70-auditoria-filtro.png) | Auditoria filtrada por pessoa, com a linha do tempo dos eventos. | `/projetos/capital-de-giro-pj/auditoria?usuario=bruno&acao=&entrevista=&desde=&ate=` | carla (aprovadora) | Auditoria |
| [`71-perguntas-e-respostas.png`](71-perguntas-e-respostas.png) | Aba Perguntas e respostas: cada resposta como a auditoria guardou. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/respostas` | carla (aprovadora) | Auditoria |
| [`72-custo-entrevista.png`](72-custo-entrevista.png) | Custo da entrevista: total informado pelo provedor, por tarefa e por modelo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | carla (aprovadora) | Custo |
| [`73-custo-tarefas.png`](73-custo-tarefas.png) | Custo da entrevista por tarefa e por modelo, em dólar e em reais. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | carla (aprovadora) | Custo |
| [`74-custo-projeto.png`](74-custo-projeto.png) | Custo do projeto: a soma de todas as entrevistas. | `/projetos/capital-de-giro-pj/custo` | carla (aprovadora) | Custo |
| [`75-historico.png`](75-historico.png) | Histórico Git do projeto: commits por dia, com autor e operação. | `/projetos/capital-de-giro-pj/historico` | carla (aprovadora) | Histórico Git |
| [`76-commit.png`](76-commit.png) | Um commit: arquivos criados, alterados e removidos. | `/projetos/capital-de-giro-pj/historico/377d9d9f7982940a5a11ae6ebe78ddeac658a5c2` | carla (aprovadora) | Histórico Git |
| [`77-diff.png`](77-diff.png) | Diferença linha a linha de um arquivo entre duas versões. | `/projetos/capital-de-giro-pj/arquivo?caminho=AGENTS.md&rev=377d9d9f7982940a5a11ae6ebe78ddeac658a5c2&diff=true` | carla (aprovadora) | Histórico Git |
| [`78-agents-md.png`](78-agents-md.png) | AGENTS.md do workspace: estrutura, convenções e índice para agentes. | `/projetos/capital-de-giro-pj/arquivo?caminho=AGENTS.md` | carla (aprovadora) | AGENTS.md e agentes |
| [`79-claude-md.png`](79-claude-md.png) | CLAUDE.md: uma linha, @AGENTS.md, que o Claude Code importa. | `/projetos/capital-de-giro-pj/arquivo?caminho=CLAUDE.md` | carla (aprovadora) | AGENTS.md e agentes |
| [`80-projeto-escuro.png`](80-projeto-escuro.png) | Visão geral do projeto no tema escuro. | `/projetos/capital-de-giro-pj` | carla (aprovadora) | Tema escuro |
| [`81-requisitos-escuro.png`](81-requisitos-escuro.png) | Requisitos no tema escuro. | `/projetos/capital-de-giro-pj/requisitos` | carla (aprovadora) | Tema escuro |
| [`82-diagrama-escuro.png`](82-diagrama-escuro.png) | Diagrama BPMN no tema escuro. | `/projetos/capital-de-giro-pj/diagramas/PRC-0001` | carla (aprovadora) | Tema escuro |
| [`83-arvore-escuro.png`](83-arvore-escuro.png) | Árvore de decisão no tema escuro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/arvore?no=PRG-0002#painel` | carla (aprovadora) | Tema escuro |
| [`84-painel-escuro.png`](84-painel-escuro.png) | Painel no tema escuro. | `/projetos` | carla (aprovadora) | Tema escuro |
| [`85-painel-celular.png`](85-painel-celular.png) | Painel no celular, a 390 px. | `/projetos` | ana (analista) | Celular |
| [`86-gaveta-celular.png`](86-gaveta-celular.png) | Gaveta de navegação aberta no celular. | `/projetos/capital-de-giro-pj` | ana (analista) | Celular |
| [`87-requisitos-celular.png`](87-requisitos-celular.png) | Requisitos no celular: a tabela vira cartões. | `/projetos/capital-de-giro-pj/requisitos` | ana (analista) | Celular |
| [`88-questionamento-celular.png`](88-questionamento-celular.png) | Rodadas anteriores do questionamento no celular. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento?aba=anteriores` | ana (analista) | Celular |
| [`89-arvore-celular.png`](89-arvore-celular.png) | Árvore de decisão no celular. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/arvore?no=PRG-0002#painel` | ana (analista) | Celular |
| [`90-painel-celular-escuro.png`](90-painel-celular-escuro.png) | Painel no celular, no tema escuro. | `/projetos` | ana (analista) | Celular |
| [`91-painel-final.png`](91-painel-final.png) | Painel ao fim do percurso: o custo do mês em dólar e em reais. | `/projetos` | carla (aprovadora) | Encerramento |
| [`92-fatos-resolvidos.png`](92-fatos-resolvidos.png) | Fatos resolvidos pelas fontes, com a evidência, no projeto de exemplo. | `/projetos/investimentos-pf/entrevistas/ENT-0001/questionamento` | ana (analista) | Fatos das fontes e exportação (projeto Investimentos PF, preparado com o LLM de demonstração) |
| [`93-evidencia.png`](93-evidencia.png) | Evidência de um fato: o documento da fonte que respondeu à pergunta. | `/projetos/investimentos-pf/evidencias?url=memoria%3A%2F%2Fconfluence%2FCRED%2Fpolitica-credito-pj` | ana (analista) | Fatos das fontes e exportação (projeto Investimentos PF, preparado com o LLM de demonstração) |
