# Vídeo do tour do Estúdio de Requisitos

O arquivo [`estudio-de-requisitos-tour.mp4`](estudio-de-requisitos-tour.mp4) mostra um percurso pela aplicação real, do login à publicação, com narração em português do Brasil. A análise, as rodadas de respostas e a alteração de uma resposta chamam o Claude Opus durante a gravação. As esperas longas aparecem aceleradas. O rótulo "acelerado Nx" na tela indica o fator N.

- Duração: 16:23.
- Formato: MP4, 1920x1080, vídeo H.264 e áudio AAC.
- Legenda: faixa pt-BR embutida, desligada por padrão. A mesma legenda está em [`estudio-de-requisitos-tour.srt`](estudio-de-requisitos-tour.srt).
- Narração: voz `pt_BR-cadu-medium` do Piper, gerada offline.
- Dados de partida: os projetos Cartões PF e Investimentos PF, que o painel mostra no começo, foram preparados antes da gravação com o LLM de demonstração. A reunião de capital de giro, de `samples/transcricoes/`, entra dividida em duas partes.
- Armazenamento: o MP4 fica no Git LFS. Se você vir um ponteiro de texto no lugar do vídeo, rode `git lfs pull`.

## Capítulos

| Início | Capítulo |
| --- | --- |
| 00:00 | Abertura |
| 00:30 | Login e papéis |
| 01:02 | Painel |
| 01:38 | Configurações: modelo de linguagem |
| 02:14 | Configurações: fontes e publicação |
| 02:51 | Configurações: preços e câmbio |
| 03:29 | Criar projeto |
| 03:53 | Criar entrevista |
| 04:25 | Carregar transcrições |
| 05:01 | Análise em segundo plano |
| 05:39 | Relatório da análise |
| 06:11 | Requisitos |
| 06:41 | Requisitos não funcionais |
| 06:59 | Diagramas |
| 07:49 | Questionamento por rodadas |
| 08:12 | Rascunho e retomada |
| 08:32 | Fatos das fontes e exportação |
| 08:51 | Registrar respostas |
| 09:54 | Árvore de decisão |
| 10:11 | Alterar uma resposta |
| 11:01 | Rodadas anteriores |
| 11:37 | Glossário e decisões |
| 12:00 | Confirmar entendimento |
| 12:15 | Aprovação por papéis |
| 13:28 | Publicação |
| 13:56 | Auditoria |
| 14:23 | Custo |
| 14:44 | Histórico Git |
| 15:00 | AGENTS.md e agentes |
| 15:28 | Tema escuro |
| 15:42 | Celular |
| 16:00 | Encerramento |

## Regravar o vídeo

O roteiro, com o texto de cada cena, está em `scripts/video/roteiro.yaml`.

A gravação usa o LLM padrão da máquina, o Claude Code, e custa de US$ 3 a 6. Ela também substitui as imagens e o `INDICE.md` de `docs/manual/img/`. Para gravar, rode na raiz do repositório:

```
uv run python scripts/video/tour.py
```

Para ensaiar sem custo, rode `uv run python scripts/video/tour.py --fake`. O ensaio usa o LLM de demonstração, grava em `data/video/` e não toca em `docs/`.

O comando roda estes passos, em ordem:

1. `narrar.py` gera a narração de cada cena com o Piper.
2. `asr.py` confere a narração de cada cena por reconhecimento de fala, com o faster-whisper.
3. `gravar.py` grava o percurso no Edge e as imagens do manual.
4. `montar.py` monta o vídeo, a legenda e os capítulos.
5. `asr.py` confere a fala do vídeo final, cena a cena.

Cada passo também roda sozinho. O cabeçalho de cada script explica a entrada e a saída.
