/**
 * load-failed.js — Un caricamento che non riesce si vede, e si riprova da lì.
 *
 * Un elenco vuoto e un elenco che non è arrivato sono due cose diverse: con la
 * rete giù il back-office diceva "Nessun evento in corso", e un negozio pensava
 * di aver perso tutto. Quello che manca si dice qui, al posto dell'elenco.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

/** Scrive l'errore dentro `box`, con il pulsante che riprova. */
export function showFailure(box, err, retry) {
  if (!box) return;
  box.innerHTML = `<div class="load-failed" role="alert">
    <p>${esc(tr('Non si è caricato: {errore}', { errore: err.message }))}</p>
    <button class="secondary" data-retry type="button">${esc(tr('Riprova'))}</button>
  </div>`;
  box.querySelector('[data-retry]').addEventListener('click', (e) => {
    e.currentTarget.disabled = true;   // un secondo clic non serve: sta già riprovando
    retry();
  });
}

/** Per le richieste in cui "non c'è" o "non ti riguarda" è una risposta: quelle
    valgono `value`, un guasto resta un errore. */
export const orWhenMissing = (value) => (err) => {
  if ([401, 403, 404].includes(err.status)) return value;
  throw err;
};
