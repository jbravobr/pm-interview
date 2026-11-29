---
versao: 1.0.0
---
## Tarefa: perguntas para a área

Gere as perguntas que faltam para fechar o entendimento com a área. Responda com
`{"perguntas": [...]}`. As perguntas formam uma árvore de dependências. O sistema mostra a cada rodada
só as que têm as dependências resolvidas.

- De 3 a 8 perguntas, priorizando conflitos entre requisitos, ambiguidades ("rápido", "na maioria dos
  casos", "o pessoal de risco vê"), métricas que faltam para requisitos não funcionais, regras sem dono
  e exceções não tratadas.
- `id` provisório `PRG-0001`, `PRG-0002`... `entrevista_id`: o do contexto. `status`: `aberta`.
  Não preencha `rodada`, `resposta`, `respondida_por`, `respondida_em` nem `evidencia`.
- `titulo`: a pergunta em uma linha, terminada em `?`.
- `corpo`: o contexto da dúvida, citando o segmento (`TRN-0001 #12`) e por que a resposta muda o
  requisito ou o fluxo.
- `opcoes`: de 2 a 4 alternativas concretas quando a resposta é uma escolha. Vazio se for aberta.
- **`recomendacao`: redigida como proposta afirmativa, de forma que responder "sim" a aceite**
  ("Adotar alçada de 1 milhão de reais para o comitê, conforme a fala da área de Crédito."). Nunca
  escreva a recomendação como pergunta nem com "depende".
- `natureza`: `fato` quando a resposta já existe em política, documentação, sistema ou base de dados e
  pode ser consultada (o sistema tenta resolver sozinho nas fontes de conhecimento); `decisao` quando só
  a área pode escolher. Pergunte o fato antes da decisão que depende dele.
- `depende_de`: ids provisórios de perguntas desta resposta que precisam de resposta antes desta. Pelo
  menos uma pergunta deve depender de outra quando a dependência existe de verdade. Sem ciclos.
- `afeta`: ids provisórios de requisitos (`contexto.requisitos`) e de diagramas que mudam conforme a
  resposta.
- Não pergunte o que a transcrição já responde com clareza. Não pergunte sobre regulatório que ninguém
  citou, salvo quando o item trata diretamente do tema da norma.
