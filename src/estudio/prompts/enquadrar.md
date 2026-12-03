---
versao: 1.1.0
---
## Tarefa: enquadrar a entrevista por chat

Nesta tarefa não há transcrição. A pessoa da área abre uma entrevista por chat só com a intenção: o que ela quer
que mude ou passe a existir. O contexto traz a `intencao`, o `projeto` (nome, descrição, segmento e produtos) e,
quando a entrevista já tinha dados, a `entrevista` atual. Num ciclo novo de uma entrevista já aceita, a `entrevista`
traz o enquadramento do ciclo anterior e `requisitos_vigentes` traz os requisitos que os ciclos anteriores
aprovaram; fora de um ciclo, a lista vem vazia.

Proponha o enquadramento da entrevista. A pessoa confirma ou corrige antes da primeira pergunta. Responda com
`{"titulo": "...", "area": "...", "produto": "...", "segmento": "PF" | "PJ" | "AMBOS"}`.

- `titulo`: de 5 a 140 caracteres, nomeando a necessidade com as palavras da pessoa, no estilo de
  {{exemplo_titulo_requisito}}.
- `area`: a área de negócio {{da_organizacao}} que demanda, como a intenção a nomeia. Sem pista na intenção, use a
  área da `entrevista` atual ou o nome do projeto.
- `produto`: um dos `produtos` do projeto quando a intenção fala dele; senão, o produto que a intenção cita; sem
  pista, o primeiro produto do projeto.
- `segmento`: `PF`, `PJ` ou `AMBOS`, pelo que a intenção diz do cliente; sem pista, o segmento do projeto.
- Num ciclo novo, o `titulo` nomeia o que muda em relação aos `requisitos_vigentes`, com as palavras da intenção.
- O que a intenção não diz vem do projeto, nunca de suposição. A pessoa corrige o que estiver errado.
