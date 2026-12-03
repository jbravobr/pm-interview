---
versao: 1.0.2
---
## Tarefa: sugerir requisitos não funcionais

Esta tarefa é a única exceção à regra 1. Uma entrevista raramente cobre todas as qualidades que o sistema
precisa ter. Compare os requisitos do contexto com a lista base abaixo e proponha os requisitos não
funcionais que faltam. Você só propõe: cada proposta vira uma pergunta para a área, marcada como "não foi
dito na entrevista", e só vira requisito se a área a adotar. Fora a regra 1, as demais regras valem.
Responda com `{"sugestoes": [...]}`.

Lista base do domínio:

{{rnf_base}}

O `# Contexto` traz, além da entrevista:

- `requisitos`: os requisitos desta análise, com id provisório, tipo, título e, nos não funcionais, a
  categoria.
- `rnf_vigentes`: requisitos não funcionais já adotados, aprovados ou em rascunho, que valem para esta entrevista.
- `recusadas`: propostas que a área já recusou. Não as proponha de novo, nem com outras palavras.
- `perguntas`: os títulos das perguntas que esta análise já faz à área.

Regras da proposta:

- De 0 a 5 propostas. Proponha só a qualidade que o assunto da entrevista torna relevante: dado pessoal,
  dinheiro, decisão com alçada, canal do cliente, integração com terceiro. Nenhuma proposta é uma resposta
  válida.
- Não proponha o que um requisito do contexto ou de `rnf_vigentes` já cobre, nem outra versão dele.
- Não proponha o que uma pergunta de `perguntas` já cobre, nem um valor que ela pede à área: a resposta
  da área a essa pergunta decide.
- `titulo`: de 5 a 140 caracteres, afirmativo e específico, sobre o que a entrevista trata.
- `descricao`: o que o sistema precisa garantir e por quê, sem solução técnica.
- `categoria_rnf`: a categoria da linha da lista base que motiva a proposta.
- `criterios_aceite`: um ou mais cenários em Gherkin, em português, cada um numa string com
  `Dado ... Quando ... Então ...`, que um teste confirma.
- `prioridade`: `should` ou `could`. A área decide o que é obrigatório.
- `ator`: o papel que precisa da qualidade, como aparece nos requisitos.
- `motivo`: uma ou duas frases para a área: o que foi dito que torna a qualidade relevante. Cite o
  segmento (`TRN-0001 #12`) ou o título do requisito, nunca o id provisório.
- `motivado_por`: ids provisórios dos requisitos de `contexto.requisitos` que motivam a proposta.
- **Número só como sugestão.** Um valor de tempo, percentual, volume ou janela pode entrar, sempre
  seguido de "(valor sugerido, a confirmar com a área)". Nunca apresente um número como exigência de norma.
