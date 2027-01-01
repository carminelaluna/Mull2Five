/**
 * my-elo.js — «Il tuo Elo», nella propria pagina Statistiche.
 *
 * Quella pagina è anche il profilo pubblico: il numero arriva da una rotta a parte, che
 * risponde solo per chi è entrato, e qui si chiede solo sul proprio profilo.
 */
import { apiGet } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';

/** L'Elo, o l'errore: il profilo si disegna lo stesso. */
export const askElo = () => apiGet('/tournaments/me/elo').catch((err) => ({ err }));

export function drawElo(box, elo) {
  if (elo.err) { showFailure(box, elo.err, async () => drawElo(box, await askElo())); return; }
  if (!elo.games) { box.innerHTML = ''; return; }   // chi non ha mai giocato non ha niente da leggere
  const score = elo.rating === null
    ? `<p>${esc(elo.games_to_go === 1 ? tr('Ti manca 1 partita per vedere il tuo Elo.')
      : tr('Ti mancano {n} partite per vedere il tuo Elo.', { n: elo.games_to_go }))}</p>`
    : `<div class="stats-grid" style="margin:0 0 10px">
        <article class="metric"><span>${esc(tr('Punteggio'))}</span><strong>${elo.rating}</strong>
          ${elo.provisional ? `<small>${esc(tr('provvisorio'))}</small>` : ''}</article>
        <article class="metric"><span>${esc(tr('Partite'))}</span><strong>${elo.games}</strong></article>
      </div>`;
  box.innerHTML = `<h2 style="margin:24px 0 8px">${esc(tr('Il tuo Elo'))}</h2>${score}
    <p class="muted" style="margin:0">${esc(tr('Lo vedi solo tu. Parte da 1500 e si aggiorna quando un torneo si chiude. Non contano i turni liberi, le patte concordate, le partite perse a tavolino e i tavoli da quattro.'))}</p>`;
}
