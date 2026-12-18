// Cabine: tema, menu Exibir, gaveta e avisos, compartilhados pelas telas do protótipo.
// Carregado no <head>: aplica o tema antes de pintar a página.
(() => {
  let tema;
  try { tema = localStorage.getItem('estudio.tema'); } catch (e) {}
  document.documentElement.dataset.tema = tema || (matchMedia('(prefers-color-scheme: light)').matches ? 'claro' : 'escuro');
})();

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const hora = () => new Date().toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
const guardar = (chave, valor) => { try { localStorage.setItem(chave, valor); } catch (e) {} };

function toast(texto) {
  const p = document.createElement('p');
  p.className = 'toast';
  p.textContent = texto;
  $('#toasts').append(p);
  setTimeout(() => p.remove(), 6000);
}

document.addEventListener('DOMContentLoaded', () => {
  const raiz = document.documentElement, gaveta = $('[data-gaveta]'), exibir = $('[data-exibir]'), painel = $('#exibir-painel');

  function abrirGaveta(abrir) {
    gaveta.setAttribute('aria-expanded', String(abrir));
    document.body.classList.toggle('gaveta-aberta', abrir);
    if (abrir) $('#trilho a').focus();
  }
  function abrirExibir(abrir) {
    exibir.setAttribute('aria-expanded', String(abrir));
    painel.hidden = !abrir;
    if (abrir) $('input:checked', painel).focus();
  }

  gaveta.addEventListener('click', () => abrirGaveta(gaveta.getAttribute('aria-expanded') !== 'true'));
  exibir.addEventListener('click', () => abrirExibir(painel.hidden));
  document.addEventListener('click', e => { if (!painel.hidden && !e.target.closest('.exibir')) abrirExibir(false); });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (!painel.hidden) { abrirExibir(false); exibir.focus(); }
    else if (document.body.classList.contains('gaveta-aberta')) { abrirGaveta(false); gaveta.focus(); }
  });

  $$('input[name=tema]').forEach(i => {
    i.checked = i.value === raiz.dataset.tema;
    i.addEventListener('change', () => { raiz.dataset.tema = i.value; guardar('estudio.tema', i.value); });
  });
  $$('[data-layout]').forEach(a => a.addEventListener('click', () => guardar('estudio.layout', a.dataset.layout)));
});
