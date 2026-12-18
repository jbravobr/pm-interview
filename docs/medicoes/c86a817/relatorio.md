## Fatias

Leitura feita na tag `aceite/ENT-0001`, pela cópia em `tags/aceite-ENT-0001/`. Usei como insumo o `desfecho.md`, os 26 requisitos aprovados e os diagramas definitivos PRC-0002, SEQ-0005 a SEQ-0009, WFL-0002 e JOR-0002. Os ADRs e perguntas entraram só como contexto das decisões citadas pelos requisitos.

| # | Fatia | O que entrega | Requisitos |
|---|---|---|---|
| 1 | Fundação da plataforma de crédito | Identidade e perfis, controle de acesso, máscara de CPF, cadastro de parâmetros com histórico, trilha de auditoria que não pode ser alterada, operação 24x7 | RNF-0006, RNF-0005, RNF-0009, RNF-0008 (base), RNF-0003 (CA 1 e 2) |
| 2 | Aviso de vencimento, montagem e envio da proposta | Rotina que acha os vencimentos e avisa o gerente; tela de proposta; anexos; bloqueio de envio conforme o regime tributário | RF-0001, RF-0003, RN-0001, RNF-0003 (CA 1 e 2) |
| 3 | Análise no Crédito: rating, endividamento e garantias | Integração com o motor de rating e "rating pendente"; rating anterior e atual lado a lado; consultas ao SCR e ao bureau com nova tentativa; reavaliação das garantias | RF-0002, RNF-0002, RNF-0010, RN-0007, RNF-0003 (CA 3 e 4), RNF-0005 (na tela do analista) |
| 4 | Covenants, parecer e prazo do parecer | Verificação de covenant pela planilha; registro do parecer; contagem de 5 dias úteis com corte às 18h; alerta e painel da coordenação | RF-0005, RNF-0004, RN-0006, RNF-0011 |
| 5 | Encaminhamento por alçada e registro da decisão | Roteamento por valor (gerente geral da agência, alçada regional ou comitê); quem solicita não aprova; registro da decisão que não pode ser alterado | RN-0002, RN-0004, RN-0008, RNF-0007, RNF-0008 |
| 6 | Notificação da decisão e reenvio ajustado | Notificação na hora com a condição escrita; reenvio com os dados já preenchidos | RF-0006, RF-0007 |
| 7 | Formalização e confirmação ao cliente | Validade de 90 dias da aprovação do comitê; volta para análise; "Limite renovado"; confirmação ao cliente | RN-0009, RF-0008 |
| 8 | Acompanhamento no internet banking PJ | As 4 etapas visíveis só para representante ou administrador, sem o rating | RF-0004, RNF-0001 |

Ordem sugerida: 1 → 2 → 3 → 4 → 5 → 6 → 7. A fatia 8 pode correr em paralelo a partir da 5.

## Lacunas

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|
| 1 | Não há stack, arquitetura, hospedagem nem padrão de integração. O `AGENTS.md` diz "Lacunas técnicas: Nenhum", mas nenhuma lacuna técnica foi levantada | tecnico | bloqueia | AGENTS.md (seção Lacunas técnicas) |
| 1 | A política de segurança cibernética do banco não está no repositório. O único critério de RNF-0006 ("atende às regras de acesso da política") não dá para verificar. Faltam também o provedor de identidade e o SSO | tecnico | bloqueia | RNF-0006; TRN-0001 #56 |
| 1 | Falta o catálogo de perfis e de onde vêm: gerente PJ, analista, gerente geral, alçada regional, membro do comitê, coordenação, auditoria interna, e quem é o "usuário autorizado" a mudar parâmetros | negocio | supoe | RNF-0009 CA1; RNF-0004 CA2; RNF-0005 |
| 1 | O prazo de guarda do parecer e das decisões não foi confirmado: "acho que cinco anos, mas o jurídico sabe" | negocio-vago | supoe | RNF-0004 (descrição); TRN-0001 #53 |
| 1 | Não está definido o mecanismo que impede alterar o registro (banco só de acréscimo, hash, WORM), nem se o DBA também fica impedido ou só o "usuário operacional" | tecnico | supoe | RNF-0008 CA2 |
| 1 | O "24x7" não tem meta em % de disponibilidade, RTO ou janela de manutenção da própria plataforma | tecnico | supoe | RNF-0003 |
| 1 | O formato da máscara do CPF não está definido. A máscara vale para avalistas? O glossário diz "sócios e avalistas", RNF-0005 diz só sócios | negocio | supoe | RNF-0005; desfecho.md (glossário "CPF mascarado") |
| 1 | Na lista de parâmetros de RNF-0009 não entram o prazo do parecer (5 dias e corte às 18h) nem o prazo do alerta de RNF-0011, que fala em "prazo parametrizado" | negocio | supoe | RNF-0009; RNF-0011 CA1; RN-0006 CA4 |
| 2 | Não se sabe de onde vêm os limites vigentes, as datas de vencimento e o gerente responsável pela carteira (core de crédito? qual API?) | tecnico | bloqueia | RF-0001; PRC-0002 etapa 1 |
| 2 | Não se sabe de onde vêm CNPJ, regime tributário (Simples ou não), segmento corporate, sócios e avalistas | tecnico | bloqueia | RN-0001; RF-0003; RNF-0005 |
| 2 | Nenhum artefato define os campos da proposta: valor, prazo, taxa, garantias oferecidas, finalidade | negocio | bloqueia | RF-0007 ("dados da proposta"); SEQ-0005 #2 |
| 2 | Não se sabe quais dados hoje são "copiados de uma tela para outra" e que deveriam vir preenchidos, nem de quais sistemas | negocio-vago | supoe | TRN-0001 #6 |
| 2 | A lista de documentos do Simples (norma interna de Cadastro PJ) não está no repositório. Só se sabe quem é a dona | negocio | bloqueia | DEC-0004; RN-0001 CA4 e CA5 |
| 2 | Não está definido como o sistema sabe que o faturamento está "assinado pelo contador" e o contrato social "atualizado" se ele só confere se o anexo existe. Precisa de tipo de documento? Declaração do gerente? | negocio | supoe | RN-0001 CA1; DEC-0010 |
| 2 | Não está claro onde fica o "parâmetro atual do aviso" de 90 dias para o segmento corporate, nem quem confirma o valor | negocio-vago | supoe | DEC-0003; RF-0001 CA2 |
| 2 | Não está definido o canal do aviso de vencimento (e-mail, fila na plataforma, push) | negocio | supoe | RF-0001; JOR-0002 passo 1 |
| 2 | Não estão definidos o repositório de documentos (GED), os formatos aceitos e o tamanho máximo dos anexos | tecnico | supoe | RF-0003; SEQ-0005 #2 |
| 2 | O tempo de 3 s para abrir e salvar a tela de proposta foi decidido, mas nenhum requisito aprovado o carrega | achavel | supoe | DEC-0005; SEQ-0005 #2 e #3 (DEC-0005 aponta para SEQ-0001, que não é insumo) |
| 3 | Faltam a API do motor de rating, o horário da janela de madrugada e um jeito de saber que o motor "está na janela" | tecnico | bloqueia | RNF-0003 CA3 e CA4; WFL-0002 transições 2 e 3; SEQ-0006 #1 e #2 |
| 3 | Não se sabe de onde vem o "rating da última concessão" (histórico de concessões) | tecnico | supoe | RF-0002 |
| 3 | A escala de rating não está definida. "Abaixo de B" quer dizer quais classes? | negocio | supoe | RN-0007 |
| 3 | Faltam a integração com o SCR (serviço, credenciais, autorização do cliente) e a API do bureau | tecnico | bloqueia | RNF-0002; SEQ-0006 #7 e #8 |
| 3 | Não se sabe qual bureau de crédito é usado | negocio-vago | supoe | RNF-0002; glossário "bureau de crédito" |
| 3 | Os 3 s dependem de um sistema de terceiros. Faltam o percentil, o timeout e se pode usar cache. O "tempo limite" de RNF-0010 não tem valor | tecnico | supoe | RNF-0002; RNF-0010 CA1 |
| 3 | Não está definido como valorar cada garantia (aval, imóvel, recebíveis) para calcular a cobertura, nem se quem calcula é o sistema ou o analista | negocio | supoe | RN-0007 |
| 3 | Cobertura insuficiente bloqueia o parecer ou só sinaliza? Para rating A ou B o aval vale "na maioria dos casos": quais são as exceções? | negocio | supoe | RN-0007 CA1; TRN-0001 #25 |
| 3 | Não há regra de distribuição das propostas entre analistas (fila, atribuição) | negocio | supoe | SEQ-0006 #3 |
| 3 | A consulta pendente impede o parecer? RNF-0010 CA2 diz só "indica", mas WFL-0002 (condição das transições 5 a 7) e SEQ-0006 #17 dizem que bloqueia | achavel | supoe | RNF-0010 CA2 × WFL-0002 #5 a #7; SEQ-0006 #17 |
| 4 | A planilha de covenants não tem local, formato, colunas nem chave da empresa. Também não se sabe se haverá uma integração ou se o analista sobe o arquivo | negocio-vago | bloqueia | RF-0005 CA3; DEC-0007; SEQ-0006 #12 |
| 4 | Não se sabe como a plataforma lê a planilha. Planilha não é API, e SEQ-0006 a trata como "banco de dados" | tecnico | bloqueia | SEQ-0006 #12 e #13 |
| 4 | O "período" da verificação de covenant não está definido (desde a última concessão? último trimestre?). Também não está definido o que fazer se a planilha, revisada uma vez por trimestre, estiver desatualizada | negocio | supoe | RF-0005; TRN-0001 #34 |
| 4 | Falta o calendário de dias úteis (feriados nacionais, estaduais ou municipais da agência) e o fuso do corte às 18h | negocio | supoe | RN-0006 CA1 e CA2 |
| 4 | Os 5 dias úteis só valem "depois de confirmados no documento do acordo", e essa confirmação não está registrada | negocio | supoe | DEC-0002; glossário "acordo de nível de serviço" ainda diz "em divergência" |
| 4 | A contagem do prazo reinicia, pausa ou continua quando o analista devolve a proposta ou quando ela volta por expiração? | negocio | supoe | WFL-0002 transições 4 e 20; RN-0006 CA3 |
| 4 | A devolução ao gerente por documento não conforme existe no WFL-0002, mas nenhum requisito aprovado a descreve: motivo obrigatório? notificação? | negocio | supoe | WFL-0002 transição 4 |
| 4 | O conteúdo do parecer além de nome, data e justificativa não está definido: recomendação, valor ou condição sugerida? | negocio | supoe | RNF-0004; SEQ-0006 #16 |
| 4 | O alerta à coordenação não tem canal nem destinatários. O "tempo médio por etapa" não diz quais etapas | negocio | supoe | RNF-0011 CA1 e CA2 |
| 5 | Pela RN-0002 a alçada "depende do valor do limite e do rating", mas nenhuma regra usa o rating | negocio | supoe | RN-0002 (descrição × CA); TRN-0001 #12 |
| 5 | O corte de 1 milhão para o comitê ainda precisa ser "confirmado na política de alçadas vigente" | negocio | supoe | DEC-0001 |
| 5 | Não está definido o valor de referência da alçada: o limite renovado, o aumento ou a exposição total do cliente ou do grupo? | negocio | supoe | RN-0002; RN-0004 |
| 5 | Não se sabe como o comitê (órgão colegiado) registra a decisão: quórum, membros, ata, quem lança na plataforma. A segregação de RNF-0007 vale para cada membro? | negocio | bloqueia | RN-0004; RNF-0007; SEQ-0007 #1 |
| 5 | Não se sabe quem é o gerente geral e a alçada regional de cada agência (hierarquia organizacional) | tecnico | supoe | RN-0002; SEQ-0006 #19 e #20 |
| 5 | Quem "encaminha" a proposta para efeito de RNF-0007? Só o gerente PJ ou também o analista que emitiu o parecer? | negocio | supoe | RNF-0007 |
| 5 | Os diagramas se contradizem. No PRC-0002 (etapas 16 e 17), agência e regional só aprovam e vão direto para a confirmação, sem formalização. O WFL-0002 (transições 9, 10, 12 e 13) permite reprovar e aprovar com condição | negocio | supoe | PRC-0002 etapas 16, 17 e 19 × WFL-0002 |
| 6 | RF-0006 e SEQ-0007 #5 só notificam decisões do comitê. Decisões de agência ou regional com condição ou reprovação também notificam? | negocio | supoe | RF-0006; SEQ-0007 #5; WFL-0002 nota "Reprovada" |
| 6 | Não estão definidos o canal nem a latência da notificação "na hora" (in-app, e-mail, push) | negocio | supoe | RF-0006 |
| 6 | A condição é texto livre ou estruturada (aumento de garantia, redução de prazo, outros)? | negocio | supoe | RF-0006; glossário "aprovação com condição" |
| 6 | No reenvio, não está definido o que pode ser editado, se os documentos são reaproveitados e se volta à mesma alçada ou passa de novo por toda a análise | negocio | supoe | RF-0007; PRC-0002 etapa 24 |
| 6 | "Reprovada" é estado final no WFL-0002 e ao mesmo tempo tem a transição 18 para "Em elaboração". Também falta a regra de quando a renovação é dada como não concluída | achavel | supoe | WFL-0002 (estado Reprovada × transição 18); PRC-0002 etapa 22 |
| 7 | Não se sabe onde o contrato é formalizado: na plataforma ou em outro sistema? É assinatura digital? A área sabe só o nome da etapa | negocio-vago | bloqueia | SEQ-0008 #1; glossário "formalização do contrato" |
| 7 | Falta a integração com o core para efetivar o limite renovado na conta movimento | tecnico | bloqueia | WFL-0002 transição 19; glossário "conta movimento" |
| 7 | A validade de 90 dias vale também para aprovações da agência e da regional, ou só do comitê? | negocio | supoe | RN-0009; WFL-0002 transição 19 |
| 7 | A expiração só é checada quando o gerente tenta formalizar ou também por rotina diária? Com qual analista a proposta volta? | achavel | supoe | SEQ-0008 #1 e #2; WFL-0002 transição 20 |
| 7 | A confirmação ao cliente não tem canal, conteúdo nem destinatário (representante, e-mail da tesouraria). JOR-0002 diz "não definido nos requisitos" | negocio | supoe | RF-0008; JOR-0002 passo 15 |
| 8 | Falta a integração com o internet banking PJ: quem expõe a API e se é push ou pull | tecnico | bloqueia | RF-0004; SEQ-0009 |
| 8 | Não se sabe de onde vêm os perfis "representante" e "administrador" do internet banking PJ | tecnico | supoe | RF-0004 CA1 e CA3; DEC-0008 |
| 8 | Os 10 estados do WFL-0002 não estão mapeados para as 4 etapas do cliente. Onde ficam "Rating pendente", "Em elaboração" após devolução, "Reprovada", "Aprovada com condição" e "Aprovada" aguardando formalização? A reprovação aparece como "Concluída"? | negocio | supoe | RF-0004 CA2; DEC-0008; WFL-0002 |

## Artefatos úteis e inúteis

**Mais úteis**
- `entrevistas/ENT-0001/desfecho.md`: concentra num só lugar os requisitos aprovados, as decisões vigentes e o glossário. Deu para planejar quase tudo só com ele.
- `workflows/WFL-0002.md`: é o único artefato com a máquina de estados completa e as condições de cada transição. Base direta do modelo de domínio.
- `sequencias/SEQ-0006.md`: o único que nomeia as integrações (motor de rating, SCR, bureau, planilha) e o ponto exato de cada validação.
- `sequencias/SEQ-0005.md`: é onde está o tempo de 3 s da tela de proposta, que não entrou em nenhum requisito.
- `decisoes/DEC-*.md`: o campo `contexto` explica a origem da dúvida. DEC-0001 e DEC-0002 mostram que as decisões ainda dependem de confirmação.
- Front matter de `requisitos/*.md`: as `fontes` com o trecho literal e o segmento permitem conferir na transcrição.
- `entrevistas/ENT-0001/TRN-0001.md`: curta, completa e numerada. Resolve o que é ambíguo.

**Pouco úteis ou ruído**
- `processos/PRC-0002.md`: ajuda a ver o fluxo, mas contradiz o WFL-0002 nas decisões de agência e regional e pula a formalização. Ler os dois atrapalha mais do que ajuda.
- PRC-0001, SEQ-0001 a SEQ-0004, WFL-0001 e JOR-0001: não são insumo, mas estão na tag. Além disso, DEC-0005 aponta para SEQ-0001, então é preciso abri-lo para entender a decisão.
- `GLOSSARY.md` e o glossário do desfecho: vários termos estão desatualizados e contradizem as decisões ("em divergência" para comitê e acordo, "provavelmente" para monitoramento, "ainda precisa ser confirmado" para o aviso).
- JOR-0002: as notas de satisfação de 1 a 5 não têm fonte na transcrição, e os canais estão vazios ou foram chutados ("gerente", "não definido").
- `.bpmn`, `.mmd` e `.json` dos diagramas: repetem o `.md` em outro formato e não acrescentam nada para planejar.
- PRG-0011 a PRG-0015 e DEC-0011 a DEC-0015: o mesmo texto repetido; a dependência de PRG-0001 a PRG-0010 não informa nada. A decisão é só "adotar como está".
- `questionarios/`, `analise.md`, `auditoria/eventos.jsonl` e `projeto.yaml`: são metadados do processo de levantamento e não dizem nada sobre o sistema.
- RN-0003 e RN-0005: estão rejeitados. Só servem para explicar a divergência que foi resolvida.

## Contexto das transcrições

No geral, o contexto é suficiente. A TRN-0001 é uma só, vem inteira e em ordem, e cada resposta fica logo abaixo da pergunta. O problema aparece quando um requisito ou decisão cita um único segmento: a resposta curta perde o sentido sem a pergunta. Exemplos:

- **TRN-0001 #36**: "Boa pergunta. Acho que é o monitoramento, mas preciso confirmar." Sem o #35 não se sabe qual alternativa foi descartada (Risco de Crédito da diretoria). Também não se vê que a DEC-0007 transformou um "acho" em fato.
- **TRN-0001 #48**: "Hoje passa." Só faz sentido com o #47 ("Tem que passar pelo mesmo caminho?"). É a origem da RN-0008.
- **TRN-0001 #32**: "Claro, só a etapa." Depende do #31 (não mostrar o rating) e do #30 (status no internet banking). É a base da RNF-0001.