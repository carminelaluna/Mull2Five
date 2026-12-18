/**
 * motion.js — il movimento del sito, la parte che il CSS da solo non fa.
 *
 * - `morph(host, update)`: quando una fila o un elenco cambia (un filtro, un
 *   chip), le schede che restano scivolano al loro posto nuovo, quelle nuove
 *   entrano e le altre escono, invece di sparire tutte e ricomparire. Usa le
 *   View Transitions del browser; dove mancano, aggiorna e basta.
 * - La scheda di un torneo cliccata si allarga nella pagina del torneo: le si dà
 *   lo stesso nome del riquadro di arrivo (`event-card`, in app.css).
 * - `countUp(el, to)`: un numero che sale fino al suo valore.
 * - La luce che segue il puntatore sulle schede (`--mx`, `--my`).
 *
 * Tutto si spegne con "riduci movimento" del sistema.
 */

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

let running = null;

/** I nomi delle transizioni: uno per scheda, dal suo `data-vt`. */
function tag(host) {
  host.querySelectorAll('[data-vt]').forEach((el) => {
    el.style.viewTransitionName = `vt-${el.dataset.vt}`;
    el.style.viewTransitionClass = 'item';
  });
}

function untag(host) {
  host.querySelectorAll('[data-vt]').forEach((el) => {
    el.style.viewTransitionName = '';
    el.style.viewTransitionClass = '';
  });
}

/**
 * Cambia il contenuto di `host` facendo muovere le schede invece di sostituirle.
 * Una transizione alla volta: la seconda aspetta che finisca la prima, sennò il
 * browser interrompe la prima a metà.
 */
export async function morph(host, update) {
  if (!host || !document.startViewTransition || reduced() || document.hidden) {
    update();
    return;
  }
  if (running) await running.finished.catch(() => {});
  tag(host);
  const transition = document.startViewTransition(() => {
    untag(host);
    update();
    tag(host);
  });
  running = transition;
  transition.ready.catch(() => {});   // una transizione saltata non è un errore da mostrare
  try {
    await transition.finished;
  } catch { /* saltata (per esempio due nomi uguali): il contenuto è già nuovo */ }
  finally {
    untag(host);
    if (running === transition) running = null;
  }
}

/** Un numero che sale da 0 a `to` in poco più di mezzo secondo. */
export function countUp(el, to, { format = (n) => String(Math.round(n)), duration = 650 } = {}) {
  if (!el) return;
  if (reduced() || !Number.isFinite(to)) { el.textContent = format(to); return; }
  const start = performance.now();
  const step = (now) => {
    const p = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(2, -10 * p);   // parte svelto, rallenta in fondo
    el.textContent = format(p >= 1 ? to : to * eased);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* La scheda (o la riga) cliccata diventa la pagina del torneo. Il nome si toglie
   tornando indietro, quando la pagina esce dalla cache del browser. */
const OPENS_EVENT = 'a.tile[href^="event.html"], tr[data-ref]';

function nameClicked(event) {
  const card = event.target.closest?.(OPENS_EVENT);
  if (!card || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey) return;
  document.querySelectorAll('[data-vt-open]').forEach((el) => {
    el.style.viewTransitionName = '';
    el.removeAttribute('data-vt-open');
  });
  card.style.viewTransitionName = 'event-card';
  card.setAttribute('data-vt-open', '');
}

/* La luce che segue il puntatore: solo col mouse, un aggiornamento per frame. */
const LIT = '.tile, .next-up, .meta-bars, .bo-event, .empty-guide';
let pending = null;

function follow(event) {
  if (event.pointerType !== 'mouse') return;
  const card = event.target.closest?.(LIT);
  if (!card) return;
  if (pending) cancelAnimationFrame(pending);
  pending = requestAnimationFrame(() => {
    const box = card.getBoundingClientRect();
    card.style.setProperty('--mx', `${event.clientX - box.left}px`);
    card.style.setProperty('--my', `${event.clientY - box.top}px`);
    pending = null;
  });
}

export function mountMotion() {
  document.addEventListener('click', nameClicked, true);
  document.addEventListener('pointermove', follow, { passive: true });
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    document.querySelectorAll('[data-vt-open]').forEach((el) => {
      el.style.viewTransitionName = '';
      el.removeAttribute('data-vt-open');
    });
  });
}
