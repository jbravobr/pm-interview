(function () {
  "use strict";

  var raiz = document.querySelector("[data-conversa]");
  if (!raiz) return;

  // ---------- falas: abrem no fim, com a pergunta em aberto inteira à vista ----------
  var rolagem = raiz.querySelector("[data-rolagem]");
  var aberta = document.getElementById("pergunta-aberta");
  var linhaAberta = raiz.querySelector("[data-aberta]");

  function visivel(alvo) {
    var r = alvo.getBoundingClientRect();
    var c = rolagem.getBoundingClientRect();
    return Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top);
  }

  if (rolagem) {
    var seguir = true;
    var descer = function () {
      rolagem.scrollTop = rolagem.scrollHeight;
      // Um diagrama pedido depois da pergunta pode empurrá-la para cima: o topo dela volta à vista.
      if (aberta) {
        var acima = rolagem.getBoundingClientRect().top - aberta.getBoundingClientRect().top;
        if (acima > 0) rolagem.scrollTop -= acima;
      }
    };
    var vigiar = function () {
      if (!aberta || !linhaAberta) return;
      var altura = Math.min(aberta.getBoundingClientRect().height, rolagem.clientHeight);
      linhaAberta.hidden = visivel(aberta) > altura * 0.35;
    };
    var reajustar = function () {
      if (seguir) descer();
      vigiar();
    };
    rolagem.addEventListener("scroll", function () {
      var noFim = rolagem.scrollHeight - rolagem.scrollTop - rolagem.clientHeight < 8;
      seguir = noFim || (aberta !== null && visivel(aberta) >= aberta.getBoundingClientRect().height - 1);
      vigiar();
    }, { passive: true });
    window.addEventListener("resize", reajustar);
    if (window.ResizeObserver) new ResizeObserver(reajustar).observe(rolagem);
    descer();
    vigiar();

    var ver = raiz.querySelector("[data-ver-aberta]");
    if (ver && aberta) {
      ver.addEventListener("click", function (evento) {
        evento.preventDefault();
        aberta.scrollIntoView({ block: "nearest" });
        aberta.focus({ preventScroll: true });
      });
    }
  }

  // ---------- campo de resposta: Ctrl+Enter envia; cresce com o texto até um teto ----------
  var campo = raiz.querySelector("[data-fala-texto]");
  if (campo) {
    campo.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && campo.value.trim()) {
        e.preventDefault();
        campo.form.requestSubmit();
      }
    });
    campo.addEventListener("input", function () {
      campo.style.height = "auto";
      campo.style.height = Math.min(campo.scrollHeight + 2, 160) + "px";
    });
    if (window.location.hash === "#fala") campo.focus();
  }

  // ---------- resposta do entrevistador: a página recarrega quando a conversa muda ----------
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
