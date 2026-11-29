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

  // Questionamento: escrever no texto livre marca a opção "Outra resposta" da mesma pergunta.
  document.querySelectorAll("textarea[data-escolha]").forEach(function (campo) {
    campo.addEventListener("input", function () {
      var opcao = document.getElementById(campo.getAttribute("data-escolha"));
      if (opcao && campo.value.trim()) opcao.checked = true;
    });
  });
})();
