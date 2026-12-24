/**
 * control.js — Regia a tutto schermo.
 *
 * La console vera sta in console.js: qui restano solo il guardiano della
 * sessione e la scelta del torneo. Questa pagina serve in sala — su un secondo
 * schermo e ai judge, che nel back-office non entrano — mentre l'organizzatore
 * trova la stessa console dentro la pagina dell'evento.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { updateAuthNav } from './catalog.js';
import { mountConsole } from './console.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { apiRequest, requireSession } from './session.js';
import { t as tr } from './i18n.js';
import { isTournament, tournamentRef } from './tournament-link.js';

const session = requireSession();

const $ = (s) => document.querySelector(s);

let _console = null;

function open(tid) {
  _console?.destroy();
  _console = mountConsole($('#consoleHost'), tid);
}

async function init() {
  updateAuthNav();   // il menu sul nome, come nel resto del sito

  const main = document.querySelector('main');
  const select = $('#tournamentSelect');
  let mine;
  try {
    mine = await apiRequest('/tournaments/mine?working=true', { requireLogin: true });
  } catch (err) {
    main.hidden = false;
    select.hidden = true;   // senza l'elenco sarebbe una casella vuota
    showFailure($('#consoleHost'), err, init);
    return;
  }
  // La Regia è di chi ci lavora: chi gioca soltanto non ne vede nemmeno il titolo.
  main.hidden = false;
  select.hidden = false;
  if (!mine.length && !['organizer', 'admin'].includes(session.role)) {
    main.innerHTML = `<div class="status-page">
      <div>
        <h1>${esc(tr('Questa parte è di chi organizza'))}</h1>
        <p class="muted">${esc(tr('Qui lavorano organizzatori e judge del torneo.'))}</p>
        <div class="hero-cta"><a class="primary-btn" href="events.html">${esc(tr('Trova un torneo'))}</a></div>
      </div>
    </div>`;
    return;
  }

  const wanted = new URLSearchParams(location.search).get('t');
  // Quello del link c'è sempre, anche chiuso: sennò se ne apriva un altro senza dirlo.
  const running = mine.filter((t) => ['running', 'published'].includes(t.status) || isTournament(t, wanted));
  const list = running.length ? running : mine;
  if (!list.length) {
    $('#consoleHost').innerHTML = '<p class="empty">Nessun torneo gestibile su questo account.</p>';
    return;
  }

  select.innerHTML = list.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join('');
  const first = list.find((t) => isTournament(t, wanted)) || list[0];
  if (wanted) history.replaceState(null, '', `control.html?t=${tournamentRef(first)}`);
  select.value = String(first.id);
  select.addEventListener('change', (e) => open(e.target.value));

  open(first.id);
}

onReady(init);
