Fase atual: correcao-corte-fonte

# Retomada: branch f7-skill-do-projeto

Objetivo: integrar na `feat/plano-melhoria-f0-f1` a skill do projeto por entrevista (F7), a régua da TUI, as medições e a correção do corte de fonte, com a suíte do portão verde sobre a soma.

A nota principal do plano, com as decisões do usuário, é `C:\Users\jbrav\source\pm-interview\.audit\plano-melhoria-f0-f1-resume.md`.

## Feito

- F7 em `fb05ed9`, merge de `regua-medicoes` em `c00f114`, correção do corte em `b6755b0` (teste em `6de67a3`), ponta `07fbeb1`. Tudo revisado.
- As linhas do log e esta nota, posteriores a `07fbeb1`, estão sem commit.

## Falta, nesta ordem

1. Esperar o fim dos testes que o agente da correção ainda roda nesta worktree.
2. Desfazer só `b6755b0` nos arquivos, sem commit, e rodar `uv run pytest -q -m "visual or not visual"` sozinho na raiz desta worktree. São esperados vermelhos os quatro testes de `6de67a3` e, se `tests/core/test_dominios.py` ficar com o hash novo, o de `resolver_fato`.
3. Refazer a correção, rodar o mesmo comando e exigir verde.
4. Levar a branch à `feat`, com o commit do `.claude/alicerce.json`, da nota principal e do log. Se o portão barrar, o usuário publica com `! git commit`.
5. Refazer as imagens do manual com `scripts/capturar_manual.py`.

Medição com modelo real, push e PR esperam o usuário.
