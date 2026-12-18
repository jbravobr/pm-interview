// Teclas F da pele TUI. Cada tela declara as suas no template; base.html desenha com a mesma lista a barra de status
// e a ajuda. Aqui cada botão da barra se liga à ação declarada (data-acao) sobre o alvo (data-alvo, um seletor CSS).
// A tecla cujo alvo não existe na tela some da barra e da ajuda. Fora da TUI a barra fica oculta pelo CSS e as teclas
// F seguem com o navegador.
(function () {
  "use strict";

  var barra = document.querySelector("[data-teclas]");
  if (!barra) return;
  var raiz = document.documentElement;
  var ajuda = document.getElementById("ajuda-teclas");
  var VISIVEL = { checkVisibilityCSS: true, visibilityProperty: true };
  var FOCAVEL = "a[href], button, input, select, textarea, [tabindex]";

  function alvos(botao) {
    return Array.prototype.slice.call(document.querySelectorAll(botao.getAttribute("data-alvo")));
  }

  // Um alvo dentro de um painel fechado, como a gaveta do menu em tela estreita, pede o painel aberto antes do foco.
  function abrirPainel(alvo) {
    for (var el = alvo; el; el = el.parentElement) {
      var dono = el.id && document.querySelector('[aria-controls="' + el.id + '"][aria-expanded="false"]');
      if (dono && dono.checkVisibility(VISIVEL)) {
        dono.click();
        return;
      }
    }
  }

  function focar(alvo) {
    if (!alvo.checkVisibility(VISIVEL)) abrirPainel(alvo);
    if (!alvo.matches(FOCAVEL)) alvo.setAttribute("tabindex", "-1");
    alvo.scrollIntoView({ block: "nearest" });
    alvo.focus({ preventScroll: true });
  }

  // lista: os elementos do alvo, na ordem do documento; volta: Shift apertado junto.
  var ACOES = {
    abrir: function (lista) { lista[0].showModal(); },
    focar: function (lista) { focar(lista[0]); },
    clicar: function (lista) { lista[0].click(); },
    // De item em item, a partir do que tem o foco; com Shift, volta. No item, vai à opção marcada ou ao primeiro campo.
    proxima: function (lista, volta) {
      var atual = lista.findIndex(function (item) { return item.contains(document.activeElement); });
      var n = lista.length;
      var item = lista[atual < 0 ? (volta ? n - 1 : 0) : (atual + (volta ? n - 1 : 1)) % n];
      focar(item.querySelector("input:checked") || item.querySelector("input, select, textarea, button, a[href]") || item);
    },
    // O componente do alvo decide o que fazer com o sinal (o rascunho do questionamento grava na hora).
    sinal: function (lista, volta, botao) {
      lista[0].dispatchEvent(new CustomEvent("estudio:" + botao.getAttribute("data-sinal")));
    },
  };

  function acionar(botao, volta) {
    var lista = alvos(botao);
    if (lista.length) ACOES[botao.getAttribute("data-acao")](lista, volta, botao);
  }

  var porTecla = {};
  barra.querySelectorAll("[data-tecla]").forEach(function (botao) {
    var tecla = botao.getAttribute("data-tecla");
    var existe = alvos(botao).length > 0;
    var linha = ajuda && ajuda.querySelector('tr[data-tecla="' + tecla + '"]');
    botao.hidden = !existe;
    if (linha) linha.hidden = !existe;
    if (!existe) return;
    porTecla[tecla] = botao;
    botao.addEventListener("click", function () { acionar(botao, false); });
  });

  // O que precisa ficar acima da barra (a conversa em tela larga, a barra de envio) usa a altura dela, que muda
  // quando os botões quebram linha em tela estreita.
  if (window.ResizeObserver) {
    new ResizeObserver(function () {
      raiz.style.setProperty("--status-altura", barra.offsetHeight + "px");
    }).observe(barra);
  }

  document.addEventListener("keydown", function (evento) {
    var botao = porTecla[evento.key];
    if (!botao || raiz.getAttribute("data-layout") !== "tui" || evento.ctrlKey || evento.altKey || evento.metaKey) return;
    evento.preventDefault();
    if (!document.querySelector("dialog[open]")) acionar(botao, evento.shiftKey);
  });
})();
