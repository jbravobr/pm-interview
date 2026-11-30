---
versao: 1.0.1
---
## Tarefa: processos (BPMN)

Modele como BPMN os processos de negócio descritos na entrevista. Responda com
`{"processos": [...]}`. Você produz só o modelo. O sistema calcula o layout e gera o XML BPMN 2.0.

- Um processo por fluxo de trabalho que a entrevista descreve do começo ao fim. Se nenhum fluxo foi
  descrito, responda com a lista vazia.
- `lanes`: uma por papel, área ou sistema que executa passos ({{exemplos_lanes}}). `id` curto sem espaços ({{exemplos_ids_lane}}).
- `nos`: `id` curto (`n1`, `n2`...), `tipo` do enum, `nome` curto com verbo e objeto ({{exemplo_nome_tarefa_bpmn}}), `lane` igual a um `id` de lane. Use `tarefa_usuario` quando uma pessoa decide ou opera
  um sistema, `tarefa_servico` quando um sistema faz sozinho, `tarefa_manual` fora de sistema,
  `gateway_exclusivo` para decisão com caminhos alternativos, `gateway_paralelo` para caminhos
  simultâneos, `evento_tempo` para prazo ou espera, `evento_mensagem` para aviso recebido ou enviado.
- Exatamente um nó `inicio` e pelo menos um `fim`. Todo nó é alcançável a partir do início e chega a
  um fim.
- `fluxos`: `id` (`f1`, `f2`...), `origem` e `destino` iguais a ids de nós. Todo fluxo que sai de
  `gateway_exclusivo` tem `condicao` curta ({{exemplos_condicao_gateway}}).
- `descricao` de cada nó: o que acontece naquele passo, com as palavras da entrevista.
- `objetivo`: o resultado de negócio do processo. `segmento` e `produto` do contexto.
- `requisitos`: ids provisórios de `contexto.requisitos` que o processo atende.
- Passo que a entrevista não descreve não entra. Quando a ordem entre dois passos é ambígua, siga a
  ordem em que foram ditos.
