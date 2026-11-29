// Medição da leitura limpa de um diagrama já desenhado no visor, em tamanho natural. Devolve, por SVG:
// - linha_sobre_texto: traço visível sem preenchimento (line/path/polyline: linha de vida, mensagem, aresta,
//   transição) amostrado a cada ~0,5 px de tela; em cada ponto dentro da caixa de um texto, a pilha de
//   `elementsFromPoint` precisa ter um elemento opaco (fill ou background sólido) acima do traço;
// - texto_x_texto: pares de textos cujas caixas se cruzam (folga de 1 px);
// - fundo_cobre_texto: fundo inserido pelo diagrama.js que cobre outro texto pintado antes dele;
// - texto_na_borda: texto dentro de uma figura cheia (caixa, nota, rótulo do alt) com menos de 1 px de folga
//   até a borda; folga negativa é texto que sai da caixa (cortado ou vazando);
// - texto_sobre_figura: texto cuja caixa cruza uma figura cheia que não contém o centro dele;
// - texto_cortado: texto que passa da área do SVG ou do seu foreignObject, onde o navegador o recorta;
// - aresta_sob_rotulo_alheio: aresta (data-edge) que passa sob o rótulo de outra aresta, mesmo coberta pelo
//   fundo: a linha some sob um rótulo que não é o dela e parece pertencer a ele.
// Os pontos de tela só têm hit-test dentro da janela: quem chama garante que o SVG inteiro está à vista.
(svg) => {
  const caixa = b => ({x: b.left, y: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height});
  const visivel = el => {
    for (let a = el; a && a !== svg.parentElement; a = a.parentElement) {
      const c = getComputedStyle(a);
      if (c.display === 'none' || c.visibility === 'hidden' || parseFloat(c.opacity) === 0) return false;
    }
    return true;
  };
  const semCor = v => !v || v === 'none' || v === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(v);
  const alfa = v => { const m = /rgba\([^)]*,\s*([\d.]+)\)$/.exec(v); return m ? parseFloat(m[1]) : 1; };
  const opacidadeTotal = el => {
    let o = 1;
    for (let a = el; a && a !== svg.parentElement; a = a.parentElement) o *= parseFloat(getComputedStyle(a).opacity);
    return o;
  };
  // Traço sem preenchimento: linha de vida, mensagem, aresta, transição. Contorno de figura cheia fica de fora.
  const tracos = [...svg.querySelectorAll('line, path, polyline')].filter(el => {
    const c = getComputedStyle(el);
    if (semCor(c.stroke) || parseFloat(c.strokeOpacity) === 0 || parseFloat(c.strokeWidth) === 0) return false;
    if (el.closest('marker, defs')) return false;
    if (el.tagName !== 'line' && !semCor(c.fill) && parseFloat(c.fillOpacity) > 0) return false;
    return visivel(el);
  });
  const opaco = el => {
    if (el instanceof SVGElement) {
      if (['text', 'tspan', 'svg', 'g', 'foreignObject'].includes(el.tagName)) return false;
      const c = getComputedStyle(el);
      return !semCor(c.fill) && alfa(c.fill) === 1 && parseFloat(c.fillOpacity) === 1 && opacidadeTotal(el) === 1;
    }
    const c = getComputedStyle(el);
    return alfa(c.backgroundColor) === 1 && !semCor(c.backgroundColor) && opacidadeTotal(el) === 1;
  };
  const nome = el => el.tagName + (el.getAttribute('class') ? '.' + el.getAttribute('class').trim().split(/\s+/).join('.') : '');
  // Caixas visíveis dos textos, linha a linha: no SVG, cada tspan folha (o bpmn-js põe uma linha por tspan, e a
  // caixa do text inteiro cobriria o canto vazio ao lado de uma linha curta); no foreignObject, cada linha HTML.
  const textos = [];
  // O número do autonumber é texto branco sobre o círculo do marker da mensagem; o marker não entra no hit-test.
  for (const t of svg.querySelectorAll('text:not(.sequenceNumber)')) {
    if (!t.textContent.trim() || !visivel(t)) continue;
    const folhas = [...t.querySelectorAll('tspan')].filter(s => !s.querySelector('tspan') && s.textContent.trim());
    for (const parte of folhas.length ? folhas : [t]) {
      const b = parte.getBoundingClientRect();
      if (b.width > 0) textos.push({el: t, t: t.textContent.trim().slice(0, 50), c: caixa(b), recorte: null});
    }
  }
  for (const f of svg.querySelectorAll('foreignObject')) {
    if (!f.textContent.trim() || !visivel(f)) continue;
    // só os nós de texto: a caixa do foreignObject inteiro traria também a área vazia dos div
    const andar = document.createTreeWalker(f, NodeFilter.SHOW_TEXT);
    for (let n = andar.nextNode(); n; n = andar.nextNode()) {
      if (!n.textContent.trim()) continue;
      const r = document.createRange(); r.selectNodeContents(n);
      for (const b of r.getClientRects()) if (b.width > 0) textos.push({el: f, t: f.textContent.trim().slice(0, 50), c: caixa(b), recorte: caixa(f.getBoundingClientRect())});
    }
  }
  const origem = svg.getBoundingClientRect();
  const onde = c => ' (x=' + Math.round(c.x - origem.left) + ', y=' + Math.round(c.y - origem.top) + ')';
  const dentro = (c, x, y) => x > c.x + 0.5 && x < c.r - 0.5 && y > c.y + 0.5 && y < c.b - 0.5;
  const cruzamentos = new Map();
  const alheios = new Map();
  const aresta = el => el.getAttribute('data-edge') === 'true' ? el.getAttribute('data-id') : null;
  const donoDoRotulo = el => { const g = el.closest('[data-id]'); return g ? g.getAttribute('data-id') : null; };
  for (const el of tracos) {
    const total = el.getTotalLength();
    const m = el.getScreenCTM();
    const passo = 0.5 / Math.max(Math.abs(m.a), Math.abs(m.d), 0.01);
    for (let s = 0; s <= total; s += passo) {
      const q = el.getPointAtLength(s);
      const p = new DOMPoint(q.x, q.y).matrixTransform(m);
      for (const tx of textos) {
        if (!dentro(tx.c, p.x, p.y)) continue;
        const chave = tx.t + ' | ' + nome(el);
        const pilha = document.elementsFromPoint(p.x, p.y);
        const i = pilha.indexOf(el);
        // sem hit (pointer-events: none): vale a ordem de pintura do documento
        const coberto = i >= 0 ? pilha.slice(0, i).some(opaco)
          : pilha.some(e => opaco(e) && !e.contains(el) && (el.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING));
        const reg = cruzamentos.get(chave) || {texto: tx.t, traco: nome(el), pontos: 0, expostos: 0, x: Math.round(p.x - origem.left), y: Math.round(p.y - origem.top)};
        reg.pontos++; if (!coberto) reg.expostos++;
        cruzamentos.set(chave, reg);
        const id = aresta(el), dono = donoDoRotulo(tx.el);
        if (id && dono && id !== dono) alheios.set(chave, "aresta " + id + " passa sob '" + tx.t + "' (de " + dono + ')' + onde(tx.c));
      }
    }
  }
  const todos = [...cruzamentos.values()];
  const cruza = (a, b, folga) => a.x < b.r - folga && b.x < a.r - folga && a.y < b.b - folga && b.y < a.b - folga;
  const pares = [];
  for (let i = 0; i < textos.length; i++)
    for (let j = i + 1; j < textos.length; j++)
      if (textos[i].el !== textos[j].el && !textos[i].el.contains(textos[j].el) && !textos[j].el.contains(textos[i].el) && cruza(textos[i].c, textos[j].c, 1))
        pares.push("'" + textos[i].t + "' × '" + textos[j].t + "'" + onde(textos[i].c));
  const fundos = [...svg.querySelectorAll('.fundo-rotulo')];
  const ordem = [...svg.querySelectorAll('*')];
  const cobre = [];
  for (const f of fundos) {
    const cf = caixa(f.getBoundingClientRect());
    const dono = (f.nextElementSibling ? f.nextElementSibling.textContent.trim() : '').slice(0, 50);
    for (const tx of textos)
      if (ordem.indexOf(tx.el) < ordem.indexOf(f) && cruza(cf, tx.c, 0.5)) cobre.push("'" + dono + "' cobre '" + tx.t + "'" + onde(tx.c));
  }
  // Texto dentro de uma figura cheia (caixa de tarefa, ator, nota, rótulo do alt) precisa de 1 px de folga até a borda.
  // Figuras pequenas (círculo de ator da jornada, início e fim do workflow) só entram na checagem de invasão.
  const cheias = [...svg.querySelectorAll('rect, polygon, path, circle')].filter(e => {
    if (e.classList.contains('fundo-rotulo') || e.closest('marker, defs') || !visivel(e)) return false;
    const c = getComputedStyle(e);
    return !semCor(c.fill) && parseFloat(c.fillOpacity) > 0;
  }).map(e => ({e, c: caixa(e.getBoundingClientRect())})).filter(f => f.c.w > 0 && f.c.h > 0);
  const figuras = cheias.filter(f => f.c.w > 20 && f.c.h > 15);
  const naBorda = [];
  for (const tx of textos) {
    const cx = (tx.c.x + tx.c.r) / 2, cy = (tx.c.y + tx.c.b) / 2;
    const dona = figuras.filter(f => cx > f.c.x && cx < f.c.r && cy > f.c.y && cy < f.c.b)
      .sort((a, b) => a.c.w * a.c.h - b.c.w * b.c.h)[0];
    if (!dona) continue;
    const folga = Math.min(tx.c.x - dona.c.x, dona.c.r - tx.c.r, tx.c.y - dona.c.y, dona.c.b - tx.c.b);
    if (folga < 1) naBorda.push("'" + tx.t + "' com folga de " + folga.toFixed(1) + 'px em ' + nome(dona.e) + onde(tx.c));
  }
  // Texto que invade uma figura alheia: a caixa do texto cruza a figura, mas o centro do texto está fora dela.
  const invade = [];
  for (const tx of textos) {
    const cx = (tx.c.x + tx.c.r) / 2, cy = (tx.c.y + tx.c.b) / 2;
    for (const f of cheias)
      if (cruza(tx.c, f.c, 1) && !(cx > f.c.x && cx < f.c.r && cy > f.c.y && cy < f.c.b))
        invade.push("'" + tx.t + "' invade " + nome(f.e) + onde(tx.c));
  }
  const area = caixa(origem);
  const fora = (c, r) => c.x < r.x - 0.5 || c.r > r.r + 0.5 || c.y < r.y - 0.5 || c.b > r.b + 0.5;
  const cortados = textos.filter(tx => fora(tx.c, area) || (tx.recorte && fora(tx.c, tx.recorte)))
    .map(tx => "'" + tx.t + "'" + onde(tx.c) + (fora(tx.c, area) ? ' passa da borda do SVG' : ' passa do foreignObject'));
  const numeracao = [...svg.querySelectorAll('text.sequenceNumber')].map(t => parseInt(t.textContent, 10));
  const b = svg.getBoundingClientRect();
  return {
    largura: Math.round(b.width), altura: Math.round(b.height), numeracao,
    textos: textos.length, tracos: tracos.length, fundos: fundos.length,
    linha_sobre_texto: todos.filter(r => r.expostos > 0),
    cruzamentos_cobertos: todos.filter(r => r.expostos === 0).length,
    texto_x_texto: pares, fundo_cobre_texto: cobre, texto_na_borda: naBorda, texto_sobre_figura: invade, texto_cortado: cortados,
    aresta_sob_rotulo_alheio: [...alheios.values()],
  };
}
