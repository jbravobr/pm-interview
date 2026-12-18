## Fatias

Só usei como insumo o que está na tag `aceite/ENT-0001` (`tags/aceite-ENT-0001/`): os 26 requisitos aprovados, o `desfecho.md` e os diagramas definitivos PRC-0002, SEQ-0004, SEQ-0005, SEQ-0006, WFL-0002 e JOR-0002. Consultei a transcrição, as perguntas e a análise só como contexto.

**Conclusão geral:** a regra de negócio está boa o bastante para escrever testes de aceite na maioria das fatias. O time não consegue começar a construir, por três motivos:
- Não está definido se a "plataforma de crédito" é um sistema que já existe e vamos estender ou um sistema novo.
- Não existe modelo de dados da proposta.
- As oito integrações (PRG-0011 a PRG-0018) continuam abertas, só com a recomendação do modelo.

| # | Fatia | Entrega | Requisitos |
|---|---|---|---|
| 1 | Fundação da proposta | Entidade proposta com a máquina de estados do WFL-0002, autenticação e perfis, trilha de auditoria inalterável, cadastro de parâmetros com histórico, disponibilidade 24x7 | RNF-0006, RNF-0009, RNF-0008, RNF-0003 |
| 2 | Montagem e envio com documentos obrigatórios | Tela de proposta (abrir e salvar em até 3 s), anexos, bloqueio do envio com a lista do que falta (incluindo a lista do Simples), início da contagem do prazo de parecer | RF-0003, RN-0001, RNF-0002 (tela), RNF-0003, RN-0006 (início da contagem) |
| 3 | Aviso de vencimento | Rotina que avisa o gerente PJ com antecedência configurável por segmento | RF-0001 |
| 4 | Rating e fila do motor | Cálculo do rating no envio, fila durante o lote ou a manutenção do motor, rating anterior e atual lado a lado | RF-0002, RNF-0003 (critérios 3 e 4) |
| 5 | Análise de crédito e parecer | SCR e bureau em até 3 s com falha tratada, covenants, cobertura de garantia, CPF mascarado ou completo com registro de acesso, parecer auditável, prazo de 5 dias úteis e alerta de atraso | RNF-0002 (consultas), RNF-0011, RF-0005, RN-0007, RNF-0005, RNF-0008 (consulta ao CPF), RNF-0004 (parecer), RN-0006, RNF-0010 |
| 6 | Alçada, comitê e reenvio | Roteamento por valor, segregação de funções, registro inalterável da decisão, decisão do comitê com tarefa e e-mail, reenvio sem redigitar | RN-0002, RN-0003, RN-0008, RNF-0007, RNF-0008 (aprovação), RNF-0004 (comitê), RF-0006, RF-0007, RNF-0009 (cortes de alçada) |
| 7 | Formalização, validade e confirmação | Formalização do contrato, volta para análise depois de 90 dias, confirmação ao cliente por notificação e e-mail | RN-0009, RF-0008, RNF-0009 (validade) |
| 8 | Acompanhamento no internet banking PJ | Etapa visível só para usuário master ou representante legal, sem o rating | RF-0004, RNF-0001 |

## Lacunas

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|
| 1 | Não está dito se a "plataforma de crédito" é um sistema que já existe e vamos estender ou um sistema novo. O glossário a trata como existente ("Sistema em que o gerente monta..."), mas nenhum artefato diz qual sistema é nem qual é a stack | tecnico | bloqueia | GLOSSARY.md; desfecho.md (Glossário, "plataforma de crédito") |
| 1 | Nenhum requisito lista os campos da proposta (valor do limite, prazo, taxa, garantias e valores, sócios e avalistas, dados financeiros). Sem isso não há modelo de dados nem tela | negocio | bloqueia | RF-0007 ("Dados: dados da proposta"); RF-0003 |
| 1 | Pré-preenchimento: de onde vêm os dados do cliente (cadastro PJ, sistema de limites) para evitar redigitação | tecnico | bloqueia | PRG-0011 (aberta) |
| 1 | Provedor de identidade, autenticação forte e sistema de gestão de perfis. A política de segurança cibernética (CMN 4.893) não está no repositório e o RNF-0006 tem um único critério, que não dá para verificar | tecnico | bloqueia | RNF-0006; PRG-0018 (aberta); TRN-0001 #56 ("Isso a TI já conhece bem") |
| 1 | WFL-0002 marca "Reprovada" como estado final, mas tem a transição 12 (Reprovada → Proposta em preparação). Não está claro se proposta reprovada pode ser reaberta ou se o gerente abre uma proposta nova | negocio | supoe | WFL-0002 (estados e transição 12) |
| 1 | Quem é o "usuário autorizado" a mudar parâmetros (alçadas, corte do comitê, validade, cobertura), se a mudança precisa de aprovação de uma segunda pessoa e se vale para propostas já em curso ou só para as novas | negocio | supoe | RNF-0009 |
| 1 | Lista fechada dos parâmetros configuráveis. O RNF-0009 diz "como os..."; não está claro se a antecedência do aviso (RF-0001), o prazo de parecer e o corte de covenants entram | negocio | supoe | RNF-0009; RF-0001; RF-0005 |
| 1 | Tecnologia do registro inalterável (WORM, log encadeado, banco só de acréscimo) e quem pode ler esse registro | tecnico | supoe | RNF-0008 |
| 1 | A meta 24x7 não tem número de disponibilidade (por exemplo 99,x%), RTO/RPO nem janela de manutenção da própria plataforma | tecnico | supoe | RNF-0003 |
| 1 | Não há volume de propostas nem de usuários simultâneos para dimensionar as metas de 3 s | tecnico | supoe | RNF-0002 |
| 2 | Conteúdo da lista de documentos para empresa do Simples. O repositório só diz que "o cadastro sabe" e ninguém foi identificado como responsável | negocio-vago | bloqueia | RF-0003; RN-0001; TRN-0001 #21-#23 |
| 2 | Como o sistema sabe que a empresa é do Simples (campo do cadastro PJ? consulta à Receita?) | tecnico | supoe | RN-0001; RF-0003 |
| 2 | Onde os anexos ficam (GED?), formatos e tamanho aceitos, e como cada anexo é marcado com o tipo de documento obrigatório | tecnico | bloqueia | PRG-0016 (aberta) |
| 2 | Contrato social "atualizado", balanço "do último exercício" e certidão negativa (federal? estadual? trabalhista?): não está dito qual certidão vale nem se o sistema cobra validade. A decisão diz só "presença do anexo", mas a regra cita atributos | negocio | supoe | RN-0001; DEC-0005 |
| 2 | O fluxo não prevê o analista devolver a proposta ao gerente quando o conteúdo de um documento está errado (por exemplo, balanço sem assinatura). Também não está dito se isso para ou reinicia o prazo de 5 dias | negocio | supoe | RF-0003 critério 4; PRC-0002 etapa 8 |
| 2 | Calendário de dias úteis (feriados nacionais, estaduais ou municipais da agência?) e fuso horário do corte das 18h | negocio | supoe | RN-0006; DEC-0001 |
| 2 | Num reenvio depois de aprovação com condição ou de reprovação, não está dito se o prazo de 5 dias úteis recomeça | negocio | supoe | RN-0006; RF-0007 |
| 3 | Não está claro se o aviso de vencimento é construído por nós ou se é o "sistema de aviso" que já existe com o parâmetro por segmento. Nesse caso, RF-0001 seria só integração | tecnico | bloqueia | RF-0001; DEC-0002; SEQ-0004 msg 1; PRG-0012 (aberta) |
| 3 | Canal do aviso ao gerente (tarefa na plataforma? e-mail?) e conteúdo do aviso | negocio | supoe | RF-0001; PRC-0002 etapa 1 |
| 3 | Origem do "gerente PJ responsável" pela carteira e da classificação de segmento do cliente (corporate e os demais) | tecnico | supoe | RF-0001 |
| 3 | O aviso não cria a proposta em "Proposta em preparação". Não está dito quando a proposta nasce nem o que acontece se o limite vencer sem renovação | negocio | supoe | WFL-0002 (estado inicial); PRC-0002 etapas 1-2 |
| 4 | API do motor de rating, horários do lote e da janela de manutenção, e como a plataforma sabe que o motor voltou | tecnico | bloqueia | PRG-0013 (aberta); RNF-0003 |
| 4 | Fonte do "rating da última concessão" (base histórica de concessões?) | tecnico | bloqueia | RF-0002; PRG-0013 |
| 4 | Escala de rating (A, B, ... até qual letra?) e ordenação, necessárias para "abaixo de B" e para "piora de rating" | negocio | supoe | RN-0007; RN-0008; GLOSSARY.md (rating interno) |
| 4 | Se a proposta esperar na fila do motor, não está dito se o prazo de 5 dias úteis já corre. A PRC-0002 etapa 5 diz que conta desde o envio, mas a proposta só chega ao analista depois | achavel | supoe | PRC-0002 etapa 5; SEQ-0004 msg 10 |
| 5 | Como são feitas as consultas ao SCR (BACEN) e ao bureau, qual bureau e se a meta de 3 s se cumpre com cache ou pré-consulta. A meta depende de terceiro externo | tecnico | bloqueia | RNF-0002; PRG-0014 (aberta) |
| 5 | Tempo de espera que define "não respondeu" e texto da mensagem com "o que fazer" | negocio | supoe | RNF-0011 |
| 5 | Não está dito se o parecer pode ser emitido sem o SCR ou o bureau quando a falha persiste | negocio | supoe | RNF-0011; PRC-0002 etapas 13-15 |
| 5 | Valor de limite a partir do qual covenants são exigidos: só "valor definido na política de crédito PJ", sem número | negocio-vago | bloqueia | RF-0005; DEC-0006 |
| 5 | Onde está a planilha de covenants, qual o formato e como a plataforma lê as quebras | tecnico | bloqueia | PRG-0015 (aberta); RF-0005 |
| 5 | O "período" da verificação de covenant não está definido (desde a última concessão? últimos 12 meses? último trimestre?) | negocio | supoe | RF-0005 |
| 5 | Cálculo da cobertura de garantia: se há deságio por tipo (aval, recebíveis, aplicação, imóvel) e se o aval entra no cálculo | negocio | bloqueia | RN-0007 |
| 5 | Efeito da garantia "insuficiente": bloqueia o parecer, só alerta ou obriga a aprovação com condição | negocio | supoe | RN-0007 critério 1 |
| 5 | Regra para rating A ou B ("na maioria dos casos, só o aval"): não está dito quais são as exceções | negocio | supoe | TRN-0001 #25; GLOSSARY.md (aval) |
| 5 | Não está dito se o parecer tem resultado (favorável ou desfavorável) e se parecer desfavorável ainda segue para a alçada | negocio | supoe | RNF-0004; WFL-0002 transição 4 |
| 5 | Prazo de guarda do parecer: política de guarda do banco (o jurídico sabe), com mínimo de 5 anos. Não está dito se o mesmo prazo vale para a decisão do comitê | negocio-vago | supoe | RNF-0004; DEC-0009; TRN-0001 #53 |
| 5 | Formato da máscara de CPF, se vale também para avalistas (o RNF-0008 cita avalistas, o RNF-0005 só sócios) e se cada exibição gera registro ou só a abertura da tela | negocio | supoe | RNF-0005; RNF-0008 critério 2 |
| 5 | Prazo do alerta de atraso: o RNF-0010 diz "o que a área definir", sem dizer se é o mesmo de 5 dias úteis. Também falta dizer quem da coordenação recebe e por qual canal | negocio | supoe | RNF-0010; DEC-0013 |
| 6 | Como o rating muda a alçada. RN-0002 diz que "a alçada depende do valor e do rating", mas a regra só traz valores, e a fonte da PRG-0001 está cortada ("Rating E ou pior sobe…") | negocio | bloqueia | RN-0002; PRG-0001; desfecho.md (Fatos resolvidos) |
| 6 | A página de alçadas separa comitê regional (de 500 mil a 5 milhões) e comitê executivo (acima de 5 milhões), mas os requisitos só têm "comitê de crédito" | negocio | supoe | PRG-0001; desfecho.md (Fatos resolvidos) |
| 6 | Valor de exatamente 500 mil: RN-0003 diz "acima de 500 mil" (vai para a regional), e a fonte diz "de R$ 500 mil a R$ 5 milhões" (vai ao comitê) | negocio | supoe | RN-0003; PRG-0001 |
| 6 | O corte do comitê em 500 mil foi resolvido por fonte (PRG-0001). O RN-0003 ainda diz "Conflita com outra fala que cita 1 milhão", e o RN-0004 rejeitado tem a mesma regra com 1 milhão | achavel | supoe | RN-0003; RN-0004; desfecho.md (Fatos resolvidos pela fonte) |
| 6 | Não está dito se gerente geral e alçada regional também podem "aprovar com condição" (o WFL-0002 só prevê isso no comitê) e se a reprovação por eles gera tarefa e e-mail ao gerente | negocio | supoe | WFL-0002 transições 5-9; RF-0006 |
| 6 | Quem é a "alçada regional de crédito" no sistema (uma pessoa, um grupo, uma fila por regional) e como a proposta é distribuída | negocio | supoe | RN-0002; SEQ-0004 msg 31 |
| 6 | Se o gerente geral foi quem montou a proposta, o RNF-0007 bloqueia, mas não está dito quem decide no lugar dele (substituto, regional?) | negocio | supoe | RNF-0007 |
| 6 | Como o comitê registra a decisão no sistema: quem digita (secretaria?), se os participantes vêm de uma lista e se o RNF-0007 vale no comitê | negocio | supoe | RNF-0004 critério 2; SEQ-0005 msg 1 |
| 6 | Se a plataforma de crédito já tem um conceito de tarefa e onde fica o e-mail do gerente. Falta também o serviço de notificações | tecnico | bloqueia | RF-0006; PRG-0017 (aberta) |
| 6 | O RF-0007 só tem critério de aceite para aprovação com condição. A reprovação também permite reenvio (WFL-0002 transição 12), mas sem critério. Também não está dito se o reenvio guarda versões da proposta | negocio | supoe | RF-0007; WFL-0002 |
| 6 | O RN-0008 está "aprovado" com prioridade `wont`. Isso confunde: na prática a regra é "não construir fluxo simplificado", e o entendimento só fica claro ao ler o corpo e a TRN-0001 #48-#50 | achavel | supoe | RN-0008; TRN-0001 #48-#50 |
| 7 | O que é "formalizar o contrato" no sistema: em qual sistema o contrato é assinado e registrado, quem atualiza o limite no sistema de limites e o que dispara "Limite renovado" | tecnico | bloqueia | RN-0009; SEQ-0005 msgs 7-8; PRC-0002 etapa 27 |
| 7 | O RN-0009 diz que "a aprovação do comitê vale por 90 dias", mas o WFL-0002 aplica os 90 dias a qualquer aprovação, inclusive na agência ou na regional | negocio | supoe | RN-0009; WFL-0002 transição 14 |
| 7 | A volta para análise depois de 90 dias não define se o rating é recalculado, se os documentos são exigidos de novo e se o prazo de parecer recomeça | negocio | supoe | RN-0009; WFL-0002 transição 14 |
| 7 | E-mail do cliente para a confirmação: qual contato do cadastro, quem recebe (só master e representante legal?) e o texto da mensagem | negocio | supoe | RF-0008 |
| 7 | API do serviço de notificação e e-mail e push do internet banking PJ | tecnico | bloqueia | PRG-0017 (aberta); RF-0008 |
| 8 | Etapa que o cliente vê nos estados internos "Na fila do motor de rating", "Aprovada com condição" e "Reprovada". As cinco etapas do DEC-0008 não cobrem esses três estados | negocio | supoe | RF-0004; DEC-0008; WFL-0002 |
| 8 | Como o internet banking PJ recebe o status (evento, barramento, API) e o identifica como "master" ou "representante legal" | tecnico | bloqueia | PRG-0017; PRG-0018 (abertas); RNF-0001 |
| 8 | Se o cliente é avisado quando a renovação é reprovada e se a etapa some ou fica visível depois de terminar | negocio | supoe | RF-0004; SEQ-0006 |

## Artefatos úteis e inúteis

**Úteis**
- `tags/aceite-ENT-0001/entrevistas/ENT-0001/desfecho.md`: é o melhor artefato. Reúne em um só lugar todos os requisitos aprovados, com critérios Gherkin, as decisões vigentes e o fato resolvido por fonte (o corte do comitê).
- `workflows/WFL-0002.md`: dá a máquina de estados quase pronta para codificar, com condições e ator em cada transição. É a base da fatia 1.
- `processos/PRC-0002.md`: tem a tabela de passos com o responsável e o "próximo passo". Mostra quais etapas são do sistema e quais são de pessoas, e liga cada etapa à etapa que o cliente vê.
- `sequencias/SEQ-0004.md`: deixa explícitos os pontos de integração (motor de rating, SCR, bureau) e os ramos de falha. Ajuda a desenhar as fatias 4 e 5.
- `perguntas/PRG-0011` a `PRG-0018`: não respondem nada, mas listam com precisão as lacunas técnicas e quais requisitos cada uma afeta. Viram backlog de spikes.
- `perguntas/PRG-0001.yaml`: é o único lugar que mostra que a fonte de alçadas está cortada e que existe a separação em dois comitês.
- `AGENTS.md`: deixa clara a regra do que é insumo e lista as lacunas técnicas.

**Inúteis ou ruído**
- `GLOSSARY.md` e o glossário do desfecho: vários verbetes ainda dizem "ainda precisa ser confirmado" (segmento corporate, monitoramento da carteira, comitê de crédito, acordo de nível de serviço), embora as decisões já tenham resolvido esses pontos. Isso contradiz o que está decidido.
- `jornadas/JOR-0002.md`: dá 3 de satisfação para quase todos os passos, sem dado nenhum, e repete o PRC-0002. Não acrescenta nada para construir.
- `sequencias/SEQ-0006.md`: tem três mensagens que repetem o RF-0004 e o RNF-0001.
- `requisitos/RN-0004.md` e `RN-0005.md` (rejeitados) e os diagramas `PRC-0001`, `SEQ-0001` a `SEQ-0003`, `WFL-0001` e `JOR-0001` na tag: não são insumo e confundem quem lê a pasta sem consultar o índice.
- `entrevistas/ENT-0001/analise.md`: traz títulos antigos dos requisitos (por exemplo, "sessenta dias antes"), úteis só para histórico.
- `DEC-0010` a `DEC-0014`: dizem só "Adotar como está, com os valores sugeridos". O conteúdo fica no requisito, e a decisão não acrescenta nada.

## Contexto das transcrições

A transcrição TRN-0001 traz as perguntas da analista antes de cada resposta, então quem lê o arquivo inteiro entende o contexto. O risco aparece quando um requisito ou uma pergunta cita só a resposta curta, porque o sentido depende da pergunta anterior:

- **TRN-0001 #32**, "Claro, só a etapa.": sozinha não diz nada. A regra de não mostrar o rating ao cliente está na #31 (Patrícia) e ganha sentido com a #30.
- **TRN-0001 #36**, "Boa pergunta. Acho que é o monitoramento, mas preciso confirmar.": sem a #35 ("Risco de Crédito da diretoria ou o time de monitoramento da carteira?"), não se sabe que "o monitoramento" é o dono dos covenants. Esse é exatamente o fato que o DEC-0006 adotou.
- **TRN-0001 #50**, "Exatamente, isso não pode entrar como regra ainda.": "isso" só se entende com a #48 e a #49 (fluxo simplificado para renovação sem aumento). É a base do RN-0008, que está aprovado com prioridade `wont`.

Fora da transcrição, as respostas DEC-0010 a DEC-0014 ("Adotar ... como está") têm o mesmo problema: sem a pergunta PRG-0019 a PRG-0023, não se sabe o que foi aceito.