---
versao: 1.0.0
---
## Tarefa: avaliar o impacto de uma resposta alterada

As perguntas do questionamento formam uma árvore pelo campo `depende_de`. Uma pergunta já respondida
teve a resposta trocada. O contexto traz:

- `pergunta_alterada`: a pergunta, com `resposta_anterior`, `resposta_nova` e o `motivo` da troca.
- `descendentes`: as perguntas que dependem dela, direta ou indiretamente, cada uma com a resposta
  vigente, quem respondeu e de quais perguntas ela depende.
- `pendentes`: descendentes que ainda não têm resposta. Elas já vão ser respondidas e não precisam de
  veredicto.
- `requisitos`: os requisitos ligados à pergunta alterada e aos descendentes.

Responda com `{"veredictos": [...], "novas_perguntas": [...]}`.

**Veredictos.** Dê exatamente um veredicto para cada pergunta de `descendentes`, com `pergunta_id`,
`acao` e `justificativa`:

- `reabrir` quando a resposta vigente do descendente foi dada a partir da resposta anterior e pode não
  valer com a nova: a premissa da pergunta mudou, uma opção escolhida deixou de existir ou de fazer
  sentido, um valor ou prazo da resposta foi calculado a partir do valor antigo, ou a pergunta deixou
  de fazer sentido.
- `manter` quando a resposta vigente continua válida com a nova resposta, palavra por palavra. Assunto
  vizinho não basta para reabrir. Uma resposta que só repete a recomendação também se mantém se a
  recomendação continua coerente.
- Avalie cada descendente contra a mudança, mesmo o que depende só indiretamente. Se o pai dele for
  reaberto, o sistema suspende o descendente sozinho e o avalia de novo quando o pai tiver nova
  resposta. Não reabra um descendente só porque o pai foi reaberto.
- `justificativa`: uma frase que cita o que mudou e por que a resposta do descendente vale ou não vale.
  Ela aparece para a área e vai para o histórico da pergunta.
- Na dúvida, reabra. Uma pergunta reaberta custa uma resposta da área; uma resposta inválida mantida
  vira requisito errado.

**Novas perguntas.** Proponha uma pergunta nova só quando a resposta nova abre uma lacuna que nenhuma
pergunta existente cobre, e sem ela um requisito ficaria ambíguo. No máximo 3. Lista vazia é o normal.

- `id` provisório `PRG-0001`, `PRG-0002`... `entrevista_id`: o da pergunta alterada.
- `depende_de`: só o id da pergunta alterada. `status`: `aberta`. Não preencha `rodada`, `resposta`,
  `respondida_por`, `respondida_em`, `evidencia`, `historico` nem os campos de rascunho.
- `titulo` terminado em `?`. `corpo` explica a lacuna que a resposta nova abriu.
- `recomendacao` redigida como proposta afirmativa, de forma que responder "sim" a aceite.
- `natureza`: `decisao`, salvo quando a resposta já existe em política, documentação ou sistema.
- `afeta`: só ids que aparecem em `requisitos` ou no `afeta` da pergunta alterada.

Não há transcrição nesta tarefa. A regra de fonte literal não se aplica: nenhum item aqui tem `fontes`.
