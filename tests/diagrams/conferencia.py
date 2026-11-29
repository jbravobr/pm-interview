"""Conferência estrutural do BPMN 2.0 XML gerado, usada pelos testes de exemplo e de propriedade."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from estudio.diagrams import bpmn
from estudio.domain.models import ProcessoBPMN, TipoNoBPMN

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"
XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
NS = {"bpmn": BPMN, "bpmndi": BPMNDI, "dc": DC, "di": DI}
TAGS = {
    TipoNoBPMN.INICIO: "startEvent",
    TipoNoBPMN.FIM: "endEvent",
    TipoNoBPMN.TAREFA_USUARIO: "userTask",
    TipoNoBPMN.TAREFA_SERVICO: "serviceTask",
    TipoNoBPMN.TAREFA_MANUAL: "manualTask",
    TipoNoBPMN.GATEWAY_EXCLUSIVO: "exclusiveGateway",
    TipoNoBPMN.GATEWAY_PARALELO: "parallelGateway",
    TipoNoBPMN.EVENTO_TEMPO: "intermediateCatchEvent",
    TipoNoBPMN.EVENTO_MENSAGEM: "intermediateCatchEvent",
}
REFERENCIAS = ("sourceRef", "targetRef", "processRef", "bpmnElement")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def conferir_xml(p: ProcessoBPMN, xml: str) -> ET.Element:
    """Falha se o XML não for bem formado ou se faltar forma, aresta, referência ou atributo esperado."""
    raiz = ET.fromstring(xml.encode("utf-8"))
    assert _local(raiz.tag) == "definitions"
    todos = list(raiz.iter())
    ids = [e.get("id") for e in todos if e.get("id")]
    assert len(ids) == len(set(ids)), "ids repetidos no documento"
    existentes = set(ids)
    for e in todos:
        for atributo in REFERENCIAS:
            if e.get(atributo):
                assert e.get(atributo) in existentes, f"{atributo}={e.get(atributo)} não resolve"
        if _local(e.tag) in ("incoming", "outgoing", "flowNodeRef"):
            assert e.text in existentes

    colaboracao = raiz.find("bpmn:collaboration", NS)
    processo = raiz.find("bpmn:process", NS)
    assert colaboracao is not None and processo is not None
    participante = colaboracao.find("bpmn:participant", NS)
    assert participante is not None and participante.get("processRef") == processo.get("id")
    plano = raiz.find("bpmndi:BPMNDiagram/bpmndi:BPMNPlane", NS)
    assert plano is not None and plano.get("bpmnElement") == colaboracao.get("id")

    nos_xml = [e for e in processo if _local(e.tag) in set(TAGS.values())]
    fluxos_xml = processo.findall("bpmn:sequenceFlow", NS)
    assert len(nos_xml) == len(p.nos) and len(fluxos_xml) == len(p.fluxos)
    formas = [s.get("bpmnElement") for s in plano.iter(f"{{{BPMNDI}}}BPMNShape")]
    arestas = {e.get("bpmnElement"): e for e in plano.iter(f"{{{BPMNDI}}}BPMNEdge")}
    numeros = bpmn.numerar(p)
    for no, elemento in zip(p.nos, nos_xml):
        assert _local(elemento.tag) == TAGS[no.tipo]
        assert formas.count(elemento.get("id")) == 1, f"nó {no.id} sem BPMNShape único"
        nome = elemento.get("name") or ""
        if no.id in numeros:
            assert nome.startswith(f"{numeros[no.id]}."), nome
        documentacao = elemento.find("bpmn:documentation", NS)
        assert (documentacao is not None) == bool(no.descricao.strip())
    for fluxo, elemento in zip(p.fluxos, fluxos_xml):
        aresta = arestas.get(elemento.get("id"))
        assert aresta is not None, f"fluxo {fluxo.id} sem BPMNEdge"
        assert len(aresta.findall("di:waypoint", NS)) >= 2
        expressao = elemento.find("bpmn:conditionExpression", NS)
        origem = next(n for n in p.nos if n.id == fluxo.origem)
        aceita = origem.tipo not in (
            TipoNoBPMN.INICIO,
            TipoNoBPMN.GATEWAY_PARALELO,
            TipoNoBPMN.EVENTO_TEMPO,
            TipoNoBPMN.EVENTO_MENSAGEM,
        )
        if fluxo.condicao and aceita:
            assert expressao is not None and expressao.get(XSI_TYPE) == "bpmn:tFormalExpression"
        else:
            assert expressao is None
    for lane, elemento in zip(p.lanes, processo.findall("bpmn:laneSet/bpmn:lane", NS)):
        referencias = [r.text for r in elemento.findall("bpmn:flowNodeRef", NS)]
        esperadas = [e.get("id") for no, e in zip(p.nos, nos_xml) if no.lane == lane.id]
        assert referencias == esperadas
    return raiz
