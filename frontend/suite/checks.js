/**
 * checks.js — Quello che si guarda su ogni pagina: errori, disegno, accessibilità, lingua.
 */
import { world } from './world.js';

const TOKEN = 'mull2five-jwt-v1';

/** Entra come `who` (o come nessuno), con la lingua data e l'avviso privacy già chiuso. */
export async function enter(page, who, { lang = 'it' } = {}) {
  await page.addInitScript(([key, token, language]) => {
    if (location.protocol === 'about:' || location.protocol === 'blob:') return;   // i riquadri vuoti non hanno memoria
    localStorage.setItem('mull2five-privacy-notice-v1', '1');
    localStorage.setItem('mull2five-lang', language);
    if (token && !sessionStorage.getItem('suite-in')) { localStorage.setItem(key, token); sessionStorage.setItem('suite-in', '1'); }
  }, [TOKEN, who && (who.token || world()[who].token), lang]);
}

/** Da chiamare prima di aprire: raccoglie i guasti che la pagina non mostra. */
export function watch(page, { quiet = [] } = {}) {
  const found = { errors: [], answers: [], outside: [] };
  // "Vado al login" è il modo in cui session.js ferma lo script di una pagina che sta per cambiare.
  page.on('pageerror', (err) => !/vado al login/.test(err.message) && found.errors.push(`errore: ${err.message}`));
  page.on('console', (msg) => {
    // Le risposte 4xx le scrive il browser da sé: si contano sotto, con il loro indirizzo.
    if (msg.type() === 'error' && !/Failed to load resource|ERR_FAILED/.test(msg.text())) found.errors.push(`console: ${msg.text().slice(0, 200)}`);
  });
  page.on('response', (answer) => {
    const url = answer.url().replace(/^https?:\/\/[^/]+/, '');
    if (answer.status() >= 400 && !quiet.some((piece) => url.includes(piece))) found.answers.push(`${answer.status()} ${answer.request().method()} ${url}`);
  });
  page.on('request', (request) => {
    const { hostname, protocol } = new URL(request.url());
    if (protocol.startsWith('http') && hostname !== 'localhost') found.outside.push(hostname);
  });
  return found;
}

/** La pagina è ferma: la rete tace e non c'è più scritto "Caricamento…". */
export async function settled(page) {
  await page.waitForLoadState('load');
  await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});   // il timer non tace mai
  // Nel back-office la scheda di prima resta finché arriva la nuova (panelWaits).
  await page.waitForFunction(() => !document.querySelector('[aria-busy=true]') && ![...document.querySelectorAll('main *')].some((e) => !e.children.length
    && /^(Caricamento|Loading|Cargando|Chargement|Lädt|Laden)/.test(e.textContent.trim()) && e.checkVisibility() && e.tagName !== 'OPTION'),
  null, { timeout: 6000 }).catch(() => {});
}

/** Di quanti pixel la pagina esce di lato, e chi la spinge fuori. Il menu cambia posto con uno
    script: conta quello che resta dopo un attimo, non mentre si sposta. */
export async function overflow(page) {
  let wide = await measure(page);
  for (let tries = 0; wide && tries < 5; tries += 1) {
    await page.waitForTimeout(150);
    wide = await measure(page);
  }
  return wide;
}
const measure = (page) => page.evaluate(() => {
  const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (wide <= 1) return null;
  const guilty = [...document.querySelectorAll('body *')].filter((e) => e.checkVisibility() && e.getBoundingClientRect().right > innerWidth + 1)
    .filter((e) => ![...e.children].some((c) => c.getBoundingClientRect().right > innerWidth + 1)).slice(0, 3)
    .map((e) => `${e.tagName.toLowerCase()}${e.id ? `#${e.id}` : ''}.${String(e.className).split(' ')[0]} «${e.textContent.trim().slice(0, 40)}»`);
  return `esce di ${wide}px: ${guilty.join(' | ')}`;
});

/** I difetti che si vedono leggendo il DOM. Restituisce frasi, vuoto se è a posto.
    Un colore può stare in un riquadro dietro, che dal DOM non si collega al testo: prima di dire
    che un contrasto è basso si fotografa la scritta e si guarda il fondo vero. */
export async function audit(page) {
  const { problems, suspects } = await inspect(page);
  const low = [];
  const lab = suspects.length ? await page.context().newPage() : null;
  for (const { id, text, color, needs } of suspects) {
    const place = page.locator(`[data-suspect="${id}"]`);
    await place.evaluate((e) => e.scrollIntoView({ block: 'center' }));
    const shot = (await place.screenshot({ animations: 'disabled' })).toString('base64');
    const ratio = await lab.evaluate(async ([data, ink]) => {
      const img = new Image(); img.src = `data:image/png;base64,${data}`; await img.decode();
      const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height }).getContext('2d');
      c.drawImage(img, 0, 0);
      const px = c.getImageData(0, 0, img.width, img.height).data;
      const count = new Map();
      for (let i = 0; i < px.length; i += 4) { const k = `${px[i]},${px[i + 1]},${px[i + 2]}`; count.set(k, (count.get(k) || 0) + 1); }
      // Un numero grande riempie il suo riquadro: il colore della scritta non è il fondo, a meno che non ci sia altro.
      const isInk = (k) => k.split(',').every((v, i) => Math.abs(v - ink[i]) < 6);
      const ranked = [...count].sort((a, b) => b[1] - a[1]);
      const ground = (ranked.find(([k, n]) => !isInk(k) && n * 4 * 20 > px.length) || ranked[0])[0].split(',').map(Number);
      const mixed = [0, 1, 2].map((i) => ink[i] * ink[3] + ground[i] * (1 - ink[3]));
      const light = (rgb) => { const [r, g, b] = rgb.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const [x, y] = [light(mixed), light(ground)];
      return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    }, [shot, color]);
    if (ratio < needs - 0.05) low.push(`${text.replace('%', ratio.toFixed(1))}`);
  }
  await lab?.close();
  if (low.length) problems.push(`contrasto basso: ${low.slice(0, 5).join('; ')}${low.length > 5 ? ` (e altri ${low.length - 5})` : ''}`);
  return problems;
}
const inspect = (page) => page.evaluate(() => {
  const out = new Map();
  const suspects = [];
  const add = (what, where) => { if (!out.has(what)) out.set(what, new Set()); out.get(what).add(where); };
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest('[aria-hidden=true],[inert]'); };
  const name = (e) => `${e.tagName.toLowerCase()}${e.id ? `#${e.id}` : ''}${typeof e.className === 'string' && e.className ? `.${e.className.trim().split(/\s+/)[0]}` : ''}`;

  // Colori: il rapporto di contrasto che chiede la norma (EN 301 549 / WCAG AA).
  const rgb = (s) => { const n = s.match(/[\d.]+/g).map(Number); return s.startsWith('color(') ? [n[0] * 255, n[1] * 255, n[2] * 255, n[3] ?? 1] : [n[0], n[1], n[2], n[3] ?? 1]; };
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const light = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const [x, y] = [light(a), light(b)]; return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const behind = (e) => {
    const layers = [];
    for (let p = e; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/gradient|url/.test(s.backgroundImage) && p.tagName !== 'SELECT') return null;   // sopra un disegno non si può misurare
      const c = rgb(s.backgroundColor);
      if (c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    return layers.reverse().reduce((under, layer) => over(layer, under), [13, 13, 15, 1]);
  };

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const e = node.parentElement;
    const text = node.textContent.trim();
    if (!text || e.closest('script,style,noscript,template,svg,canvas') || !seen(e)) continue;
    if (/\b(undefined|NaN|null)\b|\[object |Invalid Date|\{[a-z_]+\}|&(amp|lt|gt|quot|#39);/.test(text)) add('testo rotto', `${name(e)} «${text.slice(0, 70)}»`);
    if (e.closest(':disabled,[aria-disabled=true],option,.sr-only')) continue;
    const s = getComputedStyle(e);
    const under = behind(e);
    if (!under) continue;
    let alpha = 1;
    for (let p = e; p; p = p.parentElement) alpha *= +getComputedStyle(p).opacity;
    const color = rgb(s.color); color[3] *= alpha;
    const size = parseFloat(s.fontSize);
    const big = size >= 24 || (size >= 18.66 && +s.fontWeight >= 700);
    const ratio = contrast(over(color, under), under);
    const needs = big ? 3 : 4.5;
    if (ratio < needs - 0.01 && !e.dataset.suspect) {
      e.dataset.suspect = suspects.length + 1;
      suspects.push({ id: e.dataset.suspect, text: `${name(e)} % «${text.slice(0, 30)}»`, color, needs });
    }
    if (size < 11) add('testo minuscolo', `${name(e)} ${size}px «${text.slice(0, 30)}»`);
  }

  // Titoli, lingua, punti di riferimento.
  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter((h) => h.checkVisibility() && !h.closest('[aria-hidden=true],[inert]'))   // anche quelli scritti solo per chi ascolta
    .map((h) => +h.tagName[1]);
  if (headings.filter((n) => n === 1).length !== 1) add('titoli', `${headings.filter((n) => n === 1).length} h1 nella pagina`);
  headings.reduce((before, now) => { if (now > before + 1) add('titoli', `da h${before} a h${now}`); return now; }, headings[0]);
  if (!document.documentElement.lang) add('lingua', 'manca lang');
  if (document.querySelectorAll('main').length !== 1) add('main', `${document.querySelectorAll('main').length} nella pagina`);
  if (!document.title.trim()) add('titolo della scheda', 'vuoto');
  if (/user-scalable=no|maximum-scale=1/.test(document.querySelector('meta[name=viewport]')?.content || '')) add('zoom', 'bloccato');

  // Ogni comando ha un nome, ed è grande abbastanza per un dito.
  const commands = [...document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea')].filter(seen);
  // Un comando più basso di 24 va bene se attorno ha posto: un cerchio di 24 non tocca gli altri (WCAG 2.5.8).
  const alone = (e) => { const r = e.getBoundingClientRect(); const [x, y] = [r.left + r.width / 2, r.top + r.height / 2];
    return commands.every((o) => { if (o === e || o.contains(e) || e.contains(o)) return true; const b = o.getBoundingClientRect(); return Math.hypot(Math.max(b.left - x, 0, x - b.right), Math.max(b.top - y, 0, y - b.bottom)) >= 12; }); };
  for (const e of document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=tab],[role=menuitem]')) {
    if (!seen(e)) continue;
    const label = e.labels?.[0];
    const by = (e.getAttribute('aria-labelledby') || '').split(' ').map((id) => document.getElementById(id)?.textContent || '').join('');
    const said = e.getAttribute('aria-label') || by || label?.textContent.trim() || e.textContent.trim() || e.title || [...e.querySelectorAll('img[alt],svg title')].map((i) => i.alt || i.textContent).join('') || (e.type === 'submit' && e.value);
    if (!said) add('comando senza nome', name(e));
    const boxes = [e, /checkbox|radio/.test(e.type) && label].filter(Boolean).map((b) => b.getBoundingClientRect());
    const box = { width: Math.max(...boxes.map((b) => b.width)), height: Math.max(...boxes.map((b) => b.height)) };
    const inText = e.tagName === 'A' && getComputedStyle(e).display === 'inline';
    if (!inText && (box.width < 24 || box.height < 24) && !alone(e)) add('bersaglio piccolo', `${name(e)} ${Math.round(box.width)}×${Math.round(box.height)}`);
  }
  for (const img of document.images) {
    if (!img.hasAttribute('alt')) add('immagine senza alt', img.src.slice(-40));
    if (seen(img) && img.complete && !img.naturalWidth) add('immagine rotta', img.src.slice(-60));
  }
  const ids = [...document.querySelectorAll('[id]')].map((e) => e.id);
  ids.filter((id, i) => ids.indexOf(id) !== i).forEach((id) => add('id doppio', `#${id}`));
  for (const e of document.querySelectorAll('[aria-controls],[aria-describedby],[aria-labelledby],label[for]')) {
    for (const attr of ['aria-controls', 'aria-describedby', 'aria-labelledby', 'for']) {
      (e.getAttribute(attr) || '').split(/\s+/).filter(Boolean).forEach((id) => { if (!document.getElementById(id)) add('riferimento a vuoto', `${name(e)} ${attr}=${id}`); });
    }
  }
  return { problems: [...out].map(([what, where]) => `${what}: ${[...where].slice(0, 5).join('; ')}${where.size > 5 ? ` (e altri ${where.size - 5})` : ''}`), suspects };
});
