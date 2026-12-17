# Criar um perfil de domínio

Este guia cria um perfil de domínio novo para os prompts do Estúdio e liga o perfil pela variável `ESTUDIO_DOMINIO`. O exemplo usa o id `seguros`. O formato do `SKILL.md` e as regras de validação estão em [Perfil de domínio, na arquitetura](ARCHITECTURE.md#perfil-de-domínio).

O perfil vale para todos os projetos da instalação. Ele troca o texto dos prompts e a lista de temas de negócio que o entrevistador cobre. O segmento PF, PJ ou AMBOS e a remoção de PII com dados brasileiros não mudam.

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
4. Reescreva a seção `rnf_base`. Ela é a lista base de requisitos não funcionais do domínio. Na análise, a tarefa `sugerir_rnf` compara os requisitos da entrevista com essa lista e propõe até 5 que faltam. Cada proposta vira uma pergunta para a área, que cai na última rodada do questionamento.

	Comece cada item com uma das 12 categorias entre crases, como no `bancario`: `desempenho`, `disponibilidade`, `seguranca`, `privacidade`, `usabilidade`, `acessibilidade`, `auditabilidade`, `conformidade`, `escalabilidade`, `interoperabilidade`, `observabilidade` ou `manutenibilidade`. A sugestão do modelo só passa com uma dessas categorias. A conferência do passo 6 não olha as categorias da lista.

	Cite uma norma só onde ela vale para o domínio. O modelo pode citar a norma na sugestão, e a área decide se adota.
5. Reescreva a seção `## checklist`. Ela lista os temas de negócio que o entrevistador precisa cobrir na conversa por chat. Na análise, a tarefa `perguntas` gera uma pergunta para cada tema que a transcrição não responde. A cópia do `bancario` traz temas bancários. Troque todos pelos do domínio novo. Para entrevistar sem checklist, apague a seção.

	Siga estas regras:

	- Escreva um tema por linha, no formato `- <tema>`. Um tema que ocupa duas linhas faz o perfil falhar com `DominioInvalido`.
	- Escreva cada tema como uma pergunta de negócio, que a área responde com o que sabe do dia a dia, como no `bancario`. O entrevistador e a tarefa `perguntas` não pedem detalhe técnico.
	- Liste só o tema cuja resposta muda um requisito ou um fluxo. O entrevistador só propõe encerrar quando nenhum tema fica pendente, então cada tema a mais pode alongar a conversa.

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

1. Ponha esta linha no arquivo `.env`:

	```
	ESTUDIO_DOMINIO=seguros
	```

2. Reinicie o servidor:

	```
	uv run estudio
	```

	O Estúdio lê o perfil uma vez, na partida. Se o perfil é inválido, o servidor mostra o erro e para antes de abrir a porta.
3. Analise uma entrevista. Na linha **Versões de prompt** de `data/workspaces/<projeto>/entrevistas/<ENT>/analise.md`, cada versão termina em `+dominio:seguros@1.0.0`.

## Mudar um perfil em uso

1. Edite os trechos do perfil. No `## checklist`, acrescente o tema novo no fim da lista. Inserir ou apagar um tema no meio muda o id dos temas seguintes, e uma conversa em andamento e as perguntas já gravadas passam a apontar para outro tema.
2. Suba `metadata.versao` no cabeçalho do `SKILL.md`. Assim, cada versão no `analise.md` e na auditoria aponta para um texto só. A regra vale para o checklist: ele não muda o texto do prompt, e a versão do perfil é o único rastro da mudança.
3. Rode a conferência do passo 6 de [Escrever o perfil](#escrever-o-perfil).
4. Reinicie o servidor.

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
