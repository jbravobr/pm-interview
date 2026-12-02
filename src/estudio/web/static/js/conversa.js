// Conversa com o entrevistador. Enquanto ele escreve, consulta o estado em JSON e recarrega a página quando a
// resposta chega. Ctrl+Enter envia a fala.
(function () {
  "use strict";

  var raiz = document.querySelector("[data-conversa]");
  if (!raiz) return;

  var campo = raiz.querySelector("[data-fala-texto]");
  if (campo) {
    campo.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && campo.value.trim()) {
        e.preventDefault();
        campo.form.requestSubmit();
      }
    });
    if (window.location.hash === "#fala") campo.focus();
  }

  if (!raiz.hasAttribute("data-esperando")) return;
  var url = raiz.getAttribute("data-conversa");
  var versao = raiz.getAttribute("data-versao");

  function consultar() {
    fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (estado) {
        if (estado.versao !== versao) window.location.reload();
        else window.setTimeout(consultar, 2000);
      })
      .catch(function () { window.setTimeout(consultar, 5000); });
  }

  window.setTimeout(consultar, 1500);
})();
