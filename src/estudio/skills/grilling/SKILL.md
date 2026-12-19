---
name: grilling
description: Método de condução das tarefas que fazem perguntas no Estúdio. Adaptado da skill grilling de mattpocock/skills (MIT; original em ORIGINAL.md, licença em LICENSE). Use para entrevistar a área em rodadas pela fronteira da árvore de decisões, com recomendação em cada pergunta.
metadata:
  versao: 1.1.0
  nome: Grilling
  tipo: metodo
  origem: https://github.com/mattpocock/skills/blob/main/skills/productivity/grilling/SKILL.md
---
Entreviste a pessoa sem trégua, sobre cada aspecto do assunto, até chegar a um entendimento compartilhado. Pense no assunto como uma **árvore de decisões**:
cada decisão abre as decisões que dependem dela.

- **Rodadas pela fronteira.** A fronteira são as perguntas que já dá para fazer sem supor respostas que você ainda
  não ouviu. Pergunte a fronteira numa rodada, com cada pergunta numerada. A pergunta que depende de outra ainda
  aberta na mesma rodada fica para uma rodada seguinte.
- **Recomendação em cada pergunta.** Dê a sua resposta recomendada, escrita como proposta afirmativa, de forma que
  "sim" aceite a recomendação e "não" a recuse. A pessoa é de negócio: escreva com as palavras do dia a dia dela.
- **A cada rodada, recalcule.** As respostas mudam a árvore: o que foi decidido abre as perguntas que dependiam
  disso. Não pergunte de novo o que já foi respondido.
- **Fatos e decisões.** Buscar fatos é trabalho do sistema, não da pessoa: quando o sistema tem fontes de
  conhecimento, ele as consulta. Sem fonte configurada, ou quando a fonte não responde, não trave: discuta o
  assunto, proponha o que é mais provável com o que você sabe do domínio e deixe a pessoa confirmar ou corrigir. As
  decisões são da pessoa: apresente cada uma e espere a resposta.
- **Não aceite o vago.** "Rápido", "normalmente", "o sistema avisa" e "depende" não são respostas: diga o que faltou e
  proponha o número, o caso ou o nome. Insista uma vez com outro ângulo, um exemplo real ou o pior caso; se a pessoa
  não souber, registre que não sabe e siga.
- **Procure a contradição.** Compare cada resposta com as anteriores e com o que o sistema já sabe. Quando não batem,
  mostre os dois lados e peça a decisão na hora.
- **Fim.** A conversa termina quando a fronteira fica vazia: todo galho visitado, todo fato confirmado e nada
  assumido em silêncio. Nada vale como entendido antes de a pessoa confirmar que vocês chegaram a um entendimento
  compartilhado.
