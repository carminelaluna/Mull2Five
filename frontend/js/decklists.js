/**
 * decklists.js — L'archivio pubblico delle liste.
 *
 * Le liste dei tornei conclusi che le hanno rese pubbliche: si filtrano per
 * formato, archetipo, carta, periodo e posizione, e sopra c'è il metagame delle
 * stesse liste, con l'immagine della carta sotto il puntatore e la matrice dei
 * matchup fra gli archetipi. Una tessera apre in una nuova scheda tutte le liste
 * di quel mazzo: la stessa pagina con `?deck=`, senza il metagame sopra, dove si
 * passa da un archetipo all'altro o a tutti insieme. Il nome del giocatore porta
 * al suo profilo pubblico.
 * Lo stato dei filtri vive nella querystring, come nella ricerca eventi: ogni
 * ricerca è un link da condividere.
 */
import './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { apiGet, publicGet, esc, fmtDate, fmtPercent, getSession, toast, updateAuthNav } from './catalog.js';
import { apiRequest } from './session.js';
import { bindCardPreview } from './card-preview.js';
import { renderDeck } from './deck-view.js';
import { ALL_DECKS, deckListsHref, mosaicLayout } from './mosaic.js';
import { loadGames } from './games.js';
import { getLang, t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { dayText } from './when.js';

const $ = (selector) => document.querySelector(selector);
const PER_PAGE = 25;
const DECK_PER_PAGE = 100;   // le liste di un mazzo solo: quasi sempre tutte in una pagina
const DEFAULT_DAYS = 90;
const PERIODS = [
  { value: 30, label: 'Ultimi 30 giorni' },
  { value: 90, label: 'Ultimi 3 mesi' },
  { value: 365, label: 'Ultimo anno' },
  { value: 0, label: 'Da sempre' },
];
const TOPS = [
  { value: 0, label: 'Tutte' },
  { value: 8, label: 'Top 8' },
  { value: 1, label: 'Solo i vincitori' },
];

let _formats = [];
// Il formato da cui parte la pagina: quello con più liste nel periodo. Un
// metagame di tutti i formati insieme non dice niente; "Tutti" resta per
// sfogliare le liste, e nell'indirizzo si scrive `format=tutti`.
let _defaultFormat = '';
const ALL_FORMATS = 'tutti';
let _open = null;   // la lista aperta nella finestra
const _cardImages = new Map();   // nome in minuscolo → immagine Scryfall ('' se non trovata)

/* ── Stato = querystring ───────────────────────────────────── */

function readState() {
  const q = new URLSearchParams(location.search);
  return {
    format: q.has('format') ? (q.get('format') === ALL_FORMATS ? '' : q.get('format')) : _defaultFormat,
    deck: q.get('deck'),   // null: il metagame; '': le liste senza archetipo
    archetype: q.get('archetype') || '',
    card: q.get('card') || '',
    days: q.has('days') ? +q.get('days') || 0 : DEFAULT_DAYS,
    top: +q.get('top') || 0,
    page: Math.max(1, +q.get('page') || 1),
  };
}

function writeState(state, { replace = false } = {}) {
  const q = new URLSearchParams();
  if (state.deck !== null) q.set('deck', state.deck);
  if (state.deck !== null || state.format !== _defaultFormat) q.set('format', state.format || ALL_FORMATS);
  if (state.archetype) q.set('archetype', state.archetype);
  if (state.card) q.set('card', state.card);
  if (state.days !== DEFAULT_DAYS) q.set('days', state.days);
  if (state.top) q.set('top', state.top);
  if (state.page > 1) q.set('page', state.page);
  const url = q.toString() ? `${location.pathname}?${q}` : location.pathname;
  if (replace) history.replaceState(null, '', url);
  else history.pushState(null, '', url);
}

function update(changes, options = {}) {
  writeState({ ...readState(), page: 1, ...changes }, options);
  run(options);
}

/* ── Filtri ────────────────────────────────────────────────── */

function radios(title, key, options, current) {
  const rows = options.map(({ value, label }) => `
    <label>
      <input type="radio" name="${key}" data-facet="${key}" value="${esc(value)}"
             ${String(current) === String(value) ? 'checked' : ''} />
      ${esc(tr(label))}
    </label>`).join('');
  return `<div class="facet"><h2>${esc(tr(title))}</h2>${rows}</div>`;
}

function textFacet(title, key, value, placeholder) {
  return `<div class="facet">
    <h2>${esc(tr(title))}</h2>
    <input data-text="${key}" aria-label="${esc(tr(title))}" placeholder="${esc(tr(placeholder))}" value="${esc(value)}" style="width:100%" />
  </div>`;
}

function renderFacets(state) {
  const formats = [{ value: '', label: 'Tutti' }, ..._formats.map((f) => ({ value: f, label: f }))];
  $('#facets').innerHTML = `
    ${radios('Formato', 'format', formats, state.format)}
    ${state.deck === null ? textFacet('Archetipo', 'archetype', state.archetype, 'Es. Burn') : ''}
    ${textFacet('Carta', 'card', state.card, 'Es. Lightning Bolt')}
    ${radios('Periodo', 'days', PERIODS, state.days)}
    ${radios('Posizione', 'top', TOPS, state.top)}
    <div class="facet">
      <button class="secondary" id="resetFilters" type="button" style="width:100%">${esc(tr('Azzera filtri'))}</button>
    </div>`;
  $('#facets').querySelectorAll('[data-facet]').forEach((input) => input.addEventListener('change', () => {
    const key = input.dataset.facet;
    update({ [key]: key === 'format' ? input.value : +input.value });
  }));
  $('#facets').querySelectorAll('[data-text]').forEach((input) => {
    let typing;
    input.addEventListener('input', () => {
      clearTimeout(typing);
      typing = setTimeout(() => update({ [input.dataset.text]: input.value.trim() }, { replace: true, keepFacets: true }), 350);
    });
  });
  $('#resetFilters').addEventListener('click', () => {
    history.pushState(null, '', state.deck === null ? location.pathname : `?${new URLSearchParams({ deck: state.deck })}`);
    run();
  });
}

/* ── Metagame ──────────────────────────────────────────────── */

async function renderMeta(state, current) {
  const panel = $('#metaPanel');
  if (!state.format) {
    panel.innerHTML = `
      <div class="archive-meta-head"><h2>${esc(tr('Metagame'))}</h2></div>
      <p class="muted">${esc(tr('Scegli un formato per vedere il metagame: tutti i formati insieme non dicono niente.'))}</p>`;
    panel.hidden = false;
    return;
  }
  const q = new URLSearchParams({ days: state.days });
  if (state.format) q.set('format', state.format);
  let meta;
  try { meta = await apiGet(`/decklists/meta?${q}`); } catch { meta = null; }
  if (!current()) return;
  if (!meta?.total_lists) { panel.hidden = true; return; }
  // Le carte più giocate su due colonne da cinque, sotto il mosaico.
  const cardTable = (list) => `
    <table class="meta-table">
      <thead><tr><th>${esc(tr('Carte più giocate'))}</th><th class="num">${esc(tr('Nelle liste'))}</th><th class="num">${esc(tr('Copie'))}</th></tr></thead>
      <tbody>${list.map((c) => `
        <tr>
          <td><button class="link-button meta-card" data-card="${esc(c.name)}" type="button">${esc(c.name)}</button></td>
          <td class="num">${fmtPercent(c.share)}</td>
          <td class="num">${c.copies}</td>
        </tr>`).join('')}</tbody>
    </table>`;
  const top = meta.top_cards.slice(0, 10);
  const cards = [top.slice(0, 5), top.slice(5)].filter((half) => half.length).map(cardTable).join('');
  panel.innerHTML = `
    <div class="archive-meta-head">
      <h2 class="sr-only">${esc(tr('Metagame'))}</h2>
      <span>${esc(tr('{n} liste', { n: meta.total_lists }))}${state.format ? ` · ${esc(state.format)}` : ''}</span>
    </div>
    <p class="mosaic-note">${esc(tr('La grandezza di una tessera dice quanto si gioca l\'archetipo, le barre i suoi Top 8 negli ultimi tornei. Un clic apre tutte le liste di quel mazzo in una nuova scheda.'))}</p>
    <div class="mosaic">${mosaicTiles(meta, state)}</div>
    ${allDecks(meta, state)}
    <div class="archive-meta-grid">${cards}</div>`;
  panel.hidden = false;
  panel.querySelectorAll('button[data-card]').forEach((b) => b.addEventListener('click', () => update({ card: b.dataset.card })));
  attachCardImages(panel, top.map((c) => c.name));
}

/** Sotto il mosaico, che ne mostra dieci: ogni archetipo del periodo, più le
 *  liste di tutti insieme. */
function allDecks(meta, state) {
  const link = (deck, label, lists) => `<a class="chip" target="_blank" rel="noopener"
      href="${esc(deckListsHref({ deck, format: state.format, days: state.days }))}">${esc(label)} <b>${lists}</b></a>`;
  const chips = meta.archetypes.map((a) => link(deckOf(a), a.archetype, a.lists)).join('');
  return `<h3 class="all-decks-title">${esc(tr('Tutti gli archetipi'))}</h3>
    <div class="chips all-decks">${link(ALL_DECKS, tr('Tutte le liste'), meta.total_lists)}${chips}</div>`;
}

/** Il mazzo da chiedere per un archetipo di /meta: "Non indicato" è il vuoto. */
const deckOf = (row) => (row.archetype === 'Non indicato' ? '' : row.archetype);

/** Nella scheda delle liste, il menu per passare a un altro archetipo. */
async function renderDeckPicker(state, current) {
  const q = new URLSearchParams({ days: state.days });
  if (state.format) q.set('format', state.format);
  let meta;
  try { meta = await apiGet(`/decklists/meta?${q}`); } catch { return; }   // resta il menu di prima
  if (!current()) return;
  const options = meta.archetypes.map((a) => [deckOf(a), `${tr(a.archetype)} (${a.lists})`]);
  options.unshift([ALL_DECKS, `${tr('Tutti gli archetipi')} (${meta.total_lists})`]);
  const shown = options.find(([deck]) => deck.toLowerCase() === state.deck.toLowerCase());
  // Un mazzo senza liste nel periodo scelto resta nel menu: è quello che si guarda.
  if (!shown) options.push([state.deck, `${deckTitle(state.deck)} (0)`]);
  $('#deckPick').innerHTML = options.map(([deck, label]) =>
    `<option value="${esc(deck)}" ${deck === (shown ? shown[0] : state.deck) ? 'selected' : ''}>${esc(label)}</option>`).join('');
}

/* ── Il mosaico degli archetipi ────────────────────────────── */

const MOSAIC_TILES = 10;
const TONES = ['#c6ff3d', '#35c7bf', '#e8a13c', '#7bd66f', '#ef6a5e'];

function rgba(hex, alpha) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function sparkBars(row, stages, highest) {
  if (stages.length < 2) return '';
  const bars = row.spark.map((count, i) => {
    const height = count ? Math.max(20, Math.round(count / highest * 100)) : 10;
    const title = `${fmtDate(stages[i].starts_on)} · ${stages[i].name}: ${count} top 8`;
    return `<i class="${count ? '' : 'is-zero'}" style="height:${height}%" title="${esc(title)}"></i>`;
  }).join('');
  return `<span class="tile-spark" aria-hidden="true">${bars}</span>`;
}

function mosaicTiles(meta, state) {
  const rows = meta.archetypes.slice(0, MOSAIC_TILES);
  const layout = mosaicLayout(rows.length);
  const stages = meta.stages || [];
  const highest = Math.max(1, ...rows.flatMap((row) => row.spark || []));
  return rows.map((row, i) => {
    const [cols, rowsSpan] = layout[i];
    const tone = TONES[i % TONES.length];
    const rank = String(i + 1).padStart(2, '0');
    const size = i === 0 ? 'lead' : rowsSpan === 2 ? 'tall' : cols >= 6 ? 'wide' : 'small';
    const lead = i === 0 && rows.length > 1;
    // Un pezzo per numero, così una lista sola o una vittoria sola si dicono al singolare.
    // Va a capo fra un pezzo e l'altro, mai fra il numero e la sua parola.
    const facts = [
      row.lists === 1 ? tr('1 lista') : tr('{n} liste', { n: row.lists }),
      tr('{n} top 8', { n: row.top8 }),
      row.wins === 1 ? tr('1 vittoria') : tr('{n} vittorie', { n: row.wins }),
    ].map((fact) => fact.replace(/ /g, '\u00a0')).join(' · ');
    return `<a class="mosaic-tile tile--${size}" target="_blank" rel="noopener" data-pattern="${i % 10}"
        href="${esc(deckListsHref({ deck: deckOf(row), format: state.format, days: state.days }))}"
        aria-label="${esc(tr('Apri le liste di {a} in una nuova scheda: {s}% del meta', { a: row.archetype, s: row.share.toLocaleString(getLang()) }))}"
        style="--span:${cols};--rows:${rowsSpan};--tone:${tone};--tone-a:${rgba(tone, 0.3)};--tone-b:${rgba(tone, 0.12)}">
      <span class="tile-art" aria-hidden="true"></span>
      <span class="tile-watermark" aria-hidden="true">${rank}</span>
      <span class="tile-top">
        <span class="tile-rank">${rank}</span>
        ${lead ? `<span class="tile-flag">${esc(tr('Il più giocato'))}</span>` : ''}
        <span class="tile-open" aria-hidden="true">↗</span>
      </span>
      <span class="tile-main">
        <span class="tile-name">${esc(row.archetype)}</span>
      </span>
      <span class="tile-bottom">
        <span class="tile-share"><b>${fmtPercent(row.share)}</b><small>${esc(tr('del meta'))}</small></span>
        <span class="tile-meta">${esc(facts)}</span>
        ${sparkBars(row, stages, highest)}
      </span>
    </a>`;
  }).join('');
}

/** Le immagini delle carte più giocate, per l'anteprima sotto il puntatore:
 *  una richiesta sola, e le carte già viste non si richiedono. */
async function attachCardImages(panel, names) {
  const missing = names.filter((name) => !_cardImages.has(name.toLowerCase()));
  if (missing.length) {
    try {
      const found = await apiRequest('/cards/lookup', { method: 'POST', body: JSON.stringify({ game: 'mtg', names: missing }) });
      for (const card of found || []) _cardImages.set(card.query.toLowerCase(), card.found ? card.image : '');
    } catch {
      return;   // senza Scryfall resta il nome: il filtro funziona lo stesso
    }
  }
  panel.querySelectorAll('[data-card]').forEach((button) => {
    const image = _cardImages.get(button.dataset.card.toLowerCase());
    if (image) button.dataset.image = image;
  });
}

/* ── Matrice dei matchup ───────────────────────────────────── */

/** Verde se l'archetipo in riga vince più della metà, rosso se perde: più è
 *  lontano dal 50%, più il colore è pieno. */
function matchupColor(rate) {
  const strength = (0.1 + Math.min(Math.abs(rate - 50), 50) / 50 * 0.45).toFixed(2);
  if (rate > 50) return `rgba(123, 214, 111, ${strength})`;
  if (rate < 50) return `rgba(239, 106, 94, ${strength})`;
  return 'rgba(255, 255, 255, 0.08)';
}

async function renderMatchups(state, current) {
  const panel = $('#matchupPanel');
  if (!state.format) { panel.hidden = true; return; }
  const q = new URLSearchParams({ days: state.days });
  if (state.format) q.set('format', state.format);
  let data;
  try { data = await apiGet(`/decklists/matchups?${q}`); } catch { data = null; }
  if (!current()) return;
  if (!data?.matches || data.archetypes.length < 2) { panel.hidden = true; return; }
  const cells = new Map(data.cells.map((c) => [`${c.archetype}\n${c.opponent}`, c]));
  const cell = (row, col) => {
    if (row === col) return '<td class="mirror">—</td>';
    const c = cells.get(`${row}\n${col}`);
    if (!c) return '<td></td>';
    const title = tr('{a} contro {b}: {v} vinti, {s} persi, {p} pari', { a: row, b: col, v: c.wins, s: c.losses, p: c.draws });
    return `<td style="background:${matchupColor(c.win_rate)}" title="${esc(title)}">
      <b>${Math.round(c.win_rate)}%</b><span>${c.wins}-${c.losses}${c.draws ? `-${c.draws}` : ''}</span></td>`;
  };
  const head = data.archetypes.map((name) => `<th scope="col" title="${esc(name)}"><span>${esc(name)}</span></th>`).join('');
  const rows = data.archetypes.map((row) => `
    <tr><th scope="row" title="${esc(row)}">${esc(row)}</th>${data.archetypes.map((col) => cell(row, col)).join('')}</tr>`).join('');
  panel.innerHTML = `
    <div class="archive-meta-head">
      <h2>${esc(tr('Matchup'))}</h2>
      <span class="muted">${esc(tr('{n} match fra gli archetipi più giocati', { n: data.matches }))}${state.format ? ` · ${esc(state.format)}` : ''}</span>
    </div>
    <div class="matchup-scroll">
      <table class="matchup-table">
        <thead><tr><th></th>${head}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <p class="muted matchup-note">${esc(tr('Le vittorie dell\'archetipo in riga contro quello in colonna; un pareggio vale mezza vittoria. Contano i match fra due liste dell\'archivio.'))}</p>`;
  panel.hidden = false;
}

/* ── Risultati ─────────────────────────────────────────────── */

function summarize(state, total) {
  const parts = [`<b>${esc(total)}</b> ${esc(total === 1 ? tr('lista') : tr('liste'))}`];
  if (state.format) parts.push(`${esc(tr('di'))} <b>${esc(state.format)}</b>`);
  if (state.archetype) parts.push(`${esc(tr('archetipo'))} <b>${esc(state.archetype)}</b>`);
  if (state.card) parts.push(`${esc(tr('con'))} <b>${esc(state.card)}</b>`);
  if (state.top) parts.push(`<b>${esc(state.top === 1 ? tr(total === 1 ? 'vincitrice' : 'vincitrici') : tr('nella top {n}', { n: state.top }))}</b>`);
  const period = PERIODS.find((p) => p.value === state.days)?.label || '';
  $('#filterSummary').innerHTML = `${parts.join(' ')} · ${esc(tr(period).toLowerCase())}.`;
}

function renderRows(data, state) {
  const body = $('#resultsBody');
  if (!data.items.length) {
    body.innerHTML = `<tr><td colspan="6" class="muted">${esc(tr('Nessuna lista con questi filtri. In archivio finiscono le liste dei tornei conclusi con classifica e liste pubbliche.'))}</td></tr>`;
    $('#resultsPagination').innerHTML = '';
    return;
  }
  body.innerHTML = data.items.map((d) => `
    <tr data-deck="${d.decklist_id}">
      <td class="col-pos"><span class="pos-badge${d.position === 1 ? ' first' : ''}">${d.position}°</span></td>
      <td class="col-name">${d.player_public_id
    ? `<a class="player-link" href="player.html?p=${encodeURIComponent(d.player_public_id)}" title="${esc(tr('Profilo del giocatore'))}">${esc(d.player_name)}</a>`
    : esc(d.player_name)}</td>
      <td class="col-deck">${esc(d.archetype || '—')}${d.main_count ? `<span class="col-sub">${esc(tr('{n} carte', { n: d.main_count }))}${d.side_count ? ` + ${d.side_count}` : ''}</span>` : ''}</td>
      <td class="col-event">${esc(d.tournament_name)}
        <span class="col-sub">${esc(d.format)} · ${esc(dayText(d.starts_on))}${d.store_name ? ` · ${esc(d.store_name)}` : ''} · ${esc(tr('{n} giocatori', { n: d.players }))}</span></td>
      <td class="col-score">${esc(d.record)}<span class="col-sub">${esc(tr('{n} punti', { n: d.points }))}</span></td>
      <td class="col-open"><button class="secondary" type="button">${esc(tr('Vedi lista'))}</button></td>
    </tr>`).join('');
  // Il nome del giocatore porta al suo profilo; il resto della riga apre la lista.
  body.querySelectorAll('[data-deck]').forEach((row) => row.addEventListener('click', (event) => {
    if (!event.target.closest('a')) openDeck(+row.dataset.deck);
  }));

  const pages = Math.ceil(data.total / data.per_page);
  $('#resultsPagination').innerHTML = pages <= 1 ? '' : `
    <button class="secondary" ${state.page <= 1 ? 'disabled' : ''} id="prevPage">← ${esc(tr('Prec'))}</button>
    <span class="page-info">${state.page} / ${pages}</span>
    <button class="secondary" ${state.page >= pages ? 'disabled' : ''} id="nextPage">${esc(tr('Succ'))} →</button>`;
  $('#prevPage')?.addEventListener('click', () => { writeState({ ...state, page: state.page - 1 }); run(); });
  $('#nextPage')?.addEventListener('click', () => { writeState({ ...state, page: state.page + 1 }); run(); });
}

let _runs = 0;

async function run({ keepFacets = false } = {}) {
  // Con due filtri premuti in fretta la prima risposta può arrivare per ultima: si disegna solo quella dell'ultimo.
  _runs += 1;
  const mine = _runs;
  const current = () => mine === _runs;
  const state = readState();
  if (!keepFacets) renderFacets(state);
  if (state.deck === null) {
    renderMeta(state, current);
    renderMatchups(state, current);
  } else {
    showDeckHeading(state.deck);
    renderDeckPicker(state, current);
  }
  const q = new URLSearchParams({
    days: state.days, page: state.page, per_page: state.deck === null ? PER_PAGE : DECK_PER_PAGE,
  });
  if (state.deck !== null && state.deck !== ALL_DECKS) q.set('deck', state.deck);
  for (const key of ['format', 'archetype', 'card']) if (state[key]) q.set(key, state[key]);
  if (state.top) q.set('top', state.top);
  // Con un filtro restano le righe di prima finché non arrivano le nuove.
  const body = $('#resultsBody');
  if (!body.children.length) body.innerHTML = `<tr><td colspan="6" class="muted arriving">${esc(tr('Caricamento…'))}</td></tr>`;
  body.setAttribute('aria-busy', 'true');
  try {
    const data = await apiGet(`/decklists?${q}`);
    if (!current()) return;
    summarize(state, data.total);
    renderRows(data, state);
  } catch (err) {
    if (!current()) return;
    body.innerHTML = '<tr><td colspan="6"></td></tr>';
    showFailure(body.querySelector('td'), err, () => run({ keepFacets: true }));
  } finally {
    if (current()) body.removeAttribute('aria-busy');
  }
}

/* ── La lista aperta ───────────────────────────────────────── */

async function openDeck(id) {
  const dialog = $('#deckViewDialog');
  const body = $('#deckViewBody');
  body.innerHTML = `<p class="empty">${esc(tr('Caricamento lista…'))}</p>`;
  $('#deckSave').hidden = !getSession();
  $('#deckPlayer').hidden = true;
  if (!dialog.open) dialog.showModal();
  try {
    _open = await apiGet(`/decklists/${id}`);
  } catch (err) {
    showFailure(body, err, () => openDeck(id));
    return;
  }
  $('#deckViewEyebrow').textContent = `${_open.position}° · ${_open.tournament_name}`;
  $('#deckViewTitle').textContent = `${_open.archetype || tr('Lista')} — ${_open.player_name}`;
  if (_open.player_public_id) {
    $('#deckPlayer').href = `player.html?p=${encodeURIComponent(_open.player_public_id)}`;
    $('#deckPlayer').hidden = false;
  }
  await renderDeck(body, _open.raw_text, { meta: {
    title: _open.archetype || tr('Lista'), by: _open.player_name,
    details: [`${_open.position}° / ${_open.players}`, _open.tournament_name, fmtDate(_open.starts_on), _open.format],
  } });
}

async function saveOpenDeck() {
  if (!_open) return;
  try {
    await apiRequest('/decks', {
      method: 'POST',
      body: JSON.stringify({
        name: `${_open.archetype || tr('Lista')} — ${_open.player_name}`.slice(0, 120),
        format: _open.format, archetype: _open.archetype, raw_text: _open.raw_text,
      }),
    });
    toast(tr('Salvata tra le tue liste ✓'));
  } catch (err) {
    toast(err.message || tr('Salvataggio non riuscito'));
  }
}

/* ── Init ──────────────────────────────────────────────────── */

/** Il formato con più liste nel periodo dell'indirizzo; '' se non ce n'è. */
async function mostPlayedFormat() {
  const days = new URLSearchParams(location.search).get('days') ?? DEFAULT_DAYS;
  try {
    const meta = await publicGet(`/decklists/meta?${new URLSearchParams({ days })}`);
    return meta.formats?.[0]?.format || '';
  } catch {
    return '';
  }
}

const deckTitle = (deck) => (deck === ALL_DECKS ? tr('Tutti gli archetipi') : deck || tr('Archetipo non indicato'));

/** La scheda delle liste: il mazzo in cima, accanto il menu degli archetipi e il
 *  ritorno al metagame. */
function showDeckHeading(deck) {
  const name = deckTitle(deck);
  $('#pageTitle').textContent = name;
  document.title = `${name} — ${tr('Liste')} — Mull2Five`;
  $('#deckNav').hidden = false;
}

async function init() {
  updateAuthNav();
  const { deck } = readState();
  if (deck !== null) showDeckHeading(deck);
  else $('#metaPanel').hidden = false;   // vuoto tiene il suo posto (app.css): l'elenco non salta giù
  $('#deckPick').addEventListener('change', (e) => update({ deck: e.target.value }));
  // Insieme, non una dopo l'altra: la pagina le aspetta tutte e due.
  const [games, mostPlayed] = await Promise.all([loadGames(), deck === null ? mostPlayedFormat() : '']);
  // Sealed e Draft no: le loro liste non entrano in archivio (routers/archive.py).
  const mtg = games.find((g) => g.code === 'mtg');
  _formats = (mtg?.formats || []).filter((f) => !(mtg.limited_formats || []).includes(f));
  $('#deckCopy').addEventListener('click', () => {
    if (!_open) return;
    navigator.clipboard.writeText(_open.raw_text)
      .then(() => toast(tr('Lista copiata')))
      .catch(() => toast(tr('Copia non riuscita')));
  });
  $('#deckSave').addEventListener('click', saveOpenDeck);
  bindCardPreview('.meta-card');   // l'immagine della carta sotto il puntatore
  window.addEventListener('popstate', () => run());
  if (deck === null) _defaultFormat = mostPlayed;
  run();
}

init();
