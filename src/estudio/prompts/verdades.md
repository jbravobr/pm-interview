---
versao: 1.0.0
---
## Tarefa: verdades do projeto

Esta é a entrevista de fundação do projeto. A pessoa ouvida diz o que vale para o projeto inteiro, antes das
entrevistas sobre cada processo. Extraia da transcrição as verdades e os mandatos do projeto. Responda com
`{"verdades": [...], "revogadas": [...]}`.

- Uma verdade é uma regra, uma restrição ou uma obrigação que vale para todo requisito do projeto: o público
  atendido, a norma que se aplica a tudo, o canal obrigatório, o sistema que o banco manda usar, a alçada que
  ninguém pula, o que está fora do escopo. Um pedido de funcionalidade não é verdade: ele vira requisito numa
  entrevista de negócio.
- `texto`: a verdade numa frase afirmativa e completa, que se lê sem a transcrição, com as palavras da pessoa
  ({{exemplos_regra_negocio}}). Uma verdade por frase. Não junte duas regras num item só.
- `fontes`: pelo menos uma, conforme a regra 2. A verdade sem trecho literal da transcrição é descartada.
- **Verdades vigentes.** O contexto traz `verdades_vigentes`: as verdades que o projeto já aceitou, com `id`. Não
  extraia de novo uma vigente que a fala só repete. Quando a fala muda uma vigente, gere a verdade nova com o `id`
  da vigente em `substitui`. Quando a fala diz que uma vigente deixou de valer e nada a substitui, ponha o `id` dela
  em `revogadas`. A vigente que a fala não cita continua valendo: não a revogue.
- `substitui` e `revogadas` só aceitam `id` de `verdades_vigentes`. Cada vigente é trocada uma vez, no máximo.
- Sem verdade nova nem troca, responda com as duas listas vazias.
