/**
 * motion.js — il movimento del sito, la parte che il CSS da solo non fa.
 *
 * - `morph(host, update)`: quando una fila o un elenco cambia (un filtro, un
 *   chip), le schede che restano scivolano al loro posto nuovo, quelle nuove
 *   entrano e le altre escono, invece di sparire tutte e ricomparire. Usa le
 *   View Transitions del browser; dove mancano, aggiorna e basta.
 * - `countUp(el, to)`: un numero che sale fino al suo valore.
 * - La luce che segue il puntatore sulle schede e sulle carte dei mazzi
 *   (`--mx`, `--my`).
 * - `celebrate(el)`: scintille nei cinque colori del mana, a iscrizione riuscita.
 * - Sul telefono una finestra si chiude trascinandola giù dalla maniglia. La ×
 *   resta: il gesto è una scorciatoia, non l'unico modo.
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

/* La luce che segue il puntatore: solo col mouse, un aggiornamento per frame. */
const LIT = '.tile, .next-up, .meta-bars, .bo-event, .card-tile';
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

const MANA = ['#f8f1d1', '#4aa3df', '#8d7f9c', '#ef6a5e', '#7bd66f'];

/** Una manciata di scintille da `el`: poche, brevi, e poi non ne resta niente. */
export function celebrate(el) {
  if (!el?.animate || reduced()) return;
  const box = el.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  const count = 20;
  for (let i = 0; i < count; i += 1) {
    const spark = document.createElement('span');
    spark.className = 'spark';
    spark.setAttribute('aria-hidden', 'true');
    spark.style.cssText = `left:${x - 4}px;top:${y - 4}px;background:${MANA[i % MANA.length]}`;
    document.body.append(spark);
    const angle = (i / count) * 2 * Math.PI;
    const far = 70 + (i % 4) * 22;
    const dx = Math.cos(angle) * far;
    const dy = Math.sin(angle) * far;
    spark.animate([
      { transform: 'translate(0, 0) scale(1)', opacity: 1 },
      { transform: `translate(${dx}px, ${dy}px) scale(.9)`, opacity: 1, offset: 0.55 },
      { transform: `translate(${dx * 1.15}px, ${dy * 1.15 + 46}px) scale(.2)`, opacity: 0 },
    ], { duration: 950 + (i % 5) * 60, easing: 'cubic-bezier(.16, 1, .3, 1)', fill: 'both' })
      .finished.catch(() => {}).finally(() => spark.remove());
  }
}

/* Il foglio sul telefono: si trascina solo dalla fascia in alto (maniglia e
   titolo), così scorrere il contenuto non lo chiude. */
const GRIP = 64;      // px dall'alto in cui si può afferrare
const LET_GO = 110;   // oltre questi px, lasciandolo, si chiude
let sheet = null;

function grab(event) {
  sheet = null;
  if (event.touches.length !== 1 || !window.matchMedia('(max-width: 760px)').matches) return;
  const dialog = event.target.closest?.('dialog[open]');
  if (!dialog || event.target.closest('button, a, input, select, textarea, label')) return;
  const y = event.touches[0].clientY;
  if (dialog.scrollTop > 0 || y - dialog.getBoundingClientRect().top > GRIP) return;
  sheet = { dialog, from: y, moved: 0 };
}

function drag(event) {
  if (!sheet) return;
  const moved = Math.max(0, event.touches[0].clientY - sheet.from);
  event.preventDefault();
  // Un colpetto quando lasciandolo si chiuderebbe (Android; altrove non c'è).
  if (moved > LET_GO && sheet.moved <= LET_GO) navigator.vibrate?.(8);
  sheet.moved = moved;
  sheet.dialog.style.transition = 'none';
  sheet.dialog.style.translate = `0 ${moved}px`;
}

function release() {
  if (!sheet) return;
  const { dialog, moved } = sheet;
  sheet = null;
  // Tolti gli stili, la transizione di app.css parte da dove sta il dito.
  dialog.style.transition = '';
  dialog.style.translate = '';
  if (moved <= LET_GO) return;
  // Come Esc: chi ha qualcosa da chiedere prima di chiudere lo chiede.
  if (dialog.requestClose) dialog.requestClose();
  else if (dialog.dispatchEvent(new Event('cancel', { cancelable: true }))) dialog.close();
}

export function mountMotion() {
  document.addEventListener('pointermove', follow, { passive: true });
  document.addEventListener('touchstart', grab, { passive: true });
  document.addEventListener('touchmove', drag, { passive: false });
  document.addEventListener('touchend', release);
  document.addEventListener('touchcancel', release);
}
