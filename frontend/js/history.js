/**
 * history.js — Lo storico: l'elenco dei tornei conclusi, dal più recente.
 * Ogni torneo porta alla sua pagina, dove ci sono classifica e liste (results.js).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { apiGet, eventTile, updateAuthNav } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

let _all = [];

async function loadHistory() {
  const list = document.querySelector('#histList');
  try {
    // I tornei conclusi (status=completed). list_tournaments è pubblico.
    _all = (await apiGet('/tournaments?status=completed')) || [];
    _all.sort((a, b) => String(b.starts_on).localeCompare(String(a.starts_on)));
  } catch (err) { list.innerHTML = `<p class="empty">${esc(tr('Errore: {msg}', { msg: err.message }))}</p>`; return; }
  draw();
}

function draw() {
  const q = (document.querySelector('#histSearch').value || '').toLowerCase();
  const items = _all.filter(t => t.name.toLowerCase().includes(q));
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
