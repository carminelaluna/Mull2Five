/**
 * event-page.js — Pagina pubblica di una manifestazione.
 *
 * Il programma di un weekend in un posto solo: main event e side event con le
 * loro date, invece di far cercare al giocatore sette tornei sparsi nel
 * calendario. Nel modello si chiama Event; "manifestazione" e il nome in
 * interfaccia, perche "evento" da noi e gia il singolo torneo.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { publicGet, esc, eventTile, fmtDate, placeLabel, updateAuthNav } from './catalog.js';
import { bigName } from './escape.js';
import { t as tr } from './i18n.js';
import { showMissing, showPageFailure } from './load-failed.js';

const $ = (s) => document.querySelector(s);

/** Le tappe si leggono per giornata: a un weekend la domanda e "oggi cosa c'e?". */
function byDay(tournaments) {
  const days = new Map();
  for (const t of tournaments) {
    const key = String(t.starts_on).slice(0, 10);
    if (!days.has(key)) days.set(key, []);
    days.get(key).push(t);
  }
  return [...days.entries()].sort(([a], [b]) => a.localeCompare(b));
}

async function load() {
  const slug = new URLSearchParams(location.search).get('e');
  const host = $('#eventPage');
  if (!slug) { showMissing(host, tr('Manifestazione non indicata.')); return; }

  let data;
  try {
    data = await publicGet(`/events/by-slug/${encodeURIComponent(slug)}`);
  } catch (err) {
    showPageFailure(host, err, load);
    return;
  }

  const ev = data.event;
  document.title = `${ev.name} — Mull2Five`;
  const periodo = ev.ends_on && ev.ends_on !== ev.starts_on
    ? `${fmtDate(ev.starts_on)} → ${fmtDate(ev.ends_on)}`
    : fmtDate(ev.starts_on);

  const giornate = byDay(data.tournaments);
  const programma = giornate.length
    ? giornate.map(([day, tornei]) => `
        <section class="rail">
          <div class="rail-head"><h2>${esc(fmtDate(day))}</h2></div>
          <div class="public-events-grid">${tornei.map(eventTile).join('')}</div>
        </section>`).join('')
    : '<p class="empty">Il programma non è ancora stato pubblicato.</p>';

  host.innerHTML = `
    <div class="profile-head">
      <div style="flex:1;min-width:240px">
        <span class="eyebrow">Manifestazione</span>
        ${bigName(ev.name)}
        ${ev.description ? `<p style="color:var(--muted);margin:0">${esc(ev.description)}</p>` : ''}
        <div class="tile-meta" style="margin-top:8px">
          <span>${esc(periodo)}</span>
          ${placeLabel(ev) ? `<span>${esc(placeLabel(ev))}</span>` : ''}
          ${ev.organization_slug
            ? `<a class="secondary-link" href="store.html?s=${esc(ev.organization_slug)}">Il negozio ↗</a>`
            : ''}
        </div>
        <div class="profile-stats">
          <div class="profile-stat"><strong>${ev.tournament_count}</strong><span>${esc(ev.tournament_count === 1 ? tr('tappa') : tr('tappe'))}</span></div>
          <div class="profile-stat"><strong>${giornate.length}</strong><span>${esc(giornate.length === 1 ? tr('giornata') : tr('giornate'))}</span></div>
        </div>
      </div>
    </div>
    ${programma}`;
}

onReady(() => { updateAuthNav(); load(); });
