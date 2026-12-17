# Vídeo do tour do Estúdio de Requisitos

O arquivo [`estudio-de-requisitos-tour.mp4`](estudio-de-requisitos-tour.mp4) mostra um percurso pela aplicação real, com narração em português do Brasil. O percurso vai do login ao aceite da entrevista e segue para um novo ciclo por chat, que revisa um requisito aceito. A análise, as rodadas de respostas, a alteração de uma resposta, o aceite e o chat chamam o Claude Opus durante a gravação. As esperas longas aparecem aceleradas. O rótulo "acelerado Nx" na tela indica o fator N.

- Duração: 23:02.
- Formato: MP4, 1920x1080, vídeo H.264 e áudio AAC.
- Legenda: faixa pt-BR embutida, desligada por padrão. A mesma legenda está em [`estudio-de-requisitos-tour.srt`](estudio-de-requisitos-tour.srt).
- Narração: voz `pt_BR-cadu-medium` do Piper, gerada offline.
- Dados de partida: os projetos Cartões PF e Investimentos PF, que o painel mostra no começo, foram preparados antes da gravação com o LLM de demonstração. A reunião de capital de giro, de `samples/transcricoes/`, entra dividida em duas partes.
- Armazenamento: o MP4 fica no Git LFS. Se você vir um ponteiro de texto no lugar do vídeo, rode `git lfs pull`.
- Versão do produto: a gravação é de 3 de dezembro de 2026. Ela mostra o Estúdio daquele dia, e o Estúdio de hoje tem mais coisas. Veja [O que o vídeo não mostra](#o-que-o-vídeo-não-mostra).

## Capítulos

| Início | Capítulo |
| --- | --- |
| 00:00 | Abertura |
| 00:38 | Login e papéis |
| 01:15 | Painel |
| 01:50 | Configurações: modelo de linguagem |
| 02:27 | Configurações: fontes, repositório e permissões |
| 03:13 | Configurações: preços e câmbio |
| 03:51 | Criar projeto |
| 04:21 | Criar entrevista |
| 05:02 | Carregar transcrições |
| 05:39 | Análise em segundo plano |
| 06:21 | Relatório da análise |
| 06:53 | Requisitos |
| 07:24 | Requisitos não funcionais |
| 07:43 | Diagramas |
| 08:28 | Questionamento por rodadas |
| 08:58 | Rascunho e retomada |
| 09:23 | Fatos das fontes e exportação |
| 09:40 | Registrar respostas |
| 10:37 | Árvore de decisão |
| 10:54 | Alterar uma resposta |
| 11:45 | Rodadas anteriores |
| 12:21 | Requisitos não funcionais sugeridos |
| 13:09 | Glossário e decisões |
| 13:34 | Confirmar entendimento |
| 14:10 | Aceite da entrevista |
| 15:06 | Publicação |
| 15:35 | Novo ciclo por chat |
| 17:12 | Ciclo revisa um requisito aceito |
| 18:25 | Novo aceite |
| 20:22 | Auditoria |
| 20:49 | Custo |
| 21:10 | Histórico Git |
| 21:25 | AGENTS.md e agentes |
| 22:03 | Tema escuro |
| 22:17 | Celular |
| 22:34 | Encerramento |

## O que o vídeo não mostra

O vídeo vem antes destas mudanças. A narração e a legenda não as citam, e as telas gravadas não as têm:

- O seletor **Skills do entrevistador** e as skills de conhecimento.
- O cartão **Temas do negócio**, com o checklist de temas.
- As rodadas de até 3 perguntas com recomendação, e a pergunta aberta que abre a conversa por chat.
- A entrevista de fundação, as verdades do projeto e o cartão **Verdades do projeto** da visão geral.
- O cartão **Conecte o modelo de linguagem** do painel, que aparece até alguém escolher o provedor, e o botão **Usar este provedor**.
- A transcrição do chat com as perguntas do entrevistador como contexto. O vídeo diz que a conversa vira a transcrição "só com as falas" da área. Hoje as falas da área seguem como a única fonte, e as perguntas do entrevistador aparecem como contexto.

O [manual](../manual/MANUAL.md) e o [README](../../README.md) descrevem o Estúdio atual. O vídeo não foi regravado, porque uma regravação com o Claude Code tem custo.

## Regravar o vídeo

O roteiro, com o texto de cada cena, está em `scripts/video/roteiro.yaml`.

A gravação sem `--fake` chama o Claude Code e tem custo. A desta versão custou US$ 8,30, somado das auditorias da gravação. O script só escolhe o provedor com `--fake`. Sem `--fake`, o Estúdio recusa criar projeto, com o erro 409, até alguém escolher o provedor. Por isso, defina `ESTUDIO_LLM_PROVEDOR=claude_code` no ambiente ou no `.env` antes de gravar. Para gravar, rode na raiz do repositório:

```
uv run python scripts/video/tour.py
```

Para ensaiar sem custo, rode `uv run python scripts/video/tour.py --fake`. O ensaio usa o LLM de demonstração, que o próprio `--fake` escolhe, grava em `data/video/` e não toca em `docs/`.

O comando roda estes passos, em ordem:

1. `narrar.py` gera a narração de cada cena com o Piper.
2. `asr.py` confere a narração de cada cena por reconhecimento de fala, com o faster-whisper.
3. `gravar.py` grava o percurso no Edge.
4. `montar.py` monta o vídeo, a legenda e os capítulos.
5. `asr.py` confere a fala do vídeo final, cena a cena.

Cada passo também roda sozinho. O cabeçalho de cada script explica a entrada e a saída. As imagens do manual saem de outro script, o `scripts/capturar_manual.py`.
