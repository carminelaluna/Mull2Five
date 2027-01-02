/**
 * sizes.js — Le misure di quello che si vede adesso: pagina, menu aperto, finestra, avviso.
 *
 * checks.js guarda se la pagina esce di lato. Qui si guarda il resto: un riquadro che finisce
 * sotto lo schermo, una scritta tagliata, un pulsante coperto da un altro o più basso del vicino.
 * È nato dalla campanella (27/12/2026): da computer si apriva sotto il bordo, e nessuna prova la apriva.
 */

/** Gli schermi su cui un riquadro può non starci: contano anche quelli bassi. */
export const SCREENS = [
  [320, 568], [390, 664], [844, 390], [768, 1024], [1000, 640], [1280, 720], [1366, 600], [1920, 1080],
];

/** Restituisce frasi, vuoto se tutto sta al suo posto. Le posizioni di scorrimento restano com'erano. */
export const misfits = (page) => page.evaluate(() => {
  const out = new Map();
  const add = (what, where) => { if (!out.has(what)) out.set(what, new Set()); out.get(what).add(where); };
  const [W, H] = [document.documentElement.clientWidth, innerHeight];
  const box = (e) => e.getBoundingClientRect();
  const seen = (e) => { const r = box(e); return r.width > 1 && r.height > 1 && e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest('[inert]'); };
  const name = (e) => `${e.tagName.toLowerCase()}${e.id ? `#${e.id}` : ''}${typeof e.className === 'string' && e.className ? `.${e.className.trim().split(/\s+/)[0]}` : ''} «${(e.getAttribute('aria-label') || e.textContent).trim().replace(/\s+/g, ' ').slice(0, 32)}»`;
  const size = (r) => `${Math.round(r.left)},${Math.round(r.top)} → ${Math.round(r.right)},${Math.round(r.bottom)}`;

  // 1. Quello che sta sopra la pagina sta nello schermo: se è fermo, scorrere non lo porta in vista.
  const still = (e) => { for (let p = e; p; p = p.parentElement) if (getComputedStyle(p).position === 'fixed') return true; return false; };
  // La testata e le barre che restano ferme mentre il resto ci scorre sotto.
  const stuck = (e) => { for (let p = e; p; p = p.parentElement) if (/fixed|sticky/.test(getComputedStyle(p).position)) return p; return null; };
  const layers = [...document.querySelectorAll('body *')].filter((e) => seen(e) && !e.matches('.skip-link, .spark, ::backdrop')
    && (e.matches('dialog[open], [popover], [role=menu], [role=listbox], .row-menu-list, .account-menu-list') || getComputedStyle(e).position === 'fixed'));
  for (const e of layers) {
    const r = box(e);
    const s = getComputedStyle(e);
    if (s.pointerEvents === 'none' && !e.textContent.trim()) continue;   // un fondo disegnato
    if (r.left < -1 || r.right > W + 1) add('riquadro fuori di lato', `${name(e)} ${size(r)} su ${W}×${H}`);
    if (still(e) ? r.top < -1 || r.bottom > H + 1 : r.top + scrollY < -1) add('riquadro fuori in altezza', `${name(e)} ${size(r)} su ${W}×${H}`);
    if (e.scrollHeight > e.clientHeight + 2 && /hidden|clip/.test(s.overflowY) && e.clientHeight) {
      const inner = [...e.querySelectorAll('*')].some((c) => c.scrollHeight > c.clientHeight + 2 && /auto|scroll/.test(getComputedStyle(c).overflowY));
      if (!inner) add('riquadro tagliato in fondo', `${name(e)} alto ${e.clientHeight}, ne servono ${e.scrollHeight}`);
    }
  }

  // 2. I comandi: con una finestra aperta contano solo i suoi.
  const top = [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
  const commands = [...top.querySelectorAll('a[href], button, summary, select, input:not([type=hidden]), textarea, [role=tab]')].filter((e) => seen(e) && !e.matches('.skip-link'));
  // Le righe di testo di un comando; un bollino messo apposta a cavallo del bordo non è la sua scritta.
  const textOf = (e) => {
    const lines = [];
    const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      let badge = false;
      for (let p = node.parentElement; p && p !== e; p = p.parentElement) badge ||= getComputedStyle(p).position === 'absolute';
      if (badge || !node.textContent.trim() || !seen(node.parentElement)) continue;
      const range = document.createRange(); range.selectNodeContents(node);
      lines.push(...[...range.getClientRects()].filter((r) => r.width > 1 && r.height > 1));
    }
    return lines;
  };
  for (const e of [...commands.filter((c) => !/^(SELECT|INPUT|TEXTAREA)$/.test(c.tagName)), ...[...top.querySelectorAll('h1,h2,h3,th,label,.pill,.badge')].filter(seen)]) {
    const s = getComputedStyle(e);
    if (e.closest('.sr-only') || s.display === 'inline') continue;
    const r = box(e);
    if (/hidden|clip/.test(s.overflowX) && e.scrollWidth > e.clientWidth + 1 && !e.title) add('scritta tagliata', `${name(e)} ${e.clientWidth} su ${e.scrollWidth}`);
    if (/hidden|clip/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 3 && !e.title) add('scritta tagliata in altezza', `${name(e)} ${e.clientHeight} su ${e.scrollHeight}`);
    if (e.matches('button, a, summary') && s.backgroundColor !== 'rgba(0, 0, 0, 0)' && !/hidden|clip/.test(s.overflowX)
      && textOf(e).some((t) => t.left < r.left - 1 || t.right > r.right + 1 || t.top < r.top - 3 || t.bottom > r.bottom + 3)) add('scritta fuori dal pulsante', `${name(e)} ${size(r)}`);
  }
  // Senza fondo una scritta può sporgere, ma non fino a toccare la voce accanto (il menu in basso).
  for (const e of commands) {
    const next = e.nextElementSibling;
    if (!next || !commands.includes(next) || getComputedStyle(e).display === 'inline' || /hidden|clip/.test(getComputedStyle(e).overflowX)) continue;
    const [mine, other] = [textOf(e), textOf(next)];
    if (mine.some((a) => other.some((b) => a.right > b.left - 2 && a.left < b.right && a.top < b.bottom && a.bottom > b.top))) add('scritte che si toccano', `${name(e)} e ${name(next)}`);
  }
  for (const e of [...top.querySelectorAll('select')].filter(seen)) {
    const pen = document.createElement('canvas').getContext('2d');
    const s = getComputedStyle(e);
    pen.font = s.font;
    const chosen = e.selectedOptions[0]?.textContent.trim() || '';
    if (s.fieldSizing === 'content' && box(e).width < e.parentElement.clientWidth - 2) continue;   // larga quanto la scelta, da sé
    if (s.appearance === 'base-select' && s.whiteSpace === 'normal') continue;   // va a capo
    const needs = pen.measureText(chosen).width + (parseFloat(s.letterSpacing) || 0) * chosen.length;
    const room = e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
    if (needs > room + 1) add('scelta tagliata nella tendina', `${name(e).split(' «')[0]} «${chosen.slice(0, 32)}» ${Math.round(room)} su ${Math.round(needs)}`);
  }

  // Sotto i 16 pixel l'iPhone ingrandisce la pagina quando si tocca un campo.
  if (W < 600) {
    for (const e of commands.filter((c) => c.matches('select, textarea, input:not([type=checkbox], [type=radio], [type=range], [type=color], [type=file], [type=submit], [type=button])'))) {
      if (parseFloat(getComputedStyle(e).fontSize) < 16) add('campo sotto i 16 pixel', `${name(e).split(' «')[0]} ${getComputedStyle(e).fontSize}`);
    }
  }

  // 3. Due comandi non stanno uno sull'altro.
  const solid = commands.filter((e) => getComputedStyle(e).display !== 'inline');
  // Solo la parte che si vede: in un riquadro che scorre, le righe di sotto sono tagliate dal suo bordo.
  const rects = solid.map((e) => {
    const r = { ...box(e).toJSON() };
    for (let p = e.parentElement; p && !layers.includes(p); p = p.parentElement) {
      if (!/auto|scroll/.test(getComputedStyle(p).overflowY)) continue;
      const edge = box(p);
      r.top = Math.max(r.top, edge.top); r.bottom = Math.min(r.bottom, edge.bottom);
    }
    return r;
  });
  for (let i = 0; i < solid.length; i += 1) {
    for (let j = i + 1; j < solid.length; j += 1) {
      const [a, b, x, y] = [rects[i], rects[j], solid[i], solid[j]];
      if (x.contains(y) || y.contains(x) || stuck(x) !== stuck(y) || layers.some((l) => l.contains(x) !== l.contains(y))) continue;
      const [w, h] = [Math.min(a.right, b.right) - Math.max(a.left, b.left), Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)];
      if (w > 3 && h > 3) add('comandi sovrapposti', `${name(x)} e ${name(y)}`);
    }
  }

  // 4. Pulsanti pieni affiancati: stessa altezza e stessa riga. In una griglia (le tessere del Metagame) la misura dice altro.
  const plates = commands.filter((e) => e.matches('button, a') && getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)' && e.textContent.trim());
  for (const e of plates) {
    const next = e.nextElementSibling;
    if (!plates.includes(next) || getComputedStyle(e.parentElement).display.includes('grid')) continue;
    const [a, b] = [box(e), box(next)];
    if (b.left < a.right - 1 || Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) < 4) continue;   // vanno a capo
    if (Math.abs(a.height - b.height) > 2 || Math.abs(a.top - b.top) > 2) add('pulsanti vicini non allineati', `${name(e)} ${Math.round(a.height)}px e ${name(next)} ${Math.round(b.height)}px, sfalsati di ${Math.round(Math.abs(a.top - b.top))}`);
  }

  // 5. Portato in vista, ogni comando si può toccare: niente ci sta sopra.
  const spots = [document.scrollingElement, ...document.querySelectorAll('body *')].filter((e) => e.scrollTop || e.scrollLeft).map((e) => [e, e.scrollLeft, e.scrollTop]);
  const touched = new Set();
  const popup = '.inbox-panel, [role=menu], [role=listbox], .row-menu-list, #toast';   // aperti per un momento: coprire è il loro mestiere
  for (const e of commands) {
    if (e.disabled || getComputedStyle(e).pointerEvents === 'none') continue;
    e.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
    const r = textOf(e).length && getComputedStyle(e).display === 'inline' ? textOf(e)[0] : box(e);
    const [x, y] = [r.left + r.width / 2, r.top + r.height / 2];
    if (x < 0 || y < 0 || x > W || y > H) { add('comando che non si raggiunge', `${name(e)} ${size(r)} su ${W}×${H}`); continue; }
    const hit = document.elementFromPoint(x, y);
    if (!hit || e.contains(hit) || hit.contains(e) || hit.closest('label')?.contains(e) || [...(e.labels || [])].some((l) => l.contains(hit))) continue;
    if (hit.closest(popup) && hit.closest(popup) !== e.closest(popup)) continue;
    const cover = hit.closest('button, a, dialog, [popover], nav, header, section') || hit;
    if (!touched.has(cover) && touched.add(cover)) add('comando coperto', `${name(e)} da ${name(cover)}`);
  }
  for (const [e] of [[document.scrollingElement], ...[...document.querySelectorAll('body *')].filter((n) => n.scrollTop || n.scrollLeft).map((n) => [n])]) { e.scrollTop = 0; e.scrollLeft = 0; }
  for (const [e, left, down] of spots) { e.scrollLeft = left; e.scrollTop = down; }

  return [...out].map(([what, where]) => `${what}: ${[...where].slice(0, 4).join('; ')}${where.size > 4 ? ` (e altri ${where.size - 4})` : ''}`);
});

/** Il sito si guarda e non si tocca: ogni scrittura riceve un no, e quel no è l'avviso da misurare. */
export async function readOnly(page) {
  await page.route('**/api/**', (route) => {
    const request = route.request();
    if (request.method() === 'GET' || request.url().includes('/cards/lookup')) return route.fallback();
    if (request.url().includes('/notifications/read')) return route.fulfill({ json: { unread: 0 } });
    if (request.url().includes('/analytics/')) return route.fulfill({ status: 204 });
    return route.fulfill({ status: 409, json: { detail: 'Il torneo è già stato chiuso da un altro organizzatore: ricarica la pagina e riprova fra poco.' } });
  });
}
