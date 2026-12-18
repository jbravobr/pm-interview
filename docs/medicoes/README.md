# Medições da régua de construibilidade

A régua entrega um workspace aceito a um agente, que planeja a construção e lista as lacunas que encontra. Cada pasta desta página guarda uma medição: `relatorio.md`, o texto do agente; `contagem.json`, a soma feita pelo script; e `uso.json`, o custo da rodada do agente.

**A linha de base é a medição de `9cce293`: 57 lacunas, 18 bloqueiam. Dessas 18, o workspace já registra 11 como pergunta aberta, e 7 são desconhecidas.** Compare com ela a próxima medição.

## Resultados

Cada célula de lacuna traz o total e, depois da barra, as que bloqueiam o começo de uma fatia.

| Medição | Commit do Estúdio | Lacunas | Registradas | Desconhecidas | Custo da geração | Custo da régua |
|---|---|---:|---:|---:|---:|---:|
| [Base](1403b1f/relatorio.md) | `1403b1f`, antes das fases F2 a F6, com o prompt `perguntas` 1.1.0 | 66 / 15 | 0 / 0 | 66 / 15 | US$ 4,24 | US$ 1,16 |
| [F2 a F6](c86a817/relatorio.md) | `c86a817`, com o prompt `perguntas` 1.4.0 | 57 / 14 | 0 / 0 | 57 / 14 | US$ 4,52 | US$ 1,00 |
| [Linha de base nova](9cce293/relatorio.md) | `9cce293`, com o prompt `perguntas` 1.5.0 | 57 / 18 | 11 / 11 | 46 / 7 | US$ 4,63 | US$ 0,90 |

As três medições usam o modelo `claude-opus-5-5` na geração e na régua, o prompt [`scripts/regua/prompt.md`](../../scripts/regua/prompt.md) 1.1.0 e o mesmo roteiro, [`scripts/regua/gerar.py`](../../scripts/regua/gerar.py). As datas são 17 e 18 de dezembro de 2026. A medição de `9cce293` rodou antes do commit, com o prompt que o commit gravou.

Contagem por classe, com o total e as que bloqueiam:

| Classe | `1403b1f` | `c86a817` | `9cce293` | Registradas em `9cce293` |
|---|---:|---:|---:|---:|
| `negocio` | 36 / 7 | 31 / 3 | 33 / 3 | 0 / 0 |
| `negocio-vago` | 9 / 2 | 6 / 2 | 3 / 2 | 0 / 0 |
| `tecnico` | 14 / 6 | 16 / 9 | 18 / 13 | 11 / 11 |
| `achavel` | 7 / 0 | 4 / 0 | 3 / 0 | 0 / 0 |

## Como ler os números

- **Registrada** é a lacuna que cita, na coluna `artefato`, um `PRG-nnnn` com status `aberta` no workspace medido. O script confere o status no clone que o agente leu.
- **Desconhecida** é toda a diferença. Ela inclui a lacuna coberta por uma pergunta que o agente não citou.
- Registrada não quer dizer respondida. A pergunta técnica aberta segue para o time técnico e não trava o aceite.
- Cada medição é uma rodada só. O workspace da primeira avaliação, medido duas vezes, deu 56 / 12 e 61 / 13. Uma diferença desse tamanho pode ser ruído.
- O roteiro responde "sim" a toda pergunta da área. Uma recomendação que só aponta para outro documento vira decisão, e a lacuna continua.

Para recontar uma medição, rode o comando abaixo. Sem `--repo`, o script não diz quais lacunas são registradas. Os clones medidos não estão no repositório.

```bash
uv run python scripts/regua/medir.py --contar docs/medicoes/9cce293/relatorio.md --repo PASTA_DO_WORKSPACE_MEDIDO
```

## 11 das 13 lacunas técnicas que bloqueiam já são pergunta aberta

A avaliação anterior contou 9, e o corpo do commit `9cce293` repete esse número. O 9 é o número de linhas com o texto "(aberta)". A conta perdeu a linha 47, que cita `PRG-0013` sem essa marca, e a linha 80, que diz "(abertas)". As duas citam perguntas abertas.

A coluna **Cobre** compara o texto da lacuna com o da pergunta, à mão. O script não faz essa comparação.

| Linha de [`relatorio.md`](9cce293/relatorio.md) | Lacuna | Pergunta aberta | Cobre |
|---:|---|---|---|
| 25 | Plataforma de crédito nova ou existente, e a stack | nenhuma | não |
| 27 | Origem dos dados do cliente | `PRG-0011` | sim |
| 28 | Provedor de identidade, perfis e política de segurança | `PRG-0018` | em parte: não pede o texto da política |
| 37 | Onde os anexos ficam | `PRG-0016` | em parte: não pede o tamanho aceito |
| 42 | Aviso de vencimento novo ou existente | `PRG-0012` | em parte: pede o sistema atual, não se ele continua |
| 46 | API e horários do motor de rating | `PRG-0013` | em parte: não pede como saber que o motor voltou |
| 47 | Fonte do rating da última concessão | `PRG-0013` | sim |
| 50 | Consulta ao SCR e ao bureau | `PRG-0014` | sim |
| 54 | Planilha de covenants | `PRG-0015` | sim |
| 71 | Tarefa e e-mail do gerente na plataforma | `PRG-0017` | em parte: só o serviço de notificação |
| 74 | Sistema em que o contrato é formalizado | nenhuma | não |
| 78 | API de notificação, e-mail e push | `PRG-0017` | sim |
| 80 | Status e perfis no internet banking PJ | `PRG-0017` e `PRG-0018` | em parte: não pede como saber quem é master ou representante legal |

## As 7 lacunas desconhecidas que bloqueiam

Nas colunas **Transcrição** e **Checklist** estão fatos. Eles vêm de [`a-capital-giro-pj.txt`](../../samples/transcricoes/a-capital-giro-pj.txt), da seção `checklist` da skill [`bancario`](../../src/estudio/skills/bancario/SKILL.md) 1.2.0 e das perguntas do workspace medido. A coluna **O que evitaria** é inferência: nenhuma correção foi testada.

| Linha e classe | Lacuna | Transcrição | Checklist | O que evitaria |
|---|---|---|---|---|
| 26, `negocio` | Campos da proposta | Não responde. Cita valor, garantias e documentos, sem lista de campos. | Cobre, no item 2. A análise não gerou pergunta desse item. | Tirar da cota os temas do checklist sem resposta, como o prompt 1.5.0 fez com as perguntas técnicas. A análise já gerou 10 perguntas para a área, o máximo da cota. |
| 35, `negocio-vago` | Lista de documentos do Simples | Não responde. Os segmentos 21 a 23 dizem que a coordenação do Cadastro sabe. | Cobre, no item 14. `PRG-0006` perguntou a lista junto com outras duas dúvidas. | Manter uma pendência com dono quando a resposta só aponta para outro documento. A recomendação aceita foi "usar a lista própria do cadastro". |
| 53, `negocio-vago` | Valor a partir do qual há covenants | Não responde. O segmento 34 diz "para limites maiores". | Não cobre. `PRG-0007` perguntou mesmo assim, sem tema. | A mesma pendência com dono. A recomendação aceita foi "a partir do valor definido na política de crédito PJ". Um item do checklist sobre valores de corte ajudaria. |
| 56, `negocio` | Como cada garantia conta na cobertura | Não responde. O segmento 25 dá os tipos e os 120%. | Não cobre. Nenhuma pergunta trata do cálculo. | Um item do checklist sobre cálculo: o que entra na conta, o que fica fora e com que desconto. |
| 63, `negocio` | Como o rating muda a alçada | Não responde. O segmento 12 cita o rating, e o 46 só dá valores. | Cobre, no item 4. `PRG-0001` perguntou. | Entregar ao modelo a página inteira da fonte, e não fechar a pergunta de fato cuja resposta diz que o trecho está cortado. A correção entrou depois da medição: o trecho passou a 4000 caracteres e o prompt `resolver_fato` 1.0.2 recusa trecho cortado. |
| 25, `tecnico` | Plataforma nova ou existente, e a stack | Responde em parte. O segmento 6 mostra que a plataforma existe. Ninguém diz se o projeto a estende nem qual é a stack. | Não cobre. | Um item do checklist que pergunte se o projeto muda um sistema atual ou cria outro. A stack segue como pergunta técnica: o prompt 1.5.0 a cita, e o modelo não a gerou. |
| 74, `tecnico` | Sistema em que o contrato é formalizado | Não responde. Os segmentos 60 e 62 citam só o prazo e a confirmação. | Não cobre. | Gerar a pergunta técnica também para a etapa do processo sem sistema citado. O prompt 1.5.0 parte do sistema citado, e a etapa 27 do `PRC-0002` não cita nenhum. |

Na linha 63, o Estúdio tinha a resposta e a cortou. O documento de alçadas da fonte falsa diz "Rating E ou pior sobe uma alçada". A função `trecho`, em [`src/estudio/connectors/_texto.py`](../../src/estudio/connectors/_texto.py), entrega 280 caracteres, e o texto que chegou ao modelo acaba em "Rating E ou pior sobe…". A resposta gravada em `PRG-0001` avisa que o trecho está cortado, e mesmo assim a pergunta ficou como `resolvida_por_fonte`. A correção entrou depois desta medição, com o trecho de 4000 caracteres e a regra do prompt `resolver_fato` 1.0.2 sobre o `…`, e nenhum número ou relatório acima foi remedido.

Três das sete lacunas também aparecem, com outras palavras, nas medições de `1403b1f` e `c86a817` e bloqueiam nas duas: os campos da proposta, a stack da plataforma e a formalização do contrato.
