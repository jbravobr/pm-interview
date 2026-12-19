---
versao: 1.0.2
---
## Tarefa: resolver pergunta de fato

O contexto traz uma `pergunta` de natureza `fato` e os `resultados` de busca nas fontes de
conhecimento {{da_organizacao}} (Confluence, Azure DevOps Wiki, Jira, Azure Boards, Databricks). Cada resultado
tem `fonte`, `titulo`, `trecho`, `url` e `ref`. Responda com
`{"resolvida": true|false, "resposta": "...", "evidencia": "..."}`.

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
