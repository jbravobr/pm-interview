# Configurar o login pelo Microsoft Entra ID

Este guia registra o Estúdio de Requisitos como aplicativo no Microsoft Entra ID e liga o login por OpenID Connect com `ESTUDIO_AUTH=entra`. O código está em `src/estudio/web/oidc.py`, e os testes estão em `tests/web/test_entra.py`.

O fluxo é authorization code com PKCE. O navegador vai à tela de login da Microsoft e volta a `/auth/callback` com um código de uso único. O servidor troca esse código pelo `id_token` no token endpoint, valida o token e abre a sessão. PKCE é um par de valores que prova, na troca, que o pedido vem de quem começou o login.

Você precisa de:

- Uma conta com permissão para registrar aplicativos no tenant do banco e para atribuir pessoas a aplicativos empresariais.
- O nome do host HTTPS do Estúdio, como `estudio.banco.exemplo`. Este guia chama esse nome de `<host>`.
- Saída HTTPS do servidor para `login.microsoftonline.com`. Veja [Liberar a rede até a Microsoft](#liberar-a-rede-até-a-microsoft).

## Registrar o aplicativo no Entra ID

1. No [Microsoft Entra admin center](https://entra.microsoft.com), em **App registrations**, clique em **New registration**.
2. Em **Name**, escreva `Estúdio de Requisitos`.
3. Em **Supported account types**, escolha **Accounts in this organizational directory only**.
	O Estúdio aceita só tokens do tenant configurado. Ele confere os claims `iss` e `tid` de cada `id_token`.
4. Em **Redirect URI**, escolha a plataforma **Web**.
5. No campo da URI, escreva `https://<host>/auth/callback`.
6. Clique em **Register**.
7. Na página **Overview**, copie os dois identificadores:
	- **Application (client) ID** vai em `ESTUDIO_ENTRA_CLIENT_ID`.
	- **Directory (tenant) ID** vai em `ESTUDIO_ENTRA_TENANT_ID`.
8. Em **Authentication**, deixe desmarcadas as opções **Access tokens** e **ID tokens** de **Implicit grant and hybrid flows**.
	O Estúdio recebe o `id_token` no token endpoint, não na URL de retorno.
9. Para testar na sua máquina, adicione em **Authentication** a redirect URI `http://localhost:<porta>/auth/callback`, da plataforma **Web**.
	A porta padrão do Estúdio é `8000`. A seção [Testar na sua máquina](#testar-na-sua-máquina) mostra a configuração local.
10. Em **API permissions**, confira as permissões delegadas `openid` e `profile` do Microsoft Graph. Adicione as que faltarem.
11. Clique em **Grant admin consent**. Confirme na janela seguinte.
	Sem esse consentimento, a política do tenant pode mostrar à pessoa uma tela que pede aprovação de administrador.

O Estúdio pede os escopos `openid profile`. O escopo `profile` traz os claims `oid` e `preferred_username`, que formam o login da pessoa. O Estúdio não chama o Microsoft Graph e não usa a permissão `User.Read` que o portal põe em todo registro novo.

## Criar a credencial do aplicativo

O Estúdio se identifica no token endpoint com um certificado ou com um client secret. Defina só um dos dois. Com os dois definidos, a app não sobe.

Prefira o certificado. O client secret é uma senha que vai no corpo de toda troca de código, e quem lê a variável de ambiente pode usar essa senha em outro lugar. Com certificado, a chave privada não sai do servidor. Cada troca leva uma client assertion: um JWT que o Estúdio assina na hora, que vale 5 minutos e tem um `jti` único.

### Usar um certificado (recomendado)

O Estúdio lê um único arquivo PEM, sem senha, com a chave privada RSA e o certificado. O portal recebe só o certificado.

1. Se a PKI do banco emite o certificado da aplicação, pule para o passo 2 com o par dela. Para gerar um par autoassinado, rode:

	```
	openssl req -x509 -newkey rsa:2048 -nodes -keyout estudio.key -out estudio.crt -days 365 -subj "/CN=estudio-de-requisitos"
	```

	A opção `-nodes` grava a chave sem senha. O Estúdio não lê chave com senha.
2. Junte a chave e o certificado num arquivo:

	```
	cat estudio.key estudio.crt > estudio.pem
	```

	A ordem da chave e do certificado no arquivo não importa. Se o arquivo traz uma cadeia, o certificado da aplicação precisa ser o primeiro certificado do arquivo.
3. Em **Certificates & secrets**, na aba **Certificates**, clique em **Upload certificate**.
4. Envie `estudio.crt`. Nunca envie `estudio.pem`, porque ele contém a chave privada.
5. Copie `estudio.pem` para o servidor. Dê permissão de leitura só à conta que roda o Estúdio.
6. Defina `ESTUDIO_ENTRA_CERTIFICADO` com o caminho absoluto de `estudio.pem`.
7. Apague as cópias de `estudio.key` e `estudio.pem` que ficaram fora do servidor.

A cada troca de código, `CertificadoCliente` assina a client assertion com PS256. O cabeçalho do JWT traz `typ` igual a `JWT` e `x5t#S256`, o thumbprint SHA-256 do certificado em base64url. O Entra ID usa esse thumbprint para achar o certificado enviado no passo 4.

O Estúdio lê o arquivo só na inicialização. Para trocar o certificado antes do vencimento:

1. Envie o certificado novo em **Certificates & secrets**. O antigo continua valendo.
2. Troque o arquivo no servidor.
3. Reinicie o Estúdio.
4. Remova o certificado antigo do portal.

### Usar um client secret

1. Em **Certificates & secrets**, na aba **Client secrets**, clique em **New client secret**.
2. Escolha a validade.
3. Clique em **Add**.
4. Copie o valor da coluna **Value** para `ESTUDIO_ENTRA_CLIENT_SECRET`.
	O portal mostra esse valor só uma vez. Não copie o **Secret ID**, que identifica o segredo mas não autentica.
5. Anote a data de vencimento.

O Estúdio lê o segredo só na inicialização. Para trocar o segredo antes do vencimento:

1. Crie um segredo novo, como nos passos 1 a 4.
2. Troque o valor de `ESTUDIO_ENTRA_CLIENT_SECRET`.
3. Reinicie o Estúdio.
4. Apague o segredo antigo no portal.

## Dar os papéis do Estúdio

O Estúdio tem três papéis: `area`, `aprovador` e `admin`. O [README](../README.md#usuários-de-desenvolvimento-e-papéis) mostra o que cada papel pode fazer. Os valores antigos `analista` e `area_negocio` ainda valem e viram `area`. Uma instalação com `analista=Estudio.Analista` continua funcionando sem mudança.

O Estúdio tira os papéis de três claims do `id_token`:

- `roles` traz os app roles do aplicativo atribuídos à pessoa.
- `groups` traz os object IDs dos grupos da pessoa.
- `oid` traz o object ID da própria pessoa. Só a [tela de Permissões](#pela-tela-de-permissões) dá papel por `oid`.

As regras vêm de dois lugares, e a pessoa recebe a soma dos dois:

- `ESTUDIO_ENTRA_PAPEIS`, na instalação. A variável é obrigatória no modo `entra`.
- A tela **Configurações › Permissões**, que o admin edita sem reiniciar o Estúdio.

Use app roles, por dois motivos:

- **Overage de grupos.** Acima de 200 grupos, o Entra ID tira o claim `groups` do JWT e põe `_claim_names` ou `hasgroups` no lugar. O Estúdio não consulta o Microsoft Graph para buscar a lista. A pessoa em overage não recebe os papéis que vêm de grupo. Se nenhuma regra de app role ou de pessoa dá papel a ela, e há pelo menos uma regra de grupo, ela recebe 403. Com regras só de app roles, o Estúdio ignora o overage.
- **Quem dá o acesso.** Só quem administra o aplicativo empresarial no Entra ID atribui um app role. Com grupos, o acesso ao Estúdio fica com quem controla os membros do grupo, inclusive o dono do grupo.

### Com app roles (recomendado)

Crie um app role por papel. Esta tabela sugere os valores:

| Papel | **Value** do app role |
| --- | --- |
| `area` | `Estudio.Area` |
| `aprovador` | `Estudio.Aprovador` |
| `admin` | `Estudio.Admin` |

Não use um GUID como **Value**. O Estúdio trata todo valor em formato de GUID como object ID de grupo.

1. No registro do aplicativo, em **App roles**, clique em **Create app role**.
2. Preencha **Display name** e **Description**.
3. Em **Allowed member types**, escolha **Users/Groups**.
4. Em **Value**, escreva o valor do papel.
5. Clique em **Apply**.
6. Repita os passos 1 a 5 para cada papel.
7. Em **Enterprise applications**, abra **Estúdio de Requisitos**.
8. Em **Users and groups**, clique em **Add user/group**.
9. Escolha as pessoas ou os grupos.
10. Escolha o app role.
11. Clique em **Assign**.
12. Defina `ESTUDIO_ENTRA_PAPEIS` com os valores dos app roles:

	```
	ESTUDIO_ENTRA_PAPEIS=area=Estudio.Area,aprovador=Estudio.Aprovador,admin=Estudio.Admin
	```

O claim `roles` não pede nada em **Token configuration**. O Entra ID põe no `id_token` os app roles atribuídos à pessoa.

Para barrar no Entra ID quem não tem app role, ligue **Assignment required?** em **Properties**, no aplicativo empresarial. Com essa opção, a pessoa sem atribuição vê o erro `AADSTS50105` na página da Microsoft e não chega ao Estúdio. O Estúdio não registra essa tentativa.

### Com grupos

Se alguma pessoa que usa o Estúdio pode estar em mais de 200 grupos, use app roles. Essa pessoa não recebe os papéis dos grupos. Sem app role nem regra de pessoa, ela recebe 403 por overage.

1. No registro do aplicativo, em **Token configuration**, clique em **Add groups claim**.
2. Marque **Security groups**.
3. Na seção **ID**, escolha **Group ID**.
4. Deixe desmarcada a opção **Emit groups as role claims**.
	Com essa opção marcada, os grupos vão para o claim `roles`, e as regras de grupo não casam.
5. Clique em **Add**.
6. Em **Groups**, copie o **Object ID** de cada grupo.
7. Defina `ESTUDIO_ENTRA_PAPEIS` com os object IDs:

	```
	ESTUDIO_ENTRA_PAPEIS=area=5a5a5a5a-1111-4222-8333-444444444444,aprovador=6b6b6b6b-2222-4333-8444-555555555555
	```

### Como o Estúdio lê `ESTUDIO_ENTRA_PAPEIS`

A função `regras_papel`, em `src/estudio/web/oidc.py`, lê a variável na inicialização:

- O formato é `papel=valor`, com os itens separados por vírgula. O Estúdio ignora os espaços em volta de cada parte.
- O papel é `area`, `aprovador` ou `admin`. `analista` e `area_negocio` viram `area`.
- Um valor em formato de GUID casa só com o claim `groups`. A comparação ignora maiúsculas e minúsculas.
- Qualquer outro valor casa só com o claim `roles`. A comparação diferencia maiúsculas e minúsculas: `Estudio.Admin` não casa com `estudio.admin`.
- Um papel pode aparecer mais de uma vez. Com `admin=Estudio.Admin,admin=<object-id>`, quem tem o app role ou está no grupo recebe `admin`.
- Você pode misturar regras de grupo e de app role.
- A pessoa recebe todo papel que tem pelo menos uma regra que casa. Um grupo ou app role sem regra não dá papel.

A separação entre os dois claims fecha uma brecha. Um tenant pode emitir nomes de grupo em vez de object IDs. Se qualquer claim casasse com qualquer valor, um grupo criado com o nome `Estudio.Admin` daria o papel `admin`. Com a separação, um nome casa só com `roles`, e só quem administra o aplicativo atribui app roles. O teste `test_usuario_sem_papel_recebe_403_amigavel` cobre os dois cruzamentos: grupo com nome de app role e app role com GUID de grupo.

### Pela tela de Permissões

O admin dá papéis sem reiniciar o Estúdio, em **Configurações › Permissões**, na rota `/configuracoes/permissoes`. A tela lista as regras de `ESTUDIO_ENTRA_PAPEIS` em **Definidas na instalação**, só para leitura. As linhas de **Definidas nesta tela** se somam a elas.

1. Entre com uma conta que tenha o papel `admin`.
2. Abra **Configurações** e clique na aba **Permissões**.
3. Em **Definidas nesta tela**, escolha o tipo da linha:
	- **Grupo do Entra ID**: o object ID do grupo, copiado do portal do Entra ID, em **Groups**.
	- **Pessoa do Entra ID**: o object ID da pessoa, copiado do portal do Entra ID, em **Users**. O Estúdio compara com o claim `oid`.
	- **App role**: o **Value** do app role, como `Estudio.Aprovador`.
4. Marque os papéis da linha.
5. Clique em **Salvar as permissões**.

A tela grava em `<dados>/config/conexoes.json`, o mesmo arquivo das outras configurações, e aceita até 500 linhas. Ela recusa salvar se ninguém ficar com `admin` ou com `aprovador`, contando também as regras da instalação. Cada gravação vira um evento `config.alterar` na auditoria global, com as linhas de antes e as de depois.

## Configurar as variáveis de ambiente

O Estúdio lê as variáveis do ambiente e do arquivo `.env` da pasta em que o processo começa. Uma variável de ambiente vence o valor do `.env`. Os campos estão em `ConfiguracaoWeb`, em `src/estudio/web/config.py`. A validação das variáveis `ESTUDIO_ENTRA_*` está em `config_entra`, em `src/estudio/web/oidc.py`, e só roda no modo `entra`.

Na coluna **Obrigatória**, "com `entra`" quer dizer obrigatória quando o login resolvido é `entra`.

| Variável | Obrigatória | Padrão | Regras |
| --- | --- | --- | --- |
| `ESTUDIO_AUTH` | não | `dev` com `ESTUDIO_MODO_DEV=true`. `entra` com `ESTUDIO_MODO_DEV=false`. | `dev` ou `entra`, em minúsculas. Outro valor impede a app de subir. |
| `ESTUDIO_MODO_DEV` | não | `true` | Com `false`, o cookie de sessão ganha `Secure`, as respostas ganham HSTS e `ESTUDIO_SECRET_KEY` passa a ser obrigatória. Com `false`, `ESTUDIO_AUTH=dev` impede a app de subir. |
| `ESTUDIO_SECRET_KEY` | com `ESTUDIO_MODO_DEV=false` | vazio | Chave que assina o cookie de sessão. Fora do modo dev, precisa de 32 caracteres ou mais. Vazia no modo dev, a app gera uma chave aleatória a cada início, e as sessões caem ao reiniciar. |
| `ESTUDIO_ENTRA_TENANT_ID` | com `entra` | sem padrão | **Directory (tenant) ID**, no formato GUID. Um nome de domínio, como `banco.onmicrosoft.com`, impede a app de subir. |
| `ESTUDIO_ENTRA_CLIENT_ID` | com `entra` | sem padrão | **Application (client) ID**, no formato GUID. |
| `ESTUDIO_ENTRA_CLIENT_SECRET` | com `entra`, esta ou `ESTUDIO_ENTRA_CERTIFICADO` | sem padrão | **Value** do client secret. A app não sobe com esta variável e `ESTUDIO_ENTRA_CERTIFICADO` definidas ao mesmo tempo. |
| `ESTUDIO_ENTRA_CERTIFICADO` | com `entra`, esta ou `ESTUDIO_ENTRA_CLIENT_SECRET` | sem padrão | Caminho do arquivo PEM sem senha, com a chave privada RSA e o certificado. Um caminho relativo parte da pasta em que o processo começa. |
| `ESTUDIO_ENTRA_REDIRECT_URI` | com `entra` | sem padrão | Igual à redirect URI registrada, no formato `https://<host>/auth/callback`. Aceita porta. `http` só vale com o host `localhost` ou `127.0.0.1`. O caminho é exatamente `/auth/callback`, sem barra final, query ou fragmento. |
| `ESTUDIO_ENTRA_PAPEIS` | com `entra` | vazio | Regras `papel=valor` separadas por vírgula. Veja [Como o Estúdio lê `ESTUDIO_ENTRA_PAPEIS`](#como-o-estúdio-lê-estudio_entra_papeis). |
| `ESTUDIO_SESSAO_HORAS` | não | `8` | Duração máxima da sessão, em horas, contada do login. Também é o `Max-Age` do cookie. |

Um `.env` de produção com certificado e app roles fica assim:

```dotenv
ESTUDIO_MODO_DEV=false
ESTUDIO_AUTH=entra
ESTUDIO_SECRET_KEY=<64-caracteres-aleatorios>
ESTUDIO_ENTRA_TENANT_ID=<directory-tenant-id>
ESTUDIO_ENTRA_CLIENT_ID=<application-client-id>
ESTUDIO_ENTRA_CERTIFICADO=/etc/estudio/estudio.pem
ESTUDIO_ENTRA_REDIRECT_URI=https://estudio.banco.exemplo/auth/callback
ESTUDIO_ENTRA_PAPEIS=area=Estudio.Area,aprovador=Estudio.Aprovador,admin=Estudio.Admin
```

Para gerar uma `ESTUDIO_SECRET_KEY` de 64 caracteres, rode:

```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

No Azure, entregue `ESTUDIO_SECRET_KEY` e `ESTUDIO_ENTRA_CLIENT_SECRET` como variáveis de ambiente vindas do Key Vault. O Estúdio não lê o Key Vault direto.

## Ligar o login pelo Entra ID

`ESTUDIO_AUTH` escolhe o login. O valor vem só de variável de ambiente ou do `.env`. Nenhuma tela do Estúdio muda esse valor, porque trocar o login pela interface seria uma escalada de privilégio.

A tabela mostra o login que vale em cada combinação:

| `ESTUDIO_MODO_DEV` | Sem `ESTUDIO_AUTH` | `ESTUDIO_AUTH=dev` | `ESTUDIO_AUTH=entra` |
| --- | --- | --- | --- |
| `true`, o padrão | login de desenvolvimento | login de desenvolvimento | Entra ID |
| `false` | Entra ID | a app não sobe | Entra ID |

No modo `entra`, `ESTUDIO_USUARIOS_DEV` não vale. No modo `dev`, as variáveis `ESTUDIO_ENTRA_*` não valem, e `/auth/callback` responde 404.

1. Defina as variáveis da seção anterior.
	Fora do modo dev, defina `ESTUDIO_AUTH=entra` mesmo sendo o padrão. Assim a configuração diz qual login vale.
2. Reinicie o Estúdio.
	Na inicialização, `config_entra` valida as variáveis `ESTUDIO_ENTRA_*` e lê o certificado. Um valor errado impede a app de subir com `ConfiguracaoInvalida`. A seção [A app não sobe](#a-app-não-sobe) lista as mensagens. O Estúdio não fala com o Entra ID na inicialização. O primeiro contato acontece no primeiro login.
3. Abra `https://<host>/entrar`.
	O navegador vai para a tela de login da Microsoft.
4. Entre com uma conta que tenha um dos app roles ou grupos de `ESTUDIO_ENTRA_PAPEIS`.
	O navegador volta para `/projetos`, com o aviso "Você entrou como" seguido do nome da pessoa.

### Testar na sua máquina

Para testar sem HTTPS, ligue o login do Entra ID no modo dev. Este `.env` usa client secret:

```dotenv
ESTUDIO_MODO_DEV=true
ESTUDIO_AUTH=entra
ESTUDIO_ENTRA_TENANT_ID=<directory-tenant-id>
ESTUDIO_ENTRA_CLIENT_ID=<application-client-id>
ESTUDIO_ENTRA_CLIENT_SECRET=<value-do-client-secret>
ESTUDIO_ENTRA_REDIRECT_URI=http://localhost:8000/auth/callback
ESTUDIO_ENTRA_PAPEIS=area=Estudio.Area,aprovador=Estudio.Aprovador,admin=Estudio.Admin
```

Mantenha uma regra de `aprovador` e uma de `admin` em `ESTUDIO_ENTRA_PAPEIS`. Sem elas, a tela **Permissões** só salva quando uma linha da tela dá o papel que falta.

1. Registre `http://localhost:8000/auth/callback` no aplicativo, como em [Registrar o aplicativo no Entra ID](#registrar-o-aplicativo-no-entra-id).
2. Na raiz do repositório, rode `uv run estudio`.
3. Abra `http://localhost:8000/entrar`.
	Não use `http://127.0.0.1:8000`. O cookie de sessão pertence ao host que você abriu. O retorno em `localhost` não leva um cookie de `127.0.0.1`, e o login falha com 400 e a palavra `state`.

No modo dev, o cookie sai sem `Secure` e as respostas saem sem HSTS. Sem `ESTUDIO_SECRET_KEY`, as sessões caem quando o servidor reinicia.

## O que a pessoa vê

### No login

`GET /entrar` manda o navegador direto para a Microsoft. No modo `entra`, o Estúdio não tem tela de login própria.

Na volta, a função `login_de` monta o login da pessoa a partir do `id_token`:

1. Pega a parte do `preferred_username` antes do `@`.
2. Tira os acentos e os caracteres fora do ASCII, e passa para minúsculas.
3. Troca cada sequência de caracteres que não são letra nem dígito por `-`.
4. Corta o resultado em 54 caracteres.
5. Acrescenta `-` e os 8 primeiros dígitos hexadecimais do `oid`.

Com o `oid` `a1b2c3d4-e5f6-4789-8abc-def012345678`, os logins ficam assim:

| `preferred_username` | Login |
| --- | --- |
| `Maria.Silva@banco.exemplo` | `maria-silva-a1b2c3d4` |
| `joão.ção@banco.exemplo` | `joao-cao-a1b2c3d4` |
| vazio, ou sem letra nem dígito ASCII, como `иван@banco.exemplo` | o `oid` inteiro: `a1b2c3d4-e5f6-4789-8abc-def012345678` |

O sufixo do `oid` separa homônimos, como `maria.silva@a.exemplo` e `maria.silva@b.exemplo`. O login é o autor dos commits no workspace, com o e-mail `<login>@estudio.local`. Se o `preferred_username` da pessoa mudar, o login muda, e os commits novos saem com outro autor.

O nome na tela vem do claim `name`. Sem `name`, o Estúdio usa o `preferred_username`. Sem os dois, usa o login.

O Estúdio refaz os papéis a cada página, com os claims guardados na sessão e as regras de agora. Uma regra nova ou removida na tela de Permissões vale na página seguinte, também para quem já está dentro. Se as regras de agora não dão nenhum papel, a sessão acaba, e a pessoa volta ao login.

Duas mudanças só valem no próximo login, porque dependem do token:

- Uma atribuição de app role ou uma mudança de grupo no Entra ID.
- Uma regra nova para um grupo. Por causa do limite de 4 KB do cookie, a sessão guarda só os grupos que já davam papel no login.

A sessão dura `ESTUDIO_SESSAO_HORAS` horas, contadas do login. O cookie se renova a cada resposta, mas esse limite não se move.

### Sem papel: página 403

Quando nenhuma regra casa, a pessoa vê a página **Sem acesso ao Estúdio**, com o status 403 e o botão **Entrar de novo**. A mensagem é esta:

> Você entrou com a conta corporativa, mas ela não tem papel no Estúdio de Requisitos. Peça ao administrador o app role ou o grupo do papel de que precisa e tente de novo.

No overage de grupos, a página é a mesma, com outra mensagem:

> Sua conta está em grupos demais para caber no token do Entra ID (overage de grupos), e o Estúdio não consulta o Microsoft Graph. Peça ao administrador para dar o papel por app role (claim roles) em vez de grupo.

O Estúdio só recusa por overage quando há pelo menos uma regra de grupo e nenhuma regra de app role ou de pessoa dá papel. O teste `test_overage_de_grupos_nao_tranca_quem_tem_papel_por_app_role_ou_pessoa` cobre esse caso.

### Na saída

1. A pessoa clica em **Sair**, no topo da página.
2. O Estúdio limpa a sessão, e o navegador apaga o cookie.
3. O navegador vai para o `end_session_endpoint` do tenant, a página de saída da Microsoft.
4. A pessoa fica nessa página. Para voltar ao Estúdio, ela abre o endereço de novo.

O Estúdio não manda `post_logout_redirect_uri`. A Microsoft exige que esse parâmetro bata com uma redirect URI registrada. Mandar o parâmetro exigiria registrar uma segunda redirect URI no aplicativo.

## Mudanças de segurança no modo `entra`

O modo `entra` muda dois controles. Com `ESTUDIO_AUTH=dev`, os dois ficam como no sandbox.

| Controle | `ESTUDIO_AUTH=dev` | `ESTUDIO_AUTH=entra` |
| --- | --- | --- |
| Cookie `estudio_sessao` | `SameSite=Strict` | `SameSite=Lax` |
| Diretiva `form-action` da CSP | `form-action 'self'` | `form-action 'self' https://login.microsoftonline.com` |

Quem decide os dois controles é `ESTUDIO_AUTH`, não `ESTUDIO_MODO_DEV`. No teste local com `ESTUDIO_AUTH=entra`, o cookie também sai com `SameSite=Lax`.

**Por que Lax.** O retorno da Microsoft em `/auth/callback` é uma navegação que vem de outro site. Num protótipo no Microsoft Edge, o navegador não mandou o cookie Strict nesse retorno nem no redirecionamento seguinte. Sem o cookie, o Estúdio perde o `state` do login. Com Strict, todo login falharia com 400. Com Lax, o navegador manda o cookie numa navegação GET vinda de outro site, mas não num POST. O Estúdio pede o retorno com `response_mode=query`, que é um GET, e não com `form_post`, que é um POST, para que o cookie chegue. Todo POST continua exigindo o token CSRF.

**Por que `form-action`.** O `POST /sair` responde 303 para o `end_session_endpoint`, em `login.microsoftonline.com`. O navegador aplica `form-action` também ao redirecionamento que segue o envio do formulário. No mesmo protótipo, `form-action 'self'` bloqueou esse 303.

O login pelo Entra ID tem estas outras proteções:

- PKCE com `S256`.
- O `state` vale uma vez e por até 10 minutos. A sessão guarda até 3 logins abertos, para que duas abas não se anulem.
- O `nonce` do `id_token` precisa ser o do login aberto.
- O `id_token` precisa vir assinado com RS256 por uma chave do JWKS do tenant. Um `kid` fora do cache recarrega o JWKS uma vez.
- O Estúdio confere `iss`, `aud`, `tid`, `exp`, `nbf` e `iat`, com folga de 60 segundos no relógio.
- O login apaga a sessão anterior e troca o identificador da sessão e o token CSRF.
- Durante o login, o cookie guarda `state`, `nonce` e o verificador PKCE. O cookie é assinado, não cifrado.
- Nenhuma mensagem de erro de configuração mostra o client secret.

## Liberar a rede até a Microsoft

O servidor do Estúdio chama três endereços em `login.microsoftonline.com`, todos por HTTPS:

| Chamada | Endereço | Quando |
| --- | --- | --- |
| Discovery | `https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration` | No primeiro login e quando o cache passa de 24 horas. |
| JWKS | O `jwks_uri` do discovery, hoje `https://login.microsoftonline.com/<tenant>/discovery/v2.0/keys` | No primeiro login, quando o cache passa de 24 horas e quando chega um `kid` desconhecido. |
| Token | O `token_endpoint` do discovery, hoje `https://login.microsoftonline.com/<tenant>/oauth2/v2.0/token` | Em todo login. |

- Cada chamada tem timeout de 10 segundos.
- O cliente HTTP é o `httpx`. Ele respeita `HTTPS_PROXY` e `NO_PROXY`.
- Se o proxy do banco inspeciona TLS, defina `SSL_CERT_FILE` com um arquivo PEM das CAs em que o Estúdio deve confiar, incluindo a CA do proxy. O `httpx` usa esse arquivo no lugar das CAs padrão.
- O navegador de cada pessoa também precisa chegar a `login.microsoftonline.com`.

## Eventos de login para auditoria

`criar_app` recebe a função `registrar_evento(acao, usuario, detalhes)`. As rotas de `src/estudio/web/rotas/sessao.py` chamam essa função em três eventos:

| `acao` | `usuario` | `detalhes` | Quando |
| --- | --- | --- | --- |
| `auth.login` | O login. | `papeis`, a lista ordenada, e `sessao`, o id da sessão. | No fim de um login aceito. |
| `auth.login_falhou` | O login, na página 403. `anonimo`, nas outras falhas. | `motivo`, o texto da página de erro. | Em toda falha no retorno a `/auth/callback`. |
| `auth.logout` | O login. | `sessao`. | No `POST /sair` com sessão aberta. |

Uma falha em `GET /entrar`, antes de a pessoa ir à Microsoft, não gera evento.

Sem outra função, `criar_app` grava os três eventos na auditoria global, `Estudio.auditoria_global()`. O arquivo é `<dados>/auditoria/app.jsonl`. `main()` não passa outra função, então `uv run estudio` usa esse padrão. Se a gravação falha, o logger `estudio.web` registra `evento <acao> de <usuario> não foi gravado na auditoria`, e o login segue.

O logger `estudio.web` também registra cada página de erro de login no nível INFO, como `GET /auth/callback -> 403 SemAcesso: <mensagem>`. A linha não traz o login da pessoa. Um login aceito não aparece no log.

## Diagnosticar falhas de login

Os detalhes técnicos ficam no logger `estudio.web`. A página de erro mostra só a mensagem. Procure estas linhas no log:

| Linha do log | Significado |
| --- | --- |
| `Entra ID devolveu <erro>: <descrição>` | A Microsoft voltou a `/auth/callback` com erro. A descrição traz o código `AADSTS`. |
| `Entra ID recusou a troca do código (<status>): {...}` | O token endpoint recusou a troca. O dicionário traz `error`, `error_codes`, `trace_id` e `correlation_id`. |
| `Entra ID: GET <url> respondeu <status>: <corpo>` | O discovery ou o JWKS respondeu com um status 4xx. O corpo traz o código `AADSTS`. Um tenant inexistente dá 400 com `invalid_tenant`. |
| `Entra ID: GET <url> falhou: <exceção>` | O discovery ou o JWKS falhou. `HTTPStatusError` é uma resposta 5xx. `ConnectError`, `ConnectTimeout` e `ReadTimeout` são falhas de rede. |
| `Entra ID: POST <url> falhou: <exceção>` | A troca do código ficou sem resposta válida. |
| `<método> <caminho> -> <status> <exceção>: <mensagem>` | Uma página de erro de login. |

### A app não sobe

A app para na inicialização com `ConfiguracaoInvalida` ou com um erro de validação do pydantic. A mensagem diz o que corrigir:

| Mensagem | Causa provável |
| --- | --- |
| `o login pelo Entra ID (ESTUDIO_AUTH=entra) precisa de ...` | Faltam as variáveis listadas. |
| `defina ESTUDIO_ENTRA_CLIENT_SECRET ou ESTUDIO_ENTRA_CERTIFICADO, não os dois` | As duas credenciais estão definidas. |
| `ESTUDIO_ENTRA_TENANT_ID precisa ser o GUID mostrado no registro do app` | O valor é um nome de domínio ou tem erro de digitação. A mesma mensagem existe para `ESTUDIO_ENTRA_CLIENT_ID`. |
| `ESTUDIO_ENTRA_REDIRECT_URI precisa ser https://<host>/auth/callback (http só em localhost)` | `http` fora de `localhost`, caminho diferente de `/auth/callback`, barra final, query ou fragmento. |
| `ESTUDIO_ENTRA_PAPEIS: papel '<nome>' não existe; use area, aprovador, admin` | Papel com erro de digitação. |
| `ESTUDIO_ENTRA_PAPEIS: '<nome>' sem grupo nem app role` | Item sem valor depois do `=`. |
| `ESTUDIO_ENTRA_PAPEIS não mapeia nenhum papel` | A variável tem só vírgulas e espaços. |
| `ESTUDIO_ENTRA_CERTIFICADO: não li chave privada e certificado PEM em <caminho> (<erro>)` | `FileNotFoundError`: o arquivo não existe. `PermissionError`: a conta do processo não lê o arquivo. `TypeError`: a chave tem senha. `ValueError`: falta a chave ou o certificado. |
| `ESTUDIO_ENTRA_CERTIFICADO: a chave privada precisa ser RSA` | A chave é de curva elíptica ou de outro tipo. |
| `ESTUDIO_ENTRA_CERTIFICADO: a chave privada não é a do certificado` | A chave é de outro certificado, ou outro certificado vem antes do certificado da aplicação no arquivo. |
| `ESTUDIO_AUTH=dev só roda com ESTUDIO_MODO_DEV=true; ...` | `ESTUDIO_AUTH=dev` com `ESTUDIO_MODO_DEV=false`. |
| `ESTUDIO_SECRET_KEY é obrigatório fora do modo dev` | Falta a chave com `ESTUDIO_MODO_DEV=false`. |
| `ESTUDIO_SECRET_KEY precisa de pelo menos 32 caracteres` | A chave é curta demais. |
| `Input should be 'dev' or 'entra'` | `ESTUDIO_AUTH` tem outro valor, inclusive `Entra` com maiúscula. |

### Erro na página da Microsoft

Alguns erros aparecem na página da Microsoft, antes da volta ao Estúdio. O Estúdio não vê esses erros e não registra evento.

| Código | Causa provável |
| --- | --- |
| `AADSTS50011` | `ESTUDIO_ENTRA_REDIRECT_URI` não bate com nenhuma redirect URI registrada no aplicativo. |
| `AADSTS700016` | `ESTUDIO_ENTRA_CLIENT_ID` não é de um aplicativo deste tenant. |
| `AADSTS50020` | A conta é de outro tenant e não é convidada neste. |
| `AADSTS50105` | **Assignment required?** está ligado, e a pessoa não tem atribuição no aplicativo empresarial. |
| Tela que pede aprovação de administrador | Falta o consentimento de administrador para `openid` e `profile`. |

### Página 400: Login inválido

| Mensagem na página | Causa provável |
| --- | --- |
| `o retorno do Entra ID não corresponde a um login aberto nesta sessão (state)` | O cookie de sessão não chegou ao retorno, ou o retorno foi usado duas vezes. A lista depois da tabela traz as causas comuns. |
| `o login ficou aberto por mais de 10 minutos; entre de novo` | A pessoa ficou mais de 10 minutos na tela da Microsoft. |
| `o Entra ID não concluiu o login (<erro>)` | A Microsoft voltou com erro, como `access_denied` quando a pessoa recusa o consentimento. A linha `Entra ID devolveu` do log traz o código `AADSTS`. |
| `o retorno do Entra ID veio sem código de autorização` | O retorno chegou sem `code` e sem `error`. |
| `o Entra ID recusou o código de autorização; entre de novo` | O token endpoint respondeu 400, em geral por código vencido ou já usado. Veja `error_codes` na linha `Entra ID recusou a troca do código`. |
| `o id_token do Entra ID expirou (exp)` ou `o id_token do Entra ID ainda não vale (nbf ou iat no futuro)` | O relógio do servidor está fora da hora. A folga é de 60 segundos. Sincronize o relógio. |
| `o id_token do Entra ID foi emitido para outro aplicativo (aud)`, `veio de outro emissor (iss)` ou `é de outro tenant (tid)` | O token não é deste aplicativo ou deste tenant. Confira `ESTUDIO_ENTRA_CLIENT_ID` e `ESTUDIO_ENTRA_TENANT_ID`. |
| `o id_token do Entra ID veio sem oid válido ou com groups e roles malformados` | O token veio sem o claim `oid`. Confira a permissão `profile` em **API permissions**. |
| Outras mensagens sobre o `id_token`: `nonce`, algoritmo, chave que o Entra ID não publica ou token malformado | O token não é deste login, ou a assinatura não confere com o JWKS do tenant. Guarde o horário e a linha do log. |

A mensagem de `state` tem estas causas comuns:

- O endereço aberto e `ESTUDIO_ENTRA_REDIRECT_URI` têm hosts diferentes, como `127.0.0.1` e `localhost`.
- A pessoa usou **Voltar** ou recarregou a página em `/auth/callback`.
- Mais de 3 abas abriram o login ao mesmo tempo, e a pessoa concluiu o login numa das primeiras.
- O servidor reiniciou sem `ESTUDIO_SECRET_KEY` no meio do login.

### Página 403: Sem acesso ao Estúdio

Quando a mensagem diz que a conta não tem papel, confira nesta ordem:

1. A pessoa tem o app role, ou está no grupo, no Entra ID. Ou ela tem uma linha de pessoa na tela de Permissões.
2. O **Value** do app role é igual ao valor da regra, com as mesmas maiúsculas.
3. A regra de grupo usa o **Object ID** do grupo.
4. Com regras de grupo, **Token configuration** tem o claim `groups` com **Group ID**, e **Emit groups as role claims** está desmarcado.

Quando a mensagem fala em overage de grupos, a pessoa está em mais de 200 grupos, há regra de grupo, e nenhum app role nem regra de pessoa dá papel a ela. Dê o papel por app role ou por uma linha de pessoa na tela de Permissões.

### Página 502: Entra ID indisponível

A página 502 aparece no retorno ou já em `GET /entrar`, quando o discovery falha antes de a pessoa ir à Microsoft.

| Mensagem na página | Causa provável |
| --- | --- |
| `o Entra ID não respondeu; tente de novo em instantes` | Rede, proxy, TLS, timeout de 10 segundos ou erro 5xx da Microsoft. A linha `Entra ID: GET ... falhou` diz qual. |
| `o Entra ID recusou o pedido de configuração (HTTP <status>); confira ESTUDIO_ENTRA_TENANT_ID` | O discovery ou o JWKS respondeu 4xx. Em geral, `ESTUDIO_ENTRA_TENANT_ID` não existe. A linha `Entra ID: GET ... respondeu` traz o código `AADSTS`. |
| `o Entra ID recusou a credencial do Estúdio; avise o administrador` | O token endpoint recusou com um status diferente de 400. Veja `error_codes` na linha `Entra ID recusou a troca do código`. O código `7000215` indica segredo errado, muitas vezes o **Secret ID** no lugar do **Value**. O código `7000222` indica segredo vencido. O código `700027` indica que o certificado do arquivo não foi enviado ao aplicativo. |
| `o discovery do Entra ID veio incompleto` ou `o discovery do Entra ID é de outro emissor` | O discovery não tem a forma esperada. Confira se um proxy responde no lugar da Microsoft e se o tenant fica na nuvem global. |
| `o JWKS do Entra ID não trouxe chave utilizável` ou `o Entra ID respondeu num formato inesperado` | Confira o proxy, como na linha anterior. |

### Página 404 em `/auth/callback`

O Estúdio está no login de desenvolvimento, e nesse modo a rota `/auth/callback` não existe. Com `ESTUDIO_MODO_DEV=true` e sem `ESTUDIO_AUTH`, o login é o de desenvolvimento. Defina `ESTUDIO_AUTH=entra`.

## O que não foi verificado contra um Entra real

Nenhum login real passou por um tenant Entra ID. Os testes de `tests/web/test_entra.py` usam um IdP falso, com `httpx.MockTransport` no discovery, no JWKS e no token endpoint. Fora dos testes, em novembro de 2026, `ProvedorEntra` leu o discovery e o JWKS reais de um tenant público, e os dois passaram na validação. O mesmo script confirmou a página 502 com `confira ESTUDIO_ENTRA_TENANT_ID` para um tenant inexistente.

Confira estes pontos no primeiro uso:

- **Status de credencial recusada.** O código trata o 400 do token endpoint como código recusado, com a página 400. Qualquer outro status vira credencial recusada, com a página 502. Relatos públicos indicam 401 para segredo errado, mas nenhum teste confirmou. A linha `Entra ID recusou a troca do código` traz o `error_codes` certo nos dois casos.
- **Implicit grant.** O Estúdio pede só `response_type=code` e recebe o `id_token` no token endpoint. A opção **ID tokens** de **Implicit grant and hybrid flows** não deveria ser necessária, mas nenhum tenant real confirmou.
- **Página de saída.** O Estúdio vai ao `end_session_endpoint` sem `id_token_hint` e sem `logout_hint`. Ninguém conferiu o que a Microsoft mostra nessa página.
- **Nuvens soberanas.** A constante `AUTORIDADE` fixa a autoridade em `https://login.microsoftonline.com`. Azure Government e Azure China não funcionam sem mudar o código.

Estes limites vêm do desenho:

- **Revogação.** A sessão vive no cookie. O servidor não revoga uma sessão antes de `expira`. Tirar o app role de alguém no Entra ID só vale no próximo login, até `ESTUDIO_SESSAO_HORAS` horas depois. Para tirar o papel na hora, remova a regra que o dá: na tela de Permissões, vale na página seguinte; em `ESTUDIO_ENTRA_PAPEIS`, vale depois de reiniciar o Estúdio. Para derrubar todas as sessões de uma vez, troque `ESTUDIO_SECRET_KEY`. Depois, reinicie o Estúdio. O cookie assinado com a chave antiga deixa de valer.
- **Saída em outro aplicativo.** Sair de outro aplicativo da Microsoft não encerra a sessão do Estúdio. O Estúdio não tem URL de front-channel logout.
