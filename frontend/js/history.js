/**
 * history.js — Lo storico: l'elenco dei tornei conclusi, dal più recente.
 * Ogni torneo porta alla sua pagina, dove ci sono classifica e liste (results.js).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { apiGet, eventTile, updateAuthNav } from './catalog.js';
import { showFailure } from './load-failed.js';

let _all = null;   // finché non arriva non si dice che è vuoto

async function loadHistory() {
  const list = document.querySelector('#histList');
  try {
    // I tornei conclusi (status=completed). list_tournaments è pubblico.
    _all = (await apiGet('/tournaments?status=completed')) || [];
    _all.sort((a, b) => String(b.starts_on).localeCompare(String(a.starts_on)));
  } catch (err) { showFailure(list, err, loadHistory); return; }
  draw();
}

function draw() {
  if (!_all) return;
  // Come la ricerca degli eventi: ogni parola, nel nome o in dove si gioca.
  const words = (document.querySelector('#histSearch').value || '').toLowerCase().split(/\s+/);
  const items = _all.filter((t) => {
    const said = [t.name, t.venue, t.city, t.organization_name].join(' ').toLowerCase();
    return words.every((word) => said.includes(word));
  });
  const list = document.querySelector('#histList');
  if (!items.length) { list.innerHTML = '<p class="empty">Nessun torneo concluso.</p>'; return; }
  list.innerHTML = items.map((t) => eventTile(t)).join('');
}

onReady(() => {
  // history.html?t=… mostrava i risultati di un torneo: quei link sono in giro.
  const wanted = new URLSearchParams(location.search).get('t');
  if (wanted) { location.replace(`event.html?id=${encodeURIComponent(wanted)}`); return; }
  updateAuthNav();
  document.querySelector('#histSearch').addEventListener('input', draw);
  loadHistory();
});
