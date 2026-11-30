// Navegação por teclado na árvore de decisão (padrão WAI-ARIA tree view). Sem JavaScript, cada nó
// continua sendo um link. Com ele, só o nó atual entra no Tab, e as setas percorrem a árvore.
(function () {
  "use strict";

  var arvore = document.querySelector("[data-arvore]");
  if (!arvore) return;
  var todos = Array.prototype.slice.call(arvore.querySelectorAll("[role=treeitem]"));
  if (!todos.length) return;

  function pai(item) {
    return item.parentElement.closest("[role=treeitem]");
  }

  function visivel(item) {
    for (var p = pai(item); p; p = pai(p)) {
      if (p.getAttribute("aria-expanded") === "false") return false;
    }
    return true;
  }

  function primeiroFilho(item) {
    return item.querySelector(":scope > [role=group] > [role=treeitem]");
  }

  var atual = arvore.querySelector("[role=treeitem][aria-selected=true]") || todos[0];
  todos.forEach(function (item) {
    item.tabIndex = item === atual ? 0 : -1;
    item.querySelectorAll(":scope > .no-cartao a, :scope > .grupo-rotulo a").forEach(function (a) {
      a.tabIndex = -1;
    });
  });

  function focar(item) {
    atual.tabIndex = -1;
    item.tabIndex = 0;
    item.focus();
    atual = item;
  }

  function alternar(item, aberto) {
    if (item.hasAttribute("aria-expanded")) item.setAttribute("aria-expanded", aberto ? "true" : "false");
  }

  arvore.addEventListener("keydown", function (evento) {
    var item = evento.target.closest("[role=treeitem]");
    if (!item) return;
    var lista = todos.filter(visivel);
    var i = lista.indexOf(item);
    var aberto = item.getAttribute("aria-expanded") === "true";
    switch (evento.key) {
      case "ArrowDown":
        if (i < lista.length - 1) focar(lista[i + 1]);
        break;
      case "ArrowUp":
        if (i > 0) focar(lista[i - 1]);
        break;
      case "Home":
        focar(lista[0]);
        break;
      case "End":
        focar(lista[lista.length - 1]);
        break;
      case "ArrowRight":
        if (item.getAttribute("aria-expanded") === "false") alternar(item, true);
        else if (aberto && primeiroFilho(item)) focar(primeiroFilho(item));
        break;
      case "ArrowLeft":
        if (aberto) alternar(item, false);
        else if (pai(item)) focar(pai(item));
        break;
      case "Enter":
      case " ":
        var link = item.querySelector(":scope > .no-cartao a");
        if (link) link.click();
        else alternar(item, !aberto);
        break;
      default:
        return;
    }
    evento.preventDefault();
  });

  arvore.addEventListener("click", function (evento) {
    var botao = evento.target.closest(".alternar");
    if (!botao) return;
    var item = botao.closest("[role=treeitem]");
    alternar(item, item.getAttribute("aria-expanded") !== "true");
    focar(item);
    evento.preventDefault();
  });

  var selecionado = arvore.querySelector("[aria-selected=true]");
  if (selecionado && window.location.hash === "#painel") {
    var painel = document.getElementById("painel");
    if (painel) painel.focus({ preventScroll: false });
  }
})();
