# Criar um perfil de domínio

Este guia cria um perfil de domínio novo para os prompts do Estúdio e liga o perfil pela variável `ESTUDIO_DOMINIO`. O exemplo usa o id `seguros`. O formato do `SKILL.md` e as regras de validação estão em [Perfil de domínio, na arquitetura](ARCHITECTURE.md#perfil-de-domínio).

O perfil vale para todos os projetos da instalação. Ele troca só o texto dos prompts. O segmento PF, PJ ou AMBOS e a remoção de PII com dados brasileiros não mudam.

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
4. Reescreva a seção `rnf_base`. Ela é a lista base de requisitos não funcionais do domínio. Na análise, a tarefa `sugerir_rnf` compara os requisitos da entrevista com essa lista e propõe até 5 que faltam. Cada proposta vira uma pergunta para a área, que cai na última rodada do questionamento.

	Comece cada item com uma das 12 categorias entre crases, como no `bancario`: `desempenho`, `disponibilidade`, `seguranca`, `privacidade`, `usabilidade`, `acessibilidade`, `auditabilidade`, `conformidade`, `escalabilidade`, `interoperabilidade`, `observabilidade` ou `manutenibilidade`. A sugestão do modelo só passa com uma dessas categorias. A conferência do passo 5 não olha as categorias da lista.

	Cite uma norma só onde ela vale para o domínio. O modelo pode citar a norma na sugestão, e a área decide se adota.
5. Confira se o perfil compõe todas as tarefas:

	```
	uv run python -c "from estudio.prompts import TAREFAS, carregar; [carregar(t, 'seguros') for t in TAREFAS]"
	```

	Sem saída, o perfil está válido. Se o comando falha, a última linha traz o erro. A mensagem de `DominioInvalido` diz o motivo, como as chaves que faltam e as que sobram.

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

1. Edite os trechos do perfil.
2. Suba `metadata.versao` no cabeçalho do `SKILL.md`. Assim, cada versão no `analise.md` e na auditoria aponta para um texto só.
3. Rode a conferência do passo 5 de [Escrever o perfil](#escrever-o-perfil).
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
