# Retomada: etapas e abas por tipo de entrevista

Fase atual: concluído

## Objetivo

As entrevistas de fundação e de skill mostram só as etapas e as abas que usam. O usuário aprovou a mudança na sessão 3f43aaf4-546c-4d2f-b590-10f29ef24935.

## Estado

- Branch `etapas-por-tipo`, worktree `.claude/worktrees/etapas`, a partir de `599ebfd`, o merge do manual na `feat`.
- A régua, o cartão e as abas saem da máquina de estados do tipo (`src/estudio/web/apresentacao.py`). Fundação e skill ficam com 4 etapas e com as abas Visão geral, Conversa e Custo.
- As 111 imagens do manual foram refeitas, e as imagens 96, 103 e 105 foram conferidas.
- O `ruff check` falhava na `feat`; `e763aac` corrige.
- Commits: `104051a` (mudança e testes) e `9cd33e4` (imagens). Suíte completa verde: 1815 testes (tarefa `b80vv75hd`).

## Próximo passo

1. Faça o merge na `feat`. Se o portão barrar, passe o comando ao usuário.

## Espera o usuário

- Medições com modelo real, push e PR.
- Não faça commit das worktrees `manual` e `f7`: o log delas em disco é uma cópia antiga.
