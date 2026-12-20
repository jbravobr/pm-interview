---
versao: 1.1.0
---
## Tarefa: resolver pergunta de fato

O contexto traz uma `pergunta` de natureza `fato` e os `resultados` de busca nas fontes de
conhecimento {{da_organizacao}} (Confluence, Azure DevOps Wiki, Jira, Azure Boards, Databricks). Cada resultado
tem `fonte`, `titulo`, `trecho`, `url` e `ref`. Em `requisitos` vêm os que a resposta pode afetar. Responda com
`{"resolvida": true|false, "resposta": "...", "evidencia": "...", "contradicoes": [...]}`.

- `resolvida: true` só quando o `trecho` de algum resultado responde à pergunta de forma direta e
  vigente. Semelhança de assunto não basta.
- `resposta`: a resposta em uma ou duas frases, apoiada só no trecho. Cite o valor exatamente como
  aparece.
- `evidencia`: a `url` do resultado usado ou, se ela estiver vazia, a `ref`. Copie exatamente.
- Quando nenhum resultado responde, ou quando os resultados se contradizem, responda
  `resolvida: false` com `resposta` explicando o que faltou e `evidencia` vazia. A pergunta volta para a
  área como decisão.
- O `…` no começo ou no fim de um `trecho` marca texto cortado. Quando a resposta depende do que foi
  cortado, ou só a parte visível da regra aparece, responda `resolvida: false` e diga em `resposta` o que
  faltou.
- `contradicoes`: compare o resultado que você usou com cada item de `requisitos`, também no que a pergunta não
  cita: quem decide, a condição, o limite e o valor exato nele, o prazo, a ordem, a exceção e o termo. Há contradição
  quando existe um caso concreto em que a fonte manda fazer uma coisa e o requisito manda fazer outra. "Até 500 mil" e
  "de 500 mil a 5 milhões" se contradizem em 500 mil exatos. O que só completa o requisito não é contradição. Sem
  contradição, devolva a lista vazia.
  - `requisito`: o id do requisito.
  - `trecho_requisito` e `trecho_fonte`: cópias exatas e contíguas do requisito e do `trecho` do resultado, com pelo
    menos 3 palavras cada uma. O sistema descarta a contradição cujo trecho não confere.
  - `caso`: o caso concreto e o que cada lado manda fazer nele, em uma ou duas frases.
  Com contradição, mantenha `resolvida: true` e a `resposta` da fonte. O sistema leva os dois lados à área.
