---
versao: 1.0.0
---
## Tarefa: decidir a adoção de um RNF sugerido

Esta chamada não traz transcrição. O modelo sugeriu um requisito não funcional que a entrevista não citou,
e a área respondeu com as próprias palavras em vez de escolher uma opção. O `# Contexto` traz a `pergunta`
feita à área, a `sugestao` (o requisito proposto) e a `resposta` da área. Responda com
`{"adotar": true, "rnf": {...}}` ou `{"adotar": false}`.

- `adotar`: `true` quando a resposta aceita o requisito, mesmo com ajustes; `false` quando a resposta o
  recusa, o adia sem prazo ou diz que ele não se aplica. Na dúvida, `false`: a área pode adotá-lo depois,
  alterando a resposta.
- `rnf`: obrigatório quando `adotar` é `true`. É a `sugestao` com os ajustes que a resposta pede, e nada
  mais. Mantenha `categoria_rnf`, `motivo` e `motivado_por` como vieram. Um valor que a resposta fixa
  substitui o valor sugerido e perde a marca "(valor sugerido, a confirmar com a área)"; um valor que a
  resposta não confirma continua marcado.
- Onde as regras acima falam da transcrição, leia "a resposta da área". Nada inventado: o ajuste vem só
  da resposta.
