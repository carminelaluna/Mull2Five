/**
 * app.js — Home "Scopri": rail per tipo di contenuto invece di una lista piatta.
 *
 * Ogni rail ha i suoi chip di filtro rapido e un "tutti →" che porta alla ricerca
 * completa con i filtri già impostati. Chi sa cosa cerca va dritto su events.html;
 * chi non lo sa, scorre.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import {
  apiGet, askPosition, esc, eventTile, forgetPosition, loadingTiles, placeholder,
  savedPosition, seriesTile, storeTile, updateAuthNav,
} from './catalog.js';
import { t as tr } from './i18n.js';
import { countUp, morph } from './motion.js';
import { loadNextUp } from './next-up.js';

const $ = (s) => document.querySelector(s);

/* Ogni voce è un chip: etichetta + parametri di ricerca. Il primo è il default. */
const EVENT_RAILS = [
  { label: 'Tutti',        params: { days: 30 } },
  { label: 'Questa settimana', params: { days: 7 } },
  { label: 'RCQ',          params: { event_types: 'rcq', days: 180 } },
  { label: 'Prerelease',   params: { event_types: 'prerelease', days: 60 } },
  { label: 'Competitivi',  params: { rel: 'Competitive,Professional', days: 90 } },
];

const STORE_RAILS = [
  { label: 'Tutti',      params: {} },
  { label: 'Vicino a me', params: { near: true } },
  { label: 'Premium',    params: { premium_only: true } },
];

let _position = savedPosition();

function query(params) {
  const q = new URLSearchParams({ status: 'published', ...params });
  if (params.near) {
    q.delete('near');
    if (_position) { q.set('near_lat', _position.lat); q.set('near_lng', _position.lng); q.set('radius_km', 100); }
  }
  return q.toString();
}

/** Chip di una rail: aria-pressed segna l'attivo, il click ricarica solo quella rail. */
function renderChips(host, rails, active, onPick) {
  host.innerHTML = rails.map((r, i) => `
    <button class="chip" type="button" data-i="${i}" aria-pressed="${i === active}">${esc(r.label)}</button>
  `).join('');
  host.querySelectorAll('[data-i]').forEach((btn) =>
    btn.addEventListener('click', () => onPick(+btn.dataset.i)));
}

/* La prima volta una fila mostra le schede finte; cambiando chip invece restano
   quelle di prima, velate, finché arrivano le nuove: allora quelle che ci sono
   ancora scivolano al posto nuovo e le altre entrano o escono (motion.js). */
function waitOn(host) {
  if (host.querySelector('[data-vt]')) host.setAttribute('aria-busy', 'true');
  else loadingTiles(host);
}

function swap(host, update) {
  const animate = host.getAttribute('aria-busy') === 'true';
  // "morphed": da qui le schede le muove morph, non più l'entrata a cascata (app.css).
  const done = () => { host.removeAttribute('aria-busy'); if (animate) host.classList.add('morphed'); update(); };
  return animate ? morph(host, done) : done();
}

async function loadEvents(index = 0) {
  const host = $('#eventsRail');
  renderChips($('#eventsChips'), EVENT_RAILS, index, loadEvents);
  waitOn(host);
  const rail = EVENT_RAILS[index];
  try {
    const events = await apiGet('/tournaments?' + query(rail.params));
    await swap(host, () => {
      if (!events.length) emptyEvents(host, index);
      else host.innerHTML = events.slice(0, 12).map(eventTile).join('');
    });
  } catch (err) {
    host.removeAttribute('aria-busy');
    placeholder(host, `Impossibile caricare gli eventi: ${err.message}`);
  }
  const q = new URLSearchParams(rail.params);
  $('#eventsAll').href = 'events.html?' + q.toString();
}

/* Una fila vuota propone dove guardare: tutti gli eventi del mese, la ricerca
   su tre mesi, i risultati dei tornei già giocati. */
function emptyEvents(host, index) {
  const actions = [];
  if (index) actions.push(`<button class="primary" type="button" data-all>${esc(tr('Mostra tutti gli eventi del mese'))}</button>`);
  actions.push(`<a class="${index ? 'secondary' : 'primary'}" href="events.html?days=90">${esc(tr('Cerca nei prossimi tre mesi'))}</a>`);
  actions.push(`<a class="secondary" href="events.html?stato=conclusi">${esc(tr('Vedi i tornei conclusi'))}</a>`);
  host.innerHTML = `<div class="empty-guide">
      <p class="empty-guide-title">${esc(tr('Nessun evento in questa selezione.'))}</p>
      <div class="empty-guide-actions">${actions.join('')}</div></div>`;
  host.querySelector('[data-all]')?.addEventListener('click', () => loadEvents(0));
}

/* Il metagame del formato più giocato, con le quote degli archetipi: dopo le
   iscrizioni è la cosa che chi gioca cerca di più. Si guarda l'ultimo mese; con
   pochi tornei il mese può essere vuoto, e allora tre mesi o un anno. Senza
   liste in archivio la sezione non c'è. */
const META_WINDOWS = [30, 90, 365];

async function loadMeta() {
  const section = $('#metaSection');
  try {
    let days = 0;
    let format = '';
    for (const window of META_WINDOWS) {
      const all = await apiGet(`/decklists/meta?days=${window}`);
      format = all.formats?.[0]?.format || '';
      if (format) { days = window; break; }
    }
    if (!format) return;
    const meta = await apiGet(`/decklists/meta?days=${days}&format=${encodeURIComponent(format)}`);
    const top = meta.archetypes.filter((a) => a.archetype !== 'Non indicato').slice(0, 5);
    if (!top.length) return;
    const widest = Math.max(...top.map((a) => a.share));
    $('#metaTitle').textContent = tr('Metagame {formato}', { formato: format });
    $('#metaAll').href = `decklists.html?format=${encodeURIComponent(format)}`;
    $('#metaBars').innerHTML = top.map((a, i) => `
      <div class="home-meta" style="--i:${i}">
        <div class="home-meta-line"><span>${esc(a.archetype)}</span><span class="home-meta-share" data-share="${a.share}">0%</span></div>
        <div class="home-meta-track"><div class="home-meta-fill${i ? '' : ' first'}" style="width:${Math.max(4, Math.round(100 * a.share / widest))}%"></div></div>
      </div>`).join('');
    $('#metaNote').textContent = tr('Ultimi {n} giorni · {liste} liste', { n: days, liste: meta.total_lists });
    section.hidden = false;
    const decimals = (n) => (Number.isInteger(n) ? 0 : 1);
    section.querySelectorAll('[data-share]').forEach((el) => {
      const share = Number(el.dataset.share);
      countUp(el, share, { format: (n) => `${n.toFixed(decimals(share)).replace('.', ',')}%` });
    });
  } catch { /* la home senza metagame resta utile */ }
}

async function loadStores(index = 0) {
  const host = $('#storesRail');
  renderChips($('#storesChips'), STORE_RAILS, index, loadStores);
  waitOn(host);
  const params = { ...STORE_RAILS[index].params };
  const q = new URLSearchParams();
  if (params.premium_only) q.set('premium_only', 'true');
  if (params.near && _position) {
    q.set('near_lat', _position.lat); q.set('near_lng', _position.lng); q.set('radius_km', 100);
  }
  try {
    const stores = await apiGet('/organizations?' + q.toString());
    await swap(host, () => {
      if (stores.length) host.innerHTML = stores.slice(0, 12).map(storeTile).join('');
      else {
        placeholder(host, params.near && !_position
          ? 'Concedi la posizione per vedere i negozi vicini.'
          : 'Nessun negozio in questa selezione.');
      }
    });
  } catch (err) {
    host.removeAttribute('aria-busy');
    placeholder(host, `Impossibile caricare i negozi: ${err.message}`);
  }
}

async function loadSeries() {
  const host = $('#seriesRail');
  loadingTiles(host);
  try {
    const series = await apiGet('/seasons/public');
    if (!series.length) {
      // Senza circuiti la rail sparisce: meglio niente che una sezione vuota.
      $('#seriesSection').style.display = 'none';
      return;
    }
    host.innerHTML = series.slice(0, 12).map(seriesTile).join('');
  } catch {
    $('#seriesSection').style.display = 'none';
  }
}

/* ── Posizione ─────────────────────────────────────────────── */

function renderGeo() {
  const el = $('#geoBar');
  el.innerHTML = _position
    ? `<span class="dist-badge">📍 Posizione attiva</span>
       <button class="chip" id="geoForget" type="button">${esc(tr('Dimentica'))}</button>`
    : `<button class="chip" id="geoAsk" type="button">${esc(tr('📍 Usa la mia posizione'))}</button>
       <span style="color:var(--muted);font-size:.82rem">per ordinare eventi e negozi per distanza</span>`;
  $('#geoAsk')?.addEventListener('click', async () => {
    try {
      _position = await askPosition();
      renderGeo();
      loadEvents(0);
      loadStores(1);
    } catch (err) {
      el.insertAdjacentHTML('beforeend', `<span style="color:var(--danger);font-size:.82rem">${esc(err.message)}</span>`);
    }
  });
  $('#geoForget')?.addEventListener('click', () => {
    forgetPosition();
    _position = null;
    renderGeo();
    loadEvents(0);
    loadStores(0);
  });
}

onReady(() => {
  updateAuthNav();
  // I nomi delle frecce dei caroselli, che disegna il CSS (::scroll-button).
  document.querySelectorAll('.rail-scroll').forEach((rail) => {
    rail.dataset.prev = tr('Scorri indietro');
    rail.dataset.next = tr('Scorri avanti');
  });
  loadNextUp($('#nextUp'));
  loadMeta();
  renderGeo();
  loadEvents(0);
  loadStores(_position ? 1 : 0);
  loadSeries();
});
