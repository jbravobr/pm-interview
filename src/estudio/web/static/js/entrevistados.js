// Linhas de entrevistados no formulário "Nova entrevista": adicionar clona o <template>, remover tira a linha.
// As linhas ficam sempre numeradas de 1 a N (nome, id, for e o número no rótulo), então o erro do servidor
// ("Entrevistado 2: informe o nome") aponta a linha que a pessoa vê. Sem JavaScript, duas linhas fixas.
(function () {
  "use strict";

  var MAXIMO = 30;

  document.querySelectorAll("[data-entrevistados]").forEach(function (grupo) {
    var lista = grupo.querySelector("[data-entrevistados-linhas]");
    var modelo = grupo.querySelector("template[data-modelo-entrevistado]");
    var adicionar = grupo.querySelector("[data-adicionar-entrevistado]");
    var aviso = grupo.querySelector("[data-entrevistados-aviso]");
    if (!lista || !modelo || !adicionar) return;

    function linhas() {
      return Array.prototype.slice.call(lista.querySelectorAll("[data-entrevistado]"));
    }

    function anunciar(texto) {
      if (!aviso) return;
      aviso.textContent = "";
      window.setTimeout(function () { aviso.textContent = texto; }, 50);
    }

    function numerar(linha, n) {
      linha.querySelectorAll("[name], [id], [for], [aria-describedby]").forEach(function (campo) {
        ["name", "id", "for", "aria-describedby"].forEach(function (atributo) {
          var valor = campo.getAttribute(atributo);
          if (valor) campo.setAttribute(atributo, valor.replace(/entrevistados-(\d+|__n__)-/g, "entrevistados-" + n + "-"));
        });
      });
      linha.querySelectorAll("[data-numero]").forEach(function (span) { span.textContent = String(n); });
    }

    function atualizar() {
      var todas = linhas();
      todas.forEach(function (linha, k) {
        numerar(linha, k + 1);
        var remover = linha.querySelector("[data-remover-entrevistado]");
        if (remover) remover.hidden = todas.length < 2;
      });
      adicionar.hidden = false;
      adicionar.disabled = todas.length >= MAXIMO;
    }

    function ligar(linha) {
      var remover = linha.querySelector("[data-remover-entrevistado]");
      if (!remover) return;
      remover.addEventListener("click", function () {
        var todas = linhas();
        var posicao = todas.indexOf(linha);
        linha.remove();
        atualizar();
        var restantes = linhas();
        var proxima = restantes[Math.min(posicao, restantes.length - 1)];
        var foco = proxima && proxima.querySelector("input");
        (foco || adicionar).focus();
        anunciar("Entrevistado " + (posicao + 1) + " removido. Restam " + restantes.length + ".");
      });
    }

    adicionar.addEventListener("click", function () {
      if (linhas().length >= MAXIMO) return;
      var copia = modelo.content.firstElementChild.cloneNode(true);
      lista.appendChild(copia);
      ligar(copia);
      atualizar();
      var n = linhas().length;
      var nome = copia.querySelector("input");
      if (nome) nome.focus();
      anunciar("Entrevistado " + n + " adicionado.");
    });

    linhas().forEach(ligar);
    atualizar();
  });
})();
