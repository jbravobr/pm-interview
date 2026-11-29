# Estúdio de Requisitos — Arquitetura (sandbox)

## Objetivo

Transformar transcrições de entrevistas com áreas de negócio (banco, PF e PJ, todos os produtos) em
requisitos funcionais, não funcionais e regras de negócio, **e** em jornadas e fluxos (BPMN, sequência,
workflow de estados, jornada do cliente). Tudo rastreável até o trecho da entrevista, versionado em Git
e consumível por Claude Code e outros agentes.

O sandbox roda localmente sem Azure. Cada dependência de nuvem fica atrás de uma interface com uma
implementação local (fake) e uma implementação real (REST). Trocar de sandbox para o banco é configuração.

## Fluxo

1. Analista cria **Projeto** e **Entrevista** (área, entrevistados, produto, segmento).
2. Analista faz upload de uma ou várias **transcrições** (`.txt`, `.md`, `.vtt`, `.docx`).
3. `ingest` normaliza em `Transcricao.segmentos`. `redact` remove PII (CPF, CNPJ, e-mail, telefone,
   cartão com Luhn, agência/conta) **antes** de qualquer chamada ao LLM ou gravação no Git.
4. `analisar` chama o LLM por tarefa (requisitos, processos BPMN, sequências, workflows, jornadas,
   perguntas, glossário). A saída é validada contra `estudio.domain.models`. Cada `Fonte.trecho` passa
   por verificação determinística contra a transcrição redigida. Um item sem fonte verificável é descartado
   e registrado no relatório da análise.
5. **Questionamento** (adaptado de `mattpocock/skills` grilling): as perguntas formam uma árvore
   (`depende_de`). A **fronteira** são as perguntas abertas cujas dependências estão resolvidas. Cada
   **rodada** mostra a fronteira inteira, numerada, com recomendação. "Sim" aceita a recomendação.
   - Pergunta de **fato**: o sistema tenta resolver sozinho consultando as fontes de conhecimento
     (Confluence, Azure DevOps Wiki, Jira, Azure Boards, Databricks). Se não acha, vira pergunta de decisão
     marcada "fato não encontrado nas fontes".
   - Pergunta de **decisão**: só humano responde. Cada resposta gera um `Decisao` (DEC) e reprocessa os
     itens afetados, que ganham uma nova versão.
   - A rodada aberta pode ser exportada como **questionário** Markdown (to-questionnaire) para alguém
     responder de forma assíncrona.
   - O glossário é atualizado na hora em que um termo é resolvido (domain-modeling).
   - **Portão de confirmação**: com a fronteira vazia, a área confirma o entendimento compartilhado. Só
     depois disso a entrevista pode ser publicada.
6. Aprovação dos requisitos conforme `estudio.domain.states.REQUISITO`.
7. **Publicar** envia os itens aprovados ao rastreador de trabalho (Jira ou Azure Boards) e à wiki
   (Confluence ou Azure DevOps Wiki), e faz push do repositório de specs.

## Formatos de dados

- `src/estudio/domain/models.py` é o contrato. Não duplique formatos em outro lugar.
- `src/estudio/domain/states.py` contém as únicas transições válidas e os papéis que podem dispará-las.

## Workspace versionado (fonte de verdade dos artefatos)

Cada projeto é um repositório Git em `data/workspaces/<projeto>/`. Toda gravação é um commit com o
usuário como autor e uma mensagem descritiva. O histórico e o diff de cada artefato vêm do Git.

```
<projeto>/
  AGENTS.md            índice para agentes: o que existe, como ler, convenções (CLAUDE.md aponta p/ ele)
  GLOSSARY.md
  projeto.yaml
  entrevistas/ENT-0001/entrevista.yaml
  entrevistas/ENT-0001/TRN-0001.md     transcrição redigida, segmentos numerados
  entrevistas/ENT-0001/analise.md      relatório: itens gerados, descartados e motivo
  requisitos/RF-0001.md                front matter YAML (o modelo) + corpo legível
  processos/PRC-0001.json | .bpmn | .md   modelo, BPMN 2.0 com DI, explicação numerada
  sequencias/SEQ-0001.json | .mmd | .md
  workflows/WFL-0001.json | .mmd | .md
  jornadas/JOR-0001.json | .mmd | .md
  perguntas/PRG-0001.yaml
  decisoes/DEC-0001.md                 formato ADR
  questionarios/ENT-0001-rodada-01.md
```

Cada `.md` de diagrama embute o código Mermaid em bloco cercado (o GitHub e o Azure DevOps renderizam) ou
referencia o `.bpmn`, e traz a explicação numerada passo a passo.

Os arquivos originais enviados ficam fora do Git em `data/raw/` e não seguem para o LLM.

## Diagramas: sem sobreposição por construção

O LLM produz só o **modelo** (`ProcessoBPMN`, `DiagramaSequencia`, `Workflow`, `Jornada`). O código
determinístico produz a notação e o layout:

- **BPMN**: layout próprio em grade (lanes nas linhas, camadas por caminho mais longo nas colunas),
  arestas ortogonais roteadas por corredores entre células, trilhas distintas por aresta, laços
  roteados por baixo. Um verificador garante que não há interseção de nó com nó, de aresta com nó
  (exceto os extremos), de segmentos colineares entre arestas nem de rótulo com nó. A saída é BPMN 2.0 XML
  com DI, renderizado no navegador por bpmn-js.
- **Sequência**: Mermaid `sequenceDiagram` com `autonumber`.
- **Workflow**: Mermaid `stateDiagram-v2`.
- **Jornada**: Mermaid `journey`.
- A numeração dos passos é idêntica no diagrama e na explicação.

## Portas e adaptadores

| Porta | Implementações |
| --- | --- |
| `LLM` | `fake` (determinística, offline), `anthropic` (Anthropic API ou Claude no Microsoft Foundry), `openai_compat` (Foundry `/openai/v1`, Azure OpenAI, OpenAI, Ollama) |
| `FonteConhecimento` (busca de fatos) | Confluence, Azure DevOps Wiki, Jira, Azure Boards, Databricks (Unity Catalog + SQL Statement API), fake |
| `RastreadorTrabalho` (publicação) | Jira, Azure Boards, fake |
| `Wiki` (publicação) | Confluence, Azure DevOps Wiki, fake |
| `Autenticacao` | sandbox: usuários de desenvolvimento com papéis. No banco: Entra ID OIDC |
| `Redator` | regex BR (sandbox). No banco: Azure AI Language PII |

A configuração vem de variáveis de ambiente `ESTUDIO_*` (pydantic-settings). Os segredos ficam só em
variável de ambiente ou Key Vault, nunca no Git.

## Segurança (controles já no sandbox)

- PII removida antes do LLM e do Git. Upload com lista de extensões permitidas e limite de tamanho.
- Saída do LLM tratada como entrada não confiável: validação de schema, verificação de trechos e escape
  de qualquer texto inserido em Mermaid, XML e HTML.
- Sessão assinada, cookie `HttpOnly` e `SameSite=Strict`, token CSRF em todo POST, CSP sem script
  inline, sem CDN (JS vendorizado), RBAC por papel em toda transição.
- Trilha de auditoria: commits do Git com autor, mais `prompt_version` e modelo registrados em `analise.md`.

## Mapeamento para o banco (Azure)

App Service ou Container Apps com VNet; Entra ID; Microsoft Foundry com Private Endpoint atrás de
APIM; Azure Repos como remote do workspace; Key Vault; Azure AI Language PII; Azure Boards e Wiki ou
Jira e Confluence; Databricks com Unity Catalog.
