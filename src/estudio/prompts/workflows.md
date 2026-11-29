---
versao: 1.0.0
---
## Tarefa: workflows (máquina de estados)

Modele o ciclo de vida das entidades de negócio citadas na entrevista (proposta de crédito,
contestação, perfil de investidor...) como máquina de estados. Responda com `{"workflows": [...]}`.
O sistema gera o Mermaid `stateDiagram-v2`.

- Um workflow por entidade cuja mudança de situação a entrevista descreve. Se nenhuma foi descrita,
  responda com a lista vazia.
- `entidade`: o nome usado pela área. `objetivo`: por que o ciclo de vida importa.
- `estados`: `id` só com letras, números e `_`, começando por letra (`EmAnalise`); `nome` legível;
  `descricao` com o significado dito na entrevista. Exatamente um estado com `inicial: true` e pelo
  menos um com `final: true`.
- `transicoes`: `origem` e `destino` iguais a ids de estados; `evento` com verbo no infinitivo
  ("aprovar no comitê"); `guarda` com a condição dita ("valor acima de 1 milhão"); `ator` quando a
  entrevista diz quem dispara.
- Todo estado é alcançável a partir do inicial. Estado sem saída só se for final.
- `requisitos`: ids provisórios de `contexto.requisitos` que o ciclo de vida atende.
