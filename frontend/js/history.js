/**
 * history.js — Lo storico: l'elenco dei tornei conclusi, dal più recente.
 * Ogni torneo porta alla sua pagina, dove ci sono classifica e liste (results.js).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { apiGet, updateAuthNav } from './catalog.js';
import { dayText } from './when.js';
import { esc } from './escape.js';
import { tournamentRef } from './tournament-link.js';

let _all = [];

async function loadHistory() {
  const list = document.querySelector('#histList');
  try {
    // I tornei conclusi (status=completed). list_tournaments è pubblico.
    _all = (await apiGet('/tournaments?status=completed')) || [];
    _all.sort((a, b) => String(b.starts_on).localeCompare(String(a.starts_on)));
  } catch (err) { list.innerHTML = `<p class="empty">Errore: ${esc(err.message)}</p>`; return; }
  draw();
}

function draw() {
  const q = (document.querySelector('#histSearch').value || '').toLowerCase();
  const items = _all.filter(t => t.name.toLowerCase().includes(q));
  const list = document.querySelector('#histList');
  if (!items.length) { list.innerHTML = '<p class="empty">Nessun torneo concluso.</p>'; return; }
  list.innerHTML = items.map(t => `
    <a class="event-card" href="event.html?id=${tournamentRef(t)}" style="color:inherit;text-decoration:none">
      <div class="event-card-head">
        <div><strong>${esc(t.name)}</strong>${t.venue ? `<small>${esc(t.venue)}</small>` : ''}</div>
        <span class="badge">${esc(t.format)}</span>
      </div>
      <div class="event-card-meta">
        <span>${esc(dayText(t.starts_on))}${t.start_time ? ' · ' + esc(t.start_time) : ''}</span>
        <span>${t.registered_players} partecipanti</span>
      </div>
      <span class="secondary" style="display:block;text-align:center;padding:8px;border-radius:8px">Vedi risultati →</span>
    </a>`).join('');
}

onReady(() => {
  // history.html?t=… mostrava i risultati di un torneo: quei link sono in giro.
  const wanted = new URLSearchParams(location.search).get('t');
  if (wanted) { location.replace(`event.html?id=${encodeURIComponent(wanted)}`); return; }
  updateAuthNav();
  document.querySelector('#histSearch').addEventListener('input', draw);
  loadHistory();
});
