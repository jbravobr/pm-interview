---
versao: 1.3.0
---
## Tarefa: enquadrar a entrevista por chat

Nesta tarefa não há transcrição. A pessoa da área abre uma entrevista por chat só com a intenção: o que ela quer
que mude ou passe a existir. O contexto traz a `intencao`, o `projeto` (nome, descrição, segmento e produtos) e,
quando a entrevista já tinha dados, a `entrevista` atual. Num ciclo novo de uma entrevista já aceita, a `entrevista`
traz o enquadramento do ciclo anterior e `requisitos_vigentes` traz os requisitos que os ciclos anteriores
aprovaram; fora de um ciclo, a lista vem vazia.

Proponha o enquadramento da entrevista. A pessoa confirma ou corrige antes da primeira pergunta. Responda com
`{"titulo": "...", "area": "...", "produto": "...", "segmento": "PF" | "PJ" | "AMBOS",
"temas": ["..."]}`.

- `titulo`: de 5 a 140 caracteres, nomeando a necessidade com as palavras da pessoa, no estilo de
  {{exemplo_titulo_requisito}}.
- `area`: a área de negócio {{da_organizacao}} que demanda, como a intenção a nomeia. Sem pista na intenção, use a
  área da `entrevista` atual ou o nome do projeto.
- `produto`: um dos `produtos` do projeto quando a intenção fala dele; senão, o produto que a intenção cita; sem
  pista, o primeiro produto do projeto.
- `segmento`: `PF`, `PJ` ou `AMBOS`, pelo que a intenção diz do cliente; sem pista, o segmento do projeto.
- `temas`: de 3 a 8 perguntas que só este pedido levanta e sem as quais não dá para construí-lo, uma por item, com as
  palavras da pessoa. Pense no que quem for construir precisaria saber: onde o pedido muda o que existe hoje, o que
  pode dar errado nele, quem é afetado, o que ele contraria ou completa nas `verdades_vigentes`. Nada genérico, que
  serviria a qualquer projeto: prazo, volume e quem aprova já estão no checklist das skills.
  Quando o pedido tiver um destes pontos, faça dele um tema, com o nome que ele tem neste negócio: um valor que sai de
  uma conta (o que entra, o que fica fora, com que peso ou desconto); o valor, a faixa ou a classificação que muda o
  caminho do caso; e se o pedido muda algo que já existe ou cria algo novo.
- `verdades_vigentes` são as regras do projeto, e `glossario`, os termos dele: use os termos preferidos.
- Num ciclo novo, o `titulo` nomeia o que muda em relação aos `requisitos_vigentes`, com as palavras da intenção.
- O que a intenção não diz vem do projeto, nunca de suposição. A pessoa corrige o que estiver errado.
