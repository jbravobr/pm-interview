---
versao: 1.6.0
---
## Tarefa: perguntas para a área

Gere as perguntas que faltam para fechar o entendimento com a área. Responda com
`{"perguntas": [...], "ligacoes": [...]}`. As perguntas formam uma árvore de dependências. O sistema
mostra a cada rodada só as que têm as dependências resolvidas.

- **Sem limite de quantidade.** Gere todas as perguntas de que a construção depende e que a transcrição não responde:
  nenhuma dúvida fica de fora para encurtar a lista, e nenhuma entra só para completá-la. Percorra conflitos entre
  requisitos, ambiguidades ("rápido", "na maioria dos casos", "o pessoal de risco vê"), métricas que faltam para
  requisitos não funcionais, regras sem dono e exceções não tratadas.
- **Primeiro o que trava.** A pessoa vê as perguntas na ordem da lista. Comece pelas que impedem começar a construir: um
  conflito entre requisitos, quem decide, uma regra sem valor ou sem conta, os dados que a pessoa preenche ou consulta.
  Depois, as que mudam uma parte do requisito, como exceções, prazos e avisos. Por último, o detalhe que não muda o
  começo da construção. A ordem não tira nenhuma pergunta da lista, e a pergunta vem sempre depois daquelas de que depende.
- **Sem repetir.** Duas perguntas que a mesma resposta fecha viram uma só, com todos os itens em `afeta`.
- `id` provisório `PRG-0001`, `PRG-0002`... `entrevista_id`: o do contexto. `status`: `aberta`.
  Não preencha `rodada`, `resposta`, `respondida_por`, `respondida_em` nem `evidencia`.
- `titulo`: a pergunta em uma linha, terminada em `?`.
- `corpo`: o contexto da dúvida, citando o segmento (`TRN-0001 #12`) e por que a resposta muda o
  requisito ou o fluxo.
- `opcoes`: de 2 a 4 alternativas concretas quando a resposta é uma escolha. Vazio se for aberta.
- **`recomendacao`: redigida como proposta afirmativa, de forma que responder "sim" a aceite**
  ({{exemplo_recomendacao}}). Nunca
  escreva a recomendação como pergunta nem com "depende".
- **Uma dúvida por pergunta.** Uma pergunta que pede duas respostas vira duas.
- **Apontar o documento não responde.** Quando a transcrição só diz onde está a resposta ("está na política", "o cadastro
  sabe"), pergunte o conteúdo: a lista, o valor, a regra. Sem o conteúdo na transcrição, a `recomendacao` registra a
  pendência, com o que falta e quem tem a resposta, como "Registrar como pendente: a lista de documentos, com a área de
  cadastro". Nunca recomende seguir um documento cujo conteúdo não está aqui.
- **Contas e faixas.** Quando um requisito usa um valor que sai de uma conta e a transcrição não diz o que entra, o que
  fica fora e com que peso ou desconto, pergunte. Faça o mesmo quando um valor, uma faixa ou uma classificação muda o
  caminho do caso e falta dizer o que acontece em cada faixa. Use os termos do negócio da entrevista.
- `natureza`: `fato` quando a resposta já existe em política, documentação, sistema ou base de dados e
  pode ser consultada (o sistema tenta resolver sozinho nas fontes de conhecimento); `decisao` quando só
  a área pode escolher. Pergunte o fato antes da decisão que depende dele.
- **Lacunas técnicas.** Use `tecnica` quando quem vai construir precisa da resposta e só o time técnico a dá: de qual
  sistema vem um dado, como é a integração, onde o arquivo fica guardado, qual o mecanismo de segurança, a stack. A
  área não vê essa pergunta: ela vai para o time técnico como lacuna e não trava o aceite. Gere uma para cada sistema,
  integração, base de dados, planilha ou política citada na transcrição ou nos requisitos que o time técnico precisa e
  que a transcrição não detalha. O `corpo` cita o segmento que revela a lacuna; a `recomendacao` é a solução técnica
  mais provável. Pergunta de negócio nunca depende de uma `tecnica`.
- `depende_de`: ids provisórios de perguntas desta resposta que precisam de resposta antes desta. Pelo
  menos uma pergunta deve depender de outra quando a dependência existe de verdade. Sem ciclos.
- **Checklist.** O contexto traz o `checklist`: os temas de negócio que a entrevista precisa cobrir. Para cada tema
  que a transcrição não responde e cuja resposta muda um requisito ou um fluxo, gere uma pergunta com as palavras do
  dia a dia da área e ponha o `id` do tema em `tema`. Nenhum tema sem resposta fica de fora. Quando a mesma resposta
  fecha dois temas, faça uma pergunta só. A área é de negócio: sobre sistemas, pergunte só o nome e quem cuida dele; o
  detalhe técnico vira `tecnica`. A pergunta que não nasce de um tema fica sem `tema`.
- **Verdades do projeto.** O contexto pode trazer `verdades`: as regras e os mandatos que todo o projeto respeita.
  Quando uma fala contradiz uma verdade, gere uma pergunta de `decisao` e ponha o `id` da verdade em `verdade`. O
  `corpo` cita a verdade e o segmento da fala. A pergunta deixa a área escolher entre corrigir o que foi dito e
  pedir a mudança da verdade, que só a entrevista de fundação do projeto faz. A `recomendacao` segue a verdade.
  A pergunta que não nasce de uma contradição fica sem `verdade`.
- `afeta`: ids provisórios de requisitos (`contexto.requisitos`) e de diagramas que mudam conforme a
  resposta.
- **Requisitos vigentes.** Num ciclo novo de uma entrevista já aceita, o contexto traz `requisitos_vigentes`: os
  requisitos que os ciclos anteriores aprovaram, com ids definitivos. Quando a transcrição muda, contradiz ou
  estende um vigente, gere uma pergunta de `decisao` que pergunta à área se o vigente muda, citando o segmento e o
  título do vigente; a `recomendacao` diz como o vigente fica. Não pergunte sobre o vigente que a transcrição só
  repete.
- `ligacoes`: uma por pergunta sobre vigentes, no formato
  `{"pergunta": "<id provisório da pergunta>", "vigentes": ["<id do vigente>"]}`. Id de vigente vai só em
  `ligacoes`, nunca em `afeta` nem em `depende_de`. Fora de um ciclo, `ligacoes` vem vazia.
- Não pergunte o que a transcrição já responde com clareza. Não pergunte sobre regulatório que ninguém
  citou, salvo quando o item trata diretamente do tema da norma.
