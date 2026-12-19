# Vídeo da sessão completa do Estúdio de Requisitos

O arquivo [`estudio-de-requisitos-tour.mp4`](estudio-de-requisitos-tour.mp4) mostra uma sessão contínua na aplicação real, com narração em português do Brasil. A sessão começa com o painel vazio e vai do cadastro de verdades, glossário e skill à entrevista por chat, à conclusão, à publicação e a um novo ciclo. Ela alterna os layouts Cabine, claro e escuro, e TUI. Uma máscara escurece a tela em volta do que a narração cita.

As conversas, as análises, as rodadas, a alteração de uma resposta e a conclusão chamam o Claude Opus durante a gravação. As esperas longas aparecem aceleradas, e o rótulo "acelerado Nx" indica o fator N.

- Duração: 24:13.
- Formato: MP4, 1920x1080, vídeo H.264 e áudio AAC.
- Legenda: faixa pt-BR embutida, desligada por padrão. A mesma legenda está em [`estudio-de-requisitos-tour.srt`](estudio-de-requisitos-tour.srt).
- Narração: voz `pt_BR-cadu-medium` do Piper, gerada offline.
- Respostas da entrevista: Ana Souza é uma personagem. Outro modelo, o Claude Sonnet, escreve as falas dela a partir da ficha do caso em `scripts/video/pessoa.py`, porque as perguntas mudam a cada gravação.
- Simulado: as páginas do Confluence, os itens do Jira e as tabelas do Databricks vêm da fonte de demonstração, e a publicação vai para destinos simulados. O banco e as pessoas são fictícios.
- Armazenamento: o MP4 fica no Git LFS. Se você vir um ponteiro de texto no lugar do vídeo, rode `git lfs pull`.

## O que esta gravação não mostra como aconteceu

- **Realce refeito aos 8:30.** Na montagem, uma imagem parada com o realce na pergunta 3 substituiu cerca de 7 s da tela original e somou 8 s à cena. O texto da tela é o original. O `montar.py` não refaz esse ajuste: uma montagem nova da gravação original sai sem ele.
- **Ana não vê o diagrama.** O modelo que escreve as falas dela só recebe texto. Por isso, perto de 9:55, ela diz que o diagrama não abriu, embora ele apareça na tela.
- **Nenhuma resposta contrariou uma verdade.** O confronto de 8:30 é entre uma verdade do projeto e uma página de alçadas. O aviso sobre uma resposta contrária a uma verdade, citado na cena das verdades, não aparece.

## Capítulos

| Início | Capítulo |
| --- | --- |
| 00:00 | Abertura |
| 00:33 | Os dois layouts |
| 01:03 | Configurações: modelo de linguagem |
| 01:30 | Configurações: fontes, repositório e custos |
| 02:10 | Criar o projeto |
| 02:31 | Verdades do projeto |
| 03:19 | Glossário |
| 03:40 | Ensinar uma skill ao entrevistador |
| 06:15 | Adotar a skill |
| 06:39 | Começar a entrevista por chat |
| 07:06 | Enquadramento e temas |
| 07:33 | Fatos das fontes |
| 07:57 | O entrevistador insiste |
| 08:30 | O entrevistador confronta |
| 09:30 | Diagrama no meio da conversa |
| 09:53 | Até não faltar nada |
| 14:03 | Relatório da análise, no TUI |
| 14:33 | Requisitos |
| 14:56 | Requisitos não funcionais |
| 15:10 | Diagramas |
| 16:00 | Questionamento com teclas de função |
| 16:42 | Rodada a rodada |
| 17:39 | Árvore de decisão, no Cabine escuro |
| 18:00 | Mudar de ideia |
| 19:27 | Concluir a entrevista |
| 20:17 | Publicação |
| 20:38 | Entrevista por transcrição |
| 21:32 | Novo ciclo, no TUI |
| 22:55 | Auditoria, custo e histórico |
| 23:25 | Pronto para quem constrói |
| 23:45 | Celular |
| 23:55 | Encerramento |

## Regravar o vídeo

O roteiro, com o texto de cada cena, está em `scripts/video/roteiro.yaml`. Os `comentarios` dele descrevem o que o modelo fez nesta gravação. Depois de gravar de novo, reveja cada um e monte outra vez.

A gravação usa o LLM padrão da máquina, o Claude Code. A desta versão custou US$ 16,51, somado das auditorias da gravação e das falas de Ana. Para gravar, rode na raiz do repositório:

```
uv run python scripts/video/tour.py
```

Para ensaiar sem custo, rode `uv run python scripts/video/tour.py --fake`. O ensaio usa o LLM de demonstração, grava em `data/video/` e não toca em `docs/`.

O comando roda estes passos, em ordem:

1. `narrar.py` gera a narração de cada cena com o Piper.
2. `asr.py` confere a narração de cada cena por reconhecimento de fala, com o faster-whisper.
3. `gravar.py` grava o percurso no Edge.
4. `montar.py` monta o vídeo, a legenda e os capítulos.
5. `asr.py` confere a fala do vídeo final, cena a cena.

Cada passo também roda sozinho. O cabeçalho de cada script explica a entrada e a saída. As imagens do manual saem de outro script, o `scripts/capturar_manual.py`.
