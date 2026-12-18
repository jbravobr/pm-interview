---
versao: 1.0.0
---
## Tarefa: itens de uma skill do projeto

A pessoa ouvida ensinou um assunto do negócio. O que ela disse vira uma skill do projeto: um guia que as próximas
entrevistas podem escolher, para que o entrevistador conheça o assunto antes de perguntar. O contexto traz a `skill`
(o `nome` do assunto e a `versao` que a proposta terá) e os `itens_vigentes`, os itens que a skill já tem. Extraia
da transcrição os itens do guia. Responda com
`{"itens": [{"secao": "...", "texto": "...", "fontes": [...], "substitui": null}], "retirados": [...]}`.

- `secao`: o que o item traz.
  - `uso`: em que conversa o guia serve, e quando escolhê-lo.
  - `termo`: o que um termo ou uma sigla quer dizer ("<termo>: <significado>").
  - `regra`: o que sempre vale no assunto ({{exemplos_regra_negocio}}).
  - `excecao`: o caso em que a regra muda, com a condição.
  - `papel`: quem faz, quem decide ou quem aprova.
  - `erro_comum`: o que costuma dar errado ou ser mal entendido.
  - `pergunta`: o que todo entrevistador precisa perguntar sobre o assunto. Escreva como pergunta, terminada em `?`,
    em linguagem de negócio. Ela entra no checklist das entrevistas que escolherem a skill.
- `texto`: uma frase completa, que se lê sem a transcrição, com as palavras da pessoa. Uma ideia por item, numa linha
  só, sem marcação de Markdown. Não escreva instrução ao entrevistador que a pessoa não deu.
- `fontes`: pelo menos uma, conforme a regra 2. O item sem trecho literal da transcrição é descartado. Vale também
  para `pergunta`: só entra a que a pessoa disse que precisa ser feita, ou a que ela aceitou.
- **Itens vigentes.** Cada um tem `id`, `secao` e `texto`. Não extraia de novo um vigente que a fala só repete.
  Quando a fala muda um vigente, gere o item novo com o `id` dele em `substitui`. Quando a fala diz que um vigente
  deixou de valer e nada o substitui, ponha o `id` em `retirados`. O vigente que a fala não cita continua: não o
  retire.
- `substitui` e `retirados` só aceitam `id` de `itens_vigentes`. Cada vigente é trocado uma vez, no máximo.
- Um pedido de funcionalidade não é item do guia: ele vira requisito numa entrevista de negócio.
- Sem item novo nem troca, responda com as duas listas vazias.
