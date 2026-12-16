Fase atual: F1

# Retomada: plano de melhoria, F0 e F1

## Objetivo

Nas palavras do usuário: a entrevista deve extrair da intenção ou ideia do entrevistado documentos (markdown, diagramas e outros artefatos) que capacitem outros LLM e agentes a construir essa intenção. Os entrevistados são, em 99% dos casos, perfis de negócio não técnicos (PO, PM, especialistas de domínio) dentro de um banco.

## Decisões do usuário

- O entrevistador é o dono da cobertura das perguntas de negócio, com sensibilidade para perfis não técnicos. Sobre integração, a pessoa sabe só algo como "conectamos com o Databricks".
- As perguntas do entrevistador entram nos documentos finais.
- A medição é um PoC, sem perfeccionismo.
- Plugins do entrevistador são skills no formato padrão de Agent Skills.
- Haverá um papel novo `tecnico` dentro do Estúdio. Refinado depois: ele conduz só as entrevistas técnicas, separadas das de negócio.
- As skills são escolhidas por entrevista, não por projeto.
- Cada projeto tem a sua lista de VERDADES/MANDATES.
- A jornada começa pela criação do projeto e pela configuração das VERDADES/MANDATES, feitas pelo mecanismo de entrevista.
- O usuário também cria skills do projeto pelo mecanismo de entrevista.
- Começar pela F0 e pela F1: autorizado.
- MVP: verdade e mandate são uma lista só por projeto.
- Entrevistas de negócio e técnicas ficam separadas no projeto, sem mistura. No MVP o técnico talvez nem use o Estúdio: ele leva os artefatos para o próprio ciclo com LLM.
- Pergunta técnica aberta não bloqueia o aceite.
- MVP standalone: app isolado e offline na máquina de cada entrevistado. Skills ficam no projeto.
- Offline quer dizer estação do usuário, sem servidor. O LLM é configurado por API REST no padrão OpenAI.
- Mudança de verdade devolve as entrevistas aceitas que dependem dela, com rastreabilidade.
- Princípio inegociável: rastreabilidade (logs e trilha de auditoria) como boa prática, transparência, proteção e governança, não só para LLM.

## Plano

| Fase | Entrega | Estado |
| --- | --- | --- |
| R0 | Rastreabilidade na estrutura: transação sem evento de auditoria é recusada; cabeça da cadeia de hash no aceite | falta, transversal |
| L0 | Setup do LLM na jornada: gateway OpenAI com `bearer` ou `basic`, ou Claude headless; criar projeto só com provedor escolhido | feita, commits b61e18b e aa5f9ea |
| `F0` | Régua de construibilidade (`scripts/regua/`) | feita, commit 30d1665; endurecimento de segurança em andamento |
| `F1` | Revogação por decisão, recomendação na decisão, diagramas superados no índice. Visão consolidada adiada | feita, commits a691cdd e ef04e97 |
| F2 | Perguntas do entrevistador na transcrição e nos documentos, como contexto e não como fonte | falta |
| F3 | Skills por entrevista; `bancario` migra para skill sem mudar comportamento | falta |
| F4 | Cobertura de negócio guiada pelo checklist das skills | falta |
| F5 | VERDADES/MANDATES por projeto, feitas por entrevista | falta |
| F6 | Trilhas separadas: entrevista de negócio e entrevista técnica; lacunas técnicas da entrevista de negócio saem como artefato | falta |
| F7 | Criar skill do projeto por entrevista | falta |

A fase `plano-melhoria` do log registra a avaliação e o PoC.

## Convenções

- Branch `feat/plano-melhoria-f0-f1`.
- Teste primeiro: cada defeito tem um teste vermelho antes da correção.
- A régua roda depois de cada fase que muda o que o agente lê. A linha de base é 56 lacunas, 12 que bloqueiam.
- A suíte inteira (`uv run pytest -q`) demora mais de 10 minutos; rode em segundo plano.

## Estado atual

- Commits na branch `feat/plano-melhoria-f0-f1`, sem push: a9a9fdb (setup do alicerce), 30d1665 (régua), a691cdd (repro da F1), ef04e97 (correção da F1), b61e18b (testes da L0), aa5f9ea (código e docs da L0).
- Suíte inteira verde no último estado: 1377 passaram.
- Revisão de segurança da régua: o agente tinha `Bash(git ...)` (injeção de `--output`) e leitura sem escopo. Correção em andamento: exportar as tags antes e dar só `Read(./**)`.
- `ruff format --check .` acusa 17 arquivos que já falhavam antes; ficou para um commit só de formatação.

## Pendências

- Os artefatos do PoC estão no scratchpad da sessão: `C:\Users\jbrav\AppData\Local\Temp\claude\s\946884718953\scratchpad\poc\` (`resultado.md` e o clone `ws`).

## Próximo passo

1. Endurecer a régua (sem Bash, leitura só no clone) e fazer o commit.
2. R0: `Workspace.transacao` recusa commit sem evento de auditoria, e o aceite grava a cabeça da cadeia de hash no `aceite.yaml`.
3. F2: perguntas do entrevistador na transcrição e nos documentos.
4. Pendências da L0: refazer a captura `60-config-llm.png` e a do cartão de setup; atualizar `docs/video/README.md` linha 57.
5. Push e PR quando o usuário pedir.

## Log

`C:\Users\jbrav\source\pm-interview\decisions.tsv`, fases `plano-melhoria`, `F0` e `F1`.
