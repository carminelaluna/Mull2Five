/**
 * load-failed.js — Un caricamento che non riesce si vede, e si riprova da lì.
 *
 * Un elenco vuoto e un elenco che non è arrivato sono due cose diverse: con la
 * rete giù il back-office diceva "Nessun evento in corso", e un negozio pensava
 * di aver perso tutto. Quello che manca si dice qui, al posto dell'elenco.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

/** Scrive l'errore dentro `box`, con il pulsante che riprova. `text` serve dove dal posto
    non si capisce che cosa manca. */
export function showFailure(box, err, retry, text = tr('Non si è caricato: {errore}', { errore: err.message })) {
  if (!box) return;
  box.innerHTML = `<div class="load-failed" role="alert">
    <p>${esc(text)}</p>
    <button class="secondary" data-retry type="button">${esc(tr('Riprova'))}</button>
  </div>`;
  box.querySelector('[data-retry]').addEventListener('click', (e) => {
    e.currentTarget.disabled = true;   // un secondo clic non serve: sta già riprovando
    retry();
  });
}

/** Una pagina che esiste solo con un indirizzo giusto (torneo, negozio, circuito, profilo):
    il titolo dice cosa manca, e da lì si va ai tornei. */
export function showMissing(host, title) {
  host.innerHTML = `<div class="plate"><h1>${esc(title)}</h1>
    <a class="primary" href="events.html">${esc(tr('Cerca un torneo'))}</a></div>`;
}

/** L'indirizzo sbagliato e il guasto sono due cose diverse: solo il secondo si riprova. */
export function showPageFailure(host, err, retry) {
  if (err.status === 404) showMissing(host, err.message);
  else showFailure(host, err, retry);
}

/** Per le richieste in cui "non c'è" o "non ti riguarda" è una risposta: quelle
    valgono `value`, un guasto resta un errore. */
export const orWhenMissing = (value) => (err) => {
  if ([401, 403, 404].includes(err.status)) return value;
  throw err;
};
