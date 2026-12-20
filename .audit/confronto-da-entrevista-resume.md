Fase atual: PR

# Retomada: confronto das regras da entrevista

## Objetivo, nas palavras do usuário

"o que pode ser feito para que não tenhamos este tipo de divergência em mais casos ?" e "precisamos apertar mais e mais sem exageros e sem ficarmos em looping eterno no desenvolvimento"

## Decisões do usuário

- Implementar os quatro itens com o ajuste do caso sem resposta, em outra branch, depois do PR da Rede ("sim").
- Sem trabalho de medição.
- O usuário não falou de commit nem de PR desta branch.

## Plano

- Feito: PR da Rede aberto, https://github.com/jbravobr/pm-interview/pull/4.
- Feito, fase `confronto`: código, prompts e 24 testes em `tests/core/test_confronto.py`.
- Feito: uma execução real com o `claude-opus-5-5`, sem gravar nada.
- Feito: documentação e as imagens 16, 25, 67, 68, 69, 71 e 72 do manual. Requisito rejeitado não gera mais contradição com a fonte.
- Feito: suíte completa no código final, 1791 testes verdes. Commits 4777535 e 7912721.

## Convenções da tarefa

- A branch parte de `feat/rede-do-projeto`. O PR dela, se houver, tem essa branch como base até o PR 4 entrar.
- O LLM acha, o código confere a citação, a pessoa decide.
- No máximo duas passadas. Não afinar o prompt sem uma falha vista numa entrevista real.

## Estado atual

- Branch `feat/confronto-da-entrevista`, enviada, com PR para `feat/rede-do-projeto`.
- Verificado: 24 testes do confronto e os 19 de `tests/core/test_dominios.py` passaram. Quatro defeitos plantados no código foram pegos pelos testes.

## Pendências

- Entrevista que já estava com tudo respondido antes desta versão só é confrontada quando alguém altera uma resposta.
- `dev/null/` na raiz não entra no commit. `.audit/usuario-unico-resume.md`, `.audit/main-resume.md` e `.audit/fechamento.jsonl` já tinham mudanças de antes.

## Próximo passo

Esperar a revisão do usuário. O PR 4 entra primeiro; depois a base deste PR passa a ser `main`.

## Log de decisões

`decisions.tsv`, na raiz do repositório.
