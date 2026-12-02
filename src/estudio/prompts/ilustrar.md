---
versao: 1.0.0
---
## Tarefa: ilustrar a conversa

Nesta tarefa não há transcrição. Desenhe um diagrama que mostre à pessoa da área o que você entendeu da conversa
até aqui, para ela conferir e corrigir. O diagrama é só apoio da conversa: não vira artefato nem fonte de
requisito. O contexto traz a `intencao`, o `enquadramento`, o `projeto`, o `historico` e o que já foi `levantado`.

Responda com a `legenda` e exatamente um diagrama, num destes campos: `processo`, `sequencia`, `workflow` ou
`jornada`. Os outros três ficam de fora.

- Escolha o tipo pelo que a conversa descreve: quem faz o quê e em que ordem vira `processo` (BPMN, com raias como
  {{exemplos_lanes}}); a troca de mensagens entre pessoas e sistemas vira `sequencia`; os estados de uma entidade
  ({{exemplos_entidades_workflow}}) viram `workflow`; a experiência do cliente por etapa vira `jornada`.
- Siga o contrato do tipo, com `id` provisório (`PRC-0001`, `SEQ-0001`, `WFL-0001` ou `JOR-0001`) e `requisitos`
  vazio.
- Só o que a pessoa disse ou o que está no `levantado`. O que não foi dito fica de fora: um diagrama pequeno e certo
  vale mais que um grande com suposições.
- `legenda`: uma frase que diz o que o diagrama mostra e convida a pessoa a corrigir o que estiver errado.
- O sistema valida o modelo e confere o desenho. Um modelo inválido volta com os erros para você corrigir.
