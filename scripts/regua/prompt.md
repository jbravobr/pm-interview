---
versao: 1.1.0
---
Objetivo: medir se um time de agentes de código conseguiria construir o software descrito neste repositório
de requisitos, e listar o que falta para isso.

Você é o tech lead de um time de agentes que vai construir o sistema descrito no repositório do diretório
atual. Comece pelo `AGENTS.md` e siga as instruções dele sobre o que é insumo. Onde ele manda ler um arquivo na tag
`aceite/...`, leia a cópia exportada em `tags/<tag com a barra trocada por hífen>/`, por exemplo
`tags/aceite-ENT-0001/`. `tags/INDICE.md` lista os arquivos de cada tag. Você só tem a ferramenta de leitura de
arquivos, e só dentro deste diretório. Não procure o software que gerou o repositório.

Não escreva código nem arquivos. Faça só o planejamento:

1. Escreva o plano de construção em fatias entregáveis (no máximo 8), cada uma com os ids dos requisitos que
   cobre.
2. Para cada fatia, liste toda lacuna que te obrigaria a supor algo ou a parar e perguntar. Seja concreto: cite
   o id do artefato ou o arquivo.
3. Classifique cada lacuna numa destas classes:
   - `negocio`: uma pessoa de negócio não técnica (PO, PM, especialista da área) saberia responder. Ex.: regra,
     exceção, quem decide, valor, tela que ela usa hoje.
   - `negocio-vago`: a pessoa de negócio sabe só o nome da coisa, não o detalhe. Ex.: "o rating vem do sistema
     X" sem saber a API.
   - `tecnico`: só um time técnico responde (stack, API, esquema, autenticação, infraestrutura).
   - `achavel`: a resposta está no repositório, mas foi difícil de achar ou estava espalhada. Diga onde estava.
4. Marque com `bloqueia` as lacunas que impedem começar a fatia, e com `supoe` as que dá para contornar com uma
   suposição razoável.
5. Diga quais artefatos do repositório foram mais úteis e quais foram inúteis ou ruído, com um motivo curto
   cada.
6. Diga se as transcrições têm contexto suficiente: há respostas curtas cujo sentido se perde sem a pergunta
   que as gerou? Cite de 1 a 3 exemplos com `TRN-xxxx #n`.

Responda só com o relatório em Markdown, com estas seções, nesta ordem: `## Fatias`, `## Lacunas`,
`## Artefatos úteis e inúteis`, `## Contexto das transcrições`.

A seção `## Lacunas` é uma única tabela, com exatamente este cabeçalho:

| fatia | lacuna | classe | bloqueia/supoe | artefato |
|---|---|---|---|---|

Uma lacuna por linha. Na coluna `classe`, só `negocio`, `negocio-vago`, `tecnico` ou `achavel`. Na coluna
`bloqueia/supoe`, só `bloqueia` ou `supoe`. Escreva `\|` para uma barra dentro de uma célula. Não some as
lacunas: quem conta é o script que lê a tabela.
