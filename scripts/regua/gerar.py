"""Gera o workspace que a régua mede: o projeto Capital de Giro PJ, da transcrição ao aceite, pelos serviços.

Roda o mesmo roteiro em qualquer commit que tenha a API de serviços atual, para comparar duas versões do código
com a mesma entrada: cria o projeto e a entrevista, carrega `samples/transcricoes/a-capital-giro-pj.txt`, analisa,
responde "sim" a toda pergunta da área (aceita a recomendação), rejeita o maior id de cada conflito, confirma e
aceita. Sem chat e sem ciclo: o roteiro é determinístico do lado humano.

Uso:
    uv run python scripts/regua/gerar.py --dados PASTA_NOVA [--provedor claude_code|fake]

Com `claude_code` cada chamada ao modelo tem custo. Grava em PASTA_NOVA/workspaces/capital-de-giro-pj e imprime o
caminho do workspace e o custo somado das auditorias.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
TRANSCRICAO = RAIZ / "samples" / "transcricoes" / "a-capital-giro-pj.txt"
RODADAS_MAX = 15


def gerar(dados: Path, provedor: str) -> Path:
    from estudio.connectors import ConfiguracaoConectores
    from estudio.diagrams import renderizar
    from estudio.domain.models import Entrevistado, Segmento, StatusPergunta
    from estudio.llm import ConfiguracaoLLM
    from estudio.pipeline.questionamento import ConflitoAberto, fronteira
    from estudio.servicos import Arquivo, Estudio
    from estudio.web.config import USUARIOS_DEV_PADRAO, usuarios_dev

    u = usuarios_dev(USUARIOS_DEV_PADRAO)
    est = Estudio.configurado(
        dados,
        renderizar,
        dominio="bancario",
        llm=ConfiguracaoLLM(_env_file=None, provedor=provedor),
        conectores=ConfiguracaoConectores(_env_file=None),
    )
    projeto = est.criar_projeto(
        u["ana"],
        nome="Capital de Giro PJ",
        descricao="Renovação do limite de capital de giro de pessoa jurídica, do pedido do gerente à alçada.",
        segmento=Segmento.PJ,
        produtos=["capital de giro"],
    )
    e = est.criar_entrevista(
        u["ana"],
        projeto.id,
        titulo="Renovação de capital de giro PJ",
        area="Crédito PJ",
        entrevistados=[
            Entrevistado(nome="Marcelo Tavares", cargo="Gerente PJ", area="Rede PJ"),
            Entrevistado(nome="Patrícia Lemos", cargo="Analista de crédito", area="Crédito PJ"),
            Entrevistado(nome="Fábio Nogueira", cargo="Coordenador de Crédito PJ", area="Crédito PJ"),
        ],
        produto="capital de giro",
        segmento=Segmento.PJ,
        data="2026-11-17",
    )
    est.carregar_transcricoes(
        u["ana"], projeto.id, e.id, [Arquivo(TRANSCRICAO.name, TRANSCRICAO.read_bytes())]
    )
    est.analisar_entrevista(u["ana"], projeto.id, e.id)
    est.iniciar_questionamento(u["ana"], projeto.id, e.id)
    ws = est.workspace(projeto.id)
    for _ in range(RODADAS_MAX):
        abertas = [p for p in fronteira(ws.listar_perguntas(e.id)) if p.status is StatusPergunta.ABERTA]
        if not abertas:
            break
        est.responder_perguntas(u["bruno"], projeto.id, e.id, {p.id: "sim" for p in abertas})
    else:
        raise RuntimeError(f"o questionamento não convergiu em {RODADAS_MAX} rodadas")
    while conflito := next(
        (b for b in est.bloqueios(ws, ws.ler_entrevista(e.id)) if isinstance(b, ConflitoAberto)), None
    ):
        est.transicionar_requisito(u["bruno"], projeto.id, max(conflito.requisito, conflito.com), "rejeitar")
    est.confirmar_entendimento(u["bruno"], projeto.id, e.id)
    est.aceitar(u["carla"], projeto.id, e.id)
    return ws.dir


def custo(dados: Path) -> float:
    total = 0.0
    for arquivo in dados.glob("**/auditoria/*.jsonl"):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if linha.strip() and (uso := json.loads(linha).get("uso_llm")):
                total += uso["custo_usd"]
    return round(total, 2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dados", type=Path, required=True, help="pasta nova para os dados do Estúdio")
    parser.add_argument("--provedor", default="claude_code")
    args = parser.parse_args()
    if args.dados.exists() and any(args.dados.iterdir()):
        sys.exit(f"a pasta {args.dados} já existe e não está vazia")
    ws = gerar(args.dados, args.provedor)
    print(json.dumps({"workspace": str(ws), "custo_usd": custo(args.dados)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
