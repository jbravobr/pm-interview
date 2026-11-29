// Visor de diagramas: BPMN com bpmn-js (navigated viewer) e Mermaid, ambos vendorizados. A fonte vem por fetch
// da própria aplicação. O único innerHTML é o SVG do Mermaid, que sai sanitizado pelo DOMPurify do próprio Mermaid
// com securityLevel "strict"; a CSP sem script inline cobre o resto.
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

  function bpmn(xml) {
    var viewer = new window.BpmnJS({ container: visor });
    return viewer.importXML(xml).then(function () {
      limpar();
      var canvas = viewer.get("canvas");
      canvas.zoom("fit-viewport", "auto");
      zoom.mais = function () { canvas.zoom(canvas.zoom() * 1.25); };
      zoom.menos = function () { canvas.zoom(canvas.zoom() / 1.25); };
      zoom.ajustar = function () { canvas.zoom("fit-viewport", "auto"); };
    });
  }

  function mermaid(fonte) {
    window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "default" });
    return window.mermaid.render("svg-" + visor.getAttribute("data-id"), fonte).then(function (resultado) {
      visor.innerHTML = resultado.svg;
      var svg = visor.querySelector("svg");
      var largura = parseFloat(svg.style.maxWidth) || svg.viewBox.baseVal.width || svg.getBoundingClientRect().width;
      var fator = 1;
      function aplicar() {
        visor.classList.add("real");
        svg.style.width = Math.round(largura * fator) + "px";
      }
      zoom.mais = function () { fator *= 1.25; aplicar(); };
      zoom.menos = function () { fator /= 1.25; aplicar(); };
      zoom.ajustar = function () {
        fator = 1;
        visor.classList.remove("real");
        svg.style.width = "100%";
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
