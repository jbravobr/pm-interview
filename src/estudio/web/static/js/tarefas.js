// Tarefas em segundo plano. Duas peças, sem script inline:
// 1. [data-tarefa]: a página de uma tarefa consulta o estado em JSON e atualiza barra, etapas e resultado.
// 2. [data-tarefas-ativas]: no topo de toda página, um selo com as tarefas da pessoa em andamento e uma
//    notificação quando uma delas termina, mesmo depois de recarregar ou trocar de página.
(function () {
  "use strict";

  var E = window.Estudio || { toast: function () {}, icone: function () { return document.createElement("span"); } };
  var VISTAS = "estudio-tarefas-avisadas";
  var ICONES = { pendente: "circle-dashed", rodando: "loader-circle", feita: "circle-check", falhou: "circle-x", pulada: "circle-dot" };
  var ESTADOS = { pendente: "A fazer", rodando: "Em andamento", feita: "Feita", falhou: "Falhou", pulada: "Não foi preciso" };
  var SELOS = {
    na_fila: ["selo-na_fila", "hourglass"], rodando: ["selo-rodando", "loader-circle"], concluida: ["selo-concluida", "circle-check"],
    falhou: ["selo-falhou", "circle-x"], cancelada: ["selo-cancelada", "circle-stop"],
  };

  function lerAvisadas() {
    try { return JSON.parse(window.sessionStorage.getItem(VISTAS) || "[]"); } catch (e) { return []; }
  }
  function marcarAvisada(id) {
    try {
      var lista = lerAvisadas().filter(function (x) { return x !== id; }).concat([id]).slice(-50);
      window.sessionStorage.setItem(VISTAS, JSON.stringify(lista));
    } catch (e) { /* sem armazenamento: a notificação pode repetir, nada mais */ }
  }

  // Outras telas que mostram o resultado de uma tarefa no lugar (ex.: teste de conexão) evitam o aviso duplicado.
  if (window.Estudio) window.Estudio.marcarTarefaAvisada = marcarAvisada;

  function buscar(url) {
    return fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  // `outras` conta as que terminaram antes desta e não ganham aviso próprio.
  function avisarFim(t, outras) {
    if (lerAvisadas().indexOf(t.id) >= 0) return;
    marcarAvisada(t.id);
    var mais = outras ? " Mais " + outras + (outras === 1 ? " tarefa terminou." : " tarefas terminaram.") : "";
    if (t.estado === "concluida") {
      E.toast({ tipo: t.resultado && t.resultado.ok === false ? "alerta" : "sucesso", titulo: t.titulo + ": concluída", texto: (t.mensagem || "") + mais, link: t.link || t.url, rotuloLink: "Ver o resultado" });
    } else if (t.estado === "falhou") {
      E.toast({ tipo: "erro", titulo: t.titulo + ": falhou", texto: t.falha ? t.falha.titulo + ". " + t.falha.detalhe + mais : mais, link: t.url, rotuloLink: "Detalhes" });
    } else if (t.estado === "cancelada") {
      E.toast({ tipo: "alerta", titulo: t.titulo + ": cancelada", texto: "Nada foi gravado no repositório." + mais });
    }
  }

  function duracao(s) {
    var m = Math.floor(s / 60);
    return m + " min " + (s % 60) + " s";
  }

  // ---------- página da tarefa ----------
  var painel = document.querySelector("[data-tarefa]");
  if (painel) {
    var url = painel.getAttribute("data-tarefa");
    var barra = painel.querySelector("[data-tarefa-barra]");
    var lista = painel.querySelector("[data-tarefa-etapas]");
    var atual = painel.querySelector("[data-tarefa-atual]");
    var decorrido = painel.querySelector("[data-tarefa-decorrido]");
    var resultado = painel.querySelector("[data-tarefa-resultado]");
    var selo = document.querySelector("[data-tarefa-selo]");
    var dica = painel.querySelector("[data-tarefa-dica]");
    var cancelar = painel.querySelector("[data-tarefa-cancelar]");
    var inicio = Date.now();
    var segundos = 0;
    var relogio = null;

    var desenharEtapas = function (etapas) {
      lista.textContent = "";
      etapas.forEach(function (e) {
        var li = document.createElement("li");
        li.className = "tarefa-etapa etapa-" + e.estado;
        li.appendChild(E.icone(ICONES[e.estado] || "circle-dot", e.estado === "rodando" ? "girando" : ""));
        var texto = document.createElement("span");
        texto.textContent = e.rotulo;
        if (e.chamadas > 1) {
          var n = document.createElement("span");
          n.className = "nota";
          n.textContent = " · " + e.chamadas + " chamadas";
          texto.appendChild(n);
        }
        li.appendChild(texto);
        var sr = document.createElement("span");
        sr.className = "sr";
        sr.textContent = ": " + (ESTADOS[e.estado] || e.estado);
        li.appendChild(sr);
        lista.appendChild(li);
      });
    };

    var desenharSelo = function (t) {
      if (!selo) return;
      var par = SELOS[t.estado] || ["", "circle-dot"];
      var span = document.createElement("span");
      span.className = "selo " + par[0];
      span.appendChild(E.icone(par[1]));
      span.appendChild(document.createTextNode(t.estado_rotulo));
      selo.textContent = "";
      selo.appendChild(span);
    };

    var desenharResultado = function (t) {
      resultado.textContent = "";
      var tipo = { concluida: "sucesso", falhou: "erro", cancelada: "alerta" }[t.estado];
      if (t.estado === "concluida" && t.resultado && t.resultado.ok === false) tipo = "alerta";
      if (!tipo) return;
      var caixa = document.createElement("div");
      caixa.className = "aviso aviso-" + tipo;
      caixa.appendChild(E.icone({ sucesso: "circle-check", erro: "circle-x", alerta: t.estado === "cancelada" ? "circle-stop" : "triangle-alert" }[tipo]));
      var corpo = document.createElement("div");
      var p = document.createElement("p");
      if (t.estado === "concluida") p.textContent = t.mensagem || "Tarefa concluída.";
      else if (t.estado === "falhou") p.textContent = (t.falha ? t.falha.titulo + ". " + t.falha.detalhe : "A tarefa falhou.");
      else p.textContent = "Tarefa cancelada. Nada foi gravado no repositório do projeto; as chamadas ao modelo feitas até o cancelamento ficam no custo.";
      corpo.appendChild(p);
      if (t.estado === "concluida" && t.link) {
        var a = document.createElement("a");
        a.className = "botao";
        a.href = t.link;
        a.appendChild(E.icone("arrow-right"));
        a.appendChild(document.createTextNode("Ver o resultado"));
        corpo.appendChild(a);
      }
      caixa.appendChild(corpo);
      resultado.appendChild(caixa);
      var foco = resultado.querySelector("a");
      if (foco) foco.focus();
    };

    var aplicar = function (t) {
      var pct = Math.round(t.fracao * 1000) / 10;
      barra.setAttribute("aria-valuenow", String(Math.round(pct)));
      barra.querySelector("span").style.setProperty("--fracao", pct + "%");
      barra.classList.toggle("sucesso", t.estado === "concluida");
      barra.classList.toggle("erro", t.estado === "falhou");
      desenharEtapas(t.etapas);
      desenharSelo(t);
      segundos = t.decorrido_s;
      inicio = Date.now();
      if (decorrido) decorrido.textContent = duracao(segundos);
      if (atual) {
        atual.textContent = t.etapa_atual ? "Agora: " + t.etapa_atual
          : t.estado === "na_fila" ? "Na fila: começa assim que um trabalhador ficar livre." : "";
      }
      if (cancelar && (!t.cancelavel || t.cancelamento_pedido)) {
        var b = cancelar.querySelector("button");
        if (t.cancelamento_pedido && b) { b.disabled = true; b.lastChild.textContent = "Cancelamento pedido"; }
        if (!t.ativa) cancelar.hidden = true;
      }
      if (!t.ativa) {
        if (relogio) window.clearInterval(relogio);
        if (dica) dica.hidden = true;
        desenharResultado(t);
        avisarFim(t);
        return false;
      }
      return true;
    };

    if (painel.getAttribute("data-estado") === "na_fila" || painel.getAttribute("data-estado") === "rodando") {
      relogio = window.setInterval(function () {
        if (decorrido && painel.getAttribute("data-estado") === "rodando") {
          decorrido.textContent = duracao(segundos + Math.floor((Date.now() - inicio) / 1000));
        }
      }, 1000);
      var tentativas = 0;
      var ciclo = function () {
        buscar(url).then(function (t) {
          painel.setAttribute("data-estado", t.estado);
          if (aplicar(t)) window.setTimeout(ciclo, tentativas++ < 40 ? 1500 : 4000);
        }).catch(function () {
          if (atual) atual.textContent = "Sem resposta do servidor. Tentando de novo…";
          window.setTimeout(ciclo, 5000);
        });
      };
      window.setTimeout(ciclo, 600);
    } else {
      marcarAvisada(painel.getAttribute("data-tarefa").split("/")[2].split("?")[0]);
    }
  }

  // ---------- selo no topo e aviso de término ----------
  var topo = document.querySelector("[data-tarefas-ativas]");
  if (!topo) return;
  var conhecidas = {};
  var aqui = painel ? painel.getAttribute("data-tarefa").split("/")[2].split("?")[0] : null;

  function desenharTopo(ativas) {
    topo.textContent = "";
    topo.hidden = !ativas.length;
    if (!ativas.length) return;
    var a = document.createElement("a");
    a.href = ativas[0].url;
    a.appendChild(E.icone("loader-circle", "girando"));
    a.appendChild(document.createTextNode(
      ativas.length === 1 ? ativas[0].titulo + " · " + Math.round(ativas[0].fracao * 100) + "%" : ativas.length + " tarefas em andamento"));
    a.setAttribute("aria-label", ativas.length === 1
      ? "Tarefa em andamento: " + ativas[0].titulo + ", " + Math.round(ativas[0].fracao * 100) + "% concluído"
      : ativas.length + " tarefas em andamento");
    topo.appendChild(a);
  }

  function consultar() {
    buscar(topo.getAttribute("data-tarefas-ativas")).then(function (dados) {
      var ativas = dados.tarefas.filter(function (t) { return t.ativa; });
      dados.tarefas.forEach(function (t) {
        if (!t.ativa && conhecidas[t.id] && t.id !== aqui) avisarFim(t);
        if (!t.ativa && !conhecidas[t.id]) marcarAvisada(t.id);
        conhecidas[t.id] = t.ativa;
      });
      desenharTopo(ativas.filter(function (t) { return t.id !== aqui; }));
      if (ativas.length) window.setTimeout(consultar, 4000);
    }).catch(function () { /* o selo some; a página continua funcionando */ });
  }

  // Na primeira consulta, as terminadas antes desta página e ainda não avisadas também notificam, num aviso só:
  // um por tarefa cobriria a tela de quem volta a uma aba parada ou abre o Estúdio noutro aparelho.
  buscar(topo.getAttribute("data-tarefas-ativas")).then(function (dados) {
    var avisadas = lerAvisadas();
    dados.tarefas.forEach(function (t) { conhecidas[t.id] = t.ativa; });
    var novas = dados.tarefas.filter(function (t) { return !t.ativa && t.id !== aqui && avisadas.indexOf(t.id) < 0; });
    if (novas.length) {
      novas.slice(1).forEach(function (t) { marcarAvisada(t.id); });
      avisarFim(novas[0], novas.length - 1);
    }
    var ativas = dados.tarefas.filter(function (t) { return t.ativa && t.id !== aqui; });
    desenharTopo(ativas);
    if (dados.tarefas.some(function (t) { return t.ativa; })) window.setTimeout(consultar, 4000);
  }).catch(function () {});
})();
