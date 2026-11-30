// Telas de Configurações. Sem script inline: tudo se liga por atributos data-*.
// 1. form[data-testar]: o teste roda sem sair da página. O de LLM vira tarefa em segundo plano, acompanhada pelo
//    JSON de /tarefas/{id}; o de conexão responde na hora. O resultado chega como fragmento desenhado pelo servidor
//    (o mesmo macro da página) e entra no cartão. Sem JavaScript, o de LLM abre a página da tarefa e o de conexão
//    volta à tela com o resultado no cartão.
// 2. [data-teste-tarefa]: um teste que já rodava quando a página abriu continua sendo acompanhado.
// 3. Formulário alterado e não salvo: o teste avisa que usa a configuração salva.
// 4. "Remover o segredo salvo" desliga o campo do segredo, para não mandar as duas coisas.
(function () {
  "use strict";

  var E = window.Estudio || { icone: function () { return document.createElement("span"); } };
  var AVISADAS = "estudio-tarefas-avisadas"; // a mesma chave do tarefas.js: o resultado já apareceu no cartão

  function marcarAvisada(id) {
    try {
      var lista = JSON.parse(window.sessionStorage.getItem(AVISADAS) || "[]").filter(function (x) { return x !== id; });
      window.sessionStorage.setItem(AVISADAS, JSON.stringify(lista.concat([id]).slice(-50)));
    } catch (e) { /* sem armazenamento: a notificação de término pode aparecer também, nada mais */ }
  }

  function pedir(url, opcoes, comoJson) {
    return fetch(url, opcoes).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return comoJson ? r.json() : r.text();
    });
  }

  function postar(form) {
    var csrf = form.querySelector("input[name=csrf]");
    return pedir(form.action, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", "X-CSRF-Token": csrf ? csrf.value : "" },
    }, true);
  }

  function obter(url, comoJson) {
    return pedir(url, { credentials: "same-origin", headers: { Accept: comoJson ? "application/json" : "text/html" } }, comoJson);
  }

  function ocupar(botao) {
    botao.setAttribute("aria-disabled", "true");
    botao.setAttribute("data-ocupado", "");
  }

  function liberar(botao) {
    if (!botao) return;
    botao.removeAttribute("aria-disabled");
    botao.removeAttribute("data-ocupado");
  }

  function andamento(alvo, texto, alterado) {
    alvo.textContent = "";
    var caixa = document.createElement("div");
    caixa.className = "teste-andamento";
    if (alterado) {
      var aviso = document.createElement("p");
      aviso.className = "teste-aviso";
      aviso.appendChild(E.icone("triangle-alert", "icone-sm"));
      aviso.appendChild(document.createTextNode("Há mudanças não salvas neste cartão: o teste usa a configuração salva."));
      caixa.appendChild(aviso);
    }
    var barra = document.createElement("div");
    barra.className = "barra indeterminada";
    barra.setAttribute("role", "progressbar");
    barra.setAttribute("aria-label", "Teste de conexão em andamento");
    barra.appendChild(document.createElement("span"));
    caixa.appendChild(barra);
    var p = document.createElement("p");
    p.appendChild(E.icone("loader-circle", "girando"));
    p.appendChild(document.createTextNode(texto));
    caixa.appendChild(p);
    alvo.appendChild(caixa);
  }

  function falhou(alvo, texto) {
    alvo.textContent = "";
    var caixa = document.createElement("div");
    caixa.className = "aviso aviso-erro resultado-teste";
    caixa.appendChild(E.icone("circle-x", "icone-lg"));
    var corpo = document.createElement("div");
    var p = document.createElement("p");
    p.textContent = texto;
    corpo.appendChild(p);
    caixa.appendChild(corpo);
    alvo.appendChild(caixa);
  }

  // O fragmento vem do próprio servidor, desenhado pelo macro da página, com o texto já escapado.
  function mostrar(alvo, html) {
    alvo.innerHTML = html;
  }

  function acompanhar(alvo, urlEstado, urlResultado, botao) {
    var tentativas = 0;
    var ciclo = function () {
      obter(urlEstado, true).then(function (t) {
        if (t.ativa) {
          window.setTimeout(ciclo, tentativas++ < 20 ? 700 : 2500);
          return null;
        }
        marcarAvisada(t.id);
        return obter(urlResultado, false).then(function (html) {
          mostrar(alvo, html);
          liberar(botao);
        });
      }).catch(function () {
        falhou(alvo, "Sem resposta do servidor sobre o teste. Recarregue a página para ver o resultado.");
        liberar(botao);
      });
    };
    window.setTimeout(ciclo, 400);
  }

  // ---------- formulário alterado e não salvo ----------
  function marcarAlterado(evento) {
    var form = evento.target && evento.target.form;
    if (form && form.hasAttribute("data-config-form")) form.setAttribute("data-alterado", "");
  }
  document.addEventListener("input", marcarAlterado);
  document.addEventListener("change", marcarAlterado);

  // ---------- testar ----------
  document.querySelectorAll("form[data-testar]").forEach(function (form) {
    form.addEventListener("submit", function (evento) {
      var cartao = form.closest(".config-cartao");
      var alvo = cartao && cartao.querySelector("[data-resultado]");
      if (!alvo || !window.fetch) return;
      evento.preventDefault();
      var botao = form.querySelector("button[type=submit]");
      if (botao.getAttribute("aria-disabled") === "true") return;
      ocupar(botao);
      var alterado = !!cartao.querySelector("form[data-config-form][data-alterado]");
      andamento(alvo, "Testando a conexão…", alterado);
      postar(form).then(function (resposta) {
        if (typeof resposta.html === "string") {
          mostrar(alvo, resposta.html);
          liberar(botao);
        } else {
          acompanhar(alvo, resposta.estado, resposta.resultado, botao);
        }
      }).catch(function (e) {
        falhou(alvo, "Não deu para iniciar o teste agora (" + e.message + "). Recarregue a página e tente de novo.");
        liberar(botao);
      });
    });
  });

  // ---------- teste que já rodava quando a página abriu ----------
  document.querySelectorAll("[data-teste-tarefa]").forEach(function (caixa) {
    var alvo = caixa.closest("[data-resultado]");
    if (alvo) acompanhar(alvo, caixa.getAttribute("data-teste-tarefa"), caixa.getAttribute("data-teste-resultado"), null);
  });

  // ---------- remover o segredo salvo ----------
  document.querySelectorAll("[data-remover-segredo]").forEach(function (caixa) {
    var campo = document.getElementById(caixa.getAttribute("data-remover-segredo"));
    if (!campo) return;
    caixa.addEventListener("change", function () {
      campo.disabled = caixa.checked;
      if (caixa.checked) campo.value = "";
    });
  });
})();
