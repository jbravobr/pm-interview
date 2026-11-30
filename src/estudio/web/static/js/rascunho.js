// Rascunho automático do questionamento. Sem script inline: o formulário traz data-rascunhos, e cada
// pergunta aberta traz data-rascunho com a URL. O servidor grava no máximo a cada 30 s por pergunta e
// devolve a espera; ao sair da página, sendBeacon força a gravação do que ficou pendente.
(function () {
  "use strict";

  var form = document.querySelector("form[data-rascunhos]");
  if (!form) return;
  var csrf = form.querySelector("input[name=csrf]").value;
  var PAUSA_MS = 1500;
  var enviando = false;
  var perguntas = [];

  function hora() {
    return new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }

  form.querySelectorAll("fieldset[data-rascunho]").forEach(function (fs) {
    var url = fs.getAttribute("data-rascunho");
    var estado = fs.querySelector("[data-rascunho-estado]");
    var texto = fs.querySelector("textarea");
    var timer = null;

    function valor() {
      var marcado = fs.querySelector("input[type=radio]:checked");
      if (!marcado) return texto && texto.value.trim() ? texto.value : "";
      return marcado.value === "outra" ? texto.value : marcado.value;
    }

    var salvo = valor();

    function mostrar(mensagem) {
      if (estado) estado.textContent = mensagem;
    }

    function enviar() {
      timer = null;
      var atual = valor();
      if (atual === salvo) return;
      fetch(url, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
        body: new URLSearchParams({ texto: atual }),
        credentials: "same-origin",
      })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then(function (dados) {
          if (dados.gravado) {
            salvo = atual;
            mostrar("Rascunho salvo às " + hora() + ".");
          } else {
            mostrar("Rascunho pendente: grava em " + dados.espera_s + " s.");
            agendar(dados.espera_s * 1000);
          }
        })
        .catch(function () {
          mostrar("Não foi possível salvar o rascunho. O texto continua nesta página.");
        });
    }

    function agendar(ms) {
      if (timer) clearTimeout(timer);
      timer = setTimeout(enviar, ms);
    }

    fs.addEventListener("input", function () { agendar(PAUSA_MS); });
    fs.addEventListener("change", function () { agendar(PAUSA_MS); });

    perguntas.push({
      url: url,
      pendente: function () {
        var atual = valor();
        return atual === salvo ? null : atual;
      },
    });
  });

  form.addEventListener("submit", function () { enviando = true; });

  window.addEventListener("pagehide", function () {
    if (enviando || !navigator.sendBeacon) return;
    perguntas.forEach(function (p) {
      var atual = p.pendente();
      if (atual === null) return;
      var dados = new FormData();
      dados.append("csrf", csrf);
      dados.append("texto", atual);
      dados.append("forcar", "1");
      navigator.sendBeacon(p.url, dados);
    });
  });
})();
