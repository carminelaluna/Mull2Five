/**
 * event-page.js — Pagina pubblica di una manifestazione.
 *
 * Il programma di un weekend in un posto solo: main event e side event con le
 * loro date, invece di far cercare al giocatore sette tornei sparsi nel
 * calendario. Nel modello si chiama Event; "manifestazione" e il nome in
 * interfaccia, perche "evento" da noi e gia il singolo torneo.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import {
  publicGet, esc, feeNow, fewSeats, fmtDate, fmtMoney, placeLabel, seatsText, tournamentsText, typeLabel, updateAuthNav,
} from './catalog.js';
import { bigName } from './escape.js';
import { gameLabel } from './games.js';
import { t as tr } from './i18n.js';
import { showMissing, showPageFailure } from './load-failed.js';
import { tournamentRef } from './tournament-link.js';
import { capital, dayText, today } from './when.js';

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

/* Fino a tanti tornei il programma sta in uno sguardo e si vede tutto; oltre, un giorno alla volta. */
const AT_A_GLANCE = 8;

/** Un torneo nel programma è una riga, non una carta: il giorno lo dice già il titolo, e a una
    fiera si scorre per ora. Il luogo si scrive solo se i tornei non si giocano tutti nello stesso. */
function programRow(t, tellPlace) {
  const place = tellPlace ? placeLabel(t) : '';
  return `<li class="program-row">
    <span class="program-time">${esc(String(t.start_time || '—').slice(0, 5))}</span>
    <div class="program-what">
      <h3><a class="row-link" href="event.html?id=${encodeURIComponent(tournamentRef(t))}">${esc(t.name)}</a></h3>
      <p>${esc(t.format || '')} — ${esc(tr(typeLabel(t.event_type)))}${place ? ` · ${esc(place)}` : ''}
        <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span></p>
    </div>
    <span class="program-seats${fewSeats(t) ? ' few' : ''}">${esc(seatsText(t))}</span>
    <span class="program-cost">${feeNow(t) ? fmtMoney(feeNow(t)) : esc(tr('Gratis'))}</span>
  </li>`;
}

/** Il programma: con tanti tornei un pulsante per giornata. Il giorno scelto sta nell'indirizzo,
    così tornando indietro da un torneo si ritrova. */
function drawProgram(host, tournaments) {
  const days = byDay(tournaments);
  const tellPlace = new Set(tournaments.map(placeLabel)).size > 1;
  const oneAtATime = days.length > 1 && tournaments.length > AT_A_GLANCE;
  const section = ([day, list]) => `<section class="rail">
      <div class="rail-head"><h2>${esc(capital(dayText(day, { long: true })))}</h2></div>
      <ol class="program">${list.map((t) => programRow(t, tellPlace)).join('')}</ol>
    </section>`;
  if (!oneAtATime) { host.innerHTML = days.map(section).join(''); return; }

  host.innerHTML = `<div class="chips program-days" role="group" aria-label="${esc(tr('Giornate'))}">${days.map(([day, list]) =>
    `<button class="chip" type="button" data-day="${esc(day)}"><b>${esc(dayText(day))}</b> <span>${esc(tournamentsText(list.length))}</span></button>`).join('')}</div>
    <div></div>`;
  const show = (chosen) => {
    host.querySelectorAll('[data-day]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.day === chosen[0])));
    host.lastElementChild.innerHTML = section(chosen);
  };
  const asked = new URLSearchParams(location.search).get('giorno');
  show(days.find(([day]) => day === asked) || days.find(([day]) => day === today()) || days[0]);
  host.firstElementChild.addEventListener('click', (e) => {
    const day = e.target.closest('[data-day]')?.dataset.day;
    if (!day) return;
    const q = new URLSearchParams(location.search);
    q.set('giorno', day);
    history.replaceState(null, '', `${location.pathname}?${q}`);
    show(days.find(([d]) => d === day));
  });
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
  host.innerHTML = `
    <div class="profile-head">
      <div style="flex:1;min-width:240px">
        <span class="eyebrow">Manifestazione</span>
        ${bigName(ev.name)}
        ${ev.description ? `<p class="event-text" style="color:var(--muted);margin:0">${esc(ev.description)}</p>` : ''}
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
    <div id="programme"><p class="empty">Il programma non è ancora stato pubblicato.</p></div>`;
  if (giornate.length) drawProgram($('#programme'), data.tournaments);
}

onReady(() => { updateAuthNav(); load(); });
