# ADR 0001: comentários e dúvidas ficam no workspace Git

**Status:** proposto em 2026-11-29. O código não implementa nada deste ADR. Ele só entrega as URLs estáveis da seção [Contexto](#contexto) e segue as regras de [O que a interface atual precisa respeitar](#o-que-a-interface-atual-precisa-respeitar).

**Revisão:** em 2026-12-03, o ADR continua proposto e sem código. A seção [Revisão de 2026-12-03: papéis, aceite e ciclos](#revisão-de-2026-12-03-papéis-aceite-e-ciclos) registra o que mudou no contexto desde a proposta. O texto anterior fica como foi escrito. Em 2026-12-17, a seção [Revisão de 2026-12-17: fundação e participação](#revisão-de-2026-12-17-fundação-e-participação) conferiu o ADR contra o código da branch `feat/plano-melhoria-f0-f1`. Em 2026-12-19, a seção [Revisão de 2026-12-19: sem papéis e sem aprovação](#revisão-de-2026-12-19-sem-papéis-e-sem-aprovação) registra que o Estúdio deixou de ter papéis. Leia as revisões anteriores por ela: onde elas falam de papel, de aceite por outra pessoa ou de participação, a revisão de 2026-12-19 vale.

## Contexto

O Estúdio de Requisitos grava cada projeto num repositório Git em `data/workspaces/<projeto>/`. Cada operação na interface vira um commit, com a pessoa logada como autora. As perguntas `PRG-NNNN` têm rodada, dependências em `depende_de` e uma natureza, `fato` ou `decisao`. Cada resposta vira uma decisão `DEC-NNNN`. O log `auditoria/eventos.jsonl` é só de acréscimo e encadeado por hash. Antes de gravar, o `Redator` troca dados pessoais por marcadores como `[CPF]`. Os papéis são `analista`, `area_negocio`, `aprovador` e `admin`, e cada um dispara alguma transição.

A visão colaborativa vem depois. Nela, desenvolvedores, PO, PM e os próprios entrevistados leem as respostas, marcam dúvidas e devolvem perguntas sobre um item ou sobre o conteúdo inteiro. Este ADR escolhe onde esses comentários vivem e o que a interface de hoje precisa respeitar para não bloquear a extensão.

O código entrega estas URLs:

| Alvo | URL | Âncoras |
| --- | --- | --- |
| Requisito | `/projetos/{projeto}/requisitos/RF-0001` | `#descricao`, `#criterios`, `#criterio-{n}`, `#fontes`, `#fonte-{n}`, `#decisoes`, `#conflitos`, `#publicacoes` e `#versoes`. |
| Diagrama | `/projetos/{projeto}/diagramas/SEQ-0001` | `#explicacao` e `#versoes`. |
| Pergunta | `/projetos/{projeto}/perguntas/PRG-0001` | Nenhuma. A URL abre a árvore de decisão da entrevista com a pergunta selecionada. Na tela do questionamento, cada pergunta tem `id="PRG-0001"`. |
| Decisão | `/projetos/{projeto}/decisoes/DEC-0001` | Nenhuma. |
| Entrevista | `/projetos/{projeto}/entrevistas/ENT-0001` | `#TRN-0001-12`, o segmento 12 da transcrição `TRN-0001`. |
| Termo do glossário | `/projetos/{projeto}` | `#termo-{slug}`. |

Três fatos do código limitam o desenho:

- `Workspace.exclusivo` é uma trava por processo, e toda gravação no projeto espera por ela. `responder_perguntas` chama o LLM fora da trava. Para gravar, ele pega a trava de novo e confere o `HEAD` do projeto. Se o `HEAD` mudou durante o LLM, ele não grava nada e levanta `ProjetoMudou`.
- `Workspace.proximo_id` devolvia o maior número entre os arquivos que existem, mais um. Se a reanálise removia o item de maior número de um prefixo, o próximo id repetia o número removido, e a URL antiga abria outro artefato. A rodada 2 corrigiu isso: `proximo_id` conta também os arquivos removidos em qualquer commit.
- A reanálise remove requisitos em rascunho e diagramas, e marca as perguntas abertas como `descartada`.

## Opções

O ADR compara cinco lugares para guardar os comentários:

1. **Arquivos no workspace Git.** Cada comentário vira `comentarios/<alvo>/<id>.yaml`, gravado num commit. O `AGENTS.md` indexa as dúvidas abertas.
	- A favor: o comentário fica ao lado do artefato, no mesmo histórico e no mesmo push para o Azure Repos. Agentes leem comentários como leem perguntas e decisões. `transacao` e `proximo_id` já servem.
	- Contra: cada comentário é um commit, e a tela **Histórico** precisa de um filtro para não se encher deles. Cada gravação espera a trava do projeto. Apagar um texto exige reescrever o histórico do Git.
2. **Eventos no log de auditoria.** As ações `comentario.criar` e `duvida.marcar` entram em `auditoria/eventos.jsonl`, e a tela monta os fios a partir do log.
	- A favor: o log já é só de acréscimo e já entra no Git.
	- Contra: o log é trilha de auditoria, não depósito de conteúdo. `LogAuditoria.eventos` lê e valida o arquivo inteiro a cada consulta, e `LIMITE_TEXTO` corta cada texto em 4000 caracteres. O `AGENTS.md` não indexa o log. Um dado pessoal que o redator deixou passar nunca sai, porque remover a linha quebra a cadeia de hash.
3. **Azure DevOps ou Jira.** Os comentários ficam nos itens que os conectores publicam.
	- Contra: só requisitos em `publicado` chegam ao rastreador. Diagramas, perguntas, decisões e transcrições não têm item lá, e nenhuma âncora existe. Os comentários não voltam ao Estúdio, não passam pelo redator e não entram na auditoria. Entrevistados externos precisariam de licença e de acesso ao rastreador.
4. **Banco próprio fora do Git.**
	- A favor: escrita concorrente sem a trava, consulta rápida e remoção real de um texto.
	- Contra: cria uma segunda fonte de verdade. Agentes e o repositório no Azure Repos perdem a discussão. Pede infraestrutura nova, backup e migração.
5. **Comentários dentro do artefato,** numa lista `comentarios` no front matter.
	- Contra: cada comentário cria uma versão nova do requisito, e `#versoes` mistura discussão com conteúdo. `incorporar` regrava o requisito com a saída do LLM e teria de proteger mais um campo. Pergunta, decisão e diagrama mudariam de formato.

## Recomendação

Use a opção 1, com um evento de auditoria por operação, sem o texto. Inclua a URL do Estúdio no item que a publicação manda ao rastreador e à wiki, para que a discussão volte ao Estúdio. Descarte as opções 2, 3 e 5 pelos motivos acima. Reavalie a opção 4 se a trava virar um gargalo medido ou se o banco exigir apagar comentários como rotina.

### O alvo é o id da URL, e a âncora degrada

O alvo é o id do caminho da URL, e a âncora é o fragmento sem `#`. Num segmento, o alvo é `ENT-0001` e a âncora é `TRN-0001-12`. Num termo, o alvo é `projeto` e a âncora é `termo-{slug}`. Um comentário sobre o conteúdo inteiro aponta para `ENT-0001` ou para `projeto`, sem âncora. Este é o arquivo `comentarios/RF-0001/CMT-0007.yaml`:

```yaml
id: CMT-0007
tipo: duvida
alvo: RF-0001
ancora: criterio-2
trecho: Dado um cliente PJ com limite aprovado, quando ele pede a renovação...
versao: 3f2a9c1
entrevista_id: ENT-0001
responde_a: null
autor: joao-silva-1a2b3c4d
criado_em: 2026-12-03T14:02:11Z
texto: O limite vale por CNPJ ou por grupo econômico?
status: aberta
pergunta_id: null
```

`versao` é o SHA do último commit do arquivo do alvo. `trecho` existe só nas âncoras de posição, `criterio-{n}` e `fonte-{n}`. A tela calcula onde o comentário aparece a cada leitura e nunca regrava o arquivo. Ela segue esta ordem:

1. Uma âncora de seção, como `criterios`, fica no lugar, porque o nome não depende do conteúdo. Um segmento também fica, porque uma transcrição carregada não muda.
2. Numa âncora de posição, a tela procura o item com o texto igual a `trecho` e mostra o comentário nele, com o número atual.
3. Sem item igual, o comentário sobe para a seção `criterios` ou `fontes`. Ele leva a marca "sobre a versão `3f2a9c1`" e o link do diff até a versão atual.
4. Sem a âncora, como num termo renomeado, o comentário sobe para o alvo inteiro, com a mesma marca.
5. Sem o alvo, como num rascunho que a reanálise removeu, o comentário aparece na entrevista `entrevista_id`, com a marca "alvo removido".

### Dois papéis novos leem e comentam, sem transições

O papel `colaborador` lê todas as telas do projeto, cria comentário e dúvida, e responde. Ele não dispara transição de `ENTREVISTA` nem de `REQUISITO` e fica fora de `CRIAR` e de `RESPONDER`. Os quatro papéis atuais também comentam.

O papel `entrevistado` tem os mesmos direitos, só nas entrevistas em que o login da pessoa está em `Entrevistado.contato`. Nelas, ele vê a entrevista, as perguntas, as decisões e os requisitos que a publicação levaria: os que citam as transcrições da entrevista ou que uma decisão dela alterou. Um papel separado protege o caso de erro. Sem o app role, a pessoa não vê nada, e uma marca esquecida no `colaborador` mostraria o projeto inteiro.

O entrevistado externo entra como convidado B2B no tenant do banco, com o app role do papel `entrevistado`. O login Entra ID atual serve, porque o token do convidado sai do tenant do banco e passa na checagem de `tid`. Confira esse ponto no primeiro convite. O analista copia o login da pessoa, gerado por `login_de`, para `Entrevistado.contato`. Descarte o link mágico por e-mail: quem recebe o link encaminhado age em nome do entrevistado. Se o banco proibir convidados, use o caminho de hoje, **Exportar questionário (Markdown)**, e o analista registra a resposta.

### Cada comentário passa pelo redator e deixa trilha

O texto passa pelo `Redator` das transcrições antes de gravar, e o aviso mostra quantos dados saíram. O Estúdio não guarda o texto original, nem em `data/raw/`. O `RedatorRegexBR` não remove nomes de pessoa e de empresa, nem em comentários, nem em transcrições. A troca pelo Azure AI Language PII resolve os dois casos.

Cada operação grava um commit, com a pessoa como autora e uma mensagem como `comentario(RF-0001#criterio-2): criar CMT-0007`. Ela também grava no log do projeto um evento `comentario.criar`, `comentario.responder`, `duvida.marcar`, `duvida.converter` ou `duvida.resolver`. O `alvo` do evento é o `CMT-NNNN`. Os detalhes levam o alvo do comentário, a âncora, a contagem de dados removidos e o `pergunta_id`. Eles não levam o texto, porque uma linha do log nunca sai.

### Uma dúvida vira pergunta de decisão ligada ao item

A dúvida segue uma máquina de estados nova, `DUVIDA`, em `src/estudio/domain/states.py`:

| De | Evento | Para | Quem |
| --- | --- | --- | --- |
| `aberta` | `resolver` | `resolvida` | O autor da dúvida ou o `analista`. |
| `aberta` | `converter` | `em_questionamento` | O `analista`. |
| `em_questionamento` | A pergunta recebe uma `DEC-NNNN`. | `resolvida` | O sistema. |
| `em_questionamento` | A reanálise descarta a pergunta. | `aberta` | O sistema. |

`converter` cria uma `PRG-NNNN` de natureza `decisao` na entrevista `entrevista_id`. A natureza é `decisao` porque as fontes já rodaram, e uma pessoa levantou a dúvida ao ler o resultado. Quando o alvo é requisito ou diagrama, ele entra em `afeta`. O corpo cita a URL do alvo com a âncora. A pergunta ganha o campo `origem: CMT-0007`, e o modelo `Pergunta` muda, porque ele recusa campo extra. A pergunta entra na fronteira da próxima rodada. Se a entrevista está em `entendimento_confirmado` ou em `publicada`, `converter` também dispara um evento novo, `incluir_pergunta`, com as mesmas origens e o mesmo destino de `alterar_resposta`.

### A notificação começa na tela

A primeira versão não manda e-mail. A visão geral do projeto e a tela da entrevista ganham a lista **Dúvidas abertas**, montada a partir de `comentarios/`, e o `AGENTS.md` lista as mesmas dúvidas. A pessoa em `conduzida_por` vê a dúvida nova, e o autor da dúvida vê a resposta. O e-mail vem depois, por uma porta nova `Notificador`, com uma implementação `fake` como as outras portas. A mensagem leva o tipo do evento e a URL, nunca o texto, porque o texto pode ter um dado que o redator deixou passar. Uma falha de envio não desfaz a operação.

### O que a interface atual precisa respeitar

Estas regras valem desde a rodada 2:

- Todo elemento endereçável tem o `id` igual à âncora da tabela do Contexto. Nenhum campo de formulário usa um desses `id`, como `descricao`.
- O `n` de `criterio-{n}` e de `fonte-{n}` é a posição na lista do front matter, a partir de 1. Ele nunca vem da ordem da tela depois de um filtro.
- Uma âncora dentro de um `<details>`, como `TRN-0001-12`, abre o bloco quando a página carrega com o fragmento.
- O estado que muda o que a pessoa vê fica na URL, como a pergunta selecionada na árvore e os filtros de **Requisitos**. Uma URL copiada mostra a mesma coisa a outra pessoa.
- Toda ação manda o id de domínio, como `escolha-PRG-0001` em `questionamento.html`. Nenhuma ação manda o índice da linha ou a posição na tela.
- Um id nunca volta a ser usado. `proximo_id` já garante isso pelo histórico do Git, e `test_id_removido_nunca_volta`, em `tests/core/test_workspace.py`, guarda a regra.
- Cada seção endereçável tem um título próprio. O botão **Comentar** entra ao lado dele sem mudar o layout.

## Consequências

- O contrato em `src/estudio/domain/models.py` ganha `Comentario`, o campo `origem` em `Pergunta` e os papéis `colaborador` e `entrevistado` em `Papel`. A máquina `DUVIDA` e o evento `incluir_pergunta` de `ENTREVISTA` entram em `states.py`.
- O papel `entrevistado` traz autorização por objeto. Hoje todo usuário logado vê todas as telas.
- Quem comenta não espera o LLM de `responder_perguntas`, porque a chamada roda fora da trava. Mas cada comentário é um commit e muda o `HEAD`. Um comentário gravado durante o LLM faz a resposta falhar com `ProjetoMudou`, e a pessoa precisa enviar de novo.

## Revisão de 2026-12-03: papéis, aceite e ciclos

Entre a proposta e esta revisão, a branch `feat/entrevista-por-chat` mudou o fluxo da entrevista. A [arquitetura](../ARCHITECTURE.md#fluxo-de-uma-entrevista) descreve o fluxo novo. A recomendação continua a mesma: comentários e dúvidas ficam no workspace Git, como na opção 1. Estes fatos mudam a leitura do texto acima:

- **Papéis.** Os papéis são `area`, `aprovador` e `admin`. Os valores `analista` e `area_negocio` viram `area` na leitura. Onde o texto diz `analista`, leia `area`, inclusive na máquina `DUVIDA`. Os papéis novos `colaborador` e `entrevistado` continuam como propostos.
- **Estados.** A entrevista não tem mais o estado `publicada`. Depois da confirmação, o aprovador aceita, e a entrevista passa a `aceita`. Publicar é opcional e não muda o estado. Onde o texto cita `publicada`, leia `aceita`. O evento `incluir_pergunta` sairia de `entendimento_confirmado` ou de `aceita`, as mesmas origens de `alterar_resposta` com a entrevista já confirmada.
- **Requisitos da entrevista.** O requisito não passa mais por `em_revisao`, `validado` e `publicado`. Ele fica em `rascunho` até o aceite da entrevista, que o leva a `aprovado`. Os requisitos que o papel `entrevistado` veria passam a ser os de que a entrevista é dona, pela função `entrevista_dona`. A opção 3 continua descartada: a publicação leva só requisitos aprovados, nunca diagramas, perguntas, decisões ou transcrições.
- **Separação de funções.** Quem participou de uma entrevista não a aceita. A função `participantes` conta como participação todo evento da entrevista no log do projeto, menos os do usuário `sistema` e as ações do aprovador. Um evento `comentario.criar` com `entrevista_id` tornaria o autor participante. A extensão precisa decidir quais eventos de comentário contam. Uma dúvida convertida em pergunta muda o conteúdo da entrevista e deveria contar. Um comentário que só pergunta talvez não.
- **Ciclos.** Uma entrevista aceita pode ter um ciclo seguinte, outra entrevista ligada por `ciclo_de`. Uma dúvida sobre um requisito aceito tem, nesse caso, um caminho além de `converter`: virar a intenção de um novo ciclo.
- **Conversa por chat.** A conversa fica fora do Git até a análise, em `<dados>/conversas/`. Um comentário sobre uma fala não teria alvo estável antes da análise. Depois dela, o alvo é o segmento da transcrição de formato `chat`, com a mesma âncora `#TRN-NNNN-n` das outras transcrições.

## Revisão de 2026-12-17: fundação e participação

O ADR continua proposto, e o código ainda não implementa comentários nem dúvidas. A branch `feat/plano-melhoria-f0-f1` acrescentou dois fatos que tocam o desenho:

- **Entrevista de fundação.** Uma entrevista tem um tipo, `negocio` ou `fundacao`, e a fundação tem a própria máquina de estados, `FUNDACAO`. Ela levanta as verdades do projeto e não tem questionamento. O evento `incluir_pergunta` seria da máquina `ENTREVISTA` e não valeria na fundação. Uma dúvida sobre uma verdade do projeto não vira pergunta de uma entrevista de negócio. O caminho dela seria a intenção de um novo ciclo da fundação, como o ADR já propõe para o requisito aceito. A [arquitetura](../ARCHITECTURE.md#verdades-e-entrevista-de-fundação) descreve a fundação.
- **Participação.** A função `participantes` continua como o ADR a descreve. A regra do aceite, porém, lê mais que ela: `Estudio.onde_participou` também segue as decisões dos requisitos rejeitados do desfecho, porque revogar por decisão conta como participar, e, na fundação, conta quem agiu nela. A decisão em aberto sobre os eventos de comentário passa a incluir esta pergunta: um comentário sobre uma verdade torna o autor participante da fundação?

## Revisão de 2026-12-19: sem papéis e sem aprovação

O ADR continua proposto, e o código ainda não implementa comentários nem dúvidas. O Estúdio mudou de modelo de acesso. Quem entra pode tudo, e o login só identifica a pessoa na auditoria e na autoria dos commits. A recomendação continua a mesma: comentários e dúvidas ficam no workspace Git, como na opção 1. Estes fatos mudam a leitura do texto acima, inclusive das duas revisões anteriores:

- **Papéis.** Não existem `analista`, `area`, `aprovador` nem `admin`, e o tipo `Papel` saiu de `src/estudio/domain/models.py`. O `Usuario` tem só `login` e `nome`. Onde o texto diz que um papel dispara uma transição, leia que qualquer pessoa logada a dispara. Isso vale também para a máquina `DUVIDA`: `resolver` e `converter` ficam abertos a qualquer pessoa logada.
- **Os papéis `colaborador` e `entrevistado`.** A proposta pressupunha papéis que limitam o que cada pessoa vê e faz. Hoje todo usuário logado vê e faz tudo, e o acesso é um só: entrar. Um entrevistado externo, que veria só as entrevistas dele, precisaria de um mecanismo de acesso restrito que o Estúdio não tem. O ADR não propõe esse mecanismo. É uma decisão em aberto, antes de qualquer código de comentário.
- **Participação.** Não existe mais a regra de que quem participou de uma entrevista não a conclui. A função `participantes` e a regra `onde_participou` saíram, e a pergunta sobre quais eventos de comentário contam como participação deixa de existir.
- **Estados.** Não existem `entendimento_confirmado`, a confirmação em separado, a devolução nem o aceite por outra pessoa. A entrevista de negócio vai de `em_questionamento` direto a `aceita`, que a tela chama de **Concluída**, quando a pessoa conclui. O evento `incluir_pergunta` sairia de `em_questionamento` ou de `aceita`, as mesmas origens de `alterar_resposta`, e levaria a entrevista a `em_questionamento`. O nome `aceita`, a rota `/aceitar`, o arquivo `aceite.yaml` e a tag `aceite/ENT-NNNN` continuam.
- **Requisitos.** O requisito continua em `rascunho`, `aprovado` ou `rejeitado`. Concluir a entrevista aprova de uma vez os requisitos dela em rascunho.
- **Conhecimento do projeto.** As verdades e os termos do glossário se cadastram direto na página do projeto, e a entrevista de fundação virou opcional. A [revisão de 2026-12-17](#revisão-de-2026-12-17-fundação-e-participação) dizia que a dúvida sobre uma verdade seguiria pela intenção de um novo ciclo da fundação. Hoje a verdade também muda por cadastro direto, e a extensão precisa escolher entre os dois caminhos.
- **Conversa por chat.** O entrevistador recebe verdades, glossário, skills e fontes em todo turno. A extensão precisa decidir se uma dúvida aberta também chega a ele.
