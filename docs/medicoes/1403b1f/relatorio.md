## Fatias

| # | Fatia | Entrega | Requisitos |
|---|---|---|---|
| 1 | Fundação: acesso, perfis, auditoria | Plataforma de crédito no ar 24x7, login conforme a política do banco, perfis, mascaramento de CPF e trilha de auditoria imutável (usada por todas as outras fatias) | RNF-0003, RNF-0005, RNF-0006, RNF-0008 (infra), RNF-0002 (orçamento de desempenho) |
| 2 | Montagem e envio da proposta | Aviso de vencimento (DEC-0003), montagem da proposta, anexos, bloqueio do envio sem a documentação obrigatória (lista padrão ou Simples), envio durante a janela do lote | RF-0002, RN-0001, RNF-0002, RNF-0003, mais o aviso de vencimento, que só está em DEC-0003 e SEQ-0005 #1 |
| 3 | Análise do Crédito e parecer | Rating anterior e atual lado a lado (com cálculo adiado na janela do lote), SCR e bureau com tratamento de falha, reavaliação de garantias e cobertura, registro do parecer | RF-0001, RN-0007, RNF-0002, RNF-0004, RNF-0005, RNF-0009, RNF-0003 |
| 4 | Verificação de covenants | Leitura do acompanhamento de covenants do monitoramento da carteira e covenant quebrado (ou nenhum) mostrado no parecer | RF-0004 |
| 5 | Alçada e decisão | Encaminhamento por valor (agência, regional, comitê), segregação de funções, registro inalterável da decisão, notificação ao gerente com a condição escrita, reenvio da proposta já preenchida | RN-0002, RN-0004, RN-0008, RNF-0007, RNF-0008, RF-0005, RF-0006 |
| 6 | Formalização e confirmação | Formalização do contrato, validade de 90 dias da aprovação do comitê, volta para análise, confirmação ao cliente | RN-0009, RF-0007 |
| 7 | Parâmetros | Manutenção dos valores de alçada, da cobertura de garantia, da validade da aprovação e da lista do Simples, com histórico de alterações | RNF-0010, RN-0001 (lista do Simples, SEQ-0009) |
| 8 | Acompanhamento: cliente e prazo | Etapa da proposta no internet banking PJ sem o rating, controle do prazo de 5 dias úteis, alerta de proposta parada, painel do coordenador | RF-0003, RNF-0001, RN-0006, RNF-0011 |

## Lacunas

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|
| 1 | Não está claro se é para construir uma plataforma nova ou evoluir a "plataforma de crédito" que já existe. Faltam stack, arquitetura-alvo e onde o sistema roda | tecnico | bloqueia | TRN-0001 #6; GLOSSARY.md "plataforma de crédito" |
| 1 | O conteúdo da política de segurança cibernética (CMN 4.893) não foi fornecido e não há provedor de identidade/SSO definido. Do jeito que está escrito, o critério de RNF-0006 não dá para verificar | tecnico | bloqueia | RNF-0006; TRN-0001 #56 ("a TI já conhece bem") |
| 1 | Falta a matriz de perfis e permissões: gerente PJ, gerente geral, regional, comitê, analista, coordenador, Cadastro, auditoria, "usuário autorizado". Não se sabe quem vê e quem faz o quê | negocio | bloqueia | RNF-0005, RNF-0006, SEQ-0009, RNF-0004 (ator Auditoria interna) |
| 1 | Faltam os sistemas de origem dos dados do cliente PJ, dos sócios, do limite vigente, do vencimento e do segmento. O gerente hoje "copia de uma tela para outra" | negocio-vago | bloqueia | TRN-0001 #6; nenhum requisito |
| 1 | Formato da máscara do CPF não definido. Também não se sabe se a regra vale para avalistas: o glossário diz que sim, RNF-0005 fala só de sócios | negocio | supoe | RNF-0005; GLOSSARY.md "CPF mascarado" |
| 1 | O 24x7 não tem meta numérica (% de disponibilidade, RTO/RPO, janela de manutenção da própria plataforma) | tecnico | supoe | RNF-0003 |
| 1 | Os 3 s não têm percentil, carga nem número de usuários simultâneos | tecnico | supoe | RNF-0002; DEC-0004 |
| 1 | Falta definir como garantir a imutabilidade (WORM, ledger, banco append-only) e quem conta como "usuário operacional" em vez de administrador | tecnico | supoe | RNF-0008 |
| 1 | Prazo de guarda dos registros não confirmado: "acho que cinco anos, o jurídico sabe" | negocio-vago | supoe | RNF-0004; TRN-0001 #53 |
| 2 | O aviso de vencimento não virou requisito aprovado. Só aparece em DEC-0003, SEQ-0005 msg 1 e JOR-0002 #1, sem critério de aceite. A própria DEC-0003 depende de "confirmar na parametrização atual", e essa confirmação não foi registrada | achavel | supoe | DEC-0003; SEQ-0005 msg 1 |
| 2 | Canal do aviso de vencimento e critério para classificar um cliente como "segmento corporate" | negocio-vago | supoe | DEC-0003; GLOSSARY.md "segmento corporate" |
| 2 | O modelo de dados da proposta não está definido: valor e prazo do limite, taxa, garantias oferecidas, sócios e avalistas. WFL-0002 tem a entidade sem atributos | negocio | bloqueia | WFL-0002; RF-0006 ("dados da proposta") |
| 2 | A lista padrão de documentos diverge. RF-0002 cita certidão negativa e "balanço assinado". RN-0001 lista balanço, DRE, faturamento assinado pelo contador e contrato social, sem a certidão | negocio | bloqueia | RF-0002 x RN-0001; TRN-0001 #19 x #21 |
| 2 | A lista de documentos do Simples nunca foi obtida. DEC-0006 só manda pedir à coordenação de Cadastro | negocio-vago | supoe | DEC-0006; TRN-0001 #21-#23 |
| 2 | Não se sabe de onde o sistema tira o regime tributário (Simples ou não) da empresa | negocio-vago | supoe | RN-0001; RF-0002 |
| 2 | Não se sabe como verificar "assinado pelo contador", "do último exercício" e "atualizado": basta o anexo estar presente ou é preciso validar assinatura digital e data? | negocio | supoe | RN-0001 crit. 1 |
| 2 | Faltam o repositório dos anexos (GED existente?), os formatos e os tamanhos aceitos | tecnico | supoe | RF-0002 |
| 3 | Falta a API do motor de rating: como pedir o cálculo, horário da janela do lote, como saber que "o motor voltou" | tecnico | bloqueia | SEQ-0006 msgs 2-4; PRC-0002 #5-#7 |
| 3 | Não se sabe onde está gravado o "rating da última concessão" | negocio-vago | supoe | RF-0001 |
| 3 | A escala de rating não está definida. Sem ela não dá para saber o que significa "abaixo de B" | negocio | supoe | RN-0007 |
| 3 | Faltam a integração com o SCR (acesso ao BACEN, autorização do cliente) e a API do bureau | tecnico | bloqueia | SEQ-0006 msgs 7-10; RNF-0002 |
| 3 | Não foi dito qual é o bureau contratado | negocio-vago | supoe | GLOSSARY.md "bureau"; RNF-0002 |
| 3 | O SCR é externo e pode não responder em 3 s. Não se sabe se cache ou pré-consulta no envio são aceitos | tecnico | supoe | RNF-0002 crit. 1 |
| 3 | Falta o timeout que caracteriza "a consulta não respondeu" | tecnico | supoe | RNF-0009 |
| 3 | Não se sabe como valorar cada garantia no cálculo da cobertura (aval, imóvel por laudo, recebíveis, aplicação, descontos) | negocio | bloqueia | RN-0007; SEQ-0006 msg 14 |
| 3 | Não se sabe o efeito de cobertura insuficiente: é só um indicador, ou bloqueia o parecer favorável ou o encaminhamento? | negocio | supoe | RN-0007; SEQ-0006 msg 16 |
| 3 | A regra de garantia para rating A ou B ("na maioria dos casos só o aval") não virou requisito | negocio | supoe | TRN-0001 #25 |
| 3 | A estrutura do parecer não está definida (favorável, desfavorável, campos além de nome, data e justificativa). Também não se sabe se parecer desfavorável segue para a alçada mesmo assim, já que WFL-0002 t3-t5 sempre segue | negocio | bloqueia | RNF-0004; WFL-0002 t3-t5 |
| 3 | A devolução por documentação (WFL-0002 t2) não tem ator, não tem requisito e não tem motivo, mas o painel do RNF-0011 conta essas devoluções | negocio | supoe | WFL-0002 t2; RNF-0011 crit. 2 |
| 3 | Não se sabe se o analista pode começar a análise antes do rating atual chegar (proposta enviada na janela do lote) | negocio | supoe | PRC-0002 #6; RF-0001 crit. 2 |
| 3 | Falta definir como as propostas são distribuídas entre os analistas (fila, atribuição) | negocio | supoe | SEQ-0006; nenhum requisito |
| 4 | A fonte é uma planilha trimestral. Não há sistema nem API do acompanhamento de covenants, embora SEQ-0006 o trate como "Banco de dados" | negocio-vago | bloqueia | DEC-0005; SEQ-0006 msg 17; RF-0004 |
| 4 | Não se sabe onde estão cadastrados os covenants de cada limite (quais indicadores, quais limites) | negocio-vago | supoe | RF-0004; GLOSSARY.md "covenant financeiro" |
| 4 | "No período" não está definido: desde a última concessão? últimos 12 meses? | negocio | supoe | RF-0004 |
| 4 | Dado com defasagem de até um trimestre: não se sabe se isso é aceitável ou se é preciso marcar a data-base no parecer | negocio | supoe | RF-0004; TRN-0001 #34 |
| 4 | O glossário ainda diz "falta confirmar" o dono dos covenants, mas DEC-0005 já resolveu | achavel | supoe | GLOSSARY.md "monitoramento da carteira" x DEC-0005 |
| 5 | RN-0002 diz que a alçada depende do valor e do rating, mas só há regra por valor | negocio | supoe | RN-0002; TRN-0001 #12 |
| 5 | Não se sabe qual valor define a alçada: o limite proposto, o limite atual ou a exposição total do cliente | negocio | supoe | RN-0002, RN-0004 |
| 5 | DEC-0001 depende de "confirmar na política de alçadas vigente". PRG-0001 tem `evidencia: null`, então não há registro de que a confirmação aconteceu | achavel | supoe | DEC-0001; PRG-0001 |
| 5 | Os termos "comitê de crédito" e "prazo de parecer" no glossário ainda dizem "divergente, deve ser confirmado", contradizendo DEC-0001 e DEC-0002 | achavel | supoe | GLOSSARY.md x DEC-0001, DEC-0002 |
| 5 | Não se sabe como o comitê, que é um colegiado, registra a decisão (secretário, votos, quórum), nem como RNF-0007 se aplica a ele | negocio | bloqueia | SEQ-0007 msgs 9-12; RNF-0007 |
| 5 | Ordem divergente: PRC-0002 #15-#16 devolve o parecer ao gerente antes da alçada, WFL-0002 t3-t5 vai do parecer direto para a alçada. Não se sabe quem dispara o encaminhamento | negocio | supoe | PRC-0002 x WFL-0002 |
| 5 | Quando o gerente geral montou a proposta, não se sabe quem é "outro aprovador da alçada" (substituto, outra agência, regional?) | negocio | supoe | RNF-0007 crit. 1 |
| 5 | RF-0005 só notifica decisões do comitê, mas WFL-0002 permite aprovação com condição e reprovação na agência e na regional | negocio | supoe | RF-0005; WFL-0002 t7, t8, t10, t11 |
| 5 | Faltam o canal da notificação "na hora" (e-mail, push, dentro da plataforma) e o tempo máximo | negocio | supoe | RF-0005; JOR-0002 #11 |
| 5 | "Reprovada" é estado final no WFL-0002, mas tem a transição 16 de reenvio. PRC-0002 #23 termina o processo ali | negocio | supoe | WFL-0002 t16; PRC-0002 #23 |
| 5 | O reenvio ajustado refaz a análise inteira do Crédito (PRC-0002 #26 volta ao #3) ou volta direto para a alçada? | negocio | supoe | PRC-0002 #26; WFL-0002 t15 |
| 5 | Falta decidir se o reenvio é uma nova versão da mesma proposta ou uma proposta nova, e como fica o histórico | tecnico | supoe | RF-0006 |
| 5 | RN-0008 está aprovado com prioridade `wont`. Na prática, só se implementa a ausência do fluxo simplificado, coberta pelo critério 1 | achavel | supoe | RN-0008 |
| 6 | Não há nenhum artefato sobre o sistema de contratos e a assinatura, nem sobre como o limite é efetivado no core de crédito | tecnico | bloqueia | SEQ-0007 msg 15; JOR-0002 #13 (canal "não informado") |
| 6 | Aprovações da agência e da regional não têm validade definida. WFL-0002 t17 fala em "aprovação vigente" sem dizer qual é | negocio | supoe | RN-0009; WFL-0002 t17 |
| 6 | PRC-0002 #20 leva a decisão da agência ou da regional direto à confirmação ao cliente (#28), sem formalização. WFL-0002 exige formalizar | negocio | supoe | PRC-0002 #20 x WFL-0002 t17 |
| 6 | A volta para análise acontece sozinha no dia 91 (WFL-0002 t18, sem ator) ou só quando o gerente tenta formalizar (RN-0009 crit. 1)? | negocio | supoe | RN-0009; WFL-0002 t18 |
| 6 | Ao voltar para análise, PRC-0002 #27 recalcula o rating (#5) e WFL-0002 vai para "Em análise". Não se sabe se o prazo de 5 dias recomeça | negocio | supoe | PRC-0002 #27; WFL-0002 t18 |
| 6 | Faltam o canal e o conteúdo da confirmação ao cliente | negocio | supoe | RF-0007; JOR-0002 #14 (canal "não informado") |
| 7 | O escopo dos parâmetros está espalhado. RNF-0010 cita alçada, cobertura e validade, mas a antecedência do aviso (DEC-0003), o prazo de parecer ("definido pela área", RNF-0011) e a lista do Simples (SEQ-0009) também são parâmetros | achavel | supoe | RNF-0010; DEC-0003; RNF-0011; SEQ-0009 |
| 7 | Não se sabe quem é o "usuário autorizado" nem se a alteração de parâmetro exige dupla aprovação | negocio | supoe | RNF-0010; SEQ-0009 msg 1 |
| 7 | "Novas propostas seguem o novo valor": não está definido se "nova" é a criada ou a enviada depois da mudança. Também não se sabe como ficam as propostas em andamento | negocio | supoe | RNF-0010 crit. 1 |
| 7 | "Percentual mínimo de cobertura por rating": é uma tabela por faixa de rating ou um único valor para "abaixo de B"? | negocio | supoe | RNF-0010; RN-0007 |
| 8 | Falta a integração com o internet banking PJ (API, autenticação do cliente, quem faz a tela). SEQ-0008 trata o internet banking como sistema interno sem detalhe | tecnico | bloqueia | SEQ-0008; RF-0003 |
| 8 | Não se sabe quais etapas o cliente vê e com que nomes. Os estados do WFL-0002 revelam a alçada e o comitê. O glossário proíbe "status sem definir as etapas", mas não as define | negocio | bloqueia | RF-0003; WFL-0002; GLOSSARY.md "etapa da proposta" |
| 8 | Não se sabe quais usuários da empresa no internet banking PJ podem ver a proposta | negocio | supoe | RF-0003 |
| 8 | Falta o calendário de dias úteis (feriados nacionais e locais) e o início da contagem: no envio, no recebimento ou após o rating na janela do lote? | tecnico | supoe | RN-0006; RNF-0011 |
| 8 | RN-0006 é obrigação do Crédito, não do sistema. O comportamento implementável é só o alerta do RNF-0011 e o prazo do acordo vigente (DEC-0008) | achavel | supoe | RN-0006; DEC-0008; SEQ-0006 msgs 21-22 |
| 8 | Não se sabe quem é o "responsável no Crédito" que recebe o alerta (analista atribuído, coordenador?) | negocio | supoe | RNF-0011 crit. 1; SEQ-0006 msg 21 |
| 8 | O painel não tem definição: métricas, filtros, período e quem acessa | negocio | supoe | RNF-0011 crit. 2; SEQ-0010 |

## Artefatos úteis e inúteis

**Úteis**
- `entrevistas/ENT-0001/desfecho.md`: reúne num só lugar todos os requisitos aprovados com critérios Gherkin e as decisões vigentes. É a melhor porta de entrada.
- `workflows/WFL-0002.md`: estados e transições com condição e ator. Vira quase direto a máquina de estados da proposta.
- `processos/PRC-0002.md`: o fluxo ponta a ponta com responsável por etapa. Também mostrou as divergências com o WFL-0002.
- `sequencias/SEQ-0006.md` e `SEQ-0007.md`: mostram as integrações (motor de rating, SCR, bureau, covenants) e os ramos de segregação e de validade.
- `decisoes/DEC-*.md` e `perguntas/PRG-*.yaml`: o contexto cita os segmentos da transcrição, e os campos `evidencia: null` revelam o que não foi confirmado.
- `entrevistas/ENT-0001/TRN-0001.md`: curta, numerada e com quem fala. Serviu para desempatar RF-0002 x RN-0001.
- Front matter dos `requisitos/*.md`: as fontes com o trecho literal permitem rastrear cada regra.

**Inúteis ou ruído**
- `questionarios/ENT-0001-rodada-0*.md`: só repetem as PRG e estão com as respostas vazias.
- `GLOSSARY.md`: útil para os termos, mas está desatualizado (comitê, prazo de parecer e monitoramento ainda aparecem como "divergente/a confirmar") e contradiz as decisões.
- PRC-0001, SEQ-0001..0004, WFL-0001 e JOR-0001 exportados na tag: não são insumo, mas estão misturados com os definitivos e confundem.
- `.bpmn`, `.mmd` e `.json` dos diagramas: duplicam o `.md` e não acrescentam nada para planejar.
- `auditoria/eventos.jsonl` e `entrevistas/ENT-0001/analise.md`: metadados de processo e de prompt, sem informação de produto.
- JOR-0002: as notas de satisfação não ajudam a construir. O único ganho foi expor "canal não informado".
- PRG-0009..0013 e DEC-0009..0013: são RNFs sugeridos pelo modelo e aceitos "como está", com a recomendação copiada palavra por palavra e respondidos pela mesma pessoa. Dão pouca evidência de validação real pela área.

## Contexto das transcrições

A transcrição completa tem contexto suficiente, porque cada segmento traz quem fala e a ordem é contínua. O problema aparece quando um requisito ou decisão cita um segmento isolado: várias respostas curtas só fazem sentido com a pergunta anterior.

- `TRN-0001 #32` ("Claro, só a etapa."): sozinha não diz nada. Depende de #30 (status no internet banking PJ) e #31 (não mostrar o rating). É a base de RF-0003 e RNF-0001.
- `TRN-0001 #36` ("Boa pergunta. Acho que é o monitoramento, mas preciso confirmar."): só se entende com a pergunta de #35 (Risco de Crédito da diretoria ou monitoramento da carteira?). Mesmo assim, DEC-0005 transformou esse "acho" em fato.
- `TRN-0001 #50` ("Exatamente, isso não pode entrar como regra ainda."): o "isso" é o fluxo simplificado de #48, confirmado pela pergunta de #49. É a base de RN-0008.

Também falta contexto nas respostas aos questionários: elas não têm transcrição nem evidência (`evidencia: null` em PRG-0001), então não há como saber se a área de fato confirmou os valores ou só aceitou a recomendação.