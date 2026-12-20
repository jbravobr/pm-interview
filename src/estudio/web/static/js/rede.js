(function () {
  "use strict";

  var alvo = document.getElementById("rede-grafo");
  if (!alvo || !window.cytoscape) return;
  var tela = document.querySelector("[data-rede-tela]");
  var detalhe = document.querySelector("[data-detalhe]");
  var vazio = document.querySelector("[data-detalhe-vazio]");
  var limpar = document.querySelector("[data-limpar]");
  var filtros = Array.prototype.slice.call(document.querySelectorAll("[data-filtro]"));
  var dados = JSON.parse(alvo.getAttribute("data-rede"));
  var FORMAS = { requisito: "round-rectangle", decisao: "ellipse", verdade: "diamond", diagrama: "hexagon", pergunta: "triangle" };
  var MAX_TITULO = 42;

  function curto(texto) {
    return texto.length > MAX_TITULO ? texto.slice(0, MAX_TITULO - 1).trimEnd() + "…" : texto;
  }

  // Os tokens usam light-dark(), que o Cytoscape não entende: o navegador resolve a cor num elemento de prova.
  function cores() {
    var prova = document.createElement("span");
    prova.hidden = true;
    document.body.appendChild(prova);
    function cor(token) {
      prova.style.color = "var(" + token + ")";
      return getComputedStyle(prova).color;
    }
    var c = {
      requisito: cor("--serie-cat-1"), decisao: cor("--serie-cat-3"), verdade: cor("--serie-cat-2"),
      diagrama: cor("--serie-cat-4"), pergunta: cor("--serie-negativa"),
      texto: cor("--cor-texto"), fundo: cor("--cor-superficie"), linha: cor("--grafico-contorno"),
      erro: cor("--serie-negativa"), foco: cor("--cor-marca"),
      fonte: getComputedStyle(document.body).fontFamily,
    };
    prova.remove();
    return c;
  }

  var LETRA_NA_TELA = 14;
  function letra(tamanho) {
    return function (el) { return Math.min(tamanho, LETRA_NA_TELA / el.cy().zoom()); };
  }

  function estilo() {
    var c = cores();
    var regras = [
      { selector: "node", style: {
        label: "data(id)", width: 30, height: 30, color: c.texto, "font-family": c.fonte, "font-size": letra(16),
        "text-wrap": "wrap", "text-max-width": function (no) { return 10 * letra(11)(no); }, "text-valign": "bottom", "text-margin-y": 5,
        "text-background-color": c.fundo, "text-background-opacity": 0.85, "text-background-padding": 2,
        "min-zoomed-font-size": 6,
      } },
      { selector: "node[!em_vigor]", style: { "background-opacity": 0.25, "border-width": 2, "border-style": "dashed" } },
      { selector: "edge", style: {
        width: 1.5, "line-color": c.linha, "target-arrow-color": c.linha, "target-arrow-shape": "triangle",
        "curve-style": "bezier", "font-family": c.fonte, "font-size": 10, color: c.texto, "text-rotation": "autorotate",
        "text-background-color": c.fundo, "text-background-opacity": 1, "text-background-padding": 2,
      } },
      { selector: 'edge[tipo = "conflita"]', style: {
        "line-color": c.erro, "line-style": "dashed", "target-arrow-shape": "none",
      } },
      { selector: 'edge[tipo = "substitui"]', style: { "line-style": "dotted" } },
      { selector: ".apagado", style: { opacity: 0.15 } },
      { selector: "node.vizinha", style: { label: "data(rotulo)", "font-size": letra(11) } },
      { selector: "edge.vizinha", style: { label: "data(relacao)", width: 2.5 } },
      { selector: "node.escolhido", style: { "border-width": 4, "border-style": "solid", "border-color": c.foco } },
      { selector: "node.sob-o-mouse", style: {
        label: "data(rotulo)", opacity: 1, "z-index": 10, "text-background-opacity": 1,
        "font-size": letra(Infinity), "text-max-width": function (no) { return 10 * letra(Infinity)(no); },
      } },
      { selector: ".oculto", style: { display: "none" } },
    ];
    Object.keys(FORMAS).forEach(function (tipo) {
      regras.splice(1, 0, { selector: 'node[tipo = "' + tipo + '"]', style: {
        shape: FORMAS[tipo], "background-color": c[tipo], "border-color": c[tipo],
      } });
    });
    return regras;
  }

  tela.hidden = false;
  var cy = window.cytoscape({
    container: alvo,
    minZoom: 0.1,
    maxZoom: 3,
    style: estilo(),
    elements: dados.nos.map(function (n) {
      return { group: "nodes", data: {
        id: n.id, tipo: n.tipo, em_vigor: n.em_vigor, rotulo: n.id + "\n" + curto(n.titulo),
      } };
    }).concat(dados.ligacoes.map(function (x) {
      return { group: "edges", data: {
        id: x.origem + " " + x.tipo + " " + x.destino, source: x.origem, target: x.destino, tipo: x.tipo, relacao: x.relacao,
      } };
    })),
    layout: { name: "preset" },
  });

  function filtrosExigidos(no) {
    var lista = [no.data("tipo")];
    if (!no.data("em_vigor")) lista.push("fora");
    if (no.degree() === 0) lista.push("solto");
    return lista;
  }

  function desenhados() {
    var nos = cy.nodes().not(".oculto");
    return nos.union(nos.edgesWith(nos));
  }

  function organizar() {
    var visiveis = desenhados();
    visiveis.layout({ name: "circle" }).run();
    visiveis.layout({
      name: "cose", randomize: false, animate: false, nodeDimensionsIncludeLabels: true, padding: 30, componentSpacing: 20,
      idealEdgeLength: function () { return 50; }, nodeRepulsion: function () { return 20000; },
    }).run();
    if (cy.zoom() > 1) { cy.zoom(1); cy.center(visiveis); }
  }

  function linha(id) {
    return document.querySelector('[data-item="' + id + '"]');
  }

  function parte(titulo, celula) {
    var bloco = document.createDocumentFragment();
    var h = document.createElement("h3");
    h.textContent = titulo;
    bloco.appendChild(h);
    celula.childNodes.forEach(function (filho) { bloco.appendChild(filho.cloneNode(true)); });
    return bloco;
  }

  function anotar(chave, valor) {
    var url = new URL(window.location.href);
    if (valor === null) url.searchParams.delete(chave); else url.searchParams.set(chave, valor);
    window.history.replaceState(null, "", url);
  }

  function soltar() {
    anotar("no", null);
    cy.elements().removeClass("apagado vizinha escolhido");
    detalhe.replaceChildren();
    detalhe.hidden = true;
    limpar.hidden = true;
    vazio.hidden = false;
  }

  function escolher(id) {
    var no = cy.getElementById(id);
    var item = linha(id);
    soltar();
    var perto = no.closedNeighborhood();
    cy.elements().not(perto).addClass("apagado");
    perto.addClass("vizinha");
    no.addClass("escolhido");
    var titulo = document.createElement("p");
    item.querySelector("[data-item-titulo]").childNodes.forEach(function (f) { titulo.appendChild(f.cloneNode(true)); });
    var situacao = document.createElement("p");
    situacao.className = "nota";
    situacao.textContent = item.querySelector("[data-item-tipo]").textContent + " · " +
      item.querySelector("[data-item-situacao]").textContent;
    detalhe.append(titulo, situacao, parte("Ligações", item.querySelector("[data-item-ligacoes]")));
    detalhe.hidden = false;
    limpar.hidden = false;
    anotar("no", id);
    vazio.hidden = true;
  }

  function filtrar() {
    var ligado = {};
    filtros.forEach(function (f) { ligado[f.getAttribute("data-filtro")] = f.checked; });
    cy.nodes().forEach(function (no) {
      no.toggleClass("oculto", !filtrosExigidos(no).every(function (f) { return ligado[f]; }));
    });
    if (cy.nodes(".escolhido.oculto").length) soltar();
  }

  cy.on("zoom", function () { cy.nodes().updateStyle(); });
  cy.on("mouseover", "node", function (e) { e.target.addClass("sob-o-mouse"); });
  cy.on("mouseout", "node", function (e) { e.target.removeClass("sob-o-mouse"); });
  // Quem sai do desenho direto para fora não gera mouseout no item.
  alvo.addEventListener("mouseleave", function () { cy.nodes().removeClass("sob-o-mouse"); });
  cy.on("tap", "node", function (e) { escolher(e.target.id()); });
  cy.on("tap", function (e) { if (e.target === cy) soltar(); });
  limpar.addEventListener("click", soltar);
  function marcados() {
    return filtros.filter(function (f) { return f.checked; }).map(function (f) { return f.getAttribute("data-filtro"); });
  }
  filtros.forEach(function (f) {
    f.addEventListener("change", function () { filtrar(); anotar("ver", marcados().join(".")); });
  });
  filtros.forEach(function (f) {
    if (f.getAttribute("data-filtro") === "solto") f.addEventListener("change", organizar);
  });
  var endereco = new URLSearchParams(window.location.search);
  var pedido = endereco.get("no");
  if (endereco.has("ver")) {
    var ver = endereco.get("ver").split(".");
    filtros.forEach(function (f) { f.checked = ver.indexOf(f.getAttribute("data-filtro")) >= 0; });
  }
  filtrar();
  organizar();

  function mostrar(id) {
    var precisa = filtrosExigidos(cy.getElementById(id));
    filtros.forEach(function (f) {
      if (f.checked || precisa.indexOf(f.getAttribute("data-filtro")) < 0) return;
      f.checked = true;
      f.dispatchEvent(new Event("change"));
    });
    escolher(id);
    cy.fit(cy.getElementById(id).closedNeighborhood(), 60);
  }
  document.querySelectorAll("[data-ver]").forEach(function (botao) {
    botao.hidden = false;
    botao.addEventListener("click", function () {
      mostrar(botao.getAttribute("data-ver"));
      tela.scrollIntoView({ block: "start" });
    });
  });
  if (pedido && cy.nodes().some(function (no) { return no.id() === pedido; })) mostrar(pedido);

  function zoom(fator) {
    cy.zoom({ level: cy.zoom() * fator, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  }
  var ZOOM = {
    mais: function () { zoom(1.25); },
    menos: function () { zoom(1 / 1.25); },
    ajustar: function () { cy.fit(desenhados(), 30); },
  };
  document.querySelectorAll("[data-zoom]").forEach(function (botao) {
    botao.addEventListener("click", ZOOM[botao.getAttribute("data-zoom")]);
  });

  new MutationObserver(function () { cy.style(estilo()); cy.resize(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-tema", "data-layout"] });
})();
