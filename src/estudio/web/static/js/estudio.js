// Comportamentos comuns das páginas. Sem script inline: tudo se liga por atributos data-*.
// Sem JavaScript, cada página continua funcionando: os avisos aparecem no topo, os formulários enviam e
// os diálogos de confirmação não aparecem.
(function () {
  "use strict";

  var SPRITE = "/static/vendor/lucide/icones.svg";
  var SVG = "http://www.w3.org/2000/svg";
  var ICONES_TOAST = { sucesso: "circle-check", alerta: "triangle-alert", erro: "circle-x", info: "info" };

  function icone(nome, classe) {
    var svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", "icone" + (classe ? " " + classe : ""));
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var uso = document.createElementNS(SVG, "use");
    uso.setAttribute("href", SPRITE + "#i-" + nome);
    svg.appendChild(uso);
    return svg;
  }

  // ---------- notificações ----------
  var regiao = document.getElementById("toasts");

  function fechar(toast) {
    if (!toast.isConnected) return;
    toast.setAttribute("data-saindo", "");
    window.setTimeout(function () { toast.remove(); }, 200);
  }

  // opcoes: { tipo: sucesso|alerta|erro|info, titulo, texto, link, rotuloLink, fixo }
  function toast(opcoes) {
    if (!regiao) return null;
    var tipo = opcoes.tipo || "info";
    var elemento = document.createElement("div");
    elemento.className = "toast " + tipo;
    elemento.setAttribute("role", tipo === "erro" ? "alert" : "status");
    elemento.appendChild(icone(ICONES_TOAST[tipo] || "info"));
    var corpo = document.createElement("div");
    corpo.className = "toast-texto";
    if (opcoes.titulo) {
      var titulo = document.createElement("strong");
      titulo.textContent = opcoes.titulo;
      corpo.appendChild(titulo);
    }
    if (opcoes.texto) corpo.appendChild(document.createTextNode(opcoes.texto));
    if (opcoes.link) {
      corpo.appendChild(document.createTextNode(" "));
      var link = document.createElement("a");
      link.href = opcoes.link;
      link.textContent = opcoes.rotuloLink || "Abrir";
      corpo.appendChild(link);
    }
    elemento.appendChild(corpo);
    var botao = document.createElement("button");
    botao.type = "button";
    botao.className = "toast-fechar";
    botao.setAttribute("aria-label", "Fechar a notificação");
    botao.appendChild(icone("x"));
    botao.addEventListener("click", function () { fechar(elemento); });
    elemento.appendChild(botao);
    regiao.appendChild(elemento);
    // Erro e notificação com link ficam até a pessoa fechar; o resto some sozinho.
    if (!opcoes.fixo && tipo !== "erro" && !opcoes.link) {
      var tempo = window.setTimeout(function () { fechar(elemento); }, 7000);
      elemento.addEventListener("mouseenter", function () { window.clearTimeout(tempo); });
      elemento.addEventListener("focusin", function () { window.clearTimeout(tempo); });
    }
    return elemento;
  }

  window.Estudio = { toast: toast, icone: icone };

  document.querySelectorAll("[data-avisos] [data-tipo]").forEach(function (aviso) {
    toast({ tipo: aviso.getAttribute("data-tipo"), texto: aviso.textContent.trim() });
  });

  // ---------- gaveta de navegação (tela estreita) ----------
  var app = document.querySelector("[data-app]");
  var botaoGaveta = document.querySelector("[data-gaveta]");
  var trilho = document.getElementById("trilho");

  function gaveta(aberta) {
    if (!app || !botaoGaveta) return;
    app.setAttribute("data-gaveta", aberta ? "aberta" : "fechada");
    botaoGaveta.setAttribute("aria-expanded", aberta ? "true" : "false");
    if (aberta) {
      var primeiro = trilho && trilho.querySelector("a[aria-current], a");
      if (primeiro) primeiro.focus();
    } else {
      botaoGaveta.focus();
    }
  }

  if (botaoGaveta) {
    botaoGaveta.addEventListener("click", function () {
      gaveta(app.getAttribute("data-gaveta") !== "aberta");
    });
    document.querySelectorAll("[data-fechar-gaveta]").forEach(function (cortina) {
      cortina.addEventListener("click", function () { gaveta(false); });
    });
    document.addEventListener("keydown", function (evento) {
      if (evento.key === "Escape" && app.getAttribute("data-gaveta") === "aberta") gaveta(false);
    });
  }

  // ---------- menu Exibir: layout e tema, aplicados na hora e guardados neste navegador (cedo.js os lê) ----------
  var exibir = document.querySelector("[data-exibir-menu]");
  if (exibir) {
    var botaoExibir = exibir.querySelector("[data-exibir]");
    var painelExibir = document.getElementById(botaoExibir.getAttribute("aria-controls"));
    var raiz = document.documentElement;

    var abrirExibir = function (aberto) {
      botaoExibir.setAttribute("aria-expanded", aberto ? "true" : "false");
      painelExibir.hidden = !aberto;
      if (aberto) painelExibir.querySelector("input:checked").focus();
    };

    exibir.hidden = false;
    botaoExibir.addEventListener("click", function () { abrirExibir(painelExibir.hidden); });
    document.addEventListener("click", function (evento) {
      if (!painelExibir.hidden && !exibir.contains(evento.target)) abrirExibir(false);
    });
    document.addEventListener("keydown", function (evento) {
      if (evento.key !== "Escape" || painelExibir.hidden) return;
      abrirExibir(false);
      botaoExibir.focus();
    });
    painelExibir.querySelectorAll("[data-exibir-atributo]").forEach(function (opcao) {
      var atributo = opcao.getAttribute("data-exibir-atributo");
      opcao.checked = raiz.getAttribute("data-" + atributo) === opcao.value;
      opcao.addEventListener("change", function () {
        raiz.setAttribute("data-" + atributo, opcao.value);
        try { window.localStorage.setItem("estudio." + atributo, opcao.value); } catch (e) {}
      });
    });
  }

  // ---------- diálogo de confirmação ----------
  var dialogo = document.getElementById("dialogo-confirmar");

  document.querySelectorAll("[data-confirmar]").forEach(function (botao) {
    botao.addEventListener("click", function (evento) {
      if (botao.hasAttribute("data-confirmado")) {
        botao.removeAttribute("data-confirmado");
        return;
      }
      evento.preventDefault();
      var mensagem = botao.getAttribute("data-confirmar");
      if (!dialogo || typeof dialogo.showModal !== "function") {
        if (window.confirm(mensagem)) enviar(botao);
        return;
      }
      dialogo.querySelector("#dialogo-titulo").textContent = botao.getAttribute("data-confirmar-titulo") || "Confirmar a ação";
      dialogo.querySelector("#dialogo-texto").textContent = mensagem;
      var confirmar = dialogo.querySelector("[data-dialogo-confirmar]");
      confirmar.textContent = botao.getAttribute("data-confirmar-acao") || "Confirmar";
      confirmar.classList.toggle("perigo", botao.hasAttribute("data-perigo"));
      dialogo.returnValue = "";
      dialogo.showModal();
      dialogo.querySelector("button[value=cancelar]").focus();
      dialogo.addEventListener("close", function aoFechar() {
        dialogo.removeEventListener("close", aoFechar);
        if (dialogo.returnValue === "confirmar") enviar(botao);
        else botao.focus();
      });
    });
  });

  function enviar(botao) {
    var form = botao.form;
    if (!form) {
      if (botao.href) window.location.href = botao.href;
      return;
    }
    botao.setAttribute("data-confirmado", "");
    if (typeof form.requestSubmit === "function") form.requestSubmit(botao);
    else botao.click();
  }

  // ---------- envio: um clique só, com indicador de progresso ----------
  document.querySelectorAll("form[method=post]").forEach(function (form) {
    if (form.hasAttribute("data-sem-ocupado")) return;
    form.addEventListener("submit", function (evento) {
      if (evento.defaultPrevented) return;
      var botao = evento.submitter;
      if (!botao || botao.hasAttribute("data-ocupado")) return;
      window.setTimeout(function () {
        botao.setAttribute("data-ocupado", "");
        botao.setAttribute("aria-disabled", "true");
      }, 0);
    });
  });
  // Voltar pelo histórico não deixa botão preso no estado "ocupado".
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("[data-ocupado]").forEach(function (b) {
      b.removeAttribute("data-ocupado");
      b.removeAttribute("aria-disabled");
    });
  });

  // ---------- copiar o link estável de um artefato ----------
  document.querySelectorAll("[data-copiar]").forEach(function (botao) {
    botao.hidden = false;
    botao.addEventListener("click", function () {
      var url = new URL(botao.getAttribute("data-copiar") || window.location.href, window.location.href).href;
      var feito = function () { toast({ tipo: "sucesso", texto: "Link copiado: " + url }); };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(url).then(feito, function () { window.prompt("Copie o link:", url); });
      } else {
        window.prompt("Copie o link:", url);
      }
    });
  });

  // ---------- voltar ----------
  document.querySelectorAll("[data-voltar]").forEach(function (botao) {
    if (window.history.length < 2) return;
    botao.hidden = false;
    botao.addEventListener("click", function () { window.history.back(); });
  });

  // ---------- âncora dentro de <details>: abre e rola até o alvo (#TRN-0001-12) ----------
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

  // ---------- questionamento: escrever no texto livre marca "Outra resposta" ----------
  document.querySelectorAll("textarea[data-escolha]").forEach(function (campo) {
    campo.addEventListener("input", function () {
      var opcao = document.getElementById(campo.getAttribute("data-escolha"));
      if (opcao && campo.value.trim()) opcao.checked = true;
    });
  });
})();
