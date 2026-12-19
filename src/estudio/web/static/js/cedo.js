// Roda no <head>, antes da pintura: marca que há JavaScript, para o CSS esconder o que o script vai substituir
// (avisos do servidor viram notificações) sem piscar, e aplica o layout e o tema escolhidos no menu Exibir.
// A escolha fica só neste navegador; sem ela, o layout é a cabine e o tema segue o do sistema.
(function () {
  var raiz = document.documentElement;
  var layout = null;
  var tema = null;
  raiz.classList.add("js");
  try {
    layout = window.localStorage.getItem("estudio.layout");
    tema = window.localStorage.getItem("estudio.tema");
  } catch (e) {}
  if (layout !== "tui") layout = "cabine";
  if (tema !== "claro" && tema !== "escuro") {
    tema = window.matchMedia("(prefers-color-scheme: light)").matches ? "claro" : "escuro";
  }
  raiz.setAttribute("data-layout", layout);
  raiz.setAttribute("data-tema", tema);
})();
