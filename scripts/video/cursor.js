// Cursor, destaque de clique e "arquivos sendo arrastados", só na gravação do vídeo. O gravar.py injeta este
// script com `context.add_init_script` num contexto com `bypass_csp=True`; a aplicação não serve nem conhece este
// arquivo, e a CSP dela continua intacta fora da gravação.
(() => {
  if (window.__demo) return;
  const CHAVE = "__demo_xy";
  const toque = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  const estilo = `
    #__demo-cursor { position: fixed; left: 0; top: 0; width: 30px; height: 30px; z-index: 2147483647;
      pointer-events: none; transform: translate(-100px, -100px); will-change: transform; }
    #__demo-cursor svg { width: 30px; height: 30px; filter: drop-shadow(0 2px 3px rgba(0,0,0,.45));
      transition: transform 90ms ease-out; transform-origin: 4px 3px; }
    #__demo-cursor.pressionado svg { transform: scale(.82); }
    #__demo-arrasto { position: fixed; left: 0; top: 0; z-index: 2147483646; pointer-events: none;
      display: flex; align-items: center; gap: 8px; padding: 8px 14px 8px 10px; border-radius: 10px;
      background: #ffffff; color: #0f172a; font: 600 15px/1.2 "Segoe UI", system-ui, sans-serif;
      border: 1px solid #94a3b8; box-shadow: 0 10px 24px rgba(15,23,42,.28); opacity: .96;
      transform: translate(-100px, -100px); }
    #__demo-arrasto svg { width: 22px; height: 22px; }
    .__demo-clique { position: fixed; z-index: 2147483646; pointer-events: none; width: 18px; height: 18px;
      margin: -9px 0 0 -9px; border-radius: 50%; border: 3px solid rgba(255, 196, 0, .95);
      background: rgba(255, 196, 0, .35); animation: __demo-onda 650ms ease-out forwards; }
    @keyframes __demo-onda { from { transform: scale(.6); opacity: 1; } to { transform: scale(3.6); opacity: 0; } }
    html.__demo-oculto #__demo-cursor, html.__demo-oculto .__demo-clique, html.__demo-oculto #__demo-arrasto
      { display: none !important; }
    html.__demo-sem-avisos #toasts { visibility: hidden !important; }
  `;
  const seta = `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M4 2.5 L4 19.5 L8.6 15.3 L11.6 22 L14.6 20.7 L11.7 14.1 L18 14.1 Z"
    fill="#ffffff" stroke="#111111" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  const arquivo = `<svg viewBox="0 0 24 24" fill="none" stroke="#1d4ed8" stroke-width="2" stroke-linecap="round"
    stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
    <path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/></svg>`;
  let cursor = null;
  let arrasto = null;
  let xy = null;
  try { xy = JSON.parse(sessionStorage.getItem(CHAVE) || "null"); } catch (e) { xy = null; }

  function posicionar(x, y) {
    xy = [x, y];
    if (cursor) cursor.style.transform = `translate(${x - 4}px, ${y - 3}px)`;
    if (arrasto) arrasto.style.transform = `translate(${x + 18}px, ${y + 14}px)`;
    try { sessionStorage.setItem(CHAVE, JSON.stringify(xy)); } catch (e) { /* sem armazenamento */ }
  }

  function onda(x, y) {
    if (!document.body) return;
    const o = document.createElement("div");
    o.className = "__demo-clique";
    o.style.left = x + "px";
    o.style.top = y + "px";
    document.body.appendChild(o);
    setTimeout(() => o.remove(), 700);
  }

  function montar() {
    if (cursor || !document.body) return;
    const s = document.createElement("style");
    s.textContent = estilo;
    document.head.appendChild(s);
    cursor = document.createElement("div");
    cursor.id = "__demo-cursor";
    cursor.innerHTML = seta;
    if (toque) cursor.style.display = "none";
    document.body.appendChild(cursor);
    if (xy) posicionar(xy[0], xy[1]);
  }

  function arrastando(rotulo) {
    if (arrasto) { arrasto.remove(); arrasto = null; }
    if (!rotulo) return;
    arrasto = document.createElement("div");
    arrasto.id = "__demo-arrasto";
    arrasto.innerHTML = arquivo;
    arrasto.appendChild(document.createTextNode(rotulo));
    document.body.appendChild(arrasto);
    if (xy) posicionar(xy[0], xy[1]);
  }

  window.addEventListener("mousemove", (e) => posicionar(e.clientX, e.clientY), true);
  window.addEventListener("pointerdown", (e) => {
    if (cursor) cursor.classList.add("pressionado");
    onda(e.clientX, e.clientY);
  }, true);
  window.addEventListener("pointerup", () => cursor && cursor.classList.remove("pressionado"), true);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", montar);
  else montar();
  window.__demo = {
    posicionar,
    onda,
    arrastando,
    ocultar: (sim, avisos) => {
      document.documentElement.classList.toggle("__demo-oculto", sim);
      document.documentElement.classList.toggle("__demo-sem-avisos", sim && !avisos);
    },
  };
})();
