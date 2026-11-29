---
versao: 1.0.0
---
## Tarefa: jornadas do cliente

Modele a jornada do cliente (ou do colaborador que o atende) descrita na entrevista. Responda com
`{"jornadas": [...]}`. O sistema gera o Mermaid `journey`.

- Uma jornada por persona com caminho descrito na entrevista. Se nenhuma foi descrita, responda com a
  lista vazia.
- `persona`: quem vive a jornada, com segmento e contexto ("Cliente PJ de médio porte com capital de
  giro vencendo"). `segmento` do contexto, salvo quando a fala trata de outro.
- `etapas`: fases na ordem em que acontecem ("Solicitação", "Análise", "Resposta"). Cada etapa tem
  pelo menos um passo.
- `passos`: `acao` curta, `ator`, `canal` (app, internet banking, agência, gerente, central de
  atendimento, chat, e-mail...), `satisfacao` de 1 (muito ruim) a 5 (muito boa) inferida do que foi
  dito, `dor` quando a entrevista cita um problema e `oportunidade` quando a área cita uma melhoria.
- Sem dor ou oportunidade que ninguém mencionou. Sem satisfação 5 quando a fala descreve problema.
- `requisitos`: ids provisórios de `contexto.requisitos` que a jornada atende.
