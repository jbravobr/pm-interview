// Upload das transcrições. O <input type="file" multiple> continua sendo o controle real: sem JavaScript, o
// formulário envia do mesmo jeito. Com ele, a lista mostra nome, tamanho e formato de cada arquivo, avisa o
// que está fora do formato ou do limite antes do envio, deixa remover um arquivo e aceita arrastar e soltar.
(function () {
  "use strict";

  var form = document.querySelector("form[data-upload]");
  if (!form) return;
  var E = window.Estudio || { icone: function () { return document.createElement("span"); } };
  var entrada = form.querySelector("input[type=file]");
  var zona = form.querySelector("[data-soltar]");
  var dica = zona && zona.querySelector(".soltar-dica");
  var caixa = form.querySelector("[data-arquivos]");
  var resumo = form.querySelector("[data-arquivos-resumo]");
  var lista = form.querySelector("[data-arquivos-lista]");
  var limite = Number(form.getAttribute("data-limite-bytes")) || 0;
  var maximo = Number(form.getAttribute("data-max-arquivos")) || 0;
  var aceitas = (entrada.getAttribute("accept") || "").split(",").map(function (x) {
    return x.trim().toLowerCase();
  }).filter(Boolean);
  var podeMontar = typeof window.DataTransfer === "function";

  function tamanho(bytes) {
    if (bytes < 1024) return bytes + " B";
    var kb = bytes / 1024;
    if (kb < 1024) return kb.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " KB";
    return (kb / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " MB";
  }

  function extensao(nome) {
    var i = nome.lastIndexOf(".");
    return i >= 0 ? nome.slice(i).toLowerCase() : "";
  }

  function problema(arquivo) {
    if (aceitas.length && aceitas.indexOf(extensao(arquivo.name)) < 0) {
      return "formato não aceito; use " + aceitas.join(", ");
    }
    if (limite && arquivo.size > limite) return "passa do limite de " + tamanho(limite);
    if (!arquivo.size) return "arquivo vazio";
    return "";
  }

  function trocar(arquivos) {
    var dt = new DataTransfer();
    arquivos.forEach(function (a) { dt.items.add(a); });
    entrada.files = dt.files;
    desenhar();
  }

  function item(arquivo, indice, todos) {
    var erro = problema(arquivo);
    var li = document.createElement("li");
    if (erro) li.className = "invalido";
    var icone = document.createElement("span");
    icone.className = "arquivo-icone";
    icone.appendChild(E.icone(erro ? "triangle-alert" : "file-text"));
    var nome = document.createElement("span");
    nome.className = "arquivo-nome";
    nome.textContent = arquivo.name;
    var detalhe = document.createElement("span");
    detalhe.className = "arquivo-detalhe";
    detalhe.textContent = tamanho(arquivo.size) + " · " + (erro ? "Problema: " + erro + "." : extensao(arquivo.name).slice(1).toUpperCase());
    li.appendChild(icone);
    li.appendChild(nome);
    li.appendChild(detalhe);
    if (podeMontar) {
      var remover = document.createElement("button");
      remover.type = "button";
      remover.className = "botao fantasma icone-so pequeno arquivo-remover";
      remover.setAttribute("aria-label", "Remover " + arquivo.name + " da lista");
      remover.appendChild(E.icone("x"));
      remover.addEventListener("click", function () {
        trocar(todos.filter(function (_, i) { return i !== indice; }));
        entrada.focus();
      });
      li.appendChild(remover);
    }
    return { li: li, erro: erro };
  }

  function desenhar() {
    var arquivos = Array.prototype.slice.call(entrada.files || []);
    lista.textContent = "";
    caixa.hidden = !arquivos.length;
    var ruins = 0;
    var total = 0;
    arquivos.forEach(function (a, i) {
      var r = item(a, i, arquivos);
      if (r.erro) ruins += 1;
      total += a.size;
      lista.appendChild(r.li);
    });
    var excesso = maximo && arquivos.length > maximo;
    var partes = [];
    if (arquivos.length) {
      partes.push((arquivos.length === 1 ? "1 arquivo escolhido" : arquivos.length + " arquivos escolhidos") + ", " + tamanho(total) + " no total.");
    }
    if (ruins) partes.push(ruins === 1 ? "1 arquivo com problema: troque ou remova antes de enviar." : ruins + " arquivos com problema: troque ou remova antes de enviar.");
    if (excesso) partes.push("O limite é de " + maximo + " arquivos por envio.");
    resumo.textContent = partes.join(" ");
    var bloquear = Boolean(ruins || excesso);
    resumo.classList.toggle("com-problema", bloquear);
    entrada.setCustomValidity(bloquear ? "Há arquivos fora do formato ou do limite. Veja a lista abaixo do campo." : "");
    if (bloquear) entrada.setAttribute("aria-invalid", "true");
    else entrada.removeAttribute("aria-invalid");
  }

  entrada.addEventListener("change", desenhar);

  if (zona && podeMontar) {
    if (dica) dica.hidden = false;
    var dentro = 0;
    zona.addEventListener("dragenter", function (evento) {
      evento.preventDefault();
      dentro += 1;
      zona.setAttribute("data-arrastando", "");
    });
    zona.addEventListener("dragover", function (evento) {
      evento.preventDefault();
      if (evento.dataTransfer) evento.dataTransfer.dropEffect = "copy";
    });
    zona.addEventListener("dragleave", function () {
      dentro = Math.max(0, dentro - 1);
      if (!dentro) zona.removeAttribute("data-arrastando");
    });
    zona.addEventListener("drop", function (evento) {
      evento.preventDefault();
      dentro = 0;
      zona.removeAttribute("data-arrastando");
      var soltos = evento.dataTransfer ? Array.prototype.slice.call(evento.dataTransfer.files) : [];
      if (!soltos.length) return;
      trocar(Array.prototype.slice.call(entrada.files || []).concat(soltos));
      entrada.focus();
    });
    // Arquivo solto fora da zona não abre no navegador nem tira a pessoa da página.
    ["dragover", "drop"].forEach(function (tipo) {
      window.addEventListener(tipo, function (evento) {
        if (!zona.contains(evento.target)) evento.preventDefault();
      });
    });
  }

  if (entrada.files && entrada.files.length) desenhar();
})();
