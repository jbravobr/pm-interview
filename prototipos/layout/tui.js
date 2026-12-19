// Comum às telas do protótipo TUI: menu Exibir, aviso na barra de status, F-keys e dica de foco.
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const msg = $('.status .msg'), dica = $('#dica'), dicaPadrao = dica.textContent;

function avisar(texto) {
  msg.textContent = texto;
  clearTimeout(avisar.t);
  avisar.t = setTimeout(() => msg.textContent = '', 6000);
}

// acoes: {F1: fn, ...}; dicaDe(elemento) devolve a dica da barra de status ou nada.
function ligarTeclas(acoes, dicaDe = () => '') {
  document.addEventListener('keydown', e => {
    const menu = $('.menu[open]');
    if (e.key === 'Escape' && menu) { menu.open = false; menu.querySelector('summary').focus(); return; }
    const acao = acoes[e.key];
    if (!acao || $('dialog[open]')) return;
    e.preventDefault();
    acao(e.shiftKey);
  });
  $$('[data-f]').forEach(b => b.addEventListener('click', () => acoes[b.dataset.f]()));
  document.addEventListener('focusin', e => {
    dica.textContent = e.target.dataset.dica || dicaDe(e.target) || dicaPadrao;
  });
}

// A escolha do layout fica guardada; nenhuma tela redireciona sozinha por causa dela.
$$('[data-layout]').forEach(a => a.addEventListener('click', () => {
  try { localStorage.setItem('estudio.layout', a.dataset.layout); } catch { /* file:// sem armazenamento */ }
}));
document.addEventListener('click', e => $$('.menu[open]').forEach(m => { if (!m.contains(e.target)) m.open = false; }));
