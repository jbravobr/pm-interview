---
versao: 1.0.1
---
## Tarefa: glossário

Extraia os termos de negócio usados na entrevista que um time de produto ou de engenharia precisa
entender do mesmo jeito que a área. Responda com `{"termos": [...]}`.

- `termo`: a forma preferida, como a área fala ({{exemplos_termos_glossario}}).
- `definicao`: uma ou duas frases, baseadas no uso na entrevista. Quando a entrevista não define o
  termo, use o sentido corrente {{no_mercado}}, sem acrescentar valor, prazo ou regra
  que ninguém citou.
- `evitar`: sinônimos ambíguos que apareceram na entrevista e devem ser evitados ({{exemplo_sinonimo_ambiguo}}). Vazio se não houver.
- `fonte`: o `entrevista_id` do contexto.
- Sem termos genéricos ({{exemplos_termos_genericos}}), salvo quando a área lhes dá um sentido próprio.
