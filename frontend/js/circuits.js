/**
 * circuits.js — Elenco dei circuiti pubblici, punto d'ingresso alle classifiche.
 *
 * Sostituisce la vecchia "Classifica stagionale": li si sceglieva la stagione da
 * un menu a tendina senza sapere cosa fossero. Qui i circuiti sono schede.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { loadingTiles, placeholder, publicGet, seriesTile, updateAuthNav } from './catalog.js';
import { t as tr } from './i18n.js';

const $ = (s) => document.querySelector(s);

async function load() {
  const grid = $('#circuitGrid');
  // Una scheda finta al posto di "Caricamento…": quando arrivano i circuiti niente si sposta.
  grid.innerHTML = '<div class="public-events-grid"></div>';
  loadingTiles(grid.firstElementChild, 1);
  try {
    const series = await publicGet('/seasons/public');
    if (!series.length) {
      placeholder(grid, 'Nessun circuito pubblicato: chiedi al tuo negozio di crearne uno.');
      return;
    }
    const active = series.filter((s) => s.is_active);
    const closed = series.filter((s) => !s.is_active);
    grid.innerHTML = [
      active.length ? `<h2 class="rail-sub">${tr('In corso')}</h2>
        <div class="public-events-grid">${active.map(seriesTile).join('')}</div>` : '',
      closed.length ? `<h2 class="rail-sub">${tr('Conclusi')}</h2>
        <div class="public-events-grid">${closed.map(seriesTile).join('')}</div>` : '',
    ].join('');
  } catch (err) {
    placeholder(grid, tr('Impossibile caricare i circuiti: {msg}', { msg: err.message }));
  }
}

onReady(() => { updateAuthNav(); load(); });
