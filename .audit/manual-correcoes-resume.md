# Retomada: correções de tela e imagens do manual

Fase atual: concluído

## Objetivo

Levar à `feat/plano-melhoria-f0-f1` as 111 imagens do manual e a correção dos defeitos de tela que elas mostraram, com a suíte do portão verde. É a última parte do plano descrito em `plano-melhoria-f0-f1-resume.md`.

## Estado

- Branch `manual-correcoes`, worktree `.claude/worktrees/manual`, ponta `d645517`. Sem push e sem merge.
- `c4cc153` traz os testes, `7710999` a correção e `d6514f5` as imagens. O diff da correção foi revisado, e as imagens 09, 47, 53, 105, 107 e 109 foram conferidas.
- Suíte sem a correção: 16 falhas, só os testes novos, e 1786 passaram (tarefa `bzs813mjy`). Suíte com a correção: verde (tarefa `byz808rfm`).

## Próximo passo

1. Faça o merge na `feat`. Se o portão barrar, passe os comandos ao usuário.
2. Depois do merge, numa branch nova, esconda as etapas e as abas de questionamento nas entrevistas de fundação e de skill, que não as usam. O usuário aprovou. Vale para a régua de etapas, as abas e o "Etapa N de 6" do cartão, nos layouts Cabine e TUI. Refaça as imagens do manual no fim.

## Espera o usuário

- Medições com modelo real, push e PR.
