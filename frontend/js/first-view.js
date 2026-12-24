/**
 * first-view.js — La pagina si mostra quando i suoi primi dati ci sono.
 *
 * Prima si vedeva "Caricamento…" per un attimo e poi la pagina vera: due schermate invece di una.
 * early.js mette `waiting` su <html>, e il passaggio fra le pagine (styles.css) tiene ferma l'immagine
 * di quella di prima. Qui si toglie appena le richieste all'API sono finite, o la toglie early.js se
 * ci mettono troppo. early.js non importa niente da qui: avrebbe un conto suo, sempre a zero.
 * Nascondere la pagina nuova non basta: si vedrebbe il vuoto (provato, 24/12/2026).
 */
const SETTLE_MS = 30;          // da una risposta può partire subito un'altra richiesta
const BACKGROUND = /^\/api\/(notifications|auth\/(refresh|me\/language)|analytics)/;   // la pagina non le aspetta

const page = document.documentElement;
let pending = 0;
let ready = document.readyState === 'complete';
let timer;

function settle() {
  clearTimeout(timer);
  if (ready && !pending && page.classList.contains('waiting')) {
    timer = setTimeout(() => page.classList.remove('waiting'), SETTLE_MS);
  }
}
document.addEventListener('DOMContentLoaded', () => { ready = true; settle(); }, { once: true });

/** Una richiesta che parte: ritorna la funzione da chiamare quando è finita. */
export function pageWaits(url) {
  if (BACKGROUND.test(url)) return () => {};
  pending += 1;
  clearTimeout(timer);
  return () => { pending -= 1; settle(); };
}
