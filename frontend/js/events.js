/**
 * events.js — Ricerca eventi con facet a sinistra e risultati a tabella.
 *
 * Lo stato dei filtri vive nella querystring: ogni ricerca è un link
 * condivisibile e il tasto indietro del browser funziona. "Salva ricerca"
 * memorizza quella querystring in locale.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { gameLabel, loadGames } from './games.js';
import { t as tr } from './i18n.js';
import { dayText } from './when.js';
import { morph } from './motion.js';
import {
  DATE_RANGES, DISTANCES, EVENT_TYPES, FORMATS, RELS,
  apiGet, askPosition, earlyBirdOn, esc, feeNow, fmtMoney, savedPosition, seatsText, typeLabel,
  updateAuthNav, placeLabel } from './catalog.js';
import { monthKey, monthRange, renderMonth } from './month-grid.js';
import { tournamentRef } from './tournament-link.js';

const $ = (s) => document.querySelector(s);
const SAVED_KEY = 'mull2five-saved-searches-v1';
const PER_PAGE = 25;

let _page = 1;
let _position = savedPosition();

/* ── Stato = querystring ───────────────────────────────────── */

function readState(search = location.search) {
  const q = new URLSearchParams(search);
  const list = (key) => (q.get(key) || '').split(',').filter(Boolean);
  return {
    games: list('games'),
    formats: list('formats'),
    event_types: list('event_types'),
    rel: list('rel'),
    days: +q.get('days') || 14,
    radius_km: q.get('radius_km') ? +q.get('radius_km') : null,
    name: q.get('name') || '',
    // "Storico" non e una pagina a parte: e questa ricerca sui tornei conclusi.
    stato: q.get('stato') === 'conclusi' ? 'conclusi' : 'programma',
    luogo: ['online', 'negozio'].includes(q.get('luogo')) ? q.get('luogo') : '',
    // Gli stessi filtri, due modi di guardarli: l'elenco e la griglia del mese.
    vista: q.get('vista') === 'mese' ? 'mese' : 'elenco',
    mese: /^\d{4}-\d{2}$/.test(q.get('mese') || '') ? q.get('mese') : monthKey(),
  };
}

const LUOGHI = [
  { value: '', label: 'Ovunque' },
  { value: 'negozio', label: 'Nei negozi' },
  { value: 'online', label: 'Online' },
];

const STATI = [
  { value: 'programma', label: 'In programma' },
  { value: 'conclusi',  label: 'Conclusi' },
];

function writeState(state, { replace = false } = {}) {
  const q = new URLSearchParams();
  for (const key of ['games', 'formats', 'event_types', 'rel']) {
    if (state[key].length) q.set(key, state[key].join(','));
  }
  q.set('days', state.days);
  if (state.radius_km) q.set('radius_km', state.radius_km);
  if (state.name) q.set('name', state.name);
  if (state.stato === 'conclusi') q.set('stato', 'conclusi');
  if (state.luogo) q.set('luogo', state.luogo);
  if (state.vista === 'mese') {
    q.set('vista', 'mese');
    q.set('mese', state.mese);
  }
  const url = `${location.pathname}?${q}`;
  if (replace) history.replaceState(null, '', url);
  else history.pushState(null, '', url);
  return q;
}

// I giochi arrivano dal backend all'avvio: formati e filtro dipendono da loro.
let _games = [];

/** I formati da proporre: quelli dei giochi scelti, o di tutti se non se ne è scelto nessuno. */
function formatChoices(state) {
  const games = state.games.length ? _games.filter((g) => state.games.includes(g.code)) : _games;
  const formats = [...new Set(games.flatMap((g) => g.formats))];
  // Senza catalogo (backend irraggiungibile) restano i formati di Magic di sempre.
  return formats.length ? formats : FORMATS;
}

function toggle(list, value) {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

/* ── Facet ─────────────────────────────────────────────────── */

function checkboxes(title, key, options, state, { limit = 6 } = {}) {
  const shown = state[`_more_${key}`] ? options : options.slice(0, limit);
  const rows = shown.map(({ value, label }) => `
    <label>
      <input type="checkbox" data-facet="${key}" value="${esc(value)}"
             ${state[key].includes(value) ? 'checked' : ''} />
      ${esc(label)}
    </label>`).join('');
  const more = options.length > limit
    ? `<button class="facet-more" type="button" data-more="${key}">
         ${esc(state[`_more_${key}`] ? tr('Mostra meno') : tr('Mostra altri {n}', { n: options.length - limit }))}
       </button>`
    : '';
  return `<div class="facet"><h3>${esc(tr(title))}</h3>${rows}${more}</div>`;
}

function radios(title, key, options, current) {
  const rows = options.map(({ value, label }) => `
    <label>
      <input type="radio" name="${key}" data-facet="${key}" value="${value}"
             ${String(current) === String(value) ? 'checked' : ''} />
      ${esc(label)}
    </label>`).join('');
  return `<div class="facet"><h3>${esc(tr(title))}</h3>${rows}</div>`;
}

function renderFacets(state) {
  const geo = _position
    ? radios('Distanza', 'radius_km', DISTANCES, state.radius_km || '')
    : `<div class="facet"><h3>${esc(tr('Distanza'))}</h3>
         <button class="chip" id="askGeo" type="button">${esc(tr('Usa la mia posizione'))}</button>
         <p style="color:var(--muted);font-size:.78rem;margin:8px 0 0">
           Serve la posizione per filtrare per distanza.</p>
       </div>`;

  $('#facets').innerHTML = `
    <div class="facet">
      <h3>${esc(tr('Nome'))}</h3>
      <input id="facetName" aria-label="${esc(tr('Nome'))}" placeholder="Cerca…" value="${esc(state.name)}" style="width:100%" />
    </div>
    ${radios('Stato', 'stato', STATI, state.stato)}
    ${radios('Dove si gioca', 'luogo', LUOGHI, state.luogo)}
    ${_games.length > 1 ? checkboxes('Gioco', 'games', _games.map((g) => ({ value: g.code, label: gameLabel(g.code) })), state) : ''}
    ${checkboxes('Tipo di evento', 'event_types', EVENT_TYPES, state)}
    ${checkboxes('Formato', 'formats', formatChoices(state).map((f) => ({ value: f, label: f })), state)}
    ${checkboxes('Livello (REL)', 'rel', RELS.map((r) => ({ value: r, label: r })), state, { limit: 3 })}
    ${state.stato === 'conclusi' || state.vista === 'mese' ? '' : radios('Periodo', 'days', DATE_RANGES, state.days)}
    ${geo}
    <div class="facet">
      <button class="secondary" id="resetFilters" type="button" style="width:100%">${esc(tr('Azzera filtri'))}</button>
      <button class="primary" id="saveSearch" type="button" style="width:100%;margin-top:6px">
        ${esc(tr('☆ Salva ricerca'))}
      </button>
    </div>`;

  $('#facets').querySelectorAll('[data-facet]').forEach((input) =>
    input.addEventListener('change', () => {
      const key = input.dataset.facet;
      const next = { ...state };
      if (input.type === 'checkbox') next[key] = toggle(state[key], input.value);
      else if (key === 'stato' || key === 'luogo') next[key] = input.value;
      else next[key] = key === 'days' ? +input.value : +input.value || null;
      _page = 1;
      writeState(next);
      run();
    }));

  $('#facets').querySelectorAll('[data-more]').forEach((btn) =>
    btn.addEventListener('click', () => {
      state[`_more_${btn.dataset.more}`] = !state[`_more_${btn.dataset.more}`];
      renderFacets(state);
    }));

  let typing;
  $('#facetName').addEventListener('input', (e) => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      _page = 1;
      writeState({ ...state, name: e.target.value.trim() }, { replace: true });
      run({ keepFocus: true });
    }, 300);
  });

  $('#resetFilters').addEventListener('click', () => {
    _page = 1;
    history.pushState(null, '', location.pathname);
    run();
  });
  $('#saveSearch').addEventListener('click', saveCurrentSearch);
  $('#askGeo')?.addEventListener('click', async () => {
    try {
      _position = await askPosition();
      run();
    } catch (err) {
      $('#askGeo').insertAdjacentHTML('afterend',
        `<p style="color:var(--danger);font-size:.78rem">${esc(err.message)}</p>`);
    }
  });
}

/* ── Riassunto in linguaggio naturale ──────────────────────── */

/* Il periodo come pezzo di frase: si traduce intero, perché "entro" e il nome
   del periodo cambiano insieme da una lingua all'altra. */
const WITHIN = {
  1: 'entro oggi', 7: 'entro una settimana', 14: 'entro due settimane',
  30: 'entro un mese', 180: 'entro sei mesi', 365: 'entro un anno',
};

/* Ogni frase passa intera da tr(), con i valori nei segnaposto: tradotta a
   pezzi restava in italiano, perché nessun pezzo è una frase del dizionario. */
function summarize(state, total) {
  const bold = (text) => `<b>${esc(text)}</b>`;
  const what = [
    state.event_types.length ? state.event_types.map((v) => tr(typeLabel(v))).join(', ') : tr('eventi di ogni tipo'),
    state.formats.length ? tr('in {formati}', { formati: state.formats.join(', ') }) : '',
    state.rel.length ? tr('a livello {livelli}', { livelli: state.rel.join('/') }) : '',
  ].filter(Boolean).join(' ');
  const near = state.radius_km && _position
    ? tr('entro {km} da te', { km: `<b>${esc(state.radius_km)} km</b>` })
    : esc(tr('ovunque'));
  const where = state.luogo === 'online' ? '<b>online</b>'
    : state.luogo === 'negozio' ? tr('{dove} nei negozi', { dove: near }) : near;
  const n = bold(total);
  if (state.stato === 'conclusi') {
    const sentence = total === 1 ? '{n} torneo concluso: {cosa} {dove}.' : '{n} tornei conclusi: {cosa} {dove}.';
    $('#filterSummary').innerHTML = tr(sentence, { n, cosa: bold(what), dove: where });
    return;
  }
  const when = WITHIN[state.days] ? tr(WITHIN[state.days]) : tr('entro {n} giorni', { n: state.days });
  const sentence = total === 1 ? '{n} risultato: {cosa} {dove}, {quando}.' : '{n} risultati: {cosa} {dove}, {quando}.';
  $('#filterSummary').innerHTML = tr(sentence, { n, cosa: bold(what), dove: where, quando: bold(when) });
}

/* ── Risultati ─────────────────────────────────────────────── */

/* Una ricerca vuota propone cosa fare invece di fermarsi a "Nessun evento":
   allargare il periodo, togliere distanza e filtri, guardare i conclusi o
   seguire un negozio. Ogni proposta è la stessa ricerca con un pezzo cambiato. */
function emptySuggestions(state) {
  const out = [];
  const finished = state.stato === 'conclusi';
  if (!finished && state.days < 30) out.push([tr('Allarga a un mese'), { ...state, days: 30 }]);
  else if (!finished && state.days < 90) out.push([tr('Allarga a tre mesi'), { ...state, days: 90 }]);
  if (state.radius_km) out.push([tr('Togli la distanza'), { ...state, radius_km: null }]);
  const filtered = ['games', 'formats', 'event_types', 'rel'].some((key) => state[key].length) || state.name || state.luogo;
  if (filtered) out.push([tr('Togli i filtri'), { ...state, games: [], formats: [], event_types: [], rel: [], name: '', luogo: '' }]);
  if (!finished) out.push([tr('Vedi i tornei conclusi'), { ...state, stato: 'conclusi' }]);
  return out;
}

function renderEmpty(body, state) {
  const suggestions = emptySuggestions(state);
  body.innerHTML = `<tr><td colspan="5"><div class="empty-guide">
      <p class="empty-guide-title">${esc(tr('Nessun evento con questi filtri.'))}</p>
      <div class="empty-guide-actions">
        ${suggestions.map(([label], i) => `<button class="${i ? 'secondary' : 'primary'}" type="button" data-suggest="${i}">${esc(label)}</button>`).join('')}
        <a class="secondary" href="stores.html">${esc(tr('Guarda i negozi vicini'))}</a>
      </div></div></td></tr>`;
  body.querySelectorAll('[data-suggest]').forEach((button) => button.addEventListener('click', () => {
    writeState(suggestions[+button.dataset.suggest][1]);
    run();
  }));
}

function renderRows(events, state) {
  const body = $('#resultsBody');
  if (!events.length) {
    renderEmpty(body, state);
    $('#resultsPagination').innerHTML = '';
    return;
  }
  const start = (_page - 1) * PER_PAGE;
  const page = events.slice(start, start + PER_PAGE);
  body.innerHTML = page.map((t) => `
    <tr data-ref="${tournamentRef(t)}" data-vt="r-${esc(tournamentRef(t))}">
      <td class="col-name">
        <a class="row-link" href="event.html?id=${tournamentRef(t)}">${esc(t.name)}</a>
        <span class="col-sub">
          <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span>
          <span class="type-badge type-${esc(t.event_type || 'other')}">${esc(typeLabel(t.event_type))}</span>
          <span class="only-phone">${esc(t.format)}</span>
          ${esc(t.rules_enforcement_level || '')}
        </span>
      </td>
      <td class="col-when">${esc(dayText(t.starts_on))}<span class="col-sub">${esc(t.start_time || '')}</span></td>
      <td class="col-format">${esc(t.format)}</td>
      <td class="col-where">${t.is_online ? '<span class="online-badge">Online</span>' : esc(placeLabel(t) || t.organization_name || '—')}
        ${t.distance_km != null ? `<span class="col-sub dist-badge">${t.distance_km} km</span>` : ''}</td>
      <td class="col-fee">${feeNow(t) ? fmtMoney(feeNow(t)) : 'Gratis'}${earlyBirdOn(t) ? ` <s>${fmtMoney(t.entry_fee_cents)}</s>` : ''}
        <span class="col-sub">${esc(seatsText(t))}</span></td>
    </tr>`).join('');
  // Il nome è un link vero (tastiera, nuova scheda); il resto della riga fa lo stesso.
  body.querySelectorAll('[data-ref]').forEach((row) => row.addEventListener('click', (event) => {
    if (!event.target.closest('a')) location.href = `event.html?id=${row.dataset.ref}`;
  }));

  const pages = Math.ceil(events.length / PER_PAGE);
  $('#resultsPagination').innerHTML = pages <= 1 ? '' : `
    <button class="secondary" ${_page <= 1 ? 'disabled' : ''} id="prevPage">${esc(tr('← Prec'))}</button>
    <span class="page-info">${_page} / ${pages}</span>
    <button class="secondary" ${_page >= pages ? 'disabled' : ''} id="nextPage">Succ →</button>`;
  $('#prevPage')?.addEventListener('click', () => { _page--; run(); });
  $('#nextPage')?.addEventListener('click', () => { _page++; run(); });
}

async function run({ keepFocus = false } = {}) {
  const state = readState();
  if (!keepFocus) renderFacets(state);
  renderSaved();

  const q = new URLSearchParams(location.search);
  q.delete('stato');
  q.delete('luogo');
  // Vista e mese sono roba nostra: il backend conosce date_from e date_to.
  q.delete('vista');
  q.delete('mese');
  if (state.luogo) q.set('online', state.luogo === 'online' ? 'true' : 'false');
  const finished = state.stato === 'conclusi';
  q.set('status', finished ? 'completed' : 'published,running');
  // Una finestra "da qui a N giorni" non ha senso guardando indietro.
  // `days` si prende dallo stato, non dall'URL: lo stato ha un valore
  // predefinito (14) e l'URL no, quindi aprendo /events.html senza parametri il
  // filtro non partiva, il backend restituiva anche il passato, e intanto il
  // riepilogo prometteva una finestra. E' l'unico parametro con un default,
  // quindi l'unico che poteva divergere.
  if (finished) q.delete('days');
  else q.set('days', state.days);
  // La griglia guarda un mese preciso, non una finestra da oggi: qui le due
  // cose si escludono, o il mese scorso tornerebbe vuoto anche quando era pieno.
  if (state.vista === 'mese') {
    const { from, to } = monthRange(state.mese);
    q.delete('days');
    q.set('date_from', from);
    q.set('date_to', to);
  }
  if (state.radius_km && _position) {
    q.set('near_lat', _position.lat);
    q.set('near_lng', _position.lng);
  } else {
    q.delete('radius_km');
  }

  const mese = state.vista === 'mese';
  const body = $('#resultsBody');
  showView(state);
  // Con dei risultati già lì si resta su quelli, velati, e poi le righe si
  // trasformano (motion.js); solo un elenco vuoto mostra le righe finte.
  const settle = !mese && !!body.querySelector('[data-vt]');
  if (settle) body.setAttribute('aria-busy', 'true');
  else if (!mese) {
    // Righe finte finché arrivano i risultati: la tabella non cambia altezza di colpo.
    body.innerHTML = Array.from({ length: 4 }, () => `<tr class="skeleton" aria-hidden="true"><td colspan="5">
      <span class="skeleton-line wide"></span><span class="skeleton-line short"></span></td></tr>`).join('');
  }
  try {
    const events = await apiGet('/tournaments?' + q.toString());
    if (mese) {
      renderMonth($('#calendarPanel'), {
        month: state.mese,
        events,
        onMonth: (key) => { writeState({ ...state, mese: key }); run(); },
      });
    } else {
      summarize(state, events.length);
      const draw = () => { body.removeAttribute('aria-busy'); renderRows(events, state); };
      if (settle) await morph(body, draw);
      else draw();
    }
  } catch (err) {
    const text = esc(tr('Errore: {msg}', { msg: err.message }));
    if (mese) $('#calendarPanel').innerHTML = `<p class="muted">${text}</p>`;
    else {
      body.removeAttribute('aria-busy');
      body.innerHTML = `<tr><td colspan="5" class="muted">${text}</td></tr>`;
    }
  }
}

/** Mostra l'elenco o la griglia, e segna quale dei due pulsanti è premuto. */
function showView(state) {
  const mese = state.vista === 'mese';
  $('#listPanel').hidden = mese;
  $('#resultsPagination').hidden = mese;
  $('#calendarPanel').hidden = !mese;
  // Il riassunto parla di finestre temporali: nella griglia il mese è già scritto.
  $('#filterSummary').hidden = mese;
  $('#viewList').setAttribute('aria-pressed', String(!mese));
  $('#viewCalendar').setAttribute('aria-pressed', String(mese));
}

/* ── Ricerche salvate ──────────────────────────────────────── */

function readSaved() {
  try { return JSON.parse(localStorage.getItem(SAVED_KEY) || '[]'); } catch { return []; }
}

function writeSaved(list) {
  try { localStorage.setItem(SAVED_KEY, JSON.stringify(list.slice(0, 8))); } catch { /* modalità privata */ }
}

function describe(state) {
  const parts = [];
  if (state.event_types.length) parts.push(state.event_types.map((v) => tr(typeLabel(v))).join('/'));
  if (state.formats.length) parts.push(state.formats.join('/'));
  if (state.radius_km) parts.push(`${state.radius_km} km`);
  const range = DATE_RANGES.find((d) => d.value === state.days);
  parts.push(range ? tr(range.label) : tr('{n} giorni', { n: state.days }));
  return parts.join(' · ');
}

function saveCurrentSearch() {
  const search = location.search || '?days=14';
  const list = readSaved().filter((s) => s.search !== search);
  list.unshift({ search });
  writeSaved(list);
  renderSaved();
}

function renderSaved() {
  const list = readSaved();
  const host = $('#savedFilters');
  if (!list.length) { host.innerHTML = ''; return; }
  host.innerHTML = '<span style="color:var(--muted);font-size:.82rem">Ricerche salvate:</span>' +
    list.map((s, i) => `
      <span class="chip saved-chip">
        <a href="${esc(s.search)}" style="color:inherit;text-decoration:none">${esc(describe(readState(s.search)))}</a>
        <button type="button" data-drop="${i}" title="Rimuovi">×</button>
      </span>`).join('');
  host.querySelectorAll('[data-drop]').forEach((btn) =>
    btn.addEventListener('click', () => {
      const list2 = readSaved();
      list2.splice(+btn.dataset.drop, 1);
      writeSaved(list2);
      renderSaved();
    }));
}

window.addEventListener('popstate', () => { _page = 1; run(); });

onReady(async () => {
  updateAuthNav();
  // I due pulsanti della vista non vengono ridisegnati: si ascoltano una volta.
  $('#viewList').addEventListener('click', () => switchView('elenco'));
  $('#viewCalendar').addEventListener('click', () => switchView('mese'));
  // Filtri e tornei partono subito: aspettando prima i giochi la pagina restava
  // vuota per una richiesta in più (18/12/2026). Con solo Magic acceso i filtri
  // sono già quelli giusti; altrimenti si ridisegnano quando arrivano i giochi.
  run();
  const before = formatChoices(readState()).join();
  _games = await loadGames();
  const state = readState();
  if (_games.length > 1 || formatChoices(state).join() !== before) renderFacets(state);
});

function switchView(vista) {
  const state = readState();
  if (state.vista === vista) return;
  _page = 1;
  writeState({ ...state, vista });
  run();
}
