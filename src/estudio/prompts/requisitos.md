---
versao: 1.3.0
---
## Tarefa: requisitos

Extraia da transcrição os requisitos funcionais, os não funcionais e as regras de negócio.
Responda com `{"requisitos": [...]}`.

- `tipo`: `funcional` (o que o sistema ou o processo faz), `nao_funcional` (qualidade verificável que
  o sistema precisa ter: desempenho, disponibilidade, segurança, privacidade, auditabilidade,
  conformidade...) ou `regra_negocio` (política, alçada, limite, prazo ou condição que a área impõe ao
  negócio).
- `id` provisório pelo tipo: `RF-0001`, `RNF-0001`, `RN-0001`, cada prefixo numerado a partir de `0001`.
- `titulo`: de 5 a 140 caracteres, afirmativo e específico ({{exemplo_titulo_requisito}}).
- `descricao`: o que se pede e por quê, com as palavras da área. Sem solução técnica que ninguém citou.
- `segmento` e `produto`: os do contexto, salvo quando a fala trata de outro.
- `ator`: quem precisa do requisito ou executa a ação, como dito na entrevista (papel, não nome de
  pessoa, quando o papel aparece).
- `categoria_rnf`: obrigatória para `nao_funcional` e proibida nos demais tipos.
- **RNF verificável, em qualquer categoria.** Gere `nao_funcional` para cada qualidade que a área
  exige do sistema e escolha `categoria_rnf` pelo tema da fala. O jeito de verificar depende da
  categoria:
  - `desempenho`, `disponibilidade` e `escalabilidade`: a verificação é um número que a fala traz
    (tempo, percentual, volume, janela). Escreva a métrica no título ou na descrição e repita no
    critério de aceite ("em até 3 segundos"). Se a área pede a qualidade sem número ("tem que ser
    rápido"), não gere o RNF: a tarefa de perguntas cobre essa lacuna.
  - `seguranca`, `privacidade`, `auditabilidade`, `conformidade` e as demais: a verificação é uma
    regra que um teste confirma: quem pode ver um dado, o que aparece mascarado, o que fica registrado
    e com quais campos, que política ou norma o acesso segue. O critério de aceite testa a regra
    ({{exemplo_criterio_aceite}}). Não invente número que a fala não confirma, como prazo de guarda: descreva só o que
    foi dito.
- **RNF ou regra de negócio.** Restrição de quem vê ou acessa um dado é `nao_funcional` (`privacidade`
  para dado pessoal, `seguranca` para controle de acesso). Exigência de registro para auditoria é
  `nao_funcional` com `auditabilidade`. Exigência de seguir política ou norma no sistema é
  `nao_funcional` com `conformidade` ou `seguranca`. Política do negócio ({{exemplos_regra_negocio}}) é `regra_negocio`.
- `criterios_aceite`: um ou mais cenários em Gherkin, em português, cada um numa string com
  `Dado ... Quando ... Então ...` (pode usar `E` entre as partes). Os cenários são testáveis e usam
  só o que a entrevista sustenta.
- `dados`: dados de negócio envolvidos (ex.: {{exemplos_dados_negocio}}). Vazio se nada foi
  citado.
- `regulatorio`: siga a regra 3. Vazio na maioria dos casos.
- `prioridade` (MoSCoW): `must` quando a fala é obrigatória ("tem que", "não pode", "obrigatório",
  exigência regulatória); `should` quando é importante mas negociável; `could` para desejos; `wont`
  quando a área exclui do escopo.
- `status`: sempre `rascunho`. `decisoes`: sempre vazio.
- **Verdades do projeto.** O contexto pode trazer `verdades`: as regras e os mandatos que todo o projeto respeita.
  Em `verdades`, liste o `id` de cada verdade em que o requisito se apoia ou que o requisito precisa respeitar.
  Não cite a verdade que a fala contradiz: a tarefa de perguntas leva a contradição à área. Sem `verdades` no
  contexto, ou quando nenhuma se aplica, `verdades` fica vazio.
- `fontes`: pelo menos uma, conforme a regra 2. Quando o requisito junta falas de mais de um segmento,
  inclua uma fonte por segmento.
- `conflitos`: ids provisórios de outros requisitos desta resposta que contradizem este (valores
  diferentes para a mesma regra, falas que se anulam). Gere os dois lados do conflito como requisitos
  separados e aponte um para o outro. Não escolha um lado.
- **Requisitos vigentes.** Num ciclo novo de uma entrevista já aceita, o contexto traz `requisitos_vigentes`: os
  requisitos que os ciclos anteriores aprovaram, com ids definitivos. Não extraia de novo o que um vigente já diz,
  nem a versão dele que a fala muda: a tarefa de perguntas pergunta à área se o vigente muda. Extraia só o que é
  novo neste ciclo.

Um requisito por necessidade. Não junte necessidades diferentes num item só e não divida uma
necessidade em vários itens. Ignore perguntas do entrevistador que o entrevistado não confirmou.
