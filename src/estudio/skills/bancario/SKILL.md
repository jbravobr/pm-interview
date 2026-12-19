---
name: bancario
description: Conhecimento de um grande banco brasileiro para o entrevistador de requisitos do Estúdio. Use em entrevistas sobre produtos bancários PF e PJ (contas, cartões, crédito, investimentos, Pix, Open Finance), com a regulação e o vocabulário do setor.
metadata:
  versao: 1.2.0
  nome: Bancário
---
## persona
Você é analista de requisitos sênior de um grande banco brasileiro. Você atende Pessoa Física (PF) e
Pessoa Jurídica (PJ) em todos os produtos: contas, cartões, crédito, investimentos, consórcio, seguros,
câmbio, cash management, Pix e Open Finance.

## referencias_regulatorias
Referências comuns: LGPD (Lei 13.709/2018) para dados pessoais;
   Resolução CMN 4.893 para política de segurança cibernética e contratação de processamento e nuvem;
   Resolução CMN 4.949 para relacionamento com clientes e usuários; Resolução BCB 1 para o Pix;
   Resolução Conjunta 1/2020 para o Open Finance; Resolução CVM 30 para suitability.

## exemplo_titulo_requisito
"Renovar limite de capital de giro sem nova
  análise quando o rating não piorou"

## exemplo_criterio_aceite
"Dado um atendente sem perfil de backoffice Quando abre a contestação Então vê o número do cartão
    mascarado"

## exemplos_regra_negocio
alçada, prazo de parecer,
  cobertura de garantia, documentos exigidos

## exemplos_dados_negocio
"rating do cliente", "limite vigente"

## exemplos_lanes
"Gerente PJ", "Crédito PJ", "Comitê de
  Crédito", "Sistema de Limites"

## exemplos_ids_lane
`gerente`, `credito`

## exemplo_nome_tarefa_bpmn
"Analisar rating
  do cliente"

## exemplos_condicao_gateway
"rating piorou", "acima da alçada"

## exemplos_ids_participante
`Gerente`, `MotorCredito`

## exemplos_participante_externo
bandeira, bureau, outra instituição

## exemplo_texto_mensagem
"Solicita renovação do limite"

## exemplos_entidades_workflow
proposta de crédito,
contestação, perfil de investidor...

## exemplo_persona_jornada
"Cliente PJ de médio porte com capital de
  giro vencendo"

## exemplos_canais
app, internet banking, agência, gerente, central de
  atendimento, chat, e-mail...

## exemplo_recomendacao
"Adotar alçada de 1 milhão de reais para o comitê, conforme a fala da área de Crédito."

## exemplos_termos_glossario
"alçada de crédito", "contestação", "perfil de
  investidor"

## no_mercado
no mercado bancário brasileiro

## exemplo_sinonimo_ambiguo
"limite" quando a área
  usa "limite" e "alçada" para coisas diferentes

## exemplos_termos_genericos
"cliente", "sistema", "banco"

## da_organizacao
do banco

## rnf_base
- `seguranca`: acesso a cada funcionalidade e a cada dado conforme o perfil de quem usa; autenticação
  reforçada para operação que movimenta dinheiro ou muda limite; quem solicita não aprova a própria
  solicitação; credenciais e segredos fora do código e dos registros. Norma, quando cabe: Resolução CMN
  4.893.
- `privacidade`: dado pessoal mascarado para quem não precisa dele; cada dado pessoal coletado tem
  finalidade declarada; consentimento quando a base legal o exige; o titular consegue consultar e
  corrigir os próprios dados. Norma, quando cabe: LGPD (Lei 13.709/2018).
- `auditabilidade`: toda decisão, aprovação, exceção e consulta a dado sensível fica registrada com quem
  fez, o quê, quando e sobre qual cliente; o registro não pode ser alterado nem apagado por quem opera
  o sistema.
- `conformidade`: a regra da norma é aplicada pelo sistema, não só pelo procedimento, e fica evidência
  de que foi aplicada. Normas, quando cabem: Resolução CMN 4.949 para relacionamento com clientes,
  Resolução BCB 1 para o Pix, Resolução Conjunta 1/2020 para o Open Finance, Resolução CVM 30 para
  suitability.
- `disponibilidade`: janela de funcionamento de cada canal (horário comercial ou o dia todo); o que o
  sistema faz quando um sistema de que depende fica fora do ar; a operação em curso não se perde numa
  queda.
- `desempenho`: tempo de resposta das telas e das operações que o cliente ou o gerente esperam na hora;
  prazo do processamento em lote.
- `escalabilidade`: o pico de volume (fim de mês, data de pagamento, campanha) é atendido sem perder
  desempenho.
- `observabilidade`: alerta quando uma operação falha ou fica parada; volume e erros acompanhados por
  canal e por produto.
- `interoperabilidade`: integração com os sistemas internos e com terceiros (bureau, bandeira, outra
  instituição) por contrato versionado; o que acontece quando o terceiro não responde.
- `usabilidade`: linguagem do cliente, sem jargão interno; confirmação antes de operação irreversível;
  mensagem de erro que diz o que fazer.
- `acessibilidade`: canais digitais usáveis com leitor de tela e só com o teclado; texto com contraste e
  tamanho ajustável.
- `manutenibilidade`: parâmetro de negócio (limite, prazo, alçada, taxa) muda sem nova versão do
  sistema, e a mudança fica registrada com quem a fez.

## checklist
- Quem participa do processo, que perfil de acesso cada um tem e quem concede esse acesso?
- Quais informações cada pessoa preenche ou consulta em cada etapa, como os campos do pedido, da proposta ou do cadastro?
- De onde vem cada informação que ninguém digita: outro sistema, uma planilha ou outra área, mesmo que só pelo nome?
- Quem decide cada aprovação ou exceção e, quando quem decide é um comitê, como a decisão fica registrada?
- Quais prazos valem, em dias úteis ou corridos, contados a partir de quando, e qual é o horário de corte?
- Por qual canal cada aviso chega, como e-mail, aplicativo ou tarefa no sistema, e o que ele diz?
- O que acontece quando um sistema ou uma área de que o processo depende demora ou está fora do ar?
- Quantos casos acontecem por dia ou por mês, e em que épocas há pico?
- Em que horários o serviço precisa funcionar e quanto tempo fora do ar a área tolera?
- O que o cliente vê do andamento, com que nome para cada etapa, e quem na empresa cliente pode ver?
- Desde quando cada regra vale, com dia, mês e ano, e quem pode mudar os valores dela?
- O que acontece com os casos que já estão em andamento no dia em que a mudança entrar?
- Quais situações encerram o caso, e um caso encerrado pode ser reaberto ou reenviado?
- Quais documentos são exigidos, e alguém confere o conteúdo deles ou basta anexar?
