// Rascunho automático do questionamento. Sem script inline: o formulário traz data-rascunhos, e cada
// pergunta aberta traz data-rascunho com a URL. O servidor grava no máximo a cada 30 s por pergunta e
// devolve a espera; com uma tarefa rodando no projeto, devolve também o motivo, e o texto fica na página.
// Ao sair da página, sendBeacon força a gravação do que ficou pendente.
(function () {
  "use strict";

  var form = document.querySelector("form[data-rascunhos]");
  if (!form) return;
  var E = window.Estudio || { icone: function () { return document.createElement("span"); } };
  var csrf = form.querySelector("input[name=csrf]").value;
  var contagem = form.querySelector("[data-contagem]");
  var PAUSA_MS = 1500;
  var ICONES = { salvo: "circle-check", pendente: "clock", erro: "triangle-alert", ocupado: "hourglass", salvando: "loader-circle" };
  var enviando = false;
  var perguntas = [];

  function hora() {
    return new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }

  function contar() {
    if (!contagem) return;
    var escolhidas = perguntas.filter(function (p) { return p.escolhida(); }).length;
    var forte = document.createElement("strong");
    forte.textContent = String(escolhidas);
    contagem.textContent = "";
    contagem.appendChild(forte);
    contagem.appendChild(document.createTextNode(" de " + perguntas.length + " pergunta(s) com resposta escolhida"));
  }

  form.querySelectorAll("fieldset[data-rascunho]").forEach(function (fs) {
    var url = fs.getAttribute("data-rascunho");
    var estado = fs.querySelector("[data-rascunho-estado]");
    var texto = fs.querySelector("textarea");
    var outra = fs.querySelector("input[type=radio][value=outra]");
    var timer = null;

    function valor() {
      var marcado = fs.querySelector("input[type=radio]:checked");
      if (!marcado) return texto && texto.value.trim() ? texto.value : "";
      return marcado.value === "outra" ? texto.value : marcado.value;
    }

    var salvo = valor();

    function mostrar(tipo, mensagem) {
      if (!estado) return;
      estado.setAttribute("data-estado", tipo);
      estado.textContent = "";
      estado.appendChild(E.icone(ICONES[tipo] || "pencil", tipo === "salvando" ? "girando" : ""));
      var span = document.createElement("span");
      span.textContent = mensagem;
      estado.appendChild(span);
    }

    // "Outra resposta" marcada pede o texto: o navegador avisa antes do envio, sem perder o resto.
    function exigirTexto() {
      if (texto && outra) texto.required = outra.checked;
    }

    function enviar() {
      timer = null;
      var atual = valor();
      if (atual === salvo) return;
      mostrar("salvando", "Salvando o rascunho…");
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
            mostrar("salvo", "Rascunho salvo às " + hora() + ".");
          } else if (dados.motivo) {
            mostrar("ocupado", dados.motivo);
            agendar(dados.espera_s * 1000);
          } else {
            mostrar("pendente", "Rascunho pendente: grava em " + dados.espera_s + " s.");
            agendar(dados.espera_s * 1000);
          }
        })
        .catch(function () {
          mostrar("erro", "Não foi possível salvar o rascunho. O texto continua nesta página.");
        });
    }

    function agendar(ms) {
      if (timer) clearTimeout(timer);
      timer = setTimeout(enviar, ms);
    }

    function mudou() {
      exigirTexto();
      contar();
      agendar(PAUSA_MS);
    }

    fs.addEventListener("input", mudou);
    fs.addEventListener("change", mudou);
    exigirTexto();

    perguntas.push({
      url: url,
      escolhida: function () { return Boolean(fs.querySelector("input[type=radio]:checked")); },
      pendente: function () {
        var atual = valor();
        return atual === salvo ? null : atual;
      },
    });
  });

  contar();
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
