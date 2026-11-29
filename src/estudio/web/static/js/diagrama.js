// Visor de diagramas: BPMN com bpmn-js (navigated viewer) e Mermaid, ambos vendorizados. A fonte vem por fetch
// da própria aplicação. O único HTML inserido é o SVG do Mermaid, que sai sanitizado pelo DOMPurify do próprio
// Mermaid com securityLevel "strict"; a CSP sem script inline cobre o resto.
(function () {
  "use strict";

  var visor = document.getElementById("visor");
  if (!visor) return;
  var erro = document.getElementById("erro-visor");
  var notacao = visor.getAttribute("data-notacao");
  var zoom = { mais: function () {}, menos: function () {}, ajustar: function () {} };

  function falhar(mensagem) {
    erro.textContent = "Não foi possível desenhar o diagrama: " + mensagem;
    erro.hidden = false;
  }

  function limpar() {
    var aviso = visor.querySelector("[data-carregando]");
    if (aviso) aviso.remove();
  }

  // Nenhuma linha (linha de vida, aresta, transição) aparece por cima de um rótulo: um retângulo opaco entra no
  // mesmo grupo, logo antes do rótulo, com a caixa dele mais FOLGA. Dentro de uma caixa de cor sólida (rótulo do
  // alt, nota) o fundo leva a cor da caixa; no resto, branco. Fica em coordenadas do SVG, então o zoom não o afeta.
  var SVG = "http://www.w3.org/2000/svg";
  var FOLGA = 3;

  function solida(cor) {
    return /^rgb\(/.test(cor);
  }

  function contem(fora, dentro) {
    return fora.x <= dentro.x && fora.y <= dentro.y &&
      fora.x + fora.width >= dentro.x + dentro.width && fora.y + fora.height >= dentro.y + dentro.height;
  }

  // Um rótulo de várias linhas pode vir como textos irmãos seguidos (condição longa do alt/loop). O fundo entra
  // antes do primeiro deles: inserido logo antes da própria linha, cobriria a linha de cima, já pintada.
  function inicioDoGrupo(rotulo, rotulos) {
    var inicio = rotulo;
    var anterior = rotulo.previousElementSibling;
    while (anterior && (rotulos.has(anterior) || anterior.classList.contains("fundo-rotulo"))) {
      inicio = anterior;
      anterior = anterior.previousElementSibling;
    }
    return inicio;
  }

  function fundo(rotulo, rotulos) {
    if (!rotulo.textContent.trim()) return;
    var caixa = rotulo.getBBox();
    if (!caixa.width || !caixa.height) return;
    var cor = "#fff";
    var inicio = inicioDoGrupo(rotulo, rotulos || new Set());
    var anterior = inicio.previousElementSibling;
    if (anterior && /^(rect|polygon|path)$/.test(anterior.tagName) && contem(anterior.getBBox(), caixa)) {
      var corCaixa = getComputedStyle(anterior).fill;
      if (solida(corCaixa)) cor = corCaixa;
    }
    var r = document.createElementNS(SVG, "rect");
    r.setAttribute("class", "fundo-rotulo");
    r.setAttribute("x", caixa.x - FOLGA);
    r.setAttribute("y", caixa.y - FOLGA);
    r.setAttribute("width", caixa.width + 2 * FOLGA);
    r.setAttribute("height", caixa.height + 2 * FOLGA);
    if (rotulo.hasAttribute("transform")) r.setAttribute("transform", rotulo.getAttribute("transform"));
    // O tema do Mermaid deixa `.edgeLabel rect` com opacidade 0,5; o fundo precisa ser opaco.
    r.style.fill = cor;
    r.style.fillOpacity = "1";
    r.style.opacity = "1";
    r.style.stroke = "none";
    rotulo.parentNode.insertBefore(r, inicio);
  }

  // Sequência: mensagens, condição e rótulo de alt/loop, senão, notas. Workflow e fluxograma: rótulo de transição.
  var ROTULOS_MERMAID = ".messageText, .loopText, .labelText, .noteText, .sectionTitle, " +
    ".edgeLabel foreignObject, .edgeLabel text";

  // No bpmn-js o rótulo externo (aresta, gateway, evento) é um elemento próprio. Ele sobe para o fim do contêiner,
  // acima das arestas irmãs, e ganha o fundo.
  function fundosBpmn(viewer) {
    viewer.get("elementRegistry").filter(function (e) { return e.type === "label"; }).forEach(function (rotulo) {
      var gfx = viewer.get("elementRegistry").getGraphics(rotulo);
      var texto = gfx && gfx.querySelector(".djs-visual text");
      if (!texto) return;
      fundo(texto);
      gfx.parentNode.appendChild(gfx);
    });
  }

  function bpmn(xml) {
    var viewer = new window.BpmnJS({ container: visor });
    return viewer.importXML(xml).then(function () {
      limpar();
      fundosBpmn(viewer);
      var canvas = viewer.get("canvas");
      canvas.zoom("fit-viewport", "auto");
      zoom.mais = function () { canvas.zoom(canvas.zoom() * 1.25); };
      zoom.menos = function () { canvas.zoom(canvas.zoom() / 1.25); };
      zoom.ajustar = function () { canvas.zoom("fit-viewport", "auto"); };
    });
  }

  // Sequência grande vem em partes: cada uma é um diagrama completo, aberto por "%% Parte k de N" (mermaid.py).
  function partes(fonte) {
    return fonte.split(/^(?=%% Parte \d+ de \d+$)/m).filter(function (p) { return p.trim(); });
  }

  // Desenha uma parte depois da outra (o render do Mermaid não é reentrante) e devolve os SVGs na ordem.
  function desenhar(lista) {
    var id = "svg-" + visor.getAttribute("data-id");
    var svgs = [];
    return lista.reduce(function (anterior, texto, k) {
      return anterior.then(function () {
        return window.mermaid.render(lista.length > 1 ? id + "-" + (k + 1) : id, texto).then(function (resultado) {
          var bloco = document.createElement("div");
          bloco.className = "parte-diagrama";
          if (lista.length > 1) {
            var titulo = document.createElement("p");
            titulo.className = "parte-titulo";
            titulo.textContent = "Parte " + (k + 1) + " de " + lista.length;
            bloco.appendChild(titulo);
          }
          bloco.insertAdjacentHTML("beforeend", resultado.svg);
          svgs.push(bloco.querySelector("svg"));
          limpar();
          visor.appendChild(bloco);
        });
      });
    }, Promise.resolve()).then(function () { return svgs; });
  }

  function mermaid(fonte) {
    window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "default" });
    return desenhar(partes(fonte)).then(function (svgs) {
      var larguras = svgs.map(function (svg) {
        var rotulos = svg.querySelectorAll(ROTULOS_MERMAID);
        var conjunto = new Set(rotulos);
        rotulos.forEach(function (rotulo) { fundo(rotulo, conjunto); });
        return parseFloat(svg.style.maxWidth) || svg.viewBox.baseVal.width || svg.getBoundingClientRect().width;
      });
      var fator = 1;
      function aplicar() {
        visor.classList.add("real");
        svgs.forEach(function (svg, k) { svg.style.width = Math.round(larguras[k] * fator) + "px"; });
      }
      zoom.mais = function () { fator *= 1.25; aplicar(); };
      zoom.menos = function () { fator /= 1.25; aplicar(); };
      zoom.ajustar = function () {
        fator = 1;
        visor.classList.remove("real");
        svgs.forEach(function (svg) { svg.style.width = "100%"; });
      };
    });
  }

  document.querySelectorAll("[data-zoom]").forEach(function (botao) {
    botao.addEventListener("click", function () { zoom[botao.getAttribute("data-zoom")](); });
  });

  fetch(visor.getAttribute("data-fonte"), { credentials: "same-origin" })
    .then(function (resposta) {
      if (!resposta.ok) throw new Error("HTTP " + resposta.status);
      return resposta.text();
    })
    .then(function (fonte) { return notacao === "bpmn" ? bpmn(fonte) : mermaid(fonte); })
    .catch(function (e) { limpar(); falhar(e && e.message ? e.message : String(e)); });
})();
