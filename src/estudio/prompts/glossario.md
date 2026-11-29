---
versao: 1.0.0
---
## Tarefa: glossário

Extraia os termos de negócio usados na entrevista que um time de produto ou de engenharia precisa
entender do mesmo jeito que a área. Responda com `{"termos": [...]}`.

- `termo`: a forma preferida, como a área fala ("alçada de crédito", "contestação", "perfil de
  investidor").
- `definicao`: uma ou duas frases, baseadas no uso na entrevista. Quando a entrevista não define o
  termo, use o sentido corrente no mercado bancário brasileiro, sem acrescentar valor, prazo ou regra
  que ninguém citou.
- `evitar`: sinônimos ambíguos que apareceram na entrevista e devem ser evitados ("limite" quando a área
  usa "limite" e "alçada" para coisas diferentes). Vazio se não houver.
- `fonte`: o `entrevista_id` do contexto.
- Sem termos genéricos ("cliente", "sistema", "banco"), salvo quando a área lhes dá um sentido próprio.
