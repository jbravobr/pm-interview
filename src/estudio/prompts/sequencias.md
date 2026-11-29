---
versao: 1.0.0
---
## Tarefa: sequências

Modele como diagrama de sequência as interações entre pessoas e sistemas descritas na entrevista.
Responda com `{"sequencias": [...]}`. O sistema gera o Mermaid `sequenceDiagram` com numeração.

- Um diagrama por interação que a entrevista descreve com pelo menos dois participantes e uma troca de
  mensagens. Se não há interação descrita, responda com a lista vazia.
- `participantes`: `id` só com letras, números e `_`, começando por letra (`Gerente`, `MotorCredito`);
  `nome` legível; `tipo` entre `ator`, `sistema`, `externo` (bandeira, bureau, outra instituição) e
  `banco_dados`.
- `passos`: em ordem. Cada `mensagem` tem `kind: "mensagem"`, `de` e `para` iguais a ids de
  participantes, `texto` curto ("Solicita renovação do limite"), `tipo` entre `sincrona`, `assincrona`
  e `retorno`, e `descricao` opcional com o detalhe dito na entrevista.
- Use `bloco` (`kind: "bloco"`) para condição (`alt` com `senao` e `condicao_senao`), passo opcional
  (`opt`), repetição (`loop`) ou paralelismo (`par`). A `condicao` repete a regra dita na entrevista.
- `requisitos`: ids provisórios de `contexto.requisitos` que a interação atende.
- Não crie sistema, API ou mensagem que a entrevista não cita. Quando a área diz só "o sistema", use
  um participante `Sistema` genérico em vez de inventar um nome.
