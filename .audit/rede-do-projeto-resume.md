Fase atual: concluído

# Retomada: tela Rede do projeto

## Objetivo, nas palavras do usuário

"Faça a implementação de uma nova tela com uso do Cytoscape.js. Esta implementação não deve impactar o app em todas as suas atuais funcionalidades, deve ser aplicado em forma de nova featura, capacitando mais o app"

## Decisões do usuário

- Diagramas e perguntas em aberto entram na rede ("Sim" à pergunta do agente).
- Refazer as imagens do manual e acrescentar as duas da tela Rede ("sim" à pergunta do agente).
- "faça o commit e abra o PR": commit e PR da tela Rede autorizados.
- Não quer medição no trabalho de confronto da entrevista. Quer apertar a régua sem exagero e sem looping no desenvolvimento.

## Plano

- Feito: tela Rede (requisitos, decisões, verdades, diagramas e perguntas em aberto), testes, README, arquitetura e texto do manual.
- Feito, fase `manual`: 114 imagens refeitas, com `113-rede.png` e `114-rede-decisao.png`.
- Feito: revisão de comentários do diff (26 apagados, 2 mantidos) e três nomes melhores.
- Falta: suíte completa verde no código final, commit, push e PR contra a `main`.
- Fora por ora: entrevistas na rede. Transcrições, glossário, skills e pessoas não entram.

## Convenções da tarefa

- A tela só lê. Sem CDN e sem script inline, por causa da CSP.
- Filtros e item escolhido ficam na URL (ADR 0001).
- Capturas novas do manual entram no fim de `scripts/capturar_manual.py`, para não renumerar as antigas.

## Estado atual

- Branch `feat/rede-do-projeto`, criada da `main`. Tudo sem commit.
- Verificado: `tests/web/test_rede_navegador.py` com 15 passed, `tests/core/test_imagens_do_manual.py` com 2 passed, ruff check e format limpos.
- `tests/web/test_rede.py` passou na última rodada conjunta.
- Uma suíte completa deu 1765 passed antes da revisão de comentários. Depois dela, os testes da Rede e do manual deram 30 passed, com os visuais.
- A suíte do código final (`uv run pytest -q -m "visual or not visual"`) roda em segundo plano, tarefa `bni92kvyp`. Ela leva cerca de 45 min. Não mude código enquanto ela roda: o hook exige a prova depois da última mudança.

## Pendências

- `dev/null/` na raiz tem ganchos que o Git LFS gravou por engano. Não entra no commit.
- O usuário aprovou implementar o confronto da entrevista, em outra branch, depois do PR da Rede. O desenho está na seção abaixo.
- `.audit/usuario-unico-resume.md`, `.audit/main-resume.md` e parte de `decisions.tsv` e `.audit/fechamento.jsonl` já tinham mudanças sem commit antes desta tarefa.

## Desenho do confronto da entrevista (próxima branch)

- `_resolver_fato` (`pipeline/questionamento.py`) passa a receber os requisitos de `afeta`. A saída `SaidaResolverFato` ganha as contradições, cada uma com o id do requisito, as duas citações e o caso concreto. Com contradição, a pergunta vira `decisao` e vai para a área com os dois lados.
- Tarefa nova de LLM `confrontar`: prompt, saída em `pipeline/tarefas.py`, rótulo em `config/metadados.py` e resposta no `llm/fake.py`. Recebe requisitos, decisões, verdades, fatos, glossário e diagramas. Confere quem, o quê, condição, limite, prazo, ordem, exceção, estado e termo.
- Ela devolve divergências e casos sem resposta, que viram perguntas de `decisao`, e cenários que as regras já respondem, que entram em `criterios_aceite` só de requisito em rascunho.
- O código confere se os ids existem e se cada citação está no texto do item. O que não passa é descartado e registrado na auditoria.
- Momento: a fronteira ficou vazia, em `iniciar_questionamento`, `responder_perguntas` e `confirmar_alteracao`, antes de `nova_rodada`.
- Limite: uma passada completa e mais uma só no que mudou. A entrevista guarda o número de passadas, num campo opcional. Entrevista antiga continua válida.
- Trava: `PerguntaPendente` já bloqueia a conclusão. Não criar outro bloqueio.
- A pergunta de confronto oferece "não sei". A resposta vira decisão "em aberto", não chama a incorporação e não trava.
- Testes: R$ 500 mil exatos na fonte contra o requisito; papel trocado; citação inventada descartada; caso sem resposta; "não sei"; no máximo duas passadas; entrevista antiga. Sem trabalho de medição, por decisão do usuário.

## Próximo passo

Ler o resultado da suíte. Com ela verde, fazer o commit sem `dev/`, o push e o PR pelos playbooks Antes do commit e Abrir um PR. Se a sessão acabou antes, rodar a suíte de novo.

## Log de decisões

`decisions.tsv`, na raiz do repositório.
