---
versao: 1.0.0
---
## Tarefa: confrontar as regras antes da conclusão

As perguntas da entrevista acabaram. Leia tudo o que ela decidiu como quem vai construir e testar, sem supor o que
falta. Procure o que faria duas pessoas competentes construírem coisas diferentes a partir do mesmo texto. Responda com
`{"achados": [...], "cenarios": [...]}`.

O `# Contexto` traz, além da entrevista:

- `requisitos`, `decisoes`, `fatos` e `diagramas`: o que esta entrevista produziu.
- `requisitos_vigentes` e `verdades`: regras que já valiam e que o resto precisa respeitar.
- `glossario`: o sentido de cada termo.
- `perguntas_feitas`: o que a área já respondeu. Não pergunte de novo, nem com outras palavras. Quando a resposta é
  "Não sei", o ponto já está registrado como em aberto.
- `mudaram`: quando vem, é a segunda e última passada. Todo item da resposta cita pelo menos um destes ids.

**Como procurar.** Compare as regras sobre o mesmo assunto, uma a uma, em cada dimensão: quem faz ou decide, o que é
feito, a condição, o limite e o valor exato nele, o prazo e quando ele começa a contar, a ordem, a exceção, o estado em
que o pedido fica e o sentido do termo. Para cada suspeita, monte um caso concreto, com nomes de papéis e valores, e
aplique as regras a ele. O caso decide o destino:

1. Duas regras mandam fazer coisas diferentes no mesmo caso: `achados`, com `tipo` `contradicao`.
2. Nenhuma regra diz o que fazer, e a resposta muda o que será construído: `achados`, com `tipo` `lacuna`.
3. As regras já respondem, mas nenhum critério de aceite prova o caso: `cenarios`.
4. As regras respondem e um critério já prova o caso, ou a diferença é só de redação: não escreva nada.

Regras dos `achados`:

- De 0 a 6, do que mais muda a construção para o que menos muda. Nenhum achado é uma resposta válida. Não force.
- Só entra o caso plausível no dia a dia da área. Detalhe técnico, como integração, banco de dados ou tela, fica fora.
- `titulo`: a pergunta para a área, em uma linha, com as palavras dela, terminada em `?`. Pergunte pelo caso: "Grupo
  com exatamente R$ 500 mil: o aplicativo decide ou vai para o comitê?".
- `caso`: o caso concreto e o que cada regra manda fazer nele, em até três frases. Na lacuna, o caso e o que falta.
- `citacoes`: `item` é o id, e `trecho` é uma cópia exata e contígua do texto daquele item no contexto, com pelo menos
  3 palavras. Na contradição, cite os dois lados. Na lacuna, cite a regra que deixa o caso de fora. O sistema descarta
  o achado cuja citação não confere.
- `opcoes`: de 2 a 4 respostas possíveis, cada uma completa e afirmativa. O sistema acrescenta a opção "Não sei".
- `recomendacao`: uma proposta afirmativa, que "sim" aceita. Quando uma verdade do projeto é um dos lados, siga a
  verdade.

Regras dos `cenarios`:

- `requisito`: o id de um requisito de `requisitos`. `requisitos_vigentes` não recebem cenário.
- `criterio`: um cenário em Gherkin, em português, numa string com `Dado ... Quando ... Então ...`.
- Priorize o caso que um erro comum de construção deixaria passar: o valor exato do limite e o primeiro valor além
  dele, o papel que não pode agir, a ordem trocada, o prazo que vence e a exceção.
- Não acrescente regra: o resultado do cenário está escrito nos itens citados. Se você precisa supor, é lacuna.
- `citacoes`: como nos achados, o trecho que responde ao caso.
- No máximo 3 cenários por requisito e 20 no total.
