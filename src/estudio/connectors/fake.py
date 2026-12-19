from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import dataclass

from estudio.connectors._conteudo import titulo_item
from estudio.connectors._texto import pontuar, termos_normalizados, trecho
from estudio.connectors.base import ItemTrabalho, PaginaWiki, ResultadoBusca, rotulo_requisito
from estudio.connectors.databricks import ColunaCatalogo, TabelaCatalogo, descrever_tabela
from estudio.domain.models import Requisito


@dataclass(frozen=True, slots=True)
class DocumentoFake:
    fonte: str
    titulo: str
    texto: str
    url: str
    ref: str


class FonteFake:
    def __init__(self, documentos: Iterable[DocumentoFake], nome: str = "fake") -> None:
        self.nome = nome
        self._documentos = tuple(documentos)

    def buscar(self, consulta: str, limite: int) -> list[ResultadoBusca]:
        termos_consulta = termos_normalizados(consulta)
        if not termos_consulta:
            return []
        pontuados = [
            (pontuar(termos_consulta, f"{d.titulo} {d.texto}"), ordem, d)
            for ordem, d in enumerate(self._documentos)
        ]
        melhores = sorted((p for p in pontuados if p[0] > 0), key=lambda p: (-p[0], p[1]))[:limite]
        return [
            ResultadoBusca(d.fonte, d.titulo, trecho(d.texto, termos_consulta), d.url, d.ref)
            for _, _, d in melhores
        ]


@dataclass(frozen=True, slots=True)
class ItemFake:
    ref: str
    titulo: str
    requisito: Requisito
    versao: int


class RastreadorFake:
    def __init__(self) -> None:
        self.itens: dict[tuple[str, str], ItemFake] = {}
        self._sequencia = 0
        self._trava = threading.Lock()

    def publicar_requisito(self, req: Requisito, projeto: str) -> ItemTrabalho:
        chave = (projeto, rotulo_requisito(req))
        with self._trava:
            atual = self.itens.get(chave)
            if atual is None:
                self._sequencia += 1
                ref, versao = f"{projeto}-{self._sequencia}", 1
            else:
                ref, versao = atual.ref, atual.versao + 1
            self.itens[chave] = ItemFake(ref, titulo_item(req), req, versao)
        return ItemTrabalho(ref, f"memoria://rastreador/{projeto}/{ref}")


@dataclass(frozen=True, slots=True)
class PaginaFake:
    titulo: str
    markdown: str
    versao: int


class WikiFake:
    def __init__(self) -> None:
        self.paginas: dict[str, PaginaFake] = {}
        self._trava = threading.Lock()

    def publicar_pagina(self, caminho: str, titulo: str, markdown: str) -> PaginaWiki:
        chave = caminho.strip("/")
        with self._trava:
            anterior = self.paginas.get(chave)
            versao = 1 if anterior is None else anterior.versao + 1
            self.paginas[chave] = PaginaFake(titulo, markdown, versao)
        return PaginaWiki(chave, f"memoria://wiki/{chave}")


PAGINAS_CONFLUENCE = (
    DocumentoFake(
        "confluence",
        "Política de Crédito PJ: diretrizes gerais",
        "A concessão de crédito a pessoa jurídica exige cadastro atualizado, rating interno vigente e "
        "análise econômico-financeira com balanço, DRE e faturamento dos últimos 12 meses. O limite "
        "global do grupo econômico considera todas as empresas com controle comum. Empresas com "
        "faturamento anual até R$ 4,8 milhões seguem o modelo de pequenas empresas (PE); acima disso, "
        "o modelo de médias e grandes. A análise vale por 90 dias. Garantias aceitas: aval dos sócios, "
        "cessão fiduciária de recebíveis, aplicação financeira vinculada e alienação fiduciária de imóvel.",
        "memoria://confluence/CRED/politica-credito-pj",
        "CRED-1001",
    ),
    DocumentoFake(
        "confluence",
        "Alçadas de aprovação de crédito PJ",
        "Alçadas por exposição total do grupo econômico: até R$ 500 mil, gerente de relacionamento com "
        "superintendente regional; de R$ 500 mil a R$ 5 milhões, comitê regional de crédito; acima de "
        "R$ 5 milhões, comitê executivo de crédito. Exceção à política exige a alçada imediatamente "
        "superior e registro da justificativa. Rating E ou pior sobe uma alçada. A decisão do comitê "
        "fica registrada em ata com quórum mínimo de três membros.",
        "memoria://confluence/CRED/alcadas-credito-pj",
        "CRED-1002",
    ),
    DocumentoFake(
        "confluence",
        "PLD/KYC: conhecimento do cliente pessoa jurídica",
        "Procedimento de PLD/FT conforme a Circular BCB 3.978/2020. No onboarding PJ, identificar o "
        "beneficiário final: pessoa natural com participação direta ou indireta acima de 25% ou que "
        "exerça controle. Verificar PEP entre sócios, administradores e procuradores. A atualização "
        "cadastral ocorre a cada 12 meses para risco alto, 24 meses para risco médio e 36 meses para "
        "risco baixo. Operações atípicas seguem para análise da área de PLD e, quando cabível, "
        "comunicação ao COAF.",
        "memoria://confluence/PLD/kyc-pj",
        "PLD-2001",
    ),
    DocumentoFake(
        "confluence",
        "Contestação de transações de cartão: prazos e fluxo",
        "O cliente pode contestar uma transação de cartão em até 90 dias da data da compra pelo app, "
        "internet banking ou central. Contestação de valor até R$ 200 recebe crédito provisório "
        "imediato. A resposta ao cliente sai em até 10 dias úteis. Casos de fraude seguem o fluxo de "
        "chargeback com a bandeira e bloqueio preventivo do cartão.",
        "memoria://confluence/CART/contestacao",
        "CART-3001",
    ),
)

ISSUES_JIRA = (
    DocumentoFake(
        "jira",
        "CRED-101 Exibir limite pré-aprovado de capital de giro no app PJ",
        "Como gerente PJ, quero que o cliente veja o limite pré-aprovado de capital de giro no app, "
        "calculado pelo motor de crédito com rating interno vigente.",
        "memoria://jira/browse/CRED-101",
        "CRED-101",
    ),
    DocumentoFake(
        "jira",
        "CRED-118 Consultar bureau externo na análise de proposta PJ",
        "Integrar a consulta ao bureau de crédito na análise da proposta PJ. Tempo de resposta máximo "
        "de 3 segundos; em caso de indisponibilidade, a proposta segue para análise manual.",
        "memoria://jira/browse/CRED-118",
        "CRED-118",
    ),
    DocumentoFake(
        "jira",
        "CART-45 Prazo de resposta da contestação de cartão",
        "Exibir ao cliente o prazo de resposta da contestação (até 10 dias úteis) e notificar a cada "
        "mudança de status.",
        "memoria://jira/browse/CART-45",
        "CART-45",
    ),
)

TABELAS_DATABRICKS = (
    TabelaCatalogo(
        "sandbox.crm.clientes_pj",
        "Cadastro de clientes pessoa jurídica, uma linha por CNPJ raiz.",
        (
            ColunaCatalogo("cnpj_raiz", "STRING", "Oito primeiros dígitos do CNPJ"),
            ColunaCatalogo("razao_social", "STRING", "Razão social registrada na Receita"),
            ColunaCatalogo("porte", "STRING", "MEI, ME, EPP, MEDIA ou GRANDE"),
            ColunaCatalogo(
                "faturamento_anual", "DECIMAL(18,2)", "Faturamento declarado dos últimos 12 meses"
            ),
            ColunaCatalogo("rating_interno", "STRING", "Rating de crédito de AA a H"),
            ColunaCatalogo("risco_pld", "STRING", "Classificação de risco PLD: BAIXO, MEDIO ou ALTO"),
            ColunaCatalogo("data_atualizacao_cadastral", "DATE", "Última atualização cadastral (KYC)"),
        ),
    ),
    TabelaCatalogo(
        "sandbox.credito.propostas",
        "Propostas de crédito PJ e PF, uma linha por proposta.",
        (
            ColunaCatalogo("id_proposta", "BIGINT", "Identificador da proposta"),
            ColunaCatalogo("cnpj_raiz", "STRING", "Cliente PJ da proposta; nulo para PF"),
            ColunaCatalogo(
                "produto", "STRING", "Capital de giro, antecipação de recebíveis, conta garantida"
            ),
            ColunaCatalogo("valor_solicitado", "DECIMAL(18,2)", "Valor pedido pelo cliente"),
            ColunaCatalogo("valor_aprovado", "DECIMAL(18,2)", "Valor aprovado; nulo se recusada"),
            ColunaCatalogo("status", "STRING", "EM_ANALISE, APROVADA, RECUSADA ou CANCELADA"),
            ColunaCatalogo(
                "alcada_aprovacao", "STRING", "Alçada que decidiu: GERENTE, REGIONAL ou EXECUTIVO"
            ),
            ColunaCatalogo("criada_em", "TIMESTAMP", "Data e hora de criação"),
            ColunaCatalogo("decidida_em", "TIMESTAMP", "Data e hora da decisão"),
        ),
    ),
    TabelaCatalogo(
        "sandbox.cartoes.contestacoes",
        "Contestações de transações de cartão abertas por clientes.",
        (
            ColunaCatalogo("id_contestacao", "BIGINT", "Identificador da contestação"),
            ColunaCatalogo("id_transacao", "STRING", "Transação contestada"),
            ColunaCatalogo(
                "motivo", "STRING", "FRAUDE, NAO_RECONHECIDA, VALOR_DIVERGENTE ou SERVICO_NAO_PRESTADO"
            ),
            ColunaCatalogo("valor", "DECIMAL(18,2)", "Valor contestado"),
            ColunaCatalogo("credito_provisorio", "BOOLEAN", "Se houve crédito provisório ao cliente"),
            ColunaCatalogo("status", "STRING", "ABERTA, EM_ANALISE, PROCEDENTE ou IMPROCEDENTE"),
            ColunaCatalogo("aberta_em", "TIMESTAMP", "Data de abertura"),
            ColunaCatalogo("prazo_resposta", "DATE", "Data limite de resposta ao cliente"),
            ColunaCatalogo("canal_abertura", "STRING", "APP, IB, CENTRAL ou AGENCIA"),
        ),
    ),
)


def _documento_tabela(t: TabelaCatalogo) -> DocumentoFake:
    return DocumentoFake(
        "databricks",
        t.nome_completo,
        descrever_tabela(t),
        f"memoria://databricks/{t.nome_completo.replace('.', '/')}",
        t.nome_completo,
    )


SEMENTES = (*PAGINAS_CONFLUENCE, *ISSUES_JIRA, *(_documento_tabela(t) for t in TABELAS_DATABRICKS))


def fonte_fake() -> FonteFake:
    return FonteFake(SEMENTES)
