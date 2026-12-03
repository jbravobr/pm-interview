# Retomada: entrevista por chat (branch `feat/entrevista-por-chat`)

## Objetivo do usuário

Estender o app para que a área inicie uma entrevista por chat, só pela intenção, com os mesmos mecanismos do upload de transcrição. O LLM conduz as entrevistas, avalia contra as fontes cadastradas e fecha a ideia com a aprovação da área. O produto final é um repositório Git pronto para outro LLM ou fábrica de agentes desenvolver: requisitos funcionais vindos dos ciclos de entrevista e, ao fim, sugestão de requisitos não funcionais. O usuário exige análise baseada em fatos, nunca suposições.

## Decisões do usuário (valem para todas as fases)

- Separação de funções mantida, inclusive para `admin`.
- Papéis: `area` (= analista; quem demanda e participa), `aprovador` (engenharia/arquitetura; check formal e aceite), `admin`. Quem participou não aceita.
- Domínio só bancário, código plug'n'play para outros (`prompts/dominios/<id>.md`, `ESTUDIO_DOMINIO`).
- Conversa do chat fica fora do Git até a análise.
- Custo não é restrição.
- Diagramas: produto final no aceite; o entrevistador pode usar diagramas durante a entrevista.
- Publicação: opcional sempre, de fácil compreensão.
- Permissões e repositório Git configuráveis (feito na F4).
- A simplificação vale para o fluxo de upload e para o chat.
- Aceite entre entrevistas: 1.a. Rejeitar conta como participação.

Fase atual: concluído

## Estado

F8 integrada na feat até `c88124c` (fast-forward; trilha em 2553306): docs D1-D18, vídeo regravado (23:02, WER 0,026), duas rodadas de correção e dois painéis fable+opus convergidos. Suíte na feat: 1350 passed; pendências fechadas; show-me-your-work feito (auditoria F8-auditoria no log). PR #1 aberto para main (https://github.com/jbravobr/pm-interview/pull/1), merge na main por merge commit autorizado pelo usuário e feito em seguida a este commit. Trabalho da branch encerrado. F8 CONCLUÍDA em 46aff1b: categoria "segurança" com cedilha em a0223d7..46aff1b (inclui wiki montada do requisito), 1353 passed. Ficam: perguntas de RNF gravadas antes da troca seguem "seguranca" (recusado, texto histórico); vídeo mantém tag ~7 s adiantada e "Categoria: seguranca" aos 12:37 por decisão do usuário. Nada enviado ao remoto. Histórico: usuário decidiu (linha `2026-12-03T12:49:55Z`): testar o aceite, trocar `.value` por `.nome` nos 4 pontos, recapturar o manual e NÃO mexer no vídeo. Agente de correção rodando no checkout principal; depois: comment-sicko + painel, suíte, show-me-your-work curto. Contexto anterior: corrigir `categoria_rnf.value` cru no src (questionamento.py:193, desfecho.py:188, workspace.py:666, _conteudo.py:121; linha `2026-12-03T11:18:33Z`) e, se sim, regravar o vídeo (~US$ 8,30), que conserta junto a frase da tag ~7 s adiantada no novo-aceite. Não remover a worktree do vídeo: data/video é a única prova das gravações.

Histórico da sessão de 2026-12-03 (já integrado): F8 em andamento (2026-12-03): docs em `7a471dc..184b6b5`; Parte 1 (código, C1-C6) em `05b5135..2719a56`, 1349 passed. Parte 2 (docs D1-D18) entregue em `2e6e012..367020e`, 0 links quebrados. Pendente depois do vídeo: correção de `entrevista.html:140` e das legendas 24, 43 e 53 em `scripts/capturar_manual.py`, com recaptura (linha `2026-12-03T06:07:32Z`). Vídeo entregue (gravação 3, 23:02, WER 0,028, US$ 16,81) na branch `worktree-agent-a863a371187b053d7`, rebaseada sobre 367020e (topo d036729). Rodada de correção entregue (abc472b, 9bb596a, fc665a7). Em curso: portão (comment-sicko + painel fable/opus; provas em %TEMP%/f8-revisao2/); achado aberto: fake.py:407 escreve "seguranca" sem cedilha na imagem 43. Depois: julgar achados, no-comments + painel sobre 2719a56..topo da worktree, suíte, ff da feat, show-me-your-work. Histórico do vídeo: na worktree `.claude/worktrees/agent-a863a371187b053d7` (rebase sobre 2719a56, ensaio fake, gravação real com claude_code, ASR). Depois: diffs, antes-do-commit (no-comments + painel), suíte, merge do vídeo, fechar `2026-12-03T04:40:22Z`, `05:52:36Z` e `05:52:37Z`, show-me-your-work. Log agora pelo plugin 3.5.1.

Histórico até a F7:

F0 a F6 prontas. F6: implementação `57eabe2..3270330`, seis rodadas de correção até `4ac674e`; último painel opus+fable sem bug de produção. Última verificação: `uv run pytest -q` = 1264 passed, 95 deselected (medido em `4ac674e`); ruff limpo. Rodadas de correção prescritas vão em opus/high. F7 autorizada pelo usuário em 2026-12-02. Desenho e decisões em %TEMP%/f7-revisao/relatorio.md. Parte A (RNF sugerido) fechada em ec6fbb8..16d55c5 após três rodadas de correção (1306 passed em 690416a). Parte B (ciclos) entregue em a5539e9..8ff6073 e fechada após três rodadas de correção e verificação (fe7ec64..6ab3f36; achados em %TEMP%/f7-revisao/achados-b*.md; 1335 passed em a88840a). A9 (LLM real, claude_code): 60 chamadas, US$ 7,47; achados corrigidos em 6e26d7e..06f5908 (injeção na resposta livre 2/8 e 6/8 -> 0/8; vigente mantido segue aprovado; crash com diagrama no afeta). F7 fechada em 06f5908 com 1347 passed. Próximo: revisão da rnf_base pelo usuário e autorização da F8. Medidas em %TEMP%/f7-a9/. Para a F8: manual cita "Requisitos a revisar" e print 52 velho. Lista rnf_base em bancario.md espera revisão do usuário. Abertos da F6 para considerar na F7: prompts do chat nunca rodaram contra LLM real; análise sem as perguntas do entrevistador; poll de 2 s relendo a auditoria. Adiados para depois da F6: login `sistema` não reservado em `participantes`; pergunta de fato reaberta / responder fora da rodada; `versao=None` aceito no serviço; `.apagando` órfão depois de upload. Nada enviado ao remoto. A trilha completa está no log de decisões; linhas `open` são pendências.

## Fases restantes (cada uma só com autorização do usuário)

- **F6 (chat, a maior):** conversa fora do Git em JSONL de acréscimo, com redação e sha256 por turno no log do projeto; máquina `CONVERSA`; tarefas `enquadrar`, `entrevistar` e `ilustrar` (diagrama durante a conversa, como contexto, não como base); fila própria; na análise, a conversa vira `Transcricao(formato="chat")` só com as falas da pessoa. Custo medido de ilustração: US$ 0,14 a 0,21 e 20 a 42 s cada.
- **F7:** ciclos como entrevista nova; RNF sugerido como pergunta, depois decisão, depois `materializar_rnf`. Nenhum RNF sem decisão.
- **F8:** README, docs, manual, vídeo (`scripts/video/gravar.py` e `roteiro.yaml` usam eventos removidos na F1), `docs/entra-id.md`, ADR 0001, ROADMAP.

## Ciclo de cada fase (não pular)

1. Registrar o escopo no log (`open`).
2. Delegar o código a um subagente `general-purpose`, `opus`, `xhigh`, com testes vistos falhando antes, um commit por unidade, sem push, sem tocar em `decisions.tsv`/`README.md`/`docs/`, sem `git stash` (o hook do log quebra o pop), sem `ruff format` em arquivos não alterados, e encerrando laços de espera em shell.
3. Revisar o relatório e o diff; rodar `uv run pytest -q` e `uv run ruff check .`.
4. Revisão: skill `alicerce:no-comments` (agente `alicerce:comment-sicko`, `opus`/`high`) e painel `fable`/`high` + `opus`/`high` com o mesmo brief de correção e segurança. Commit das remoções de comentário.
5. Julgar cada achado pelo mérito, registrar no log e mandar uma rodada única de correção a um subagente novo.
6. Rodar a suíte de novo, fechar as linhas `open` citando o `ts` delas e commitar a trilha.
7. Ao fim da F8: skill `alicerce:show-me-your-work`.

## Convenções

- Responder em português do Brasil, estilo caveman.
- Log: `node C:/Users/jbrav/.claude/plugins/cache/alicerce/alicerce/3.1.1/scripts/log.js decisions.tsv <fase> <decisão> <porquê> <evidência> <resultado>`, com o caminho literal. Para ler o log, use só `tail`, `grep` ou `cat`.
- Commits terminam com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Não fazer push.

## Pendências abertas relevantes

- Pergunta de fato reaberta e resolvida pela fonte na confirmação deixa requisito aprovado citando decisão não vigente e descendente suspensa presa; `responder` aceita POST de pergunta fora da rodada (`servicos.py:1377`, `servicos.py:1086`). Candidata à F6.

- Recuos do perfil bancário.
- Itens baixos do painel F2+F3: janela entre commit e tag, URL nua e `___` no AGENTS.md, ação "não é conflito", injeção semântica em texto livre.
- Telas de confirmar e aceitar longas.
- A impressão digital do desfecho inclui requisitos rejeitados.
- `llm/claude_code.py` tem o mesmo prazo que deixa processo filho vivo.
- Ramo POSIX de `rodar_com_prazo` não exercitado.
- Arquivo `C:\Program Files\Git\r.txt` gravado por engano; cabe ao usuário apagar.

## Transcript da sessão anterior

`C:\Users\jbrav\.claude\projects\C--Users-jbrav-source-pm-interview\7f37361e-f11a-4a36-be16-a6e27f9f1682.jsonl`
