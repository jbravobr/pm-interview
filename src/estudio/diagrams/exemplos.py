"""Modelos bancários de referência: usados nos testes do motor e no script de demonstração."""

from __future__ import annotations

from estudio.domain.models import (
    Bloco,
    DiagramaSequencia,
    Estado,
    EtapaJornada,
    FluxoBPMN,
    Jornada,
    Lane,
    Mensagem,
    NoBPMN,
    Participante,
    PassoJornada,
    ProcessoBPMN,
    Segmento,
    TipoNoBPMN,
    Transicao,
    Workflow,
)

T = TipoNoBPMN


def _no(id: str, tipo: TipoNoBPMN, nome: str, lane: str, descricao: str = "") -> NoBPMN:
    return NoBPMN(id=id, tipo=tipo, nome=nome, lane=lane, descricao=descricao)


def _fluxos(*arestas: tuple[str, str] | tuple[str, str, str]) -> list[FluxoBPMN]:
    return [
        FluxoBPMN(id=f"f{k}", origem=a[0], destino=a[1], condicao=a[2] if len(a) == 3 else None)
        for k, a in enumerate(arestas, start=1)
    ]


def abertura_conta_pj() -> ProcessoBPMN:
    return ProcessoBPMN(
        id="PRC-0001",
        titulo="Abertura de conta PJ com KYC e PLD/FT",
        objetivo="Abrir conta corrente para empresa com identificação dos sócios e triagem de PLD/FT antes da ativação.",
        segmento=Segmento.PJ,
        produto="Conta corrente PJ",
        lanes=[
            Lane(id="cliente", nome="Representante da empresa"),
            Lane(id="gerente", nome="Gerente PJ"),
            Lane(id="onboarding", nome="Sistema de onboarding"),
            Lane(id="compliance", nome="Compliance PLD/FT"),
        ],
        nos=[
            _no("inicio", T.INICIO, "Pedido de abertura", "cliente"),
            _no(
                "docs",
                T.TAREFA_USUARIO,
                "Enviar contrato social e documentos dos sócios",
                "cliente",
                "O representante envia contrato social, cartão CNPJ e documentos de identidade dos sócios pelo app.",
            ),
            _no(
                "receita",
                T.TAREFA_SERVICO,
                "Validar CNPJ e situação cadastral na Receita",
                "onboarding",
                "Consulta a situação cadastral e o quadro societário na Receita Federal.",
            ),
            _no(
                "listas",
                T.TAREFA_SERVICO,
                "Consultar listas restritivas e PEP dos sócios",
                "onboarding",
                "Triagem dos sócios e administradores em listas restritivas, sanções e PEP.",
            ),
            _no("alerta", T.GATEWAY_EXCLUSIVO, "Há alerta de PLD/FT?", "onboarding"),
            _no(
                "edd",
                T.TAREFA_USUARIO,
                "Fazer diligência reforçada (EDD)",
                "compliance",
                "Analista de PLD/FT verifica origem dos recursos e beneficiário final.",
            ),
            _no("aceito", T.GATEWAY_EXCLUSIVO, "Risco aceito?", "compliance"),
            _no("recusa", T.FIM, "Abertura recusada", "compliance"),
            _no("pacote", T.TAREFA_USUARIO, "Definir pacote de serviços e limites iniciais", "gerente"),
            _no(
                "assinatura",
                T.EVENTO_MENSAGEM,
                "Assinatura digital recebida",
                "cliente",
                "Aguarda a assinatura digital do contrato pelo representante legal.",
            ),
            _no("abrir", T.TAREFA_SERVICO, "Abrir conta e emitir credenciais", "onboarding"),
            _no("fim", T.FIM, "Conta PJ ativa", "cliente"),
        ],
        fluxos=_fluxos(
            ("inicio", "docs"),
            ("docs", "receita"),
            ("receita", "listas"),
            ("listas", "alerta"),
            ("alerta", "pacote", "Sem alerta"),
            ("alerta", "edd", "Alerta de PEP ou lista restritiva"),
            ("edd", "aceito"),
            ("aceito", "pacote", "Sim"),
            ("aceito", "recusa", "Não"),
            ("pacote", "assinatura"),
            ("assinatura", "abrir"),
            ("abrir", "fim"),
        ),
        requisitos=["RF-0001", "RN-0002", "RNF-0003"],
    )


def capital_de_giro() -> ProcessoBPMN:
    return ProcessoBPMN(
        id="PRC-0002",
        titulo="Concessão de capital de giro PJ",
        objetivo="Conceder capital de giro com análises em paralelo e aprovação conforme a alçada.",
        segmento=Segmento.PJ,
        produto="Capital de giro",
        lanes=[
            Lane(id="gerente", nome="Gerente PJ"),
            Lane(id="credito", nome="Sistema de crédito"),
            Lane(id="analise", nome="Análise de crédito"),
            Lane(id="comite", nome="Comitê de crédito"),
        ],
        nos=[
            _no("inicio", T.INICIO, "Pedido de capital de giro", "gerente"),
            _no("proposta", T.TAREFA_USUARIO, "Registrar proposta com balanço e faturamento", "gerente"),
            _no("divide", T.GATEWAY_PARALELO, "Iniciar análises", "credito"),
            _no("scr", T.TAREFA_SERVICO, "Consultar SCR do Bacen e bureaus", "credito"),
            _no("rating", T.TAREFA_SERVICO, "Calcular rating e limite pré-aprovado", "credito"),
            _no("garantias", T.TAREFA_USUARIO, "Avaliar garantias (duplicatas e aval)", "analise"),
            _no("junta", T.GATEWAY_PARALELO, "Consolidar análises", "credito"),
            _no(
                "alcada",
                T.GATEWAY_EXCLUSIVO,
                "Valor dentro da alçada da agência?",
                "analise",
                "Alçada da agência: até R$ 500 mil por grupo econômico.",
            ),
            _no("aprova_ag", T.TAREFA_USUARIO, "Aprovar na alçada do gerente geral", "gerente"),
            _no("reuniao", T.EVENTO_TEMPO, "Reunião semanal do comitê", "comite"),
            _no("delibera", T.TAREFA_USUARIO, "Deliberar em comitê de crédito", "comite"),
            _no("aprovou", T.GATEWAY_EXCLUSIVO, "Comitê aprovou?", "comite"),
            _no("formaliza", T.TAREFA_SERVICO, "Formalizar CCB e liberar crédito", "credito"),
            _no("liberado", T.FIM, "Crédito liberado", "gerente"),
            _no("recusada", T.FIM, "Proposta recusada", "comite"),
        ],
        fluxos=_fluxos(
            ("inicio", "proposta"),
            ("proposta", "divide"),
            ("divide", "scr"),
            ("divide", "rating"),
            ("divide", "garantias"),
            ("scr", "junta"),
            ("rating", "junta"),
            ("garantias", "junta"),
            ("junta", "alcada"),
            ("alcada", "aprova_ag", "Até R$ 500 mil"),
            ("alcada", "reuniao", "Acima de R$ 500 mil"),
            ("reuniao", "delibera"),
            ("delibera", "aprovou"),
            ("aprova_ag", "formaliza"),
            ("aprovou", "formaliza", "Aprovado"),
            ("aprovou", "recusada", "Recusado"),
            ("formaliza", "liberado"),
        ),
        requisitos=["RF-0010", "RN-0011"],
    )


def contestacao_cartao_pf() -> ProcessoBPMN:
    return ProcessoBPMN(
        id="PRC-0003",
        titulo="Contestação de compra no cartão PF",
        objetivo="Tratar a contestação de compra não reconhecida, com crédito provisório e disputa na bandeira.",
        segmento=Segmento.PF,
        produto="Cartão de crédito",
        lanes=[
            Lane(id="cliente", nome="Cliente PF"),
            Lane(id="cartoes", nome="Sistema de cartões"),
            Lane(id="atendimento", nome="Central de atendimento"),
            Lane(id="chargeback", nome="Backoffice de chargeback"),
        ],
        nos=[
            _no("inicio", T.INICIO, "Compra não reconhecida", "cliente"),
            _no("registra", T.TAREFA_USUARIO, "Registrar contestação no app", "cliente"),
            _no("bloqueia", T.TAREFA_SERVICO, "Bloquear cartão e lançar crédito provisório", "cartoes"),
            _no("analisa", T.TAREFA_USUARIO, "Analisar documentação da contestação", "chargeback"),
            _no("completa", T.GATEWAY_EXCLUSIVO, "Documentação completa?", "chargeback"),
            _no(
                "solicita",
                T.TAREFA_USUARIO,
                "Solicitar documentos complementares",
                "atendimento",
                "Prazo de 10 dias corridos para o cliente responder.",
            ),
            _no("envia", T.TAREFA_USUARIO, "Enviar boletim de ocorrência e comprovantes", "cliente"),
            _no("disputa", T.TAREFA_SERVICO, "Abrir disputa na bandeira", "chargeback"),
            _no("resposta", T.EVENTO_MENSAGEM, "Resposta da bandeira", "chargeback"),
            _no("procede", T.GATEWAY_EXCLUSIVO, "Disputa procedente?", "chargeback"),
            _no("efetiva", T.TAREFA_SERVICO, "Efetivar crédito definitivo", "cartoes"),
            _no("estorna", T.TAREFA_SERVICO, "Estornar crédito provisório e notificar", "cartoes"),
            _no("fim", T.FIM, "Contestação encerrada", "cliente"),
        ],
        fluxos=_fluxos(
            ("inicio", "registra"),
            ("registra", "bloqueia"),
            ("bloqueia", "analisa"),
            ("analisa", "completa"),
            ("completa", "solicita", "Documentação incompleta"),
            ("solicita", "envia"),
            ("envia", "analisa", "Documentação incompleta: reanalisar"),
            ("completa", "disputa", "Completa"),
            ("disputa", "resposta"),
            ("resposta", "procede"),
            ("procede", "efetiva", "Procedente"),
            ("procede", "estorna", "Improcedente"),
            ("efetiva", "fim"),
            ("estorna", "fim"),
        ),
        requisitos=["RF-0020", "RN-0021", "RNF-0022"],
    )


def sequencia_kyc_pj() -> DiagramaSequencia:
    def m(de: str, para: str, texto: str, tipo: str = "sincrona", descricao: str = "") -> Mensagem:
        return Mensagem(de=de, para=para, texto=texto, tipo=tipo, descricao=descricao)  # type: ignore[arg-type]

    return DiagramaSequencia(
        id="SEQ-0001",
        titulo="Validação KYC na abertura de conta PJ",
        objetivo="Mostrar as chamadas entre app, onboarding, Receita e motor de PLD/FT na abertura de conta PJ.",
        participantes=[
            Participante(id="Rep", nome="Representante legal", tipo="ator"),
            Participante(id="App", nome="App Empresas", tipo="sistema"),
            Participante(id="Onb", nome="Onboarding PJ", tipo="sistema"),
            Participante(id="Receita", nome="Receita Federal", tipo="externo"),
            Participante(id="PLD", nome="Motor PLD/FT", tipo="sistema"),
            Participante(id="Cad", nome="Cadastro único", tipo="banco_dados"),
        ],
        passos=[
            m("Rep", "App", "Envia CNPJ, contrato social e documentos dos sócios"),
            m("App", "Onb", "Cria proposta de abertura"),
            m("Onb", "Receita", "Consulta situação cadastral e QSA"),
            m("Receita", "Onb", "Situação ativa; QSA com 2 sócios", "retorno"),
            Bloco(
                tipo="par",
                condicao="Triagem e pré-cadastro",
                passos=[
                    m("Onb", "PLD", "Solicita triagem dos sócios (listas e PEP)", "assincrona"),
                    m("Onb", "Cad", "Grava pré-cadastro da empresa"),
                ],
            ),
            Bloco(
                tipo="alt",
                condicao="Sem alerta de PLD/FT",
                passos=[
                    m("PLD", "Onb", "Triagem aprovada", "retorno"),
                    m("Onb", "App", "Conta aberta; credenciais enviadas", "retorno"),
                ],
                senao=[
                    m("PLD", "Onb", "Alerta: sócio PEP; exige EDD", "retorno"),
                    m("Onb", "App", "Abertura em análise pelo Compliance", "retorno"),
                    Bloco(
                        tipo="loop",
                        condicao="A cada 24h até a decisão do Compliance",
                        passos=[m("App", "Onb", "Consulta status da proposta")],
                    ),
                ],
                condicao_senao="Alerta de PEP ou lista restritiva",
            ),
            Bloco(
                tipo="opt",
                condicao="Cliente optou por notificação",
                passos=[m("App", "Rep", "Notifica resultado por push", "assincrona")],
            ),
        ],
        requisitos=["RF-0001", "RNF-0003"],
    )


def workflow_proposta_credito() -> Workflow:
    return Workflow(
        id="WFL-0001",
        titulo="Ciclo de vida da proposta de capital de giro",
        entidade="Proposta de crédito PJ",
        objetivo="Definir os estados da proposta e quem pode movê-la entre eles.",
        estados=[
            Estado(
                id="rascunho", nome="Rascunho", descricao="Gerente ainda preenche a proposta.", inicial=True
            ),
            Estado(
                id="em_analise", nome="Em análise", descricao="Análises de SCR, rating e garantias em curso."
            ),
            Estado(id="em_comite", nome="Em comitê", descricao="Aguarda a reunião semanal do comitê."),
            Estado(id="aprovada", nome="Aprovada"),
            Estado(
                id="formalizada", nome="Formalizada", descricao="CCB assinada e crédito liberado.", final=True
            ),
            Estado(id="recusada", nome="Recusada", final=True),
            Estado(id="cancelada", nome="Cancelada", final=True),
        ],
        transicoes=[
            Transicao(
                origem="rascunho",
                destino="em_analise",
                evento="enviar para análise",
                guarda="documentos completos",
                ator="Gerente PJ",
            ),
            Transicao(origem="rascunho", destino="cancelada", evento="cancelar", ator="Gerente PJ"),
            Transicao(
                origem="em_analise",
                destino="rascunho",
                evento="devolver para ajuste",
                guarda="pendência documental",
                ator="Analista",
            ),
            Transicao(
                origem="em_analise",
                destino="aprovada",
                evento="aprovar na alçada",
                guarda="valor <= R$ 500 mil",
                ator="Gerente geral",
            ),
            Transicao(
                origem="em_analise",
                destino="em_comite",
                evento="encaminhar ao comitê",
                guarda="valor > R$ 500 mil",
                ator="Analista",
            ),
            Transicao(origem="em_comite", destino="aprovada", evento="aprovar", ator="Comitê"),
            Transicao(origem="em_comite", destino="recusada", evento="recusar", ator="Comitê"),
            Transicao(origem="aprovada", destino="formalizada", evento="assinar CCB", ator="Cliente"),
        ],
        requisitos=["RF-0010"],
    )


def jornada_contestacao() -> Jornada:
    def passo(acao: str, canal: str, nota: int, dor: str | None = None, oportunidade: str | None = None):
        return PassoJornada(
            acao=acao, ator="Cliente", canal=canal, satisfacao=nota, dor=dor, oportunidade=oportunidade
        )

    return Jornada(
        id="JOR-0001",
        titulo="Contestação de compra no cartão",
        persona="Cliente PF titular de cartão de crédito",
        segmento=Segmento.PF,
        objetivo="Entender a experiência do cliente desde a compra desconhecida até o resultado da disputa.",
        etapas=[
            EtapaJornada(
                nome="Descoberta",
                passos=[
                    passo(
                        "Recebe push de compra desconhecida",
                        "app",
                        1,
                        "Medo de fraude",
                        "Botão 'não reconheço' direto no push",
                    ),
                    passo("Bloqueia o cartão", "app", 4),
                ],
            ),
            EtapaJornada(
                nome="Registro",
                passos=[
                    passo("Registra a contestação", "app", 3, "Formulário longo"),
                    passo(
                        "Envia boletim de ocorrência", "app", 2, "Precisa registrar BO na delegacia online"
                    ),
                ],
            ),
            EtapaJornada(
                nome="Acompanhamento",
                passos=[
                    passo("Recebe crédito provisório", "app", 4),
                    passo(
                        "Liga para saber o prazo",
                        "central",
                        2,
                        "Sem previsão de prazo",
                        "Linha do tempo com os prazos da bandeira",
                    ),
                ],
            ),
            EtapaJornada(nome="Conclusão", passos=[passo("Recebe o resultado da disputa", "app", 4)]),
        ],
        requisitos=["RF-0020"],
    )


PROCESSOS = (abertura_conta_pj, capital_de_giro, contestacao_cartao_pf)
TODOS = (*PROCESSOS, sequencia_kyc_pj, workflow_proposta_credito, jornada_contestacao)
