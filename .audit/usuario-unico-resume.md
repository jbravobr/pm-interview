Fase atual: entrega

# Retomada: app sem papéis e vídeo narrado

## Objetivo, nas palavras do usuário

- "sim, simplifique o app e depois grave o vídeo, porém o uso de verdades e skills devem fazer parte do app [...] usar todo o poder do LLM aliado com as skills e verdades cadastradas, mas as capacidades via grilling de entrevistar de maneira impetuosa o usuário".
- "gere um vídeo narrado em português do Brasil, com uma sessão real e de verdade, completa com uso completo do app, demonstrando todas as funcionalidades", com máscara escura leve e realce sobre o controle ou texto citado, nos layouts TUI e "impecabble" (Cabine).
- "a skill grilling foi trazida para ser a base do modelo de entrevista para o LLM, inclusive. Para o vídeo a sessão deve usar LLM real e não fake".

## Decisões do usuário

- Sem papéis e sem aprovações.
- Verdades, glossário, skills e fontes (Databricks, Jira, Confluence) embasam a entrevista por chat.
- Primeiro simplificar o app, depois gravar. A gravação usa o LLM real, que é pago (palpite: US$ 12 a 20).

## Plano

- `simplificacao`: feito, com o portão verde e commit.
- `conhecimento-no-chat`: código feito e ensaiado com o Claude real.
- `configuracao`: segredo preso ao servidor, feito e testado.
- `manual-imagens`: MANUAL.md, README.md e ARCHITECTURE.md ajustados às 112 imagens, feito.
- `telas`: aviso único de tarefas terminadas, botão do enquadramento, rolagens do TUI e rótulos, feitos e testados; imagens do manual regravadas.
- `video`: roteiro, narração, máscara, personagem e cenas escritos. Gravado com o Claude Opus, montado e conferido.

## Convenções

- Português do Brasil, com acentos. Prosa normal em código, commits e documentos.
- Portão: `uv run pytest -q -m "visual or not visual"`, sozinho na raiz (cerca de 43 min), verde depois da última mudança.
- O usuário pediu o PR em 2026-12-19. Nenhum dado pessoal vai a serviço externo.
- O log de decisões só recebe linhas pelo script `log.js`.

## Estado atual

- Branch `feat/usuario-unico`, base 7af36b7. App em 992b843; manual, documentação e vídeo nos três commits seguintes. Os 6 commits até 943b22b estão no PR #3 (https://github.com/jbravobr/pm-interview/pull/3), aberto para a `main`.
- As 8 correções de README, ARCHITECTURE e ROADMAP estão no stage, sem commit.
- Verificado: suíte completa com 1737 testes verdes e 0 falhas. Vídeo de 24 min 13 s montado e conferido.

## Pendências

- O commit das correções dos docs espera o usuário. Ele não quer a suíte para mudança só de documentação, e o portão do alicerce nega o commit do agente sem ela.
- A revisão no-comments da branch não rodou antes do PR.
- Configurações sem lista de administradores: o usuário recusou, porque o app roda local, em máquina corporativa com proxy.
- Os limites do vídeo estão em `docs/video/README.md`, e os do app, em `docs/ROADMAP.md`.

## Próximo passo

O usuário faz o commit do que está no stage e o push, que atualiza o PR #3. A mensagem pronta fica em `C:/Users/jbrav/AppData/Local/Temp/claude/s/174370243822/scratchpad/commit.txt`. Se ela sumir, use `docs: README, arquitetura e lacunas de acordo com o app`. Depois, confira o PR e marque esta nota como concluída.

## Log de decisões

`decisions.tsv`, na raiz do repositório.
