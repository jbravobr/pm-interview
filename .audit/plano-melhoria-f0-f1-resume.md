Fase atual: layout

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
| R0 | Commit sem evento de auditoria é recusado (transação e criação); aceite guarda o hash do evento | feita, commits f51dea2 e b8658ca |
| L0 | Setup do LLM na jornada: gateway OpenAI com `bearer` ou `basic`, ou Claude headless; criar projeto só com provedor escolhido | feita, commits b61e18b e aa5f9ea |
| `F0` | Régua de construibilidade (`scripts/regua/`) | feita, commits 30d1665 e 812da98 (endurecimento) |
| `F1` | Revogação por decisão, recomendação na decisão, diagramas superados no índice. Visão consolidada adiada | feita, commits a691cdd e ef04e97 |
| F2 | Perguntas do entrevistador na transcrição do chat como contexto, nunca como fonte | feita, commits 346d95b e d318db6 |
| F3 | Skills por entrevista; `bancario` migra para skill sem mudar comportamento | feita: F3a 8428ab7 e 4a91b94; F3b efbe608, 81b76c9, 5795716, 5931442, 3acda33 e bc6378c |
| F4 | Cobertura de negócio guiada pelo checklist das skills | feita, commits b1cbe59 e 1b30257 |
| F5 | VERDADES/MANDATES por projeto, feitas por entrevista | feita: F5a 3d5b3e7 6f33af7; F5b-1 b94f622 c5aa455; grilling U1 c55d8f4 4d70b16, U2 12d3876 ba0d7a4, U4 7cf9867 c6aadfb; F5b-2 (fundação por chat) fadd21b 76fd8e2; F5c telas e rótulos 1476389 0b6bcbb, fix do encerrar d755be2 e166ac2, docs b34630a, envio das verdades ao remoto 49bbda9 05b8f23 (feita) |
| F6 | Lacunas técnicas da entrevista de negócio saem como artefato (natureza `tecnica`, seção no AGENTS.md, cartão no questionamento). Usuário decidiu: técnico fora do Estúdio no MVP, sem papel `tecnico` | feita, commits 19f2f4b e c86a817 |
| F7 | Criar skill do projeto por entrevista | falta |

A fase `plano-melhoria` do log registra a avaliação e o PoC.

## Convenções

- Branch `feat/plano-melhoria-f0-f1`.
- Teste primeiro: cada defeito tem um teste vermelho antes da correção.
- A régua roda depois de cada fase que muda o que o agente lê. A linha de base é 56 lacunas, 12 que bloqueiam.
- A suíte inteira (`uv run pytest -q`) demora mais de 10 minutos; rode em segundo plano.

## Estado atual

- Branch `feat/plano-melhoria-f0-f1`, sem push. F0, F1, L0, R0, F2 e F3 com commit; o redator aceita espaço repetido em CPF, CNPJ e cartão (8cc8c75, 21ba3c2).
- Suíte inteira verde no último commit (c86a817): 1516 passaram.
- Régua rodou de novo no workspace do PoC (scratchpad da sessão 291125185533, `regua-r1`): 61 lacunas, 13 bloqueiam. Mesmo workspace da linha de base 56/12, então a diferença é ruído. Medir a F4 pede workspace gerado de novo com o código novo.
- F4: `## checklist` nas skills (bancario 1.2.0, 14 temas), cobertura no chat com `basta` travado sem tema pendente, `tema` nas perguntas da análise, cartão "Temas do negócio" na conversa. Prompts `entrevistar` e `perguntas` em 1.2.0.
- `ruff format --check .` acusa arquivos que já falhavam antes; ficou para um commit só de formatação.

## Pendências

- Os artefatos do PoC estão no scratchpad da sessão: `C:\Users\jbrav\AppData\Local\Temp\claude\s\946884718953\scratchpad\poc\` (`resultado.md` e o clone `ws`).

## Próximo passo

0. Medição F2-F6 feita (base 66/15, HEAD 1.4.0 57/14, HEAD 1.5.0 57/18 com 8 técnicas geradas, 9 das 13 técnicas que bloqueiam já registradas). Prompt perguntas 1.5.0 e scripts/regua/gerar.py com commit em 9cce293.
0b. Layout: estilos TUI e cabine fechados pelo usuário em 5 rodadas. Protótipos em prototipos/layout/ (tui.html, tui-conversa.html, tui.css, tui.js; impeccable.html, impeccable-conversa.html, cabine.css, cabine.js), commit depois da suíte. Próximo: reconstruir o app com seletor no menu Exibir (localStorage estudio.layout e estudio.tema), aba Conversa, conversa inteira com a pergunta aberta como última fala; só quando o usuário pedir.


1. Medir a F4 e os custos do README com LLM real (custo; decisão do usuário).
2. F6 feita. Medir com LLM real quantas lacunas técnicas o prompt perguntas 1.4.0 gera (custo; decisão do usuário).
3. F7: criar skill do projeto por entrevista.
4. Capturas das telas novas (fundação, verdades, rodada com recomendação) e das 15 desatualizadas pela F6 (questionamento, árvore, relatório) pedem mudar `scripts/capturar_manual.py`.
5. Trava entre processos no log de auditoria (adiada).
6. Push e PR quando o usuário pedir.

## Log

`C:\Users\jbrav\source\pm-interview\decisions.tsv`, fases `plano-melhoria`, `F0` e `F1`.
