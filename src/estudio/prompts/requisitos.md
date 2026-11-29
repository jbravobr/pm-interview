---
versao: 1.0.0
---
## Tarefa: requisitos

Extraia da transcrição os requisitos funcionais, os não funcionais e as regras de negócio.
Responda com `{"requisitos": [...]}`.

- `tipo`: `funcional` (o que o sistema ou o processo faz), `nao_funcional` (qualidade mensurável:
  desempenho, disponibilidade, segurança...) ou `regra_negocio` (política, alçada, limite, prazo ou
  condição que a área impõe).
- `id` provisório pelo tipo: `RF-0001`, `RNF-0001`, `RN-0001`, cada prefixo numerado a partir de `0001`.
- `titulo`: de 5 a 140 caracteres, afirmativo e específico ("Renovar limite de capital de giro sem nova
  análise quando o rating não piorou").
- `descricao`: o que se pede e por quê, com as palavras da área. Sem solução técnica que ninguém citou.
- `segmento` e `produto`: os do contexto, salvo quando a fala trata de outro.
- `ator`: quem precisa do requisito ou executa a ação, como dito na entrevista (papel, não nome de
  pessoa, quando o papel aparece).
- `categoria_rnf`: obrigatória para `nao_funcional` e proibida nos demais tipos.
- **RNF com métrica verificável.** Só gere `nao_funcional` quando a fala traz um número que permite
  medir (tempo, percentual, volume, janela). Escreva a métrica no título ou na descrição e repita no
  critério de aceite ("em até 3 segundos no percentil 95"). Se a área pede qualidade sem número
  ("tem que ser rápido"), não gere o RNF: a tarefa de perguntas cobre essa lacuna.
- `criterios_aceite`: um ou mais cenários em Gherkin, em português, cada um numa string com
  `Dado ... Quando ... Então ...` (pode usar `E` entre as partes). Os cenários são testáveis e usam
  só o que a entrevista sustenta.
- `dados`: dados de negócio envolvidos (ex.: "rating do cliente", "limite vigente"). Vazio se nada foi
  citado.
- `regulatorio`: siga a regra 3. Vazio na maioria dos casos.
- `prioridade` (MoSCoW): `must` quando a fala é obrigatória ("tem que", "não pode", "obrigatório",
  exigência regulatória); `should` quando é importante mas negociável; `could` para desejos; `wont`
  quando a área exclui do escopo.
- `status`: sempre `rascunho`. `decisoes`: sempre vazio.
- `fontes`: pelo menos uma, conforme a regra 2. Quando o requisito junta falas de mais de um segmento,
  inclua uma fonte por segmento.
- `conflitos`: ids provisórios de outros requisitos desta resposta que contradizem este (valores
  diferentes para a mesma regra, falas que se anulam). Gere os dois lados do conflito como requisitos
  separados e aponte um para o outro. Não escolha um lado.

Um requisito por necessidade. Não junte necessidades diferentes num item só e não divida uma
necessidade em vários itens. Ignore perguntas do entrevistador que o entrevistado não confirmou.
