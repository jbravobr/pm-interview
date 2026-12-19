# Criar uma skill de perfil ou de conhecimento

Este guia cria uma skill nova para o entrevistador do Estúdio. Ele cobre dois tipos. O perfil de domínio troca o texto dos prompts e a lista de temas de negócio. A skill de conhecimento acrescenta o vocabulário de um negócio, sem trocar o perfil. O exemplo do perfil usa o id `seguros`, e o da skill de conhecimento usa o id `credito-pj`. O formato do `SKILL.md` e as regras de validação estão em [Skills e perfil de domínio, na arquitetura](ARCHITECTURE.md#skills-e-perfil-de-domínio).

Uma entrevista usa um perfil e zero ou mais skills de conhecimento, que você escolhe antes da análise. `ESTUDIO_DOMINIO` define o perfil padrão da instalação, para a entrevista que não escolheu outro. O segmento PF, PJ ou AMBOS e a remoção de PII com dados brasileiros não mudam com a skill.

O Estúdio tem também skills de outros dois tipos, o método `grilling` e os roteiros `fundacao` e `skill-projeto`. O `grilling` é a base do método de condução do entrevistador: ele manda insistir até a resposta ser concreta, achar a contradição e separar o fato da decisão. Essas skills entram sozinhas em algumas tarefas e não aparecem no seletor. Este guia não as cria.

Este guia cria skills do aplicativo, que valem para todos os projetos e pedem um arquivo no código. Para ensinar um assunto a um projeto só, a pessoa de negócio cria uma skill do projeto por entrevista, pela tela. Veja [Criar uma skill do projeto, no manual](manual/MANUAL.md#criar-uma-skill-do-projeto).

Rode cada comando na raiz do repositório.

## Escrever o perfil

1. Copie a pasta do perfil `bancario` para uma pasta com o id do domínio novo:

	```
	cp -r src/estudio/skills/bancario src/estudio/skills/seguros
	```

	O id é o nome da pasta. O perfil fica no `SKILL.md` dentro dela.
2. No cabeçalho do `SKILL.md` novo, troque os quatro campos:

	```
	---
	name: seguros
	description: Conhecimento de uma seguradora brasileira para o entrevistador de requisitos do Estúdio. Use em entrevistas sobre apólices, sinistros e corretagem.
	metadata:
	  versao: 1.0.0
	  nome: Seguros
	---
	```

	O `name` precisa ser igual ao nome da pasta. A `description` não pode ficar vazia. Recue `versao` e `nome` com dois espaços, porque o YAML recusa tab no recuo.

3. Um trecho não pode ter `{{` nem uma linha que começa com `## `. Reescreva o trecho de cada seção para o domínio novo, sem mudar as linhas `## <chave>`.

	Cada trecho entra no meio de uma frase do prompt. Mantenha a forma de cada trecho do `bancario`: entre aspas ou entre crases, frase inteira ou termo solto. Para ver a frase em que um trecho entra, procure a chave nos prompts:

	```
	grep -n "{{persona}}" src/estudio/prompts/*.md
	```

	Os trechos do `bancario` mudam de linha no meio de algumas frases. O perfil novo não precisa copiar essas quebras.

	A seção `## checklist` não é um trecho de marcador. O passo 5 trata dela.
4. Reescreva a seção `rnf_base`. Ela é a lista base de requisitos não funcionais do domínio. Na análise, a tarefa `sugerir_rnf` compara os requisitos da entrevista com essa lista e propõe até 5 que faltam. Cada proposta vira uma pergunta para você, que cai na última rodada do questionamento.

	Comece cada item com uma das 12 categorias entre crases, como no `bancario`: `desempenho`, `disponibilidade`, `seguranca`, `privacidade`, `usabilidade`, `acessibilidade`, `auditabilidade`, `conformidade`, `escalabilidade`, `interoperabilidade`, `observabilidade` ou `manutenibilidade`. A sugestão do modelo só passa com uma dessas categorias. A conferência do passo 6 não olha as categorias da lista.

	Cite uma norma só onde ela vale para o domínio. O modelo pode citar a norma na sugestão, e você decide se adota.
5. Reescreva a seção `## checklist`. Ela lista os temas de negócio que o entrevistador precisa cobrir na conversa por chat. Na entrevista de negócio, os temas que o enquadramento propõe para a necessidade entram no mesmo checklist, antes dos da skill. Na análise, a tarefa `perguntas` gera uma pergunta para cada tema que a transcrição não responde. A cópia do `bancario` traz temas bancários. Troque todos pelos do domínio novo. Para entrevistar sem checklist, apague a seção.

	Siga estas regras:

	- Escreva um tema por linha, no formato `- <tema>`. Um tema que ocupa duas linhas faz o perfil falhar com `DominioInvalido`.
	- Escreva cada tema como uma pergunta de negócio, que a pessoa de negócio responde com o que sabe do dia a dia, como no `bancario`. O entrevistador não pede detalhe técnico a ela, e a tarefa `perguntas` manda o detalhe técnico para o time técnico, como lacuna técnica.
	- Liste só o tema cuja resposta muda um requisito ou um fluxo. O entrevistador só propõe encerrar quando nenhum tema fica pendente, então cada tema a mais pode alongar a conversa. Um tema sai da pendência por uma resposta, por um "não sei" ou, quando a necessidade o exclui, por "não se aplica".

	O id de cada tema é `<id>#<posição>`, como `seguros#1`. Veja os ids no passo 6.
6. Confira se o perfil compõe todas as tarefas:

	```
	uv run python -c "from estudio.prompts import TAREFAS, carregar; [carregar(t, 'seguros') for t in TAREFAS]"
	```

	Sem saída, o perfil está válido. Se o comando falha, a última linha traz o erro. A mensagem de `DominioInvalido` diz o motivo, como as chaves que faltam e as que sobram, ou o item do checklist fora do formato.

	Para listar os temas com os ids, rode:

	```
	uv run python -c "from estudio.prompts import checklist; [print(t.id, t.texto) for t in checklist('seguros')]"
	```

## Ligar o perfil

Escolha uma das duas formas. A primeira vale como padrão da instalação. A segunda vale para uma entrevista só.

**Como padrão da instalação.**

1. Ponha esta linha no arquivo `.env`:

	```
	ESTUDIO_DOMINIO=seguros
	```

2. Reinicie o servidor:

	```
	uv run estudio
	```

	O Estúdio lê o perfil uma vez, na partida. Se o perfil é inválido, o servidor mostra o erro e para antes de abrir a porta.
3. Analise uma entrevista que não escolheu outro perfil. Na linha **Versões de prompt** de `data/workspaces/<projeto>/entrevistas/<ENT>/analise.md`, cada versão traz `+dominio:seguros@1.0.0`.

**Numa entrevista.**

1. Na tela de nova entrevista, de nova conversa ou de novo ciclo, abra o seletor **Skills do entrevistador**. Em **Perfil**, marque **Seguros**. Uma skill nova aparece sem reiniciar o servidor, porque as telas leem a pasta `src/estudio/skills/` a cada abertura.
2. Numa entrevista que ainda não foi analisada, abra o bloco **Skills do entrevistador**, marque o perfil e clique em **Salvar as skills**.

Depois da análise, a escolha trava. Os requisitos e as perguntas já saíram do perfil escolhido, e a tela diz isso.

## Escrever uma skill de conhecimento

Uma skill de conhecimento dá ao entrevistador o vocabulário de um negócio, como os termos do crédito para empresas. Ela não troca a persona nem as normas do perfil. O texto dela entra no fim do prompt, na seção **Conhecimento das skills desta entrevista**.

1. Crie a pasta e o arquivo `SKILL.md`. O id é o nome da pasta:

	```
	mkdir src/estudio/skills/credito-pj
	```

	Se um projeto já tem uma skill própria com esse id, nele continua valendo a do projeto.

2. Escreva o cabeçalho. O campo `metadata.tipo` com o valor `conhecimento` faz a diferença: sem ele, o Estúdio trata a skill como perfil.

	```
	---
	name: credito-pj
	description: Vocabulário do crédito para empresas. Use em entrevistas sobre limite, garantia e rating de clientes PJ.
	metadata:
	  versao: 1.0.0
	  nome: Crédito PJ
	  tipo: conhecimento
	---
	```

	O `name` precisa ser igual ao nome da pasta, e a `description` não pode ficar vazia. O seletor mostra a `description` ao lado do nome, então escreva-a para a pessoa de negócio que escolhe a skill.
3. Escreva o conhecimento depois do cabeçalho, em Markdown livre. Não há seções de marcador. O Estúdio rebaixa em dois níveis os títulos que a skill usa, para que eles caiam abaixo do título da skill no prompt.
4. Opcional: acrescente a seção `## checklist` ao fim, com um tema por linha no formato `- <tema>`. Os temas da skill somam-se aos do perfil, e o entrevistador só propõe encerrar quando cada tema tem resposta, um "não sei" ou um "não se aplica". O id de cada tema é `<id>#<posição>`, como `credito-pj#1`.
5. Confira se todas as tarefas compõem com a skill:

	```
	uv run python -c "from estudio.prompts import SelecaoSkills, TAREFAS, carregar; s = SelecaoSkills('bancario', ('credito-pj',)); [carregar(t, s) for t in TAREFAS]"
	```

	Sem saída, a skill está válida. Se o comando falha, a última linha traz o erro. Uma skill sem `metadata.tipo: conhecimento` falha com "não é de conhecimento".
6. Numa entrevista que ainda não foi analisada, abra o seletor **Skills do entrevistador**. O grupo **Conhecimento** mostra uma caixa para **Crédito PJ**. Marque a caixa e clique em **Salvar as skills**. Na entrevista nova, o seletor está no formulário. As telas leem toda skill da pasta, então só abra o seletor depois da conferência do passo anterior.
7. Depois da análise, a versão de cada prompt em `analise.md` termina em `+skills:credito-pj@1.0.0`. Sem skill de conhecimento no aplicativo nem no projeto, o grupo **Conhecimento** não aparece.

## Mudar um perfil ou uma skill em uso

1. Edite os trechos do perfil ou o texto da skill de conhecimento. No `## checklist`, acrescente o tema novo no fim da lista. Inserir ou apagar um tema no meio muda o id dos temas seguintes, e uma conversa em andamento e as perguntas já gravadas passam a apontar para outro tema.
2. Suba `metadata.versao` no cabeçalho do `SKILL.md`. Assim, cada versão no `analise.md` e na auditoria aponta para um texto só. A regra vale para o checklist: ele não muda o texto do prompt, e a versão da skill é o único rastro da mudança.
3. Rode a conferência do passo 6 de [Escrever o perfil](#escrever-o-perfil) ou do passo 5 de [Escrever uma skill de conhecimento](#escrever-uma-skill-de-conhecimento).
4. Reinicie o servidor. O Estúdio guarda os prompts compostos na memória, e uma skill editada só vale depois do reinício. A skill de um projeto não segue estes passos: ela muda por um ciclo novo da entrevista dela e vale logo depois que você a adota.

As entrevistas já analisadas guardam a versão antiga no `analise.md`. As entrevistas ainda não analisadas passam a usar o texto novo.

## Trocar um texto que não tem marcador

Se o texto que muda entre domínios ainda está escrito no prompt, crie um marcador para ele.

1. No prompt em `src/estudio/prompts/`, troque o texto por um marcador novo, como `{{nome_da_chave}}`.
2. Acrescente a seção `## nome_da_chave` ao `SKILL.md` de cada perfil em `src/estudio/skills/`. Um perfil sem a seção falha na partida da instalação que o usa.
3. No `bancario`, ponha na seção nova o texto que saiu do prompt. Assim, o texto composto do `bancario` não muda.
4. Suba a `versao` do prompt editado e a `metadata.versao` de cada perfil.
5. Rode os testes:

	```
	uv run pytest -q
	```
