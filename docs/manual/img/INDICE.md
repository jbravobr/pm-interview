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
- Rodadas da conversa: o LLM de demonstração não recomenda resposta. As perguntas e as recomendações das rodadas estão escritas no script, no formato que o modelo real devolve.
- Armazenamento: os PNG ficam no Git LFS. Se um PNG abrir como texto, rode `git lfs pull`.

São 111 imagens.

| Arquivo | O que mostra | Rota | Pessoa (papel) | Seção do manual |
| --- | --- | --- | --- | --- |
| [`01-entrar.png`](01-entrar.png) | Tela Entrar com os usuários do cenário de demonstração e os papéis de cada um. | `/entrar` | sem login | Tutorial, passo 1 |
| [`02-painel.png`](02-painel.png) | Painel com os indicadores de todos os projetos, as entrevistas por etapa e o custo do mês. | `/projetos` | ana (área) | Tutorial, passo 1 |
| [`03-novo-projeto.png`](03-novo-projeto.png) | Formulário Novo projeto preenchido. | `/projetos` | ana (área) | Tutorial, passo 2 |
| [`04-projeto-criado.png`](04-projeto-criado.png) | Visão geral do projeto recém-criado, com os botões Entrevistar por chat e Nova entrevista. | `/projetos/capital-de-giro-pj` | ana (área) | Tutorial, passo 2 |
| [`05-nova-entrevista.png`](05-nova-entrevista.png) | Formulário Nova entrevista com três entrevistados. | `/projetos/capital-de-giro-pj` | ana (área) | Tutorial, passo 3 |
| [`06-entrevista-criada.png`](06-entrevista-criada.png) | Entrevista ENT-0001 criada, com o ciclo da entrevista e os próximos passos. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana (área) | Tutorial, passo 3 |
| [`07-upload-escolhido.png`](07-upload-escolhido.png) | Área de envio com o arquivo escolhido, antes do envio. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | ana (área) | Tutorial, passo 4 |
| [`08-transcricao-carregada.png`](08-transcricao-carregada.png) | Entrevista com a transcrição carregada e o passo Analisar transcrições. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana (área) | Tutorial, passo 4 |
| [`09-transcricao-redigida.png`](09-transcricao-redigida.png) | Transcrição redigida, com os trechos numerados e os dados pessoais trocados por marcadores. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#transcricoes` | ana (área) | Tutorial, passo 4 |
| [`10-analise-andamento.png`](10-analise-andamento.png) | Página da tarefa de análise, com a barra de progresso e as etapas. | `/tarefas/<id>` | ana (área) | Tutorial, passo 5 |
| [`11-analise-concluida.png`](11-analise-concluida.png) | Análise concluída, com o resumo e o botão Ver o resultado. | `/tarefas/<id>` | ana (área) | Tutorial, passo 5 |
| [`12-relatorio.png`](12-relatorio.png) | Relatório da análise com os indicadores de requisitos, diagramas, perguntas, descartes e falhas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#relatorio` | ana (área) | Tutorial, passo 5 |
| [`13-requisitos.png`](13-requisitos.png) | Lista de requisitos do projeto, todos em Rascunho depois da análise. | `/projetos/capital-de-giro-pj/requisitos` | ana (área) | Tutorial, passo 6 |
| [`14-requisito.png`](14-requisito.png) | Tela do requisito RF-0001 em Rascunho, com a descrição, os dados e as ações. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | ana (área) | Tutorial, passo 6 |
| [`15-fonte-no-trecho.png`](15-fonte-no-trecho.png) | Transcrição aberta no trecho citado pelo requisito, com o trecho destacado. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#TRN-0001-10` | ana (área) | Tutorial, passo 6 |
| [`16-iniciar-questionamento.png`](16-iniciar-questionamento.png) | Tarefa Iniciar questionamento concluída, com a rodada 1 aberta. | `/tarefas/<id>` | ana (área) | Tutorial, passo 7 |
| [`17-fatos-resolvidos.png`](17-fatos-resolvidos.png) | Fatos resolvidos pelas fontes, com a resposta e a evidência de cada um. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | ana (área) | Tutorial, passo 7 |
| [`18-evidencia.png`](18-evidencia.png) | Documento da fonte de demonstração que respondeu à pergunta de fato. | `/projetos/capital-de-giro-pj/evidencias?url=memoria%3A%2F%2Fjira%2Fbrowse%2FCRED-101` | ana (área) | Tutorial, passo 7 |
| [`19-questionamento.png`](19-questionamento.png) | Aba Questionamento com o andamento das perguntas e a rodada 1. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Tutorial, passo 8 |
| [`20-pergunta.png`](20-pergunta.png) | Pergunta com o contexto, os itens afetados, a recomendação e as opções. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Tutorial, passo 8 |
| [`21-rascunho-salvo.png`](21-rascunho-salvo.png) | Pergunta com Outra resposta marcada, o texto livre e a nota de rascunho salvo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Pausar e retomar o questionário |
| [`22-continuar.png`](22-continuar.png) | Painel com Continuar de onde parou e o último rascunho da pessoa. | `/projetos` | bruno (área) | Pausar e retomar o questionário |
| [`23-rascunho-retomado.png`](23-rascunho-retomado.png) | A pergunta do rascunho, com a escolha e o texto recuperados. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0002` | bruno (área) | Pausar e retomar o questionário |
| [`24-registrar.png`](24-registrar.png) | Barra de envio com o total de perguntas com resposta escolhida e o botão Registrar respostas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento#PRG-0002` | bruno (área) | Tutorial, passo 8 |
| [`25-rodada-andamento.png`](25-rodada-andamento.png) | Tarefa Registrar respostas em andamento, com as etapas. | `/tarefas/<id>` | bruno (área) | Tutorial, passo 8 |
| [`26-rnf-sugerido.png`](26-rnf-sugerido.png) | Pergunta de RNF sugerido pelo modelo, com o selo Sugerido pelo modelo e as opções Adotar e Não adotar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Decidir um requisito não funcional sugerido |
| [`27-portao-bloqueado.png`](27-portao-bloqueado.png) | Fronteira vazia, as Lacunas técnicas e o Portão de confirmação com o conflito que falta resolver. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Tutorial, passo 9 |
| [`28-requisito-conflito.png`](28-requisito-conflito.png) | Requisito com a seção Possíveis conflitos e a ação Rejeitar. | `/projetos/capital-de-giro-pj/requisitos/RF-0002` | bruno (área) | Tutorial, passo 9 |
| [`29-portao-liberado.png`](29-portao-liberado.png) | Portão de confirmação liberado, com o botão Revisar o desfecho e confirmar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Tutorial, passo 9 |
| [`30-desfecho.png`](30-desfecho.png) | Tela de confirmação com o Desfecho: o que a entrevista decidiu e os requisitos que seguem para o aceite. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/confirmar` | bruno (área) | Tutorial, passo 9 |
| [`31-entendimento-confirmado.png`](31-entendimento-confirmado.png) | Entrevista em Entendimento confirmado, à espera do aceite. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | bruno (área) | Tutorial, passo 9 |
| [`32-entrevista-para-aceite.png`](32-entrevista-para-aceite.png) | Entrevista vista pela aprovadora, com o passo Aceitar entrevista. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | carla (aprovadora) | Tutorial, passo 10 |
| [`33-aceitar.png`](33-aceitar.png) | Tela de aceite, abaixo do Desfecho: as seções Aceitar e Devolver à área. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | carla (aprovadora) | Tutorial, passo 10 |
| [`34-aceitar-dialogo.png`](34-aceitar-dialogo.png) | Diálogo de confirmação do aceite. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | carla (aprovadora) | Tutorial, passo 10 |
| [`35-aceite-andamento.png`](35-aceite-andamento.png) | Tarefa de aceite em andamento, com as etapas dos diagramas definitivos e a gravação. | `/tarefas/<id>` | carla (aprovadora) | Tutorial, passo 10 |
| [`36-aceite-pronto.png`](36-aceite-pronto.png) | Aceite gravado: Pronto para desenvolvimento, com a tag e o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/aceitar` | carla (aprovadora) | Tutorial, passo 10 |
| [`37-entrevista-aceita.png`](37-entrevista-aceita.png) | Entrevista Aceita, com os requisitos aprovados e o passo Publicar (opcional). | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001` | carla (aprovadora) | Tutorial, passo 10 |
| [`38-requisito-aprovado.png`](38-requisito-aprovado.png) | Requisito RF-0001 Aprovado pelo aceite. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | carla (aprovadora) | Tutorial, passo 10 |
| [`39-publicacao.png`](39-publicacao.png) | Aba Publicação com os destinos, os indicadores e o formulário Enviar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Tutorial, passo 11 |
| [`40-publicar-dialogo.png`](40-publicar-dialogo.png) | Diálogo Publicar agora, com o aviso de que o envio não pode ser cancelado. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Tutorial, passo 11 |
| [`41-publicados.png`](41-publicados.png) | Tabela Publicados com os links do rastreador e da wiki de cada requisito. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/publicar` | carla (aprovadora) | Tutorial, passo 11 |
| [`42-requisito-publicado.png`](42-requisito-publicado.png) | Requisito aprovado com os links guardados em Publicações. | `/projetos/capital-de-giro-pj/requisitos/RF-0001` | carla (aprovadora) | Tutorial, passo 11 |
| [`43-nao-funcionais.png`](43-nao-funcionais.png) | RNF adotados da sugestão do modelo, cada um na sua categoria, com o selo Sugerido pelo modelo e sem métrica. | `/projetos/capital-de-giro-pj/requisitos/nao-funcionais` | ana (área) | Decidir um requisito não funcional sugerido |
| [`44-nova-conversa.png`](44-nova-conversa.png) | Formulário Entrevistar por chat, com a intenção escrita. | `/projetos/capital-de-giro-pj` | ana (área) | Entrevistar por chat |
| [`45-conversa-enquadramento.png`](45-conversa-enquadramento.png) | Enquadramento proposto pelo modelo: título, área, produto e segmento para conferir. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana (área) | Entrevistar por chat |
| [`46-conversa-escrevendo.png`](46-conversa-escrevendo.png) | O entrevistador escreve a primeira pergunta. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana (área) | Entrevistar por chat |
| [`47-conversa-elicitando.png`](47-conversa-elicitando.png) | Rodada 2 da conversa, com três perguntas numeradas e a recomendação de cada uma, ao lado dos Temas do negócio. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana (área) | Entrevistar por chat |
| [`48-conversa-ilustracao.png`](48-conversa-ilustracao.png) | Diagrama da conversa: o fluxo como o entrevistador entendeu até aqui. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana (área) | Entrevistar por chat |
| [`49-conversa-encerrar.png`](49-conversa-encerrar.png) | O entrevistador propõe encerrar, com o botão Concordo: encerrar e analisar. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa#fala` | ana (área) | Entrevistar por chat |
| [`50-conversa-transcricao.png`](50-conversa-transcricao.png) | Entrevista por chat analisada: a transcrição de formato chat, com as falas da área e as perguntas do entrevistador como contexto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002` | ana (área) | Entrevistar por chat |
| [`51-conversa-encerrada.png`](51-conversa-encerrada.png) | Conversa encerrada, guardada como foi, com o link para a entrevista. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa` | ana (área) | Entrevistar por chat |
| [`52-novo-ciclo.png`](52-novo-ciclo.png) | Formulário Abrir novo ciclo na entrevista aceita. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001#novo-ciclo` | ana (área) | Abrir um novo ciclo |
| [`53-ciclo-conversa.png`](53-ciclo-conversa.png) | Conversa do novo ciclo ENT-0003, com o link Ciclo de ENT-0001, o enquadramento confirmado e a primeira pergunta do entrevistador. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003/conversa#fala` | ana (área) | Abrir um novo ciclo |
| [`54-ciclo-entrevista.png`](54-ciclo-entrevista.png) | Entrevista do novo ciclo, ligada à entrevista aceita de que partiu. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003` | ana (área) | Abrir um novo ciclo |
| [`55-descartar-conversa.png`](55-descartar-conversa.png) | Seção Descartar a conversa, só para a administração, com o motivo. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0003/conversa` | admin (admin) | Descartar uma conversa |
| [`56-devolver.png`](56-devolver.png) | Seção Devolver à área, com o motivo que vira pergunta para a área. | `/projetos/cartoes-pf/entrevistas/ENT-0002/aceitar` | carla (aprovadora) | Devolver a entrevista à área |
| [`57-devolucao-pergunta.png`](57-devolucao-pergunta.png) | Rodadas anteriores de uma entrevista devolvida, com a pergunta Devolução da engenharia. | `/projetos/cartoes-pf/entrevistas/ENT-0001/questionamento?aba=anteriores` | carla (aprovadora) | Devolver a entrevista à área |
| [`58-desfecho-divergente.png`](58-desfecho-divergente.png) | Aceite bloqueado: O que mudou desde a confirmação, com o requisito alterado. | `/projetos/cartoes-pf/entrevistas/ENT-0003/aceitar` | carla (aprovadora) | Quando o aceite bloqueia |
| [`59-envio-falhou.png`](59-envio-falhou.png) | Pronto para desenvolvimento com o envio ao remoto que falhou, o erro e o botão de reenvio. | `/projetos/cartoes-pf/entrevistas/ENT-0001/aceitar` | carla (aprovadora) | Reenviar o aceite ao repositório remoto |
| [`60-config-llm.png`](60-config-llm.png) | Aba Modelo de linguagem com o provedor em uso, os provedores e a origem dos valores. | `/configuracoes/llm` | admin (admin) | Configurar o modelo de linguagem |
| [`61-config-llm-teste.png`](61-config-llm-teste.png) | Resultado do teste de conexão, com a latência, os tokens e o custo. | `/configuracoes/llm` | admin (admin) | Configurar o modelo de linguagem |
| [`62-config-fontes.png`](62-config-fontes.png) | Aba Fontes e publicação com o fluxo das fontes ao Estúdio e à publicação. | `/configuracoes/conexoes` | admin (admin) | Configurar as fontes de fatos e o destino da publicação |
| [`63-config-publicacao.png`](63-config-publicacao.png) | Seção Destino da publicação com o rastreador e a wiki. | `/configuracoes/conexoes` | admin (admin) | Configurar as fontes de fatos e o destino da publicação |
| [`64-config-repositorio.png`](64-config-repositorio.png) | Aba Repositório Git com o provedor, o modelo de URL, a credencial e o envio no aceite. | `/configuracoes/repositorio` | admin (admin) | Configurar o repositório Git |
| [`65-config-permissoes.png`](65-config-permissoes.png) | Aba Permissões com as concessões da instalação e as salvas na tela. | `/configuracoes/permissoes` | admin (admin) | Dar papéis pela tela de permissões |
| [`66-custo-entrevista.png`](66-custo-entrevista.png) | Custo da entrevista com o total, os tokens e o número de chamadas. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | ana (área) | Ler o custo do modelo de linguagem |
| [`67-custo-tarefas.png`](67-custo-tarefas.png) | Custo da entrevista por tarefa. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/custo` | ana (área) | Ler o custo do modelo de linguagem |
| [`68-custo-projeto.png`](68-custo-projeto.png) | Custo do projeto com a soma das entrevistas. | `/projetos/capital-de-giro-pj/custo` | ana (área) | Ler o custo do modelo de linguagem |
| [`69-config-precos.png`](69-config-precos.png) | Aba Preços e câmbio com a taxa e a tabela de preços. | `/configuracoes/custos` | admin (admin) | Ler o custo do modelo de linguagem |
| [`70-auditoria.png`](70-auditoria.png) | Auditoria do projeto com o selo de integridade, os indicadores e a linha do tempo. | `/projetos/capital-de-giro-pj/auditoria` | ana (área) | Ler a auditoria e o histórico |
| [`71-auditoria-filtro.png`](71-auditoria-filtro.png) | Auditoria filtrada pela pessoa carla: publicação e aceite. | `/projetos/capital-de-giro-pj/auditoria?usuario=carla` | ana (área) | Ler a auditoria e o histórico |
| [`72-perguntas-e-respostas.png`](72-perguntas-e-respostas.png) | Aba Perguntas e respostas: cada resposta como a auditoria guardou. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0001/respostas` | ana (área) | Ler a auditoria e o histórico |
| [`73-historico.png`](73-historico.png) | Histórico Git do projeto: commits por dia, com autor e operação. | `/projetos/capital-de-giro-pj/historico` | ana (área) | Ler a auditoria e o histórico |
| [`74-commit.png`](74-commit.png) | Um commit: arquivos criados, alterados e removidos. | `/projetos/capital-de-giro-pj/historico/<sha>` | ana (área) | Ler a auditoria e o histórico |
| [`75-auditoria-global.png`](75-auditoria-global.png) | Auditoria global com entradas, saídas e mudanças de configuração. | `/configuracoes/auditoria` | admin (admin) | Ler a auditoria e o histórico |
| [`76-agents-md.png`](76-agents-md.png) | AGENTS.md do projeto: como ler o repositório, convenções para agentes e índice. | `/projetos/capital-de-giro-pj/arquivo?caminho=AGENTS.md` | ana (área) | Usar o projeto com Claude Code e outros agentes |
| [`77-desfecho-md.png`](77-desfecho-md.png) | desfecho.md da entrevista: o que a área confirmou. | `/projetos/capital-de-giro-pj/arquivo?caminho=entrevistas/ENT-0001/desfecho.md` | ana (área) | Usar o projeto com Claude Code e outros agentes |
| [`78-aceite-yaml.png`](78-aceite-yaml.png) | aceite.yaml da entrevista: quem aceitou, quando, os requisitos e os diagramas definitivos. | `/projetos/capital-de-giro-pj/arquivo?caminho=entrevistas/ENT-0001/aceite.yaml` | ana (área) | Usar o projeto com Claude Code e outros agentes |
| [`79-diagramas.png`](79-diagramas.png) | Diagramas do projeto por tipo: processos, sequências, ciclos de vida e jornadas. | `/projetos/capital-de-giro-pj/diagramas` | ana (área) | Diagramas |
| [`80-diagrama-bpmn.png`](80-diagrama-bpmn.png) | Processo em BPMN no visor, com os passos numerados e os controles de zoom. | `/projetos/capital-de-giro-pj/diagramas/PRC-0001` | ana (área) | Diagramas |
| [`81-diagrama-sequencia.png`](81-diagrama-sequencia.png) | Diagrama de sequência no visor. | `/projetos/capital-de-giro-pj/diagramas/SEQ-0001` | ana (área) | Diagramas |
| [`82-decisao.png`](82-decisao.png) | Uma decisão no formato ADR, com o contexto, as alternativas e os requisitos alterados. | `/projetos/capital-de-giro-pj/decisoes/DEC-0001` | ana (área) | Decisões e glossário |
| [`83-arvore.png`](83-arvore.png) | Árvore de decisão com as perguntas por rodada, cada uma abaixo da pergunta de que depende. | `/projetos/cartoes-pf/entrevistas/ENT-0001/arvore` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`84-arvore-no.png`](84-arvore-no.png) | Painel da pergunta PRG-0002: resposta vigente, Alterar esta resposta, histórico e itens afetados. | `/projetos/cartoes-pf/entrevistas/ENT-0001/arvore?no=PRG-0002#painel` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`85-alterar.png`](85-alterar.png) | Tela Alterar a resposta de PRG-0002, com a nova resposta e o motivo. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`86-alterar-previa.png`](86-alterar-previa.png) | Prévia do impacto com os indicadores, entre eles Perdem a aprovação, e o selo Prévia: nada foi gravado. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=<token>` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`87-alterar-dialogo.png`](87-alterar-dialogo.png) | Diálogo Aplicar a alteração, com as perguntas que voltam para a área e os requisitos que perdem a aprovação. | `/projetos/cartoes-pf/entrevistas/ENT-0001/perguntas/PRG-0002/alterar?avaliacao=<token>` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`88-pergunta-reaberta.png`](88-pergunta-reaberta.png) | Pergunta reaberta pela alteração, com o selo Reaberta, a resposta anterior e o motivo. | `/projetos/cartoes-pf/entrevistas/ENT-0001/questionamento` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`89-rodadas-anteriores.png`](89-rodadas-anteriores.png) | Rodadas anteriores com a resposta vigente, quem respondeu, quando e o link alterar. | `/projetos/cartoes-pf/entrevistas/ENT-0001/questionamento?aba=anteriores` | bruno (área) | Alterar uma resposta pela árvore de decisão |
| [`90-painel-escuro.png`](90-painel-escuro.png) | Painel no tema escuro. | `/projetos` | carla (aprovadora) | Layout, tema e celular |
| [`91-conversa-escuro.png`](91-conversa-escuro.png) | Conversa encerrada no tema escuro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0002/conversa` | carla (aprovadora) | Layout, tema e celular |
| [`92-painel-celular.png`](92-painel-celular.png) | Painel no celular, a 390 px. | `/projetos` | ana (área) | Layout, tema e celular |
| [`93-gaveta-celular.png`](93-gaveta-celular.png) | Gaveta de navegação aberta no celular. | `/projetos/capital-de-giro-pj` | ana (área) | Layout, tema e celular |
| [`94-requisitos-celular.png`](94-requisitos-celular.png) | Requisitos no celular: a tabela vira cartões. | `/projetos/capital-de-giro-pj/requisitos` | ana (área) | Layout, tema e celular |
| [`95-nova-fundacao.png`](95-nova-fundacao.png) | Cartão Verdades do projeto com o formulário da entrevista de fundação aberto. | `/projetos/capital-de-giro-pj` | ana (área) | Definir as verdades do projeto |
| [`96-fundacao-conversa.png`](96-fundacao-conversa.png) | Conversa de fundação na rodada 2, com a recomendação em cada pergunta e os 9 temas do roteiro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004/conversa#fala` | ana (área) | Definir as verdades do projeto |
| [`97-verdades-propostas.png`](97-verdades-propostas.png) | Verdades propostas, cada uma com o trecho da transcrição que a sustenta. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004#verdades` | ana (área) | Definir as verdades do projeto |
| [`98-verdades-aceitar.png`](98-verdades-aceitar.png) | Entrevista de fundação vista pela aprovadora, com o passo Aceitar as verdades. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004` | carla (aprovadora) | Definir as verdades do projeto |
| [`99-verdades-aceitas.png`](99-verdades-aceitas.png) | Verdades aceitas, cada uma com o id VRD-NNNN, e o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0004` | carla (aprovadora) | Definir as verdades do projeto |
| [`100-nova-skill.png`](100-nova-skill.png) | Cartão Skills do projeto com o formulário Criar uma skill por entrevista aberto. | `/projetos/capital-de-giro-pj` | ana (área) | Criar uma skill do projeto |
| [`101-skill-conversa.png`](101-skill-conversa.png) | Conversa da skill na rodada 2, com a recomendação em cada pergunta e os 7 temas do roteiro. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005/conversa#fala` | ana (área) | Criar uma skill do projeto |
| [`102-skill-proposta.png`](102-skill-proposta.png) | Skill proposta, com os itens por seção e o trecho da transcrição de cada um. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005#skill` | ana (área) | Criar uma skill do projeto |
| [`103-skill-aceitar.png`](103-skill-aceitar.png) | Entrevista da skill vista pela aprovadora, com o passo Aceitar a skill. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005` | carla (aprovadora) | Criar uma skill do projeto |
| [`104-skill-aceita.png`](104-skill-aceita.png) | Skill aceita, na versão 1.0.0, com o estado do envio ao remoto. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0005#skill` | carla (aprovadora) | Criar uma skill do projeto |
| [`105-projeto-verdades-e-skill.png`](105-projeto-verdades-e-skill.png) | Visão geral do projeto com as verdades vigentes e a skill aceita, com o botão Mudar. | `/projetos/capital-de-giro-pj` | ana (área) | Criar uma skill do projeto |
| [`106-escolher-skills.png`](106-escolher-skills.png) | Skills do entrevistador com o perfil Bancário e a skill Garantias, do projeto, marcados. | `/projetos/capital-de-giro-pj` | ana (área) | Escolher as skills de uma entrevista |
| [`107-menu-exibir.png`](107-menu-exibir.png) | Menu Exibir aberto, com a escolha do layout e do tema. | `/projetos/capital-de-giro-pj` | ana (área) | Layout, tema e celular |
| [`108-projeto-tui.png`](108-projeto-tui.png) | Visão geral do projeto no layout TUI, com as teclas F na barra de baixo. | `/projetos/capital-de-giro-pj` | ana (área) | Layout, tema e celular |
| [`109-conversa-tui.png`](109-conversa-tui.png) | Conversa no layout TUI, com a régua de etapas no topo e a rodada com recomendação. | `/projetos/capital-de-giro-pj/entrevistas/ENT-0006/conversa` | ana (área) | Layout, tema e celular |
| [`110-questionamento-tui.png`](110-questionamento-tui.png) | Questionamento no layout TUI, com a régua de etapas e o andamento das perguntas. | `/projetos/credito-pj/entrevistas/ENT-0001/questionamento` | bruno (área) | Layout, tema e celular |
| [`111-conectar-modelo.png`](111-conectar-modelo.png) | Painel sem provedor escolhido, com o cartão Conecte o modelo de linguagem no topo. | `/projetos` | admin (admin) | Configurar o modelo de linguagem |
