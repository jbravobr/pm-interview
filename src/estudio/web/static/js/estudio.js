// Comportamentos leves de página. Sem script inline: tudo é ligado por atributos data-*.
(function () {
  "use strict";

  document.querySelectorAll("[data-voltar]").forEach(function (botao) {
    if (window.history.length < 2) return;
    botao.hidden = false;
    botao.addEventListener("click", function () { window.history.back(); });
  });

  document.querySelectorAll("button[data-confirmar]").forEach(function (botao) {
    botao.addEventListener("click", function (evento) {
      if (!window.confirm(botao.getAttribute("data-confirmar"))) evento.preventDefault();
    });
  });

  // Transcrições ficam fechadas; o link para um segmento (#TRN-0001-12) abre a transcrição e rola até ele.
  function abrirAlvo() {
    var id = decodeURIComponent(window.location.hash.slice(1));
    var alvo = id && document.getElementById(id);
    if (!alvo) return;
    var detalhes = alvo.closest("details");
    if (detalhes && !detalhes.open) {
      detalhes.open = true;
      alvo.scrollIntoView();
    }
  }
  abrirAlvo();
  window.addEventListener("hashchange", abrirAlvo);

  // Questionamento: escrever no texto livre marca a opção "Outra resposta" da mesma pergunta.
  document.querySelectorAll("textarea[data-escolha]").forEach(function (campo) {
    campo.addEventListener("input", function () {
      var opcao = document.getElementById(campo.getAttribute("data-escolha"));
      if (opcao && campo.value.trim()) opcao.checked = true;
    });
  });
})();
