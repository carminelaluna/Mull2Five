/**
 * organizer.js — Back-office organizzatore 100% online (nessun localStorage).
 *
 * Tutto passa dal backend: creazione/gestione tornei, iscritti (walk-in, check-in,
 * pagamento contanti, drop), classifica, report incassi. Accessibile da più PC:
 * ogni postazione vede gli stessi dati in tempo reale (refresh su ogni azione).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { EVENT_TYPES, fmtPercent, RELS, seatsText, stagesText, toast, typeLabel, updateAuthNav } from './catalog.js';
import { mountConsole } from './console.js';
import { renderDeck } from './deck-view.js';
import { cityInput } from './city-input.js';
import { bindDeckName, deckNamePicker, deckNameValue, fillDeckNames, focusDeckName } from './deck-name.js';
import { esc } from './escape.js';
import { orWhenMissing, showFailure } from './load-failed.js';
import { bindFormatPicker, formatOptions, formatPicker, formatValue, setFormatValue } from './formats.js';
import { gameInfo, gameLabel, loadGames, tiebreakerColumns } from './games.js';
import './payment-options.js';   // nasconde Stripe e PayPal se sul sito sono spenti
import { t as tr } from './i18n.js';
import { dayText, whenText } from './when.js';
import { $, apiFetch, fmtDate, isScreen, money, session, setScreen, startDraw } from './organizer-common.js';
import { myLocations, myStore, renderNegozio, setStoreReload } from './organizer-store.js';
import { renderFieldsEditor } from './organizer-fields.js';
import { leaveCircuits, renderCircuiti, setCircuitSource } from './organizer-circuits.js';
import { apiDownload, syncRole } from './session.js';
import { withRenamed } from './saved-decks.js';
import { confirmStart } from './start-check.js';
import { isTournament, tournamentRef } from './tournament-link.js';

// Ricaricare i tornei dopo un cambio di negozio lo sa fare solo questo file.
setStoreReload(loadTournaments);
// I circuiti scelgono fra i tornei già caricati qui, e li ricaricano dopo una modifica.
setCircuitSource(() => _tournaments, loadTournaments);
let _section = 'eventi';     // eventi | manifestazioni | circuiti | community | negozio
let _myStores = new Map();   // slug -> ruolo, nei negozi di cui si fa parte
let _canCreate = true;       // si può creare un torneo nel negozio per cui si lavora
let _suspendSlug = null;     // il negozio del torneo aperto, se lo si gestisce: da lì si sospende
let _byesEditable = false;   // i bye si assegnano prima dell'inizio, e solo se ci sono turni
let _tab = 'giocatori';      // sezione attiva DENTRO un evento
let _tagEventId = null;      // da quale evento pescare i giocatori in Community
let _tournaments = [];
let _loadError = null;       // l'ultimo caricamento dei tornei non è riuscito
let _activeId = null;        // evento aperto; null = lista eventi
let _showCancelled = false;  // gli annullati, in fondo alla lista, partono chiusi

/* Le sezioni dentro un evento. Meno di prima: classifica e report erano due
   letture degli stessi dati e stanno insieme sotto "Risultati". */
const EVENT_TABS = [
  { id: 'regia',      label: 'Regia' },
  { id: 'giocatori',  label: 'Giocatori' },
  { id: 'annunci',    label: 'Annunci' },
  { id: 'staff',      label: 'Staff' },
  { id: 'impostazioni', label: 'Impostazioni' },
  { id: 'risultati',  label: 'Risultati' },
];

/* Un giocatore che arriva qui (link vecchio, indirizzo scritto a mano) non
   vede una pagina vuota: gli si dice perché, e dove andare. La pagina parte
   nascosta (organizer.html): le sezioni non si vedono nemmeno per un attimo. */
function organizerOnly() {
  const main = document.querySelector('main');
  main.hidden = false;
  if (['organizer', 'admin'].includes(session.role)) return true;
  main.innerHTML = `<div class="status-page">
    <div>
      <h1>${esc(tr('Questa parte è di chi organizza'))}</h1>
      <p class="muted">${esc(tr('Il tuo account è da giocatore. Se organizzi tornei, chiedi di abilitarlo.'))}</p>
      <div class="hero-cta">
        <a class="primary" href="events.html">${esc(tr('Trova un torneo'))}</a>
        <a class="secondary" href="account.html?organizza=1">${esc(tr('Chiedi di organizzare'))}</a>
      </div>
    </div>
  </div>`;
  return false;
}

async function init() {
  if (session.role === 'player' && await syncRole()) { location.reload(); return; }   // abilitato da poco
  if (!organizerOnly()) return;
  updateAuthNav();   // il menu sul nome, come nel resto del sito

  // La sezione accesa si vede in due posti: la barra, e da telefono il menu a tendina.
  const navSelect = $('#boNavSelect');
  const markSection = (button) => {
    document.querySelectorAll('.bo-nav-item').forEach((x) => x.classList.toggle('active', x === button));
    if (navSelect) navSelect.value = button.dataset.section;
  };
  document.querySelectorAll('.bo-nav-item').forEach(b =>
    b.addEventListener('click', () => {
      _section = b.dataset.section;
      _activeId = null;            // cambiando sezione si esce dall'evento
      _openEventId = null;
      leaveCircuits();
      markSection(b);
      render();
    }));
  navSelect?.addEventListener('change', () =>
    document.querySelector(`.bo-nav-item[data-section="${CSS.escape(navSelect.value)}"]`)?.click());

  // ?sezione=negozio apre il Negozio: ci si torna da Stripe dopo aver collegato l'account.
  const params = new URLSearchParams(location.search);
  const section = document.querySelector(`.bo-nav-item[data-section="${CSS.escape(params.get('sezione') || '')}"]`);
  if (section) {
    _section = section.dataset.section;
    markSection(section);
  }
  // ?t=… apre direttamente quell'evento: ci si arriva dai link della regia.
  const wanted = params.get('t');
  await loadTournaments();
  // Passa da openEvent, cosi il link profondo prende la stessa scheda di default
  // di un clic sulla scheda dell'evento.
  const linked = _tournaments.find((t) => isTournament(t, wanted));
  if (linked) openEvent(linked.id);
  // Un organizzatore nuovo parte dal nome del suo negozio, e lo può saltare:
  // sennò il negozio nasce col primo torneo, col nome dell'account.
  // Se il caricamento non è riuscito non lo sappiamo: niente "apri il tuo negozio" a chi ce l'ha.
  else if (!_loadError && !section && session.role === 'organizer' && !_myStores.size && !_tournaments.length) {
    document.querySelector('.bo-nav-item[data-section="negozio"]').click();
  } else {
    render();
    if (params.has('nuovo')) newEventFromHome(params);
  }
}

/* Dalla home, "Crea questo torneo": il modulo si apre con le scelte già scritte. */
async function newEventFromHome(params) {
  history.replaceState(null, '', location.pathname);   // ricaricando non si riapre
  openNewEventDialog();
  await loadGames();   // i formati della tendina arrivano da lì
  if (params.get('formato')) setFormatValue('nFormat', params.get('formato'));
  if (params.get('giocatori')) $('#nCap').value = params.get('giocatori');
  if (params.get('ora')) $('#nTime').value = params.get('ora');
}

const STAFF_LABEL = { head_judge: 'capojudge', scorekeeper: 'scorekeeper', judge: 'judge' };

const isClosed = (t) => ['completed', 'cancelled'].includes(t.status);

// tournament_id -> avvisi. Riempita dalla lista, aggiornata entrando nel torneo.
let _warnings = {};

async function loadTournaments() {
  let loaded;
  try {
    loaded = await Promise.all([
      apiFetch('/tournaments/mine?working=true'),
      // Solo chi organizza ha avvisi: a un judge l'endpoint dice di no, ed e giusto.
      apiFetch('/tournaments/warnings/mine').catch(orWhenMissing({})),
      apiFetch('/organizations/memberships').catch(orWhenMissing([])),
    ]);
  } catch (err) {
    _loadError = err;   // resta l'elenco di prima, e la lista degli eventi lo dice
    return;
  }
  _loadError = null;
  const [tournaments, warnings, stores] = loaded;
  _myStores = new Map((stores || []).map((s) => [s.slug, s.role]));
  // I tornei li crea il titolare: lo decide il server, qui si tolgono i pulsanti.
  const current = (stores || []).find((s) => s.current);
  const roles = current ? [current.role] : [..._myStores.values()];
  _canCreate = session?.role === 'admin' || !roles.length || roles.includes('owner');
  _tournaments = tournaments || [];
  _warnings = warnings || {};
  _tournaments.sort((a, b) => String(b.starts_on).localeCompare(String(a.starts_on)));
}

/** Un avviso nella lingua di chi legge: il server manda la frase e i suoi valori. */
const warningText = (w) => (w.text ? tr(w.text, w.params) : w.message);

/** Il contatore sulle schede conta solo gli avvisi veri: le note restano dentro
    il torneo, altrimenti i badge si accendono ovunque e si smette di guardarli. */
function warnChip(list) {
  const real = (list || []).filter(w => w.level === 'warn');
  if (!real.length) return '';
  return `<span class="warn-chip" title="${esc(real.map(warningText).join('\n'))}">⚠ ${esc(real.length === 1 ? tr('1 avviso') : tr('{n} avvisi', { n: real.length }))}</span>`;
}

function activeT() { return _tournaments.find(t => String(t.id) === String(_activeId)); }

/* Non si sceglie più (tolto il 02/12/2026): resta per i tornei nati così. */
const registrationOnly = (t) => t?.structure === 'registration_only';

/* Senza turni la regia e i risultati non hanno niente da mostrare. */
const tabsFor = (t) => (registrationOnly(t)
  ? EVENT_TABS.filter((x) => !['regia', 'risultati'].includes(x.id))
  : EVENT_TABS);

/** Entra in un evento e mostra le sue sezioni. */
function openEvent(id, tab = null) {
  const t = _tournaments.find(x => String(x.id) === String(id));
  tab = tab || (t?.status === 'running' && !registrationOnly(t) ? 'regia' : 'giocatori');
  _activeId = String(id);
  _tab = tab;
  render();
}

function closeEvent() {
  stopConsole();
  _activeId = null;
  render();
}

/* Avviare si può dalla lista degli eventi e da dentro il torneo, in ogni scheda. */
function startButtons(t) {
  if (!canStart(t)) return '';
  return `<button class="mini-button active" data-act="start" data-id="${t.id}" type="button">${esc(tr('▶ Avvia'))}</button>${startByHand(t)}`;
}

function canStart(t) {
  return t.status === 'published' && !registrationOnly(t) && t.can_manage;
}

function startByHand(t, cls = 'mini-button') {
  const role = cls === 'row-menu-item' ? ' role="menuitem"' : '';
  return (t.team_size || 1) <= 1
    ? `<button class="${cls}"${role} data-act="start-hand" data-id="${t.id}" type="button" title="${esc(tr('Il primo turno lo scrivi tu dalla Regia, per esempio copiandolo da EventLink'))}">${esc(tr('▶ Avvia a mano'))}</button>`
    : '';
}

function renderCrumb() {
  const t = activeT();
  const crumb = $('#boCrumb');
  const tabs = $('#boEventTabs');
  if (!t) {
    crumb.style.display = 'none';
    tabs.style.display = 'none';
    renderWarnings(null);
    return;
  }
  crumb.style.display = '';
  crumb.innerHTML = `
    <button class="bo-back" id="boBack" type="button">${esc(tr('← Eventi'))}</button>
    <div class="bo-crumb-title">
      <strong>${esc(t.name)}</strong>
      <span class="muted">${esc(t.format)} · ${esc(whenText(t))} · ${esc(t.registered_players === 1 ? tr('1 iscritto') : tr('{n} iscritti', { n: t.registered_players }))}
        <span class="pill ${statusTone(t.status)}">${esc(statusLabel(t.status))}</span></span>
    </div>
    <div class="bo-crumb-actions">
      ${startButtons(t)}
      ${registrationOnly(t) ? '' : `<a class="mini-button" href="display.html?t=${tournamentRef(t)}" target="_blank" rel="noopener">${esc(tr('Schermo abbinamenti'))}</a>`}
      <a class="mini-button" href="event.html?id=${tournamentRef(t)}" target="_blank" rel="noopener">${esc(tr('Pagina pubblica'))} ↗</a>
      ${isClosed(t) ? '' : `<a class="mini-button" href="qr.html?t=${tournamentRef(t)}" target="_blank" rel="noopener"
         title="${esc(tr('Il QR che apre l\'iscrizione: da stampare per il banco o da condividere'))}">${esc(tr('QR iscrizione'))}</a>`}
      ${isClosed(t) ? `<a class="mini-button" href="coverage.html?t=${tournamentRef(t)}" target="_blank" rel="noopener">Scheda da pubblicare</a>` : ''}
    </div>`;
  $('#boBack').addEventListener('click', closeEvent);
  crumb.querySelectorAll('[data-act]').forEach(b =>
    b.addEventListener('click', () => tournamentAction(b.dataset.act, b.dataset.id)));

  tabs.style.display = '';
  if (!tabsFor(t).some((x) => x.id === _tab)) _tab = 'giocatori';
  tabs.innerHTML = tabsFor(t).map(x =>
    `<button class="bo-tab${x.id === _tab ? ' active' : ''}" data-tab="${x.id}" type="button">${esc(x.label)}</button>`
  ).join('');
  tabs.querySelectorAll('[data-tab]').forEach(b =>
    b.addEventListener('click', () => { _tab = b.dataset.tab; render(); }));
  renderWarnings(t);
}

/* Gli avvisi del torneo aperto, sopra ogni scheda. Si rileggono a ogni cambio
   di scheda perche a scioglierli e proprio quello che si fa qui dentro:
   nominare un capojudge, spostare la scadenza delle liste. */
const WARNING_ACTIONS = {
  no_head_judge:                 { tab: 'staff',     label: 'Apri Staff' },
  suspended_players:             { tab: 'giocatori', label: 'Apri Giocatori' },
  missing_decklists:             { tab: 'annunci',   label: 'Manda un annuncio' },
  decklist_deadline_after_start: { tab: 'giocatori', label: 'Apri Giocatori' },
  decklists_closed:              { tab: 'giocatori', label: 'Apri Giocatori' },
};

async function renderWarnings(t) {
  const box = $('#boWarnings');
  // Su un torneo annullato mancano i comandi per giocarlo: qui si dice perché.
  if (t?.status === 'cancelled') {
    box.style.display = '';
    box.innerHTML = `<div class="bo-warning info">
      <span class="bo-warning-icon" aria-hidden="true">ℹ</span>
      <span class="bo-warning-text">${esc(tr('Torneo annullato: non si può più avviare. Per giocarlo, duplicalo dalla lista degli eventi.'))}</span>
    </div>`;
    return;
  }
  // Gli avvisi sono di chi organizza: un judge nel back-office non li vede.
  if (!t || isClosed(t) || !t.can_manage) {
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }
  let warnings;
  try {
    warnings = (await apiFetch(`/tournaments/${t.id}/warnings`)) || [];
  } catch (err) {
    box.style.display = '';
    box.innerHTML = `<div class="bo-warning info"><span class="bo-warning-text">Avvisi non disponibili: ${esc(err.message)}</span></div>`;
    return;
  }
  if (String(_activeId) !== String(t.id)) return;   // nel frattempo si e cambiato torneo
  _warnings[t.id] = warnings;
  box.style.display = warnings.length ? '' : 'none';
  box.innerHTML = warnings.map(w => {
    const azione = WARNING_ACTIONS[w.code];
    return `
      <div class="bo-warning ${w.level === 'warn' ? 'warn' : 'info'}">
        <span class="bo-warning-icon" aria-hidden="true">${w.level === 'warn' ? '⚠' : 'ℹ'}</span>
        <span class="bo-warning-text">${esc(warningText(w))}</span>
        ${azione && _tab !== azione.tab
          ? `<button class="mini-button" data-warn-tab="${azione.tab}" type="button">${esc(azione.label)}</button>`
          : ''}
      </div>`;
  }).join('');
  box.querySelectorAll('[data-warn-tab]').forEach(b =>
    b.addEventListener('click', () => { _tab = b.dataset.warnTab; render(); }));
}

const STATUS_LABEL = {
  draft: 'Bozza', published: 'Aperto', running: 'In corso',
  completed: 'Concluso', cancelled: 'Annullato',
};
const statusLabel = (s) => STATUS_LABEL[s] || s;
// Il colore dice cosa guardare: in corso adesso, o bozza che nessuno vede. Il resto è normale.
const statusTone = (s) => ({ running: 'ok', draft: 'warn' }[s] || '');

let _console = null;

const tabScreen = (id, tab) => `${id}/${tab}`;

/* La console tiene due intervalli attivi: senza spegnerla continuerebbe a
   riscrivere un pannello che non esiste piu. */
function stopConsole() {
  _console?.destroy();
  _console = null;
}

async function reloadTournaments() { await loadTournaments(); render(); }

function render() {
  if (_tab !== 'regia' || !_activeId) stopConsole();
  renderCrumb();   // può cambiare scheda: prima di dire quale è aperta
  setScreen(_section !== 'eventi' ? _section : _activeId ? tabScreen(_activeId, _tab) : 'eventi');
  // Senza i tornei nessuna sezione è vera, tranne il negozio che ne fa a meno.
  if (_loadError && !_tournaments.length && _section !== 'negozio') return showFailure($('#panel'), _loadError, reloadTournaments);
  if (_section === 'manifestazioni') return renderManifestazioni();
  if (_section === 'circuiti')  return renderCircuiti();
  if (_section === 'community') return renderTag();
  if (_section === 'negozio')   return renderNegozio();
  if (!_activeId)               return renderEventList();
  if (_tab === 'regia')         return renderRegia();
  if (_tab === 'giocatori')     return renderGiocatori();
  if (_tab === 'annunci')       return renderAnnunci();
  if (_tab === 'staff')         return renderStaff();
  if (_tab === 'impostazioni')  return renderImpostazioni();
  if (_tab === 'risultati')     return renderRisultati();
}

/* ── REGIA ───────────────────────────────────────────────
   La stessa console di control.html, qui dentro l'evento: chi gestisce il
   torneo non deve cambiare scheda per far partire un timer. I link agli schermi
   pubblici restano fuori: in back-office ci sono gia nella briciola. */
function renderRegia() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  if (_console?.tournamentId === String(t.id) && $('#panel').querySelector('.ctl-console')) return;
  stopConsole();
  _console = mountConsole($('#panel'), t.id, {
    screenLinks: false,
    onStatusChange: async () => { await loadTournaments(); render(); },
  });
}

/* ── EVENTI (livello 0) ──────────────────────────────────
   La prima cosa che vedi sono i tuoi eventi, non un form da quindici campi:
   quello sta in una modale dietro "Nuovo evento". */

/** Quale della serie è: "Serie 3/8", contando le date dei tornei che si vedono. */
function seriesInfo(t) {
  if (!t.series_id) return null;
  const series = _tournaments.filter((x) => x.series_id === t.series_id)
    .sort((a, b) => String(a.starts_on).localeCompare(String(b.starts_on)));
  return { position: series.findIndex((x) => x.id === t.id) + 1, total: series.length };
}

/** I tornei della serie dopo questo, non ancora iniziati: le modifiche possono andare anche a loro. */
function followingInSeries(t) {
  if (!t.series_id) return [];
  return _tournaments.filter((x) => x.series_id === t.series_id && x.id !== t.id
    && String(x.starts_on) > String(t.starts_on) && ['draft', 'published'].includes(x.status));
}

/** Duplicare e ripetere creano un torneo: lo fa il titolare di quel negozio. */
function canCopy(t) {
  if (!t.can_manage) return false;
  const role = _myStores.get(t.organization_slug);
  return session?.role === 'admin' || (role ? role === 'owner' : _canCreate);
}

function eventCard(t) {
  const series = seriesInfo(t);
  return `
    <article class="bo-event" data-open="${t.id}">
      <div class="bo-event-main">
        <div class="tile-meta">
          <span class="type-badge type-${esc(t.event_type || 'other')}">${esc(typeLabel(t.event_type))}</span>
          <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span>
          <span class="pill ${statusTone(t.status)}">${esc(statusLabel(t.status))}</span>
          ${warnChip(_warnings[t.id])}
          ${series ? `<span class="pill">${esc(tr('Serie {n}/{tot}', { n: series.position, tot: series.total }))}</span>` : ''}
        </div>
        <div class="bo-event-name">${esc(t.name)}</div>
        <div class="tile-meta">
          <span>${esc(dayText(t.starts_on))}${t.start_time ? ' · ' + esc(t.start_time) : ''}</span>
          <span>${esc(t.format)}</span>
          <span>${esc(isClosed(t) || t.status === 'running'
            ? tr('{n} giocatori su {tot}', { n: t.registered_players, tot: t.capacity })
            : tr('{n}/{tot} iscritti · {posti}', { n: t.registered_players, tot: t.capacity, posti: seatsText(t) }))}</span>
        </div>
      </div>
      <div class="bo-event-actions row-actions">
        ${mainAction(t)}
        ${moreMenu(t)}
      </div>
    </article>`;
}

/* Ogni riga ha un pulsante solo, quello che serve adesso: prima della data si
   avvia, durante si va in Regia, dopo si guardano i risultati. Il resto sta nel
   menu "⋯", con Elimina in fondo: otto pulsanti uguali andavano letti tutti per
   trovare quello giusto (feedback dei primi negozi, 18/12/2026). */
function mainAction(t) {
  const button = (act, label, cls = 'primary') =>
    `<button class="${cls} row-main" data-act="${act}" data-id="${t.id}" type="button">${esc(label)}</button>`;
  if (canStart(t)) return button('start', tr('▶ Avvia'));
  if (t.status === 'running') return button('open-regia', registrationOnly(t) ? tr('Apri il torneo') : tr('Apri la Regia'));
  if (t.status === 'completed') return button('open-risultati', tr('Vedi risultati'), 'secondary');
  if (t.status === 'cancelled') return '';
  return button('edit', tr('Modifica'), 'secondary');
}

function moreMenu(t) {
  const item = (act, label, danger = false) =>
    `<button class="row-menu-item${danger ? ' danger' : ''}" role="menuitem" data-act="${act}" data-id="${t.id}" type="button">${esc(label)}</button>`;
  const items = [];
  if (canStart(t)) items.push(startByHand(t, 'row-menu-item'));
  if (canStart(t) || t.status !== 'draft') items.push(item('edit', tr('Modifica')));
  if (canCopy(t)) items.push(item('dup', tr('Duplica')), item('repeat', tr('Ripeti…')), item('tpl', tr('★ Modello')));
  if (!isClosed(t)) items.push('<hr>', item('close', tr('Chiudi')), item('del', tr('Elimina'), true));
  const shown = items.filter(Boolean);
  if (!shown.length || (shown.length === 1 && shown[0] === '<hr>')) return '';
  return `<details class="row-menu">
      <summary class="mini-button" aria-label="${esc(tr('Altre azioni'))}" title="${esc(tr('Altre azioni'))}">⋯</summary>
      <div class="row-menu-list" role="menu">${shown.join('')}</div>
    </details>`;
}

function renderEventList() {
  const active = _tournaments.filter(t => !isClosed(t));
  const finished = _tournaments.filter(t => t.status === 'completed');
  const cancelled = _tournaments.filter(t => t.status === 'cancelled');

  $('#panel').innerHTML = `
    <div id="boFailed"></div>
    <div class="bo-head">
      <h2>${esc(tr('I tuoi eventi'))}</h2>
      ${_canCreate ? `<div class="row-actions">
        <button class="secondary" id="boImport" type="button">${esc(tr('Importa calendario'))}</button>
        <button class="primary" id="boNew" type="button">${esc(tr('+ Nuovo evento'))}</button>
      </div>` : `<span class="muted">${esc(tr('I tornei del negozio li crea il titolare: tu li gestisci.'))}</span>`}
    </div>

    ${active.length
      ? `<div class="bo-event-list">${active.map(eventCard).join('')}</div>`
      : `<p class="empty">${esc(_canCreate ? tr('Nessun evento in corso. Creane uno con "Nuovo evento".') : tr('Nessun evento in corso.'))}</p>`}

    ${finished.length ? `
      <h2 class="rail-sub">${esc(tr('Conclusi'))}</h2>
      <p class="muted" style="margin:-6px 0 12px;font-size:.85rem">
        Restano consultabili e non si possono eliminare: sono lo storico del negozio.</p>
      <div class="bo-event-list">${finished.map(eventCard).join('')}</div>` : ''}

    ${cancelled.length ? `
      <details class="bo-more bo-cancelled" id="boCancelled"${_showCancelled ? ' open' : ''}>
        <summary>${esc(tr('Annullati ({n})', { n: cancelled.length }))}</summary>
        <p class="muted">${esc(tr('Non si giocano e sono fuori dal calendario. Iscrizioni e pagamenti si conservano per le ricevute.'))}</p>
        <div class="bo-event-list">${cancelled.map(eventCard).join('')}</div>
      </details>` : ''}`;

  if (_loadError) showFailure($('#boFailed'), _loadError, reloadTournaments);
  // Chi torna da un annullato ritrova l'elenco come l'aveva lasciato.
  $('#boCancelled')?.addEventListener('toggle', (e) => { _showCancelled = e.target.open; });
  $('#boNew')?.addEventListener('click', openNewEventDialog);
  $('#boImport')?.addEventListener('click', openScheduleImportDialog);
  $('#panel').querySelectorAll('[data-open]').forEach(card =>
    card.addEventListener('click', (e) => {
      // I pulsanti dentro la scheda hanno la precedenza sull'apertura.
      if (e.target.closest('[data-act], a, .row-menu')) return;
      openEvent(card.dataset.open);
    }));
  $('#panel').querySelectorAll('[data-act]').forEach(b =>
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      b.closest('details')?.removeAttribute('open');
      const tab = b.dataset.act.startsWith('open-') ? b.dataset.act.slice(5) : '';
      if (tab) openEvent(b.dataset.id, tab);
      else tournamentAction(b.dataset.act, b.dataset.id);
    }));
  closeRowMenusOutside($('#panel'));
}

/* Un menu "⋯" alla volta, e si chiude con un clic fuori o con Esc. */
function closeRowMenusOutside(root) {
  const menus = [...root.querySelectorAll('.row-menu')];
  menus.forEach((menu) => menu.addEventListener('toggle', () => {
    if (menu.open) menus.forEach((other) => { if (other !== menu) other.removeAttribute('open'); });
  }));
  if (closeRowMenusOutside.bound) return;
  closeRowMenusOutside.bound = true;
  document.addEventListener('click', (e) => {
    document.querySelectorAll('.row-menu[open]').forEach((menu) => { if (!menu.contains(e.target)) menu.removeAttribute('open'); });
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') document.querySelectorAll('.row-menu[open]').forEach((menu) => menu.removeAttribute('open'));
  });
}

function openNewEventDialog() {
  const dlg = $('#newEventDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header>
        <div><span class="eyebrow">Evento</span><h2>${esc(tr('Nuovo evento'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button>
      </header>
      <div class="bo-grid">
        <label style="grid-column:1/-1" id="nTemplateWrap" hidden>${esc(tr('Parti da un modello'))}
          <span style="display:flex;gap:8px;align-items:center">
            <select id="nTemplate" style="flex:1"></select>
            <button class="mini-button" id="nTemplateDel" type="button"
                    style="color:var(--danger)">${esc(tr('Elimina modello'))}</button>
          </span>
        </label>
        <label>Nome<input id="nName" required placeholder="RCQ Modern" /></label>
        <label id="nGameWrap">${esc(tr('Gioco'))}<select id="nGame"></select></label>
        <label>Formato${formatPicker('nFormat', ['Modern'], 'Modern')}</label>
        <label>Tipo evento<select id="nType">
          ${EVENT_TYPES.map(t => `<option value="${t.value}">${esc(t.label)}</option>`).join('')}
        </select></label>
        <label>Livello (REL)<select id="nRel">
          ${RELS.map(r => `<option ${r === 'Competitive' ? 'selected' : ''}>${esc(r)}</option>`).join('')}
        </select></label>
        <div id="nPlace" style="display:contents">
          <label style="grid-column:1/-1;display:none" id="nLocationWrap">${esc(tr('Sede'))}<select id="nLocation"></select></label>
          <label id="nVenueWrap">Luogo<input id="nVenue" maxlength="180" placeholder="${esc(tr('Nome del locale'))}" /></label>
          <label id="nCityWrap">${esc(tr('Città'))}<input id="nCity" maxlength="120" placeholder="Milano" /></label>
        </div>
        <label class="bo-check" style="grid-column:1/-1"><input id="nOnline" type="checkbox"  /> ${esc(tr('Torneo online (MTG Arena, Magic Online, SpellTable…)'))}</label>
        <div class="bo-pair" id="nOnlineFields" style="display:none">
          <label id="nPlatformWrap">${esc(tr('Piattaforma'))}<select id="nPlatform"></select></label>
          <label id="nLinkWrap">${esc(tr('Link per gli iscritti'))}<input id="nLink" type="url" placeholder="${esc(tr('Discord, SpellTable… https://'))}" value="" /></label>
        </div>
        <label>Data<input id="nDate" type="date" required /></label>
        <label>Orario inizio<input id="nTime" type="time" required value="20:00" /></label>
        <label>Capienza<input id="nCap" type="number" min="2" value="64" /></label>
        <label>Quota €<input id="nFee" type="number" min="0" step="0.01" value="25" /></label>
      </div>
      <details class="bo-more">
        <summary>${esc(tr('Opzioni avanzate'))}</summary>
        <div class="bo-grid" style="margin-top:10px">
          <label class="bo-check"><input id="nDeck" type="checkbox" checked /> Lista obbligatoria</label>
          <label class="bo-check"><input id="nAtEvent" type="checkbox" checked /> Pagamento al banco</label>
          <label class="bo-check pay-online"><input id="nStripe" type="checkbox" /> Online Stripe</label>
          <label class="bo-check pay-online"><input id="nPaypal" type="checkbox" /> Online PayPal</label>
          <label class="bo-check"><input id="nPairPub" type="checkbox" checked /> Abbinamenti pubblici</label>
          <label class="bo-check"><input id="nStandPub" type="checkbox" checked /> Classifica pubblica</label>
          <label class="bo-check"><input id="nDeckPub" type="checkbox" checked /> Liste pubbliche a fine torneo</label>
          <label class="bo-check"><input id="nIds" type="checkbox" checked /> ${esc(tr('Patte intenzionali'))}</label>
          <label class="span-2">${esc(tr('ID evento (EventLink)'))}<input id="nSanction" maxlength="60" placeholder="${esc(tr('se è un evento ufficiale'))}" /></label>
          <!-- Early bird, match in svizzera e formula non si scelgono più: tolti
               dalla creazione il 24/11/2026 e dalle Impostazioni il 25/11.
               Restano nascosti i due valori che il gioco o un modello possono
               portare: il formato dei match e la grandezza delle squadre. -->
          <input id="nBestOf" type="hidden" value="" />
          <input id="nTeam" type="hidden" value="1" />
        </div>
      </details>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="nSubmit" type="button">${esc(tr('Crea evento'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#nSubmit').addEventListener('click', createTournament);
  fillGameChoices();
  fillLocationChoices('#nLocation', '#nLocationWrap', '#nVenueWrap, #nCityWrap', null);
  bindFormatPicker('nFormat');
  cityInput($('#nCity'));
  bindOnline('n', $('#nGame').value || 'mtg', '');
  // I modelli si legano qui una volta sola: la tendina si ricarica, gli ascolti no.
  $('#nTemplate').addEventListener('change', () => {
    const scelto = _templates.find((m) => String(m.id) === $('#nTemplate').value);
    if (scelto) applyTemplate(scelto.payload || {});
  });
  $('#nTemplateDel').addEventListener('click', deleteTemplate);
  fillTemplateChoices();
}

/* ── Modelli di torneo ───────────────────────────────────────
   "Duplica" copia il venerdì scorso; un modello serve a settembre, quando il
   torneo di giugno non si trova più nell'elenco. */

let _templates = [];

async function fillTemplateChoices() {
  try {
    _templates = await apiFetch('/tournaments/templates');
  } catch { _templates = []; }
  const wrap = $('#nTemplateWrap');
  if (!wrap) return;
  wrap.hidden = !_templates.length;   // senza modelli, una tendina vuota è solo rumore
  $('#nTemplate').innerHTML = `<option value="">${esc(tr('— nessuno —'))}</option>`
    + _templates.map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join('');
}

/** Riempie il modulo con le impostazioni del modello. La data resta vuota: è
    l'unica cosa che un modello non può sapere. */
async function applyTemplate(p) {
  const testo = (sel, val) => { if (val != null && val !== '') $(sel).value = val; };
  const segno = (sel, val) => { if (val != null) $(sel).checked = !!val; };
  testo('#nName', p.name);
  if (p.game) {
    $('#nGame').value = p.game;
    $('#nGame').dispatchEvent(new Event('change'));   // il gioco rifà i formati
  }
  setFormatValue('nFormat', p.format);
  testo('#nType', p.event_type);
  testo('#nRel', p.rules_enforcement_level);
  testo('#nTime', p.start_time);
  testo('#nCap', p.capacity);
  $('#nFee').value = ((p.entry_fee_cents || 0) / 100).toFixed(2);
  testo('#nLocation', p.location_id);
  testo('#nVenue', p.venue);
  testo('#nCity', p.city);
  segno('#nOnline', p.is_online);
  // bindOnline riempie le piattaforme del gioco e sceglie quella del modello,
  // poi mostra o nasconde la sede: va dopo la casella, non prima.
  await bindOnline('n', p.game || $('#nGame').value || 'mtg', p.online_platform || '');
  testo('#nLink', p.online_link);
  segno('#nDeck', p.decklist_required);
  segno('#nAtEvent', p.pay_at_event);
  segno('#nStripe', p.pay_stripe);
  segno('#nPaypal', p.pay_paypal);
  segno('#nPairPub', p.pairings_public);
  segno('#nStandPub', p.standings_public);
  segno('#nDeckPub', p.decklists_public);
  testo('#nSanction', p.sanction_id);
  testo('#nBestOf', p.best_of);
  segno('#nIds', p.allow_intentional_draws);
  testo('#nTeam', p.team_size);
}

async function saveAsTemplate(id) {
  const nome = window.prompt(tr('Nome del modello (per ritrovarlo fra mesi)'));
  if (!nome || nome.trim().length < 2) return;
  try {
    await apiFetch('/tournaments/templates', {
      method: 'POST',
      body: JSON.stringify({ name: nome.trim(), from_tournament_id: +id }),
    });
    toast('Modello salvato.');
  } catch (err) { toast('Errore: ' + err.message); }
}

async function deleteTemplate() {
  const id = $('#nTemplate').value;
  if (!id) { toast('Scegli prima un modello.'); return; }
  if (!window.confirm(tr('Eliminare il modello?'))) return;
  try {
    await apiFetch(`/tournaments/templates/${id}`, { method: 'DELETE' });
    toast('Modello eliminato.');
    await fillTemplateChoices();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Torneo online: al posto della sede la piattaforma (dal catalogo dei giochi)
   e il link che vedono solo gli iscritti. */
async function bindOnline(prefix, gameCode, current) {
  const box = $(`#${prefix}Online`);
  const game = await gameInfo(gameCode);
  if (!box.isConnected) return;   // la schermata, intanto, è cambiata
  $(`#${prefix}Platform`).innerHTML = (game?.online_platforms || []).map((p) =>
    `<option value="${esc(p.code)}"${p.code === current ? ' selected' : ''}>${esc(p.name)}</option>`).join('');
  const sync = () => {
    $(`#${prefix}Place`).style.display = box.checked ? 'none' : 'contents';
    $(`#${prefix}OnlineFields`).style.display = box.checked ? '' : 'none';
  };
  box.addEventListener('change', sync);
  sync();
}

const onlineBody = (prefix) => $(`#${prefix}Online`).checked
  ? { is_online: true, online_platform: $(`#${prefix}Platform`).value, online_link: $(`#${prefix}Link`).value.trim() }
  : { is_online: false };

async function fillLocationChoices(selectSel, wrapSel, venueWrapSel, current) {
  let locations = [];
  try { locations = await myLocations(); } catch (err) {
    if (err.status !== 404) toast(tr('Le sedi non si sono caricate: {errore}', { errore: err.message }));
    return;
  }
  const select = $(selectSel);
  if (select) select.dataset.ready = '1';   // prima, "nessuna sede" non è una scelta
  if (!select || !locations.length) return;   // nessuna sede: resta solo il luogo scritto
  select.innerHTML = `<option value="">${esc(tr('Altro luogo (scrivilo sotto)'))}</option>`
    + locations.map((loc) => `<option value="${loc.id}"${loc.id === current ? ' selected' : ''}>${esc(loc.label)}</option>`).join('');
  // Un negozio con una sola sede la propone già scelta per i tornei nuovi.
  if (current === null && locations.length === 1) select.value = String(locations[0].id);
  $(wrapSel).style.display = '';
  const sync = () => {
    const nascosto = select.value ? 'none' : '';
    document.querySelectorAll(venueWrapSel).forEach((el) => { el.style.display = nascosto; });
  };
  select.addEventListener('change', sync);
  sync();
}

/* Scegliere il gioco cambia l'elenco dei formati proposti e il formato dei match
   di partenza: One Piece si gioca al meglio di 1, gli altri di 3. */
async function fillGameChoices() {
  const games = await loadGames();
  const select = $('#nGame');
  if (!select || !games.length) return;
  select.innerHTML = games.map((g) => `<option value="${esc(g.code)}">${esc(g.name)}</option>`).join('');
  // Con un gioco solo acceso non c'è niente da scegliere.
  $('#nGameWrap').style.display = games.length > 1 ? '' : 'none';
  const apply = () => {
    const game = games.find((g) => g.code === select.value) || games[0];
    $('#nFormat').innerHTML = formatOptions(game.formats, formatValue('nFormat'));
    $('#nBestOf').value = String(game.default_best_of);
  };
  select.addEventListener('change', apply);
  apply();
}

async function createTournament(e) {
  e.preventDefault();
  const body = {
    name: $('#nName').value.trim(),
    format: formatValue('nFormat') || 'Modern',
    game: $('#nGame').value || 'mtg',
    best_of: +$('#nBestOf').value || null,
    allow_intentional_draws: $('#nIds').checked,
    team_size: +$('#nTeam').value || 1,
    starts_on: $('#nDate').value,
    start_time: $('#nTime').value || null,
    capacity: +$('#nCap').value || 8,
    entry_fee_cents: Math.round((+$('#nFee').value || 0) * 100),
    currency: 'EUR',
    status: 'published',
    event_type: $('#nType').value,
    rules_enforcement_level: $('#nRel').value,
    // Con una sede scelta il luogo viene da lì: niente testo che lo copra.
    location_id: $('#nOnline').checked ? null : +$('#nLocation').value || null,
    venue: $('#nLocation').value || $('#nOnline').checked ? '' : $('#nVenue').value.trim(),
    city: $('#nLocation').value || $('#nOnline').checked ? '' : $('#nCity').value.trim(),
    ...onlineBody('n'),
    decklist_required: $('#nDeck').checked,
    pay_at_event: $('#nAtEvent').checked,
    pay_stripe: $('#nStripe').checked,
    pay_paypal: $('#nPaypal').checked,
    pairings_public: $('#nPairPub').checked,
    standings_public: $('#nStandPub').checked,
    decklists_public: $('#nDeckPub').checked,
    sanction_id: $('#nSanction').value.trim(),
  };
  if (!body.name || !body.starts_on) { toast('Nome e data obbligatori.'); return; }
  if (!body.start_time) { toast('Inserisci l\'orario di inizio.'); return; }
  // C2: almeno un metodo di pagamento dev'essere selezionato
  if (!body.pay_at_event && !body.pay_stripe && !body.pay_paypal) {
    toast('Seleziona almeno un metodo di pagamento.'); return;
  }
  try {
    const t = await apiFetch('/tournaments', { method: 'POST', body: JSON.stringify(body) });
    $('#newEventDialog').close();
    toast('Evento creato.');
    await loadTournaments();
    openEvent(t.id);   // si entra subito dentro: il passo dopo e iscrivere gente
  } catch (err) { toast('Errore: ' + err.message); }
}

async function tournamentAction(act, id) {
  if (act === 'repeat') return openRepeatDialog(id);
  if (act === 'tpl') return saveAsTemplate(id);
  if (act === 'edit') return openEvent(id, 'impostazioni');
  const confirmMsg = act === 'del'
    ? tr('Eliminare il torneo e tutti i dati? Gli iscritti ricevono un avviso. Se qualcuno ha già pagato, il torneo viene annullato: le quote pagate online tornano indietro da sole, le altre restano da rimborsare.')
    : act === 'close'
      ? tr('Chiudere il torneo? La classifica diventa definitiva e non si generano altri turni. Dalla Regia si può riaprire.')
      : null;
  if (confirmMsg && !window.confirm(confirmMsg)) return;
  try {
    if (act === 'start' || act === 'start-hand') {
      const byHand = act === 'start-hand';
      if (!await confirmStart(apiFetch, id)) return;
      await apiFetch(`/tournaments/${id}/start${byHand ? '?by_hand=true' : ''}`, { method: 'POST' });
      toast(byHand
        ? tr('Torneo avviato: ora scrivi gli abbinamenti del primo turno.')
        : tr('Torneo avviato.'));
      await loadTournaments();
      openEvent(id, 'regia');
      return;
    }
    if (act === 'close') await apiFetch(`/tournaments/${id}/close`, { method: 'POST' });
    if (act === 'del') {
      // Con dei pagamenti il server lo annulla invece di cancellarlo: le
      // ricevute si tengono per la legge fiscale. Intanto restituisce le quote
      // che può e avvisa tutti; dice quante sono partite e quante restano.
      const res = await apiFetch(`/tournaments/${id}`, { method: 'DELETE' });
      if (res?.status === 'cancelled') {
        const parts = [tr('Torneo annullato: ogni iscritto riceve un\'email.')];
        if (res.refunded) parts.push(tr('Rimborsi partiti: {n}.', { n: res.refunded }));
        if (res.refund_requested) {
          parts.push(tr('Da rimborsare: {n}, con Rimborsa o Rifiuta tra i giocatori.', { n: res.refund_requested }));
        }
        toast(parts.join(' '));
        await loadTournaments(); render();
        return;
      }
    }
    if (act === 'dup') {
      const t = await apiFetch(`/tournaments/${id}/duplicate`, { method: 'POST' });
      toast('Evento duplicato (data +7 giorni).');
      await loadTournaments();
      openEvent(t.id);
      return;
    }
    toast('Fatto.');
    await loadTournaments(); render();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* ── SERIE ──────────────────────────────────────────────
   Ripetere un torneo crea un torneo per data, con le stesse impostazioni.
   Prima di confermare si vedono le date: niente sorprese a fine mese. */
const FREQUENCIES = [
  { value: 'weekly', label: 'Ogni settimana' },
  { value: 'biweekly', label: 'Ogni due settimane' },
  { value: 'monthly', label: 'Ogni mese, stesso giorno della settimana' },
];

function openRepeatDialog(id) {
  const src = _tournaments.find((x) => String(x.id) === String(id));
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Serie'))}</span><h2>${esc(tr('Ripeti {nome}', { nome: src?.name || '' }))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('Quanto spesso'))}<select id="rpFreq">
          ${FREQUENCIES.map((f) => `<option value="${f.value}">${esc(tr(f.label))}</option>`).join('')}</select></label>
        <label>${esc(tr('Quante volte'))}<input id="rpCount" type="number" min="1" max="52" value="4" /></label>
        <label>${esc(tr('Oppure fino al'))}<input id="rpUntil" type="date" /></label>
      </div>
      <div id="rpPreview" class="muted" style="margin-top:10px;font-size:.88rem"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="rpSubmit" type="button">${esc(tr('Crea i tornei'))}</button>
      </menu>
    </form>`;
  dlg.showModal();

  // Una data di fine vince sul numero: sono due modi di dire la stessa cosa.
  const body = () => ({
    frequency: $('#rpFreq').value,
    ...($('#rpUntil').value ? { until: $('#rpUntil').value } : { count: +$('#rpCount').value || 1 }),
  });
  let ask = 0;
  const preview = async () => {
    const mine = ++ask;
    try {
      const plan = await apiFetch(`/tournaments/${id}/repeat/preview`, { method: 'POST', body: JSON.stringify(body()) });
      if (mine !== ask) return;
      $('#rpPreview').innerHTML = plan.dates.length
        ? `${esc(tr('Nuovi tornei ({n}):', { n: plan.dates.length }))} ${plan.dates.map((d) => esc(fmtDate(d))).join(', ')}`
          + (plan.already_there.length ? `<br>${esc(tr('Già in serie, saltati: {date}', { date: plan.already_there.map((d) => fmtDate(d)).join(', ') }))}` : '')
        : esc(tr('Nessuna data nuova con queste scelte.'));
      $('#rpSubmit').disabled = !plan.dates.length;
    } catch (err) {
      if (mine === ask) $('#rpPreview').textContent = err.message;
    }
  };
  ['#rpFreq', '#rpCount', '#rpUntil'].forEach((sel) => $(sel).addEventListener('input', preview));
  preview();

  $('#rpSubmit').addEventListener('click', async () => {
    try {
      const created = await apiFetch(`/tournaments/${id}/repeat`, { method: 'POST', body: JSON.stringify(body()) });
      dlg.close();
      toast(tr('Creati {n} tornei della serie.', { n: created.length }));
      await loadTournaments();
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── ISCRITTI ────────────────────────────────────────── */

/* ── GIOCATORI ───────────────────────────────────────────
   Iscritti, liste e penalità erano tre schede sulle stesse persone: si finiva
   per rimbalzare fra loro per capire se Tizio aveva pagato, consegnato la list
   e preso un warning. Qui è una riga sola per giocatore, con tutto sopra.

   Le azioni che richiedono spazio (walk-in, list, penalità) stanno in modali:
   così la tabella resta leggibile anche con sessanta iscritti. */

let _players = [];          // iscrizioni, complete di tag e stato lista
let _fields = [];           // domande all'iscrizione del torneo aperto
let _penalties = [];        // penalità del torneo, per contarle sulla riga

const DECK_BADGE = { valid: 'ok', invalid: 'warn', submitted: 'ok', missing: '' };
const PENALTY_LABEL = {
  warning: 'Warning', game_loss: 'Game Loss', match_loss: 'Match Loss',
  disqualification: 'Squalifica', note: 'Nota',
};

async function renderGiocatori() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'giocatori'));
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento giocatori…</p>';
  try {
    const loaded = await Promise.all([
      fetchAllRegs(t.id),
      apiFetch(`/tournaments/${t.id}/penalties`),
      apiFetch(`/tournaments/${t.id}/fields`),
    ]);
    if (!onScreen()) return;   // anche i dati: potrebbero essere di un altro torneo
    [_players, _penalties, _fields] = loaded;
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderGiocatori);
    return;
  }
  drawGiocatori(t);
}

function penaltiesOf(regId) {
  return _penalties.filter(p => String(p.registration_id) === String(regId));
}

/** Le risposte alle domande del torneo, in una riga sotto il nome. */
function answersLine(r) {
  const parts = _fields.filter((f) => r.answers?.[f.id]).map((f) => `${esc(f.label)}: ${esc(r.answers[f.id])}`);
  return parts.length ? `<br><small class="muted">${parts.join(' · ')}</small>` : '';
}

const PAYMENT_LABELS = {
  paid: 'Pagato', confirmed: 'Pagato', pending: 'Da pagare', failed: 'Non riuscito',
  refunded: 'Rimborsato', refund_requested: 'Rimborso richiesto',
};
const DECK_LABELS = { missing: 'Mancante', submitted: 'Consegnata', valid: 'Valida', invalid: 'Non valida' };

/* Una cella della tabella giocatori: lo stato sopra, le azioni sotto, le note in fondo. */
const cell = (top, bottom = '', note = '') =>
  `<div class="cell"><div class="cell-top">${top}</div><div class="cell-bottom">${bottom}</div></div>${note}`;

/* Come si raggiunge il giocatore: la sua email, quella del genitore per un
   minore, nessuna per un ospite. */
function contactLine(r) {
  if (r.player_kind === 'guest') return `<span class="pill">${esc(tr('ospite'))}</span>`;
  if (r.player_kind === 'profile') {
    return `<small class="muted">${esc(tr('minore · genitore: {nome}', { nome: r.guardian_name || '' }))}${r.guardian_email ? ' · ' + esc(r.guardian_email) : ''}</small>`;
  }
  return `<small class="muted">${esc(r.player_email)}${r.game_handle ? ` · <span class="handle">${esc(r.game_handle)}</span>` : ''}</small>`;
}

function playerRow(r) {
  // A torneo chiuso si guardano: il server non cambia più check-in, ritiri e liste.
  const closed = isClosed(activeT());
  const name = r.player?.display_name || r.player_email;
  const paid = ['paid', 'confirmed'].includes(r.payment_status);
  // Niente da incassare (torneo gratuito, o un codice che copre tutto): non si segna pagato.
  const free = !paid && r.amount_due_cents === 0 && !['refund_requested', 'refunded'].includes(r.payment_status);
  const deck = r.decklist_status || 'missing';
  const hasDeck = deck !== 'missing';
  const pen = penaltiesOf(r.id);
  const tags = (r.tags || []).map(x =>
    `<span class="player-tag" style="color:${esc(x.color)}">${esc(x.name)}</span>`).join('');

  // Segmenti di lista mancanti ed errori: note sotto, fuori dai due piani.
  const deckNotes = (() => {
    const notes = [];
    const attesi = activeT()?.decklist_formats || [''];
    if (attesi.length > 1) {
      const avute = new Set(r.decklist_formats || []);
      const mancanti = attesi.filter((f) => !avute.has(f)).map((f) => f || 'Costruito');
      notes.push(mancanti.length
        ? `<div class="cell-note" style="color:var(--warn)">manca: ${esc(mancanti.join(', '))}</div>`
        : '<div class="cell-note" style="color:var(--green)">tutti i segmenti</div>');
    }
    if (r.decklist_errors) notes.push(`<div class="cell-note" style="color:var(--danger)">${esc(r.decklist_errors)}</div>`);
    return notes.join('');
  })();
  const answers = answersLine(r).replace('<br>', '');

  return `<tr data-reg="${r.id}">
    <td class="pick-cell"><input type="checkbox" class="pick"${closed ? ' disabled' : ''} data-pick="${r.id}"
      data-paid="${paid ? '1' : ''}" aria-label="${esc(tr('Seleziona {nome}', { nome: name }))}" /></td>
    <td>
      ${cell(
        `<strong>${esc(name)}</strong>
         ${r.waitlisted ? '<span class="pill warn">attesa</span>' : ''}${r.dropped ? '<span class="pill">drop</span>' : ''}
         ${r.byes && !_byesEditable ? `<span class="pill ok">${esc(tr('{n} bye', { n: r.byes }))}</span>` : ''}
         ${r.pod ? `<span class="pill">${esc(tr('pod {p} · posto {s}', { p: r.pod, s: r.pod_seat }))}</span>` : ''}
         ${r.fixed_table ? `<span class="pill ok">${esc(tr('tavolo {n}', { n: r.fixed_table }))}</span>` : ''}
         ${r.team_name ? `<span class="pill">${esc(r.team_name)} · ${esc(SEAT_LETTER(r.team_seat))}</span>` : ''}`,
        contactLine(r),
        `${answers ? `<div class="cell-note">${answers}</div>` : ''}${tags ? `<div class="cell-note">${tags}</div>` : ''}`,
      )}
    </td>
    <td>
      ${cell(
        `<span class="pill ${paid || free ? 'ok' : 'warn'}">${esc(free ? tr('Gratis') : tr(PAYMENT_LABELS[r.payment_status] || r.payment_status))}</span>`,
        r.payment_status === 'refund_requested'
          ? `<button class="mini-button" data-act="refund-ok" type="button">${esc(tr('Rimborsa'))}</button>
             <button class="mini-button" data-act="refund-no" type="button">${esc(tr('Rifiuta'))}</button>`
          : paid || free ? '' : `<button class="mini-button" data-act="pay" type="button">${esc(tr('Segna pagato'))}</button>`,
      )}
    </td>
    <td>
      ${cell(
        r.checked_in ? `<span class="pill ok">${esc(tr('Presente'))}</span>` : '<span class="muted">—</span>',
        closed ? '' : `<button class="mini-button" data-act="checkin" data-val="${!r.checked_in}" type="button">${esc(r.checked_in ? tr('Annulla') : tr('Check-in'))}</button>`,
      )}
    </td>
    <td>
      ${cell(
        `<span class="pill ${DECK_BADGE[deck] || 'warn'}">${esc(tr(DECK_LABELS[deck] || deck))}</span>`,
        `${hasDeck ? `<button class="mini-button" data-act="deck-view" type="button">${esc(tr('Vedi'))}</button>` : ''}
         ${closed && hasDeck ? '' : `<button class="mini-button" data-act="deck-edit" type="button">${esc(hasDeck ? tr('Modifica') : tr('Carica'))}</button>`}`,
        deckNotes,
      )}
    </td>
    <td>
      ${cell(
        `${pen.length ? `<span class="pill warn">${pen.length}</span>` : '<span class="muted">—</span>'}
         ${r.prior_penalties ? `<span class="pill" title="${esc(tr('Penalità prese in altri tornei'))}">${esc(r.prior_penalties === 1 ? tr('1 precedente') : tr('{n} precedenti', { n: r.prior_penalties }))}</span>` : ''}`,
        `<button class="mini-button" data-act="penalty" type="button">${esc(tr('Gestisci'))}</button>`,
      )}
    </td>
    <td>
      ${cell('', `${closed ? '' : `<button class="mini-button" data-act="drop" data-val="${!r.dropped}" type="button">${esc(r.dropped ? tr('Reintegra') : tr('Ritira'))}</button>`}
        ${_byesEditable ? `<select data-byes title="${esc(tr('Bye assegnati: salta i primi turni e li vince'))}">
          ${[0, 1, 2, 3].map((n) => `<option value="${n}"${(r.byes || 0) === n ? ' selected' : ''}>${esc(tr('{n} bye', { n }))}</option>`).join('')}
        </select>` : ''}
        ${closed && !(_suspendSlug && r.player_id) ? '' : `<details class="row-menu"><summary class="mini-button" title="${esc(tr('Altre azioni'))}">⋯</summary>
          <div class="row-menu-list">
            ${closed ? '' : `<button class="mini-button" data-act="fixed-table" type="button">${esc(r.fixed_table ? tr('Cambia tavolo fisso') : tr('Tavolo fisso…'))}</button>`}
            ${_suspendSlug && r.player_id ? `<button class="mini-button" data-act="suspend" type="button">${esc(tr('Sospendi dal negozio'))}</button>` : ''}
          </div>
        </details>`}`)}
    </td>
  </tr>`;
}

/* ── Azioni su più iscritti ───────────────────────────────
   Al banco la fila non aspetta un clic per volta. Chi ha pagato non si toglie
   con una spunta: prima lo si rimborsa, e il server lo rifiuta comunque. */
function bindBulkActions(t) {
  const barra = $('#gBulk');
  const scelti = () => [...document.querySelectorAll('#gBody .pick:checked')];

  const aggiorna = () => {
    const presi = scelti();
    barra.hidden = !presi.length;
    if (!presi.length) return;
    const paganti = presi.filter((c) => c.dataset.paid).length;
    $('#gBulkCount').textContent = tr('{n} selezionati', { n: presi.length });
    // Se sono tutti paganti non c'è niente da togliere: meglio dirlo prima.
    $('#gBulkDrop').disabled = paganti === presi.length;
    $('#gBulkDrop').title = paganti
      ? tr('Chi ha pagato resta: prima va rimborsato.')
      : '';
  };

  $('#gPickAll').addEventListener('change', (e) => {
    // Solo le righe visibili: se c'è un filtro, "tutti" vuol dire quelli lì.
    document.querySelectorAll('#gBody tr:not([hidden]) .pick')
      .forEach((c) => { c.checked = e.target.checked; });
    aggiorna();
  });
  $('#gBody').addEventListener('change', (e) => {
    if (e.target.classList.contains('pick')) aggiorna();
  });

  const manda = async (percorso, conferma) => {
    const ids = scelti().map((c) => Number(c.dataset.pick));
    if (!ids.length || (conferma && !confirm(conferma(ids.length)))) return;
    try {
      const esito = await apiFetch(`/tournaments/${t.id}/registrations/${percorso}`, {
        method: 'POST', body: JSON.stringify({ registration_ids: ids }),
      });
      toast(esito.skipped.length
        ? tr('Fatti {n}. Fuori: {chi}', { n: esito.done, chi: esito.skipped.join(', ') })
        : tr('Fatti {n}.', { n: esito.done }));
      await loadTournaments();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  };

  $('#gBulkCheckIn').addEventListener('click', () => manda('bulk-check-in'));
  $('#gBulkDrop').addEventListener('click', () => manda('bulk-drop',
    (n) => tr('Togliere {n} iscritti dal torneo?', { n })));
}

function drawGiocatori(t) {
  _suspendSlug = t.can_manage && _myStores.has(t.organization_slug) ? t.organization_slug : null;
  _byesEditable = t.can_manage && ['draft', 'published'].includes(t.status) && !registrationOnly(t);
  const rows = _players.map(playerRow).join('')
    || '<tr><td colspan="7" class="muted">Nessun iscritto: usa "Iscrivi al banco".</td></tr>';
  const conLista = _players.filter(r => (r.decklist_status || 'missing') !== 'missing').length;
  const pagati = _players.filter(r => ['paid', 'confirmed'].includes(r.payment_status)).length;
  const presenti = _players.filter(r => r.checked_in).length;

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <div class="bo-head" style="margin-bottom:12px">
        <h3 style="margin:0">${esc(tr('Giocatori ({n})', { n: _players.length }))}</h3>
        <div class="row-actions">
          <button class="secondary" id="gCsv" type="button">${esc(tr('Esporta CSV'))}</button>
          ${isClosed(t) ? '' : `<button class="secondary" id="gImport" type="button">${esc(tr('Importa da file'))}</button>`}
          ${['draft', 'published'].includes(t.status) && t.entry_fee_cents > 0
            ? `<button class="secondary" id="gUnpaid" type="button">${esc(tr('Togli chi non ha pagato'))}</button>` : ''}
          ${isClosed(t) ? '' : `<button class="primary" id="gWalkIn" type="button">${esc(tr('+ Iscrivi al banco'))}</button>`}
        </div>
      </div>
      <div class="profile-stats" style="margin-bottom:14px">
        <div class="profile-stat"><strong>${pagati}</strong><span>paganti</span></div>
        <div class="profile-stat"><strong>${presenti}</strong><span>presenti</span></div>
        <div class="profile-stat"><strong>${conLista}</strong><span>liste consegnate</span></div>
        <div class="profile-stat"><strong>${_penalties.length}</strong><span>penalità</span></div>
      </div>

      <details class="bo-more" style="margin-bottom:12px"${t.decklist_required && t.decklist_locked && t.status === 'published' ? ' open' : ''}>
        <summary>${esc(tr('Controlli liste — scadenza e visibilità'))}</summary>
        <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;margin-top:10px">
          <label>Scadenza invio liste
            <input id="ctlDeadline" type="datetime-local" value="${t.decklist_deadline ? toLocalInput(t.decklist_deadline) : ''}" />
          </label>
          <label class="bo-check">
            <input id="ctlDeckPub" type="checkbox" ${t.decklists_public ? 'checked' : ''} /> Liste pubbliche nello Storico
          </label>
          <button class="primary" id="ctlSaveControls" type="button">${esc(tr('Salva'))}</button>
        </div>
        <p class="muted" style="margin:8px 0 0;font-size:.85rem">
          ${t.decklist_locks_at
            ? esc((t.decklist_locked ? tr('Le liste sono chiuse dal {data}.', { data: fmtLocal(t.decklist_locks_at) })
              : tr('Le liste si chiudono il {data}.', { data: fmtLocal(t.decklist_locks_at) })))
            : esc(tr('Nessuna scadenza: le liste si chiudono quando avvii il torneo.'))}
          ${t.decklist_locks_at ? esc(tr("Senza scadenza esplicita le liste chiudono 30 minuti prima dell'orario di inizio.")) : ''}
          ${t.decklist_locked && t.status === 'published' ? esc(tr('Per riaprirle, scegli una scadenza più avanti e salva.')) : ''}
        </p>
      </details>

      <input id="gFilter" placeholder="${esc(tr('Filtra per nome, email o tag…'))}" aria-label="${esc(tr('Filtra per nome, email o tag…'))}" style="width:100%;margin-bottom:10px" />
      <div class="bulk-bar" id="gBulk" hidden>
        <span id="gBulkCount"></span>
        <button class="secondary" id="gBulkCheckIn" type="button">${esc(tr('Check-in'))}</button>
        <button class="secondary danger-outline" id="gBulkDrop" type="button">${esc(tr('Togli dal torneo'))}</button>
      </div>
<div class="table-scroll">      <table class="bo players">
        <thead><tr>
          <th class="pick-cell"><input type="checkbox" id="gPickAll"${isClosed(t) ? ' disabled' : ''} aria-label="${esc(tr('Seleziona tutti'))}" /></th>
          <th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Pagamento'))}</th><th>${esc(tr('Check-in'))}</th><th>${esc(tr('Lista'))}</th><th>${esc(tr('Penalità'))}</th><th></th>
        </tr></thead>
        <tbody id="gBody">${rows}</tbody>
      </table></div>
    </div>
    <div id="teamsBox"></div>
    <div id="podsBox"></div>`;

  bindBulkActions(t);
  $('#gWalkIn')?.addEventListener('click', () => openWalkInDialog(t.id));
  renderTeams(t);
  renderPods(t);
  $('#gCsv').addEventListener('click', () => downloadPlayersCsv(t));
  $('#gBody').querySelectorAll('[data-byes]').forEach((sel) => sel.addEventListener('change', async () => {
    const rid = sel.closest('[data-reg]').dataset.reg;
    try {
      const updated = await apiFetch(`/tournaments/${t.id}/registrations/${rid}/byes`, {
        method: 'PUT', body: JSON.stringify({ byes: +sel.value }),
      });
      const reg = _players.find((r) => String(r.id) === String(rid));
      if (reg) reg.byes = updated.byes;
      toast(tr('Bye aggiornati.'));
    } catch (err) { toast('Errore: ' + err.message); }
  }));
  $('#gImport')?.addEventListener('click', () => openImportDialog(t));
  $('#gUnpaid')?.addEventListener('click', () => dropUnpaid(t));
  $('#ctlSaveControls').addEventListener('click', () => saveDecklistControls(t.id));
  $('#gFilter').addEventListener('input', (e) => {
    const q = e.target.value.toLowerCase();
    $('#gBody').querySelectorAll('tr').forEach(tr =>
      tr.style.display = tr.textContent.toLowerCase().includes(q) ? '' : 'none');
  });

  $('#gBody').querySelectorAll('[data-act]').forEach(btn =>
    btn.addEventListener('click', () => {
      const regId = btn.closest('[data-reg]').dataset.reg;
      const reg = _players.find(r => String(r.id) === String(regId));
      const act = btn.dataset.act;
      if (act === 'deck-view')  return openDeckViewDialog(reg, t);
      if (act === 'deck-edit')  return openDeckDialog(t.id, reg);
      if (act === 'penalty')    return openPenaltyDialog(t.id, reg);
      if (act === 'fixed-table') return setFixedTable(t, reg);
      if (act === 'refund-ok' || act === 'refund-no') return decideRefund(t, reg, act === 'refund-ok');
      if (act === 'suspend')    return openSuspendDialog(_suspendSlug, {
        user_id: reg.player_id, name: reg.player?.display_name || reg.player_email,
      }, () => renderWarnings(t));
      return regAction(t.id, act, regId, btn.dataset.val);
    }));
}

/* Chi ha annullato in tempo e aveva pagato al banco, o sul PayPal del negozio,
   o il cui rimborso online non è partito, aspetta qui: lo decide l'organizzatore.
   "Rimborsa" fa partire il rimborso online dove può; al banco i soldi li ridà
   il negozio, e qui si registra. */
async function decideRefund(t, reg, approve) {
  const nome = reg.player?.display_name || reg.player_email;
  const ask = approve
    ? tr('Rimborsare {nome}? Se ha pagato online il rimborso parte subito; se ha pagato al banco, i soldi glieli ridai tu.', { nome })
    : tr('Rifiutare il rimborso a {nome}? Il pagamento resta incassato.', { nome });
  if (!window.confirm(ask)) return;
  try {
    await apiFetch(`/tournaments/${t.id}/payments/${reg.payment_id}/refund`, {
      method: 'POST', body: JSON.stringify({ approve }),
    });
    reg.payment_status = approve ? 'refunded' : 'paid';
    drawGiocatori(t);
    toast(approve ? tr('Rimborso registrato.') : tr('Rimborso rifiutato: il pagamento resta incassato.'));
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Prima dell'inizio, chi occupa un posto senza aver pagato lo lascia a chi
   aspetta. Prima si vede chi, poi si conferma. */
async function dropUnpaid(t) {
  try {
    const plan = await apiFetch(`/tournaments/${t.id}/drop-unpaid`, { method: 'POST' });
    if (!plan.dropped.length) { toast(tr('Hanno pagato tutti.')); return; }
    const question = (plan.dropped.length === 1
      ? tr('Togliere 1 iscritto che non ha pagato?')
      : tr('Togliere {n} iscritti che non hanno pagato?', { n: plan.dropped.length }))
      + '\n\n' + plan.dropped.join(', ')
      + '\n\n' + tr("I posti liberati vanno a chi è in lista d'attesa.");
    if (!confirm(question)) return;
    const done = await apiFetch(`/tournaments/${t.id}/drop-unpaid?dry_run=false`, { method: 'POST' });
    toast(tr('Iscrizioni tolte: {n}.', { n: done.dropped.length })
      + (done.promoted ? ' ' + tr("Entrano dalla lista d'attesa: {p}.", { p: done.promoted }) : ''));
    await loadTournaments();
    renderGiocatori();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Un tavolo fisso per chi ne ha bisogno (sedia a rotelle, vicino all'uscita):
   i suoi match si giocano lì dal turno dopo. Vuoto per toglierlo. */
async function setFixedTable(t, reg) {
  const answer = prompt(tr('Tavolo fisso per {nome} (vuoto per toglierlo):', { nome: reg.player?.display_name || '' }),
    reg.fixed_table || '');
  if (answer === null) return;
  const table = answer.trim() ? +answer : null;
  if (answer.trim() && !(table >= 1)) { toast(tr('Scrivi un numero di tavolo.')); return; }
  try {
    await apiFetch(`/tournaments/${t.id}/registrations/${reg.id}/fixed-table`, { method: 'PUT', body: JSON.stringify({ table }) });
    toast(table ? tr('Tavolo fisso: {n}.', { n: table }) : tr('Tavolo fisso tolto.'));
    renderGiocatori();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* ── Squadre ─────────────────────────────────────────────
   Nei tournaments a squadre ogni squadra ha 2 o 3 posti: a ogni turno il posto A
   gioca contro il posto A avversario, e così via. Giocano le squadre complete. */
const SEAT_LETTER = (seat) => 'ABC'[seat - 1] || String(seat || '');

async function renderTeams(t) {
  const box = $('#teamsBox');
  if (!box) return;
  if ((t.team_size || 1) < 2) { box.innerHTML = ''; return; }
  let teams;
  try { teams = await apiFetch(`/tournaments/${t.id}/teams`); } catch (err) { showFailure(box, err, () => renderTeams(t)); return; }
  if (!box.isConnected) return;
  const editable = t.can_manage && ['draft', 'published'].includes(t.status);
  const seats = Array.from({ length: t.team_size }, (_, i) => i + 1);
  const taken = new Set(teams.flatMap((team) => team.members.map((m) => m.registration_id)));
  const free = _players.filter((r) => !r.dropped && !r.waitlisted && !taken.has(r.id));
  const seatCell = (team, seat) => {
    const member = team.members.find((m) => m.seat === seat);
    if (!editable) return esc(member?.name || '—');
    return `<select data-team="${team.id}" data-seat="${seat}">
      <option value="">—</option>
      ${member ? `<option value="${member.registration_id}" selected>${esc(member.name)}</option>` : ''}
      ${free.map((r) => `<option value="${r.id}">${esc(r.player?.display_name || r.player_email)}</option>`).join('')}
    </select>`;
  };
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Squadre ({n})', { n: teams.length }))}</h3>
      ${editable ? `<form id="teamForm" class="toolbar">
        <input id="teamName" required maxlength="120" placeholder="${esc(tr('Nome della squadra'))}" style="width:220px" />
        <button class="primary" type="submit">${esc(tr('Aggiungi squadra'))}</button>
      </form>` : ''}
    </div>
    <p class="muted" style="margin:0 0 8px;font-size:.85rem">${esc(tr("A ogni turno il posto A gioca contro il posto A della squadra avversaria, e così via: vince l'incontro chi vince più posti. Giocano solo le squadre complete."))}</p>
    <div class="table-scroll"><table class="bo">
      <thead><tr><th>${esc(tr('Squadra'))}</th>${seats.map((s) => `<th>${esc(tr('Posto {x}', { x: SEAT_LETTER(s) }))}</th>`).join('')}<th></th></tr></thead>
      <tbody>${teams.map((team) => `<tr>
        <td><strong>${esc(team.name)}</strong> ${team.complete ? '' : `<span class="pill warn">${esc(tr('incompleta'))}</span>`}</td>
        ${seats.map((s) => `<td>${seatCell(team, s)}</td>`).join('')}
        <td class="row-actions">${editable ? `<button class="mini-button danger" data-drop-team="${team.id}" type="button">${esc(tr('Elimina'))}</button>` : ''}</td>
      </tr>`).join('') || `<tr><td colspan="${seats.length + 2}" class="muted">${esc(tr('Nessuna squadra: aggiungine una.'))}</td></tr>`}</tbody>
    </table></div>
  </div>`;
  $('#teamForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/teams`, { method: 'POST', body: JSON.stringify({ name: $('#teamName').value.trim() }) });
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  box.querySelectorAll('[data-seat]').forEach((sel) => sel.addEventListener('change', async () => {
    try {
      await apiFetch(`/tournaments/${t.id}/teams/${sel.dataset.team}/seats/${sel.dataset.seat}`, {
        method: 'PUT', body: JSON.stringify({ registration_id: +sel.value || null }),
      });
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); renderGiocatori(); }
  }));
  box.querySelectorAll('[data-drop-team]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Eliminare la squadra? I suoi giocatori restano iscritti, senza squadra.'))) return;
    try {
      await apiFetch(`/tournaments/${t.id}/teams/${b.dataset.dropTeam}`, { method: 'DELETE' });
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/* ── Pod di draft ────────────────────────────────────────
   Per un draft i giocatori si dividono in pod (di solito da 8) e si siedono
   in ordine: al primo turno si gioca contro chi siede di fronte, dentro il pod. */
async function renderPods(t) {
  const box = $('#podsBox');
  if (!box) return;
  const draftLike = /draft/i.test(t.format || '') || t.pod_size > 0;
  if (!draftLike || registrationOnly(t)) { box.innerHTML = ''; return; }
  let pods;
  try { pods = await apiFetch(`/tournaments/${t.id}/pods`); } catch (err) { showFailure(box, err, () => renderPods(t)); return; }
  if (!box.isConnected) return;
  const editable = t.can_manage && ['draft', 'published'].includes(t.status);
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Pod di draft'))}</h3>
      <div class="toolbar">
        ${editable ? `<label>${esc(tr('Giocatori per pod'))} <select id="podSize" style="min-width:72px">
          ${[6, 7, 8, 9, 10, 12].map((n) => `<option value="${n}"${n === (t.pod_size || 8) ? ' selected' : ''}>${n}</option>`).join('')}
        </select></label>
        <button class="primary" id="podMake" type="button">${esc(pods.length ? tr('Rifai i pod') : tr('Crea i pod'))}</button>
        ${pods.length ? `<button class="secondary" id="podClear" type="button">${esc(tr('Togli'))}</button>` : ''}` : ''}
        ${pods.length ? `<button class="secondary" id="podPrint" type="button">${esc(tr('Stampa'))}</button>` : ''}
      </div>
    </div>
    <p class="muted" style="margin:0;font-size:.85rem">${esc(tr('I pod si fanno con chi è pronto a giocare (pagato, presente, con la lista se serve), prima di avviare il torneo. Al primo turno si gioca contro chi siede di fronte, poi svizzera dentro il pod.'))}</p>
    ${pods.length ? `<div class="pod-grid" id="podGrid">${pods.map((p) => `<div class="pod-card">
      <h4>${esc(tr('Pod {n}', { n: p.pod }))}</h4>
      <ol>${p.players.map((s) => `<li value="${s.seat}">${esc(s.name)}</li>`).join('')}</ol>
    </div>`).join('')}</div>` : ''}
  </div>`;
  $('#podMake')?.addEventListener('click', async () => {
    if (pods.length && !confirm(tr('Rifare i pod? Posti e gruppi cambiano.'))) return;
    try {
      await apiFetch(`/tournaments/${t.id}/pods`, { method: 'POST', body: JSON.stringify({ pod_size: +$('#podSize').value }) });
      await loadTournaments();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#podClear')?.addEventListener('click', async () => {
    try {
      await apiFetch(`/tournaments/${t.id}/pods`, { method: 'DELETE' });
      await loadTournaments();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#podPrint')?.addEventListener('click', () => {
    const w = window.open('', '_blank');
    if (!w) { toast(tr('Il browser ha bloccato la finestra di stampa.')); return; }
    w.document.write(`<!doctype html><title>${esc(t.name)} — pod</title>
      <style>body{font-family:sans-serif;padding:24px} .pod{break-inside:avoid;margin-bottom:24px}
      h1{font-size:20px} h2{font-size:16px;margin:0 0 6px} ol{margin:0;padding-left:24px;line-height:1.7}</style>
      <h1>${esc(t.name)}</h1>
      ${pods.map((p) => `<div class="pod"><h2>${esc(tr('Pod {n}', { n: p.pod }))}</h2><ol>${p.players.map((s) => `<li value="${s.seat}">${esc(s.name)}</li>`).join('')}</ol></div>`).join('')}`);
    w.document.close();
    w.print();
  });
}

/* ── Import da file ─────────────────────────────────────
   Preiscrizioni raccolte altrove, un torneo spostato da un'altra piattaforma.
   Prima l'anteprima riga per riga, poi l'import: niente sorprese. */
const IMPORT_OUTCOMES = {
  added: { label: 'Iscritto', cls: 'ok' },
  waitlisted: { label: "Lista d'attesa", cls: 'warn' },
  already: { label: 'Già iscritto', cls: '' },
  error: { label: 'Errore', cls: 'danger' },
};

/* Excel in italiano salva i CSV in Windows-1252, non in UTF-8: se il file non
   è UTF-8 valido lo si rilegge così, altrimenti le lettere accentate si rompono. */
async function readTextFile(file) {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

function openImportDialog(t) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Iscrizioni'))}</span><h2>${esc(tr('Importa da file'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Un CSV da un foglio di calcolo, con virgole o punti e virgola: serve almeno la colonna dell'email; nome, ID editore e pagato si riconoscono dall'intestazione. Chi non ha un account lo riceve, come al banco. Le email del torneo gli arrivano solo dopo che lo ha aperto, con «Password dimenticata» e la stessa email."))}</p>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('File'))}<input id="imFile" type="file" accept=".csv,.txt,text/csv,text/plain" /></label>
        <label style="grid-column:1/-1">${esc(tr('Oppure incolla qui'))}<textarea id="imText" style="min-height:110px" placeholder="email;nome;id editore&#10;mario@example.com;Mario Rossi;1234567890"></textarea></label>
        <label class="bo-check" style="grid-column:1/-1"><input id="imPaid" type="checkbox" /> ${esc(tr('Segna tutti come pagati al banco'))}</label>
      </div>
      <div id="imPreview" style="margin-top:12px"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="secondary" id="imCheck" type="button">${esc(tr('Anteprima'))}</button>
        <button class="primary" id="imGo" type="button" disabled>${esc(tr('Importa'))}</button>
      </menu>
    </form>`;
  dlg.showModal();

  /* L'anteprima si fa da sola appena c'è una lista: prima "Importa" restava
     spento finché non la si chiedeva a mano, e non si capiva perché. */
  let attesa = null;
  const anteprima = () => {
    clearTimeout(attesa);
    $('#imGo').disabled = true;
    if ($('#imText').value.trim()) attesa = setTimeout(() => $('#imCheck').click(), 400);
  };
  $('#imFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (file) $('#imText').value = await readTextFile(file);
    anteprima();
  });
  $('#imText').addEventListener('input', anteprima);

  const send = (dryRun) => apiFetch(`/tournaments/${t.id}/import`, {
    method: 'POST',
    body: JSON.stringify({ csv_text: $('#imText').value, mark_paid: $('#imPaid').checked, dry_run: dryRun }),
  });

  $('#imCheck').addEventListener('click', async () => {
    if (!$('#imText').value.trim()) { toast(tr('Scegli un file o incolla la lista.')); return; }
    try {
      const plan = await send(true);
      const rows = plan.rows.map((r) => {
        const o = IMPORT_OUTCOMES[r.outcome];
        return `<tr><td>${r.line}</td><td>${esc(r.name)}<br><small class="muted">${esc(r.email)}</small></td>
          <td><span class="pill ${o.cls}">${esc(tr(o.label))}</span>${r.detail ? `<br><small class="muted">${esc(r.detail)}</small>` : ''}</td></tr>`;
      }).join('');
      $('#imPreview').innerHTML = `
        <p style="margin:0 0 8px">${esc(tr("{n} da iscrivere, {w} in lista d'attesa, {s} saltati.", { n: plan.added, w: plan.waitlisted, s: plan.skipped }))}</p>
        <div style="max-height:280px;overflow:auto"><table class="bo">
          <thead><tr><th>${esc(tr('Riga'))}</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Esito'))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div>`;
      const total = plan.added + plan.waitlisted;
      $('#imGo').disabled = !total;
      $('#imGo').textContent = total ? tr('Importa {n}', { n: total }) : tr('Importa');
    } catch (err) { $('#imPreview').innerHTML = `<p class="field-error">${esc(err.message)}</p>`; }
  });

  $('#imGo').addEventListener('click', async () => {
    $('#imGo').disabled = true;
    try {
      const done = await send(false);
      dlg.close();
      toast(tr("Importati {n} giocatori ({w} in lista d'attesa).", { n: done.added + done.waitlisted, w: done.waitlisted }));
      await loadTournaments();   // il conteggio degli iscritti sulla scheda
      renderGiocatori();
    } catch (err) {
      toast('Errore: ' + err.message);
      $('#imGo').disabled = false;
    }
  });
}

/* ── Calendario da file ─────────────────────────────────
   EventLink non esporta il calendario: il negozio lo tiene su un foglio di
   calcolo e lo carica qui, un torneo per riga. Anteprima prima di creare;
   ricaricare lo stesso file non crea doppioni. */
const SCHEDULE_OUTCOMES = {
  new: { label: 'Da creare', cls: 'ok' },
  already: { label: 'Già in calendario', cls: '' },
  error: { label: 'Errore', cls: 'danger' },
};

/* Il modello da scaricare, con due righe d'esempio nelle prossime settimane:
   caricato così com'è, l'anteprima le accetta. */
function scheduleTemplate() {
  const day = (d) => `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`;
  const friday = new Date();
  friday.setDate(friday.getDate() + (((5 - friday.getDay() + 7) % 7) || 7));
  const saturday = new Date(friday);
  saturday.setDate(friday.getDate() + 1);
  return [
    'nome;data;ora;formato;quota;posti;tipo;descrizione',
    `Friday Night Magic;${day(friday)};20:30;Standard;5;24;FNM;Premi in buste`,
    `Draft del sabato;${day(saturday)};16:00;Draft;18;16;;3 buste a testa`,
  ].join('\r\n');
}

function openScheduleImportDialog() {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Eventi'))}</span><h2>${esc(tr('Importa calendario'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Un torneo per riga, da un foglio di calcolo (CSV): servono almeno nome e data; ora, formato, quota, posti, tipo e descrizione si riconoscono dall'intestazione. EventLink non esporta il calendario: puoi ricopiarlo nel modello."))}
        <a class="secondary-link" id="scTemplate" href="#" download="calendario-mull2five.csv">${esc(tr('Scarica il modello'))}</a></p>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('File'))}<input id="scFile" type="file" accept=".csv,.txt,text/csv,text/plain" /></label>
        <label style="grid-column:1/-1">${esc(tr('Oppure incolla qui'))}<textarea id="scText" style="min-height:110px" placeholder="nome;data;ora;formato;quota;posti&#10;Friday Night Magic;02/10/2026;20:30;Standard;5;24"></textarea></label>
        <label style="grid-column:1/-1;display:none" id="scLocationWrap">${esc(tr('Sede'))}<select id="scLocation"></select></label>
        <label id="scVenueWrap">${esc(tr('Luogo'))}<input id="scVenue" maxlength="180" /></label>
        <label id="scCityWrap">${esc(tr('Città'))}<input id="scCity" maxlength="120" placeholder="Milano" /></label>
        <label>${esc(tr('Posti se non indicati'))}<input id="scCap" type="number" min="2" max="4096" value="32" /></label>
        <div style="grid-column:1/-1;display:flex;flex-wrap:wrap;gap:8px 20px">
          <label class="bo-check"><input id="scPublish" type="checkbox" checked /> ${esc(tr('Pubblica subito'))}</label>
          <label class="bo-check"><input id="scDeck" type="checkbox" /> ${esc(tr('Lista obbligatoria'))}</label>
        </div>
      </div>
      <div id="scPreview" style="margin-top:12px"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="secondary" id="scCheck" type="button">${esc(tr('Anteprima'))}</button>
        <button class="primary" id="scGo" type="button" disabled>${esc(tr('Crea'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  fillLocationChoices('#scLocation', '#scLocationWrap', '#scVenueWrap, #scCityWrap', null);
  cityInput($('#scCity'));

  const template = $('#scTemplate');
  // Il BOM fa aprire a Excel il file in UTF-8, con le lettere accentate giuste.
  template.href = URL.createObjectURL(new Blob(['\ufeff' + scheduleTemplate()], { type: 'text/csv;charset=utf-8' }));
  dlg.addEventListener('close', () => URL.revokeObjectURL(template.href), { once: true });

  // Cambiato qualcosa, l'anteprima non vale più: si rifà prima di creare.
  const stale = () => { $('#scGo').disabled = true; };
  $('#scFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (file) $('#scText').value = await readTextFile(file);
    stale();
  });
  ['#scText', '#scLocation', '#scVenue', '#scCity', '#scCap', '#scPublish', '#scDeck'].forEach((sel) => {
    $(sel).addEventListener('input', stale);
    $(sel).addEventListener('change', stale);
  });

  const send = (dryRun) => apiFetch('/tournaments/import-schedule', {
    method: 'POST',
    body: JSON.stringify({
      csv_text: $('#scText').value,
      location_id: Number($('#scLocation').value) || null,
      city: $('#scCity').value.trim(),
      venue: $('#scVenue').value.trim(),
      capacity: Number($('#scCap').value) || 32,
      publish: $('#scPublish').checked,
      decklist_required: $('#scDeck').checked,
      dry_run: dryRun,
    }),
  });

  $('#scCheck').addEventListener('click', async () => {
    if (!$('#scText').value.trim()) { toast(tr('Scegli un file o incolla il calendario.')); return; }
    try {
      const plan = await send(true);
      const rows = plan.rows.map((r) => {
        const o = SCHEDULE_OUTCOMES[r.outcome];
        const when = [r.starts_on ? fmtDate(r.starts_on) : '', r.start_time || '', r.format,
          r.outcome === 'error' ? '' : money(r.entry_fee_cents)].filter(Boolean).join(' · ');
        return `<tr><td>${r.line}</td><td>${esc(r.name || '—')}<br><small class="muted">${esc(when)}</small></td>
          <td><span class="pill ${o.cls}" style="white-space:nowrap">${esc(tr(o.label))}</span>${r.detail ? `<br><small class="muted">${esc(r.detail)}</small>` : ''}</td></tr>`;
      }).join('');
      $('#scPreview').innerHTML = `
        <p style="margin:0 0 8px">${esc(tr(plan.new === 1 ? '1 torneo da creare, {s} saltati.' : '{n} tornei da creare, {s} saltati.', { n: plan.new, s: plan.skipped }))}</p>
        <div style="max-height:280px;overflow:auto"><table class="bo">
          <thead><tr><th>${esc(tr('Riga'))}</th><th>${esc(tr('Evento'))}</th><th>${esc(tr('Esito'))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div>`;
      $('#scGo').disabled = !plan.new;
      $('#scGo').textContent = !plan.new ? tr('Crea') : plan.new === 1 ? tr('Crea 1 torneo') : tr('Crea {n} tornei', { n: plan.new });
    } catch (err) { $('#scPreview').innerHTML = `<p class="field-error">${esc(err.message)}</p>`; }
  });

  $('#scGo').addEventListener('click', async () => {
    $('#scGo').disabled = true;
    try {
      const done = await send(false);
      dlg.close();
      toast(done.new === 1 ? tr('Creato 1 torneo.') : tr('Creati {n} tornei.', { n: done.new }));
      await loadTournaments();
      render();
    } catch (err) {
      toast('Errore: ' + err.message);
      $('#scGo').disabled = false;
    }
  });
}

/* ── Modali ──────────────────────────────────────────── */

function openWalkInDialog(tid) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Iscrizione</span><h2>${esc(tr('Iscrivi al banco'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label>Email <small class="muted">${esc(tr('(vuota: ospite senza account)'))}</small><input id="wEmail" type="email" placeholder="player@email.com" /></label>
        <label>Nome<input id="wName" required placeholder="Mario Rossi" /></label>
        <label>Wizards<input id="wWiz" placeholder="##########" /></label>
        <label class="bo-check"><input id="wPaid" type="checkbox" checked /> Pagato (contanti)</label>
      </div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="wSubmit" type="button">${esc(tr('Iscrivi'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#wSubmit').addEventListener('click', async () => {
    const body = {
      email: $('#wEmail').value.trim() || null,
      display_name: $('#wName').value.trim(),
      wizards_account: $('#wWiz').value.trim(),
      mark_paid: $('#wPaid').checked,
    };
    if (!body.display_name) { toast(tr('Il nome è obbligatorio.')); return; }
    try {
      await apiFetch(`/tournaments/${tid}/walk-in`, { method: 'POST', body: JSON.stringify(body) });
      dlg.close();
      toast('Iscritto.');
      await loadTournaments();   // aggiorna il conteggio sulla briciola
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

async function openDeckViewDialog(reg, t) {
  const body = $('#deckViewBody');
  $('#deckViewTitle').textContent = reg.player?.display_name || reg.player_email;
  body.innerHTML = '<p class="empty">Caricamento lista…</p>';
  $('#deckViewDialog').showModal();
  await renderDeck(body, reg.decklist_raw_text, {
    title: reg.archetype || '',
    meta: { by: reg.player?.display_name || '', details: [t?.name, t?.format] },
  });
}

function openDeckDialog(tid, reg) {
  const dlg = $('#boDialog');
  const name = reg.player?.display_name || reg.player_email;
  // I segmenti del torneo: con uno solo la scelta non si mostra nemmeno.
  const segmenti = activeT()?.decklist_formats?.length ? activeT().decklist_formats : [''];
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Decklist</span><h2>Lista di ${esc(name)}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      ${segmenti.length > 1 ? `<label>Segmento<select id="duFormat">
        ${segmenti.map((f) => `<option value="${esc(f)}">${esc(f || 'Costruito')}</option>`).join('')}
      </select></label>` : ''}
      <label>Carica da file (.txt/.dec)<input id="duFile" type="file" accept=".txt,.dec,.csv,text/plain" /></label>
      <label>…oppure incolla
        <textarea id="duText" style="min-height:220px">${esc(reg.decklist_raw_text || '')}</textarea></label>
      <label>${esc(tr('Nome del mazzo *'))}${deckNamePicker('duName')}</label>
      <p class="muted" style="font-size:.85rem;margin:6px 0 0">
        Caricata dallo staff: non è soggetta alla scadenza che vale per i giocatori.</p>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="duSubmit" type="button">${esc(tr('Salva lista'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  const fillNames = (current) => fillDeckNames('duName', {
    game: activeT()?.game, format: $('#duFormat')?.value || segmenti[0] || activeT()?.format, current,
  });
  bindDeckName('duName');
  fillNames(reg.archetype || '');
  $('#duFormat')?.addEventListener('change', () => fillNames(deckNameValue('duName')));
  $('#duFile').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (f) $('#duText').value = await f.text();
  });
  $('#duSubmit').addEventListener('click', async () => {
    const raw = $('#duText').value.trim();
    if (raw.length < 5) { toast('Incolla o carica una lista valida.'); return; }
    const name = deckNameValue('duName');
    if (!name) { toast(tr('Scegli il nome del mazzo.')); focusDeckName('duName'); return; }
    const btn = $('#duSubmit');
    btn.disabled = true;
    try {
      const sent = await apiFetch(`/tournaments/${tid}/registrations/${reg.id}/decklist`, {
        method: 'POST',
        body: JSON.stringify({
          raw_text: raw,
          archetype: name,
          format: $('#duFormat')?.value || '',
        }),
      });
      dlg.close();
      toast(...withRenamed(tr('Lista salvata.'), sent?.renamed));
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); btn.disabled = false; }
  });
}

function openPenaltyDialog(tid, reg) {
  const dlg = $('#boDialog');
  const name = reg.player?.display_name || reg.player_email;
  const storico = penaltiesOf(reg.id).map(p => `
    <tr>
      <td><span class="pill warn">${esc(PENALTY_LABEL[p.kind] || p.kind)}</span></td>
      <td>${esc(p.note || '—')}</td>
      <td><small class="muted">${new Date(p.created_at).toLocaleString('it-IT')}</small></td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuna penalità.</td></tr>';

  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Penalità</span><h2>${esc(name)}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label>Tipo<select id="pKind">
          ${Object.entries(PENALTY_LABEL).map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}
        </select></label>
        <label>Nota<input id="pNote" placeholder="Slow play, deck error…" /></label>
      </div>
      <button class="primary" id="pSubmit" type="button" style="width:100%;margin-top:8px">${esc(tr('Registra penalità'))}</button>
      <h3 style="margin:18px 0 6px">${esc(tr('In questo torneo'))}</h3>
      <table class="bo"><thead><tr><th>${esc(tr('Tipo'))}</th><th>${esc(tr('Nota'))}</th><th>${esc(tr('Quando'))}</th></tr></thead><tbody>${storico}</tbody></table>
      <h3 style="margin:18px 0 6px">${esc(tr('Negli altri tornei'))}</h3>
      <div id="pHistory"><p class="muted">${esc(tr('Caricamento…'))}</p></div>
      <menu><button class="secondary" value="cancel" formnovalidate>${esc(tr('Chiudi'))}</button></menu>
    </form>`;
  dlg.showModal();
  // Lo storico negli altri tornei: chi arbitra ora capisce se è recidivo.
  apiFetch(`/tournaments/${tid}/registrations/${reg.id}/penalty-history`).then((rows) => {
    $('#pHistory').innerHTML = rows.length
      ? `<table class="bo"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Turno'))}</th><th>${esc(tr('Tipo'))}</th><th>${esc(tr('Nota'))}</th><th>Judge</th></tr></thead><tbody>
        ${rows.map((p) => `<tr>
          <td>${esc(p.tournament_name)}<br><small class="muted">${esc(fmtDate(p.starts_on))}${p.store_name ? ' · ' + esc(p.store_name) : ''}</small></td>
          <td>${p.round_number ?? '—'}</td>
          <td><span class="pill warn">${esc(PENALTY_LABEL[p.kind] || p.kind)}</span></td>
          <td>${esc(p.note || '—')}</td>
          <td><small class="muted">${esc(p.judge_name || '—')}</small></td>
        </tr>`).join('')}</tbody></table>`
      : `<p class="muted">${esc(tr('Nessuna penalità negli altri tornei.'))}</p>`;
  }).catch((err) => { $('#pHistory').innerHTML = `<p class="muted">${esc(err.message)}</p>`; });
  $('#pSubmit').addEventListener('click', async () => {
    try {
      await apiFetch(`/tournaments/${tid}/penalties`, {
        method: 'POST',
        body: JSON.stringify({ registration_id: reg.id, kind: $('#pKind').value, note: $('#pNote').value.trim() }),
      });
      toast($('#pKind').value === 'disqualification'
        ? tr('Squalifica registrata: {nome} esce dal torneo.', { nome: name }) : tr('Penalità registrata.'));
      dlg.close();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

async function regAction(tid, act, rid, val) {
  const on = (val === 'true' || val === true);
  const reg = _players.find(r => String(r.id) === String(rid));
  if (!reg) return;
  // Aggiornamento ottimistico: al banco il feedback dev'essere immediato.
  // Se la chiamata fallisce si torna indietro e si dice perché.
  const prev = { payment_status: reg.payment_status, checked_in: reg.checked_in, dropped: reg.dropped };
  if (act === 'pay')     reg.payment_status = 'paid';
  if (act === 'checkin') reg.checked_in = on;
  if (act === 'drop')    reg.dropped = on;
  drawGiocatori(activeT());
  try {
    if (act === 'pay')     await apiFetch(`/tournaments/${tid}/registrations/${rid}/mark-paid`, { method: 'POST' });
    if (act === 'checkin') await apiFetch(`/tournaments/${tid}/registrations/${rid}/check-in?checked_in=${on}`, { method: 'PATCH' });
    if (act === 'drop')    await apiFetch(`/tournaments/${tid}/registrations/${rid}/drop?dropped=${on}`, { method: 'PATCH' });
  } catch (err) {
    Object.assign(reg, prev);
    if (isScreen(tabScreen(tid, 'giocatori'))) drawGiocatori(activeT());
    toast('Errore: ' + err.message);
  }
}


async function fetchAllRegs(tid) {
  const all = [];
  for (let page = 1; page < 100; page++) {
    const batch = await apiFetch(`/tournaments/${tid}/registrations?page=${page}&page_size=200`);
    if (!Array.isArray(batch) || !batch.length) break;
    all.push(...batch);
    if (batch.length < 200) break;
  }
  return all;
}


function toLocalInput(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}


function fmtLocal(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—'
    : d.toLocaleString('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}


async function saveDecklistControls(tid) {
  const raw = $('#ctlDeadline').value;
  try {
    await apiFetch(`/tournaments/${tid}/controls`, {
      method: 'PATCH',
      body: JSON.stringify({
        decklist_deadline: raw ? new Date(raw).toISOString() : null,
        decklists_public: $('#ctlDeckPub').checked,
      }),
    });
    toast('Controlli liste salvati.');
    await loadTournaments();
    render();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

/* ── ANNUNCI ─────────────────────────────────────────────
   Un annuncio senza tag va a tutti gli iscritti. Scegliendo dei tag va a chi ne
   porta almeno uno: il conteggio si aggiorna prima di scrivere, perche mandare a
   un sottoinsieme senza sapere quanto e grande e un errore facile da fare. */
async function renderAnnunci() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'annunci'));
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento annunci…</p>';

  let list = [];
  let tags = [];
  // Se i tag non arrivano si puo ancora mandare a tutti, che e il caso normale:
  // l'errore non blocca il modulo, ma va detto, non confuso con "non ci sono tag".
  // Un 403 invece e proprio "non ci sono tag": sono del negozio, e un negozio non c'e.
  let erroreTag = null;
  try {
    [list, tags] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/announcements`).then(r => r || []),
      apiFetch('/tags').then(r => r || []).catch((err) => {
        if (err.status !== 403) erroreTag = err;
        return [];
      }),
    ]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderAnnunci);
    return;
  }
  if (!onScreen()) return;

  const inviati = list.map(a => `
    <div class="ann-row">
      <div>
        <strong>${esc(a.title)}</strong>
        ${a.targeted
          ? `<span class="pill warn" title="Annuncio mirato">${esc(a.audience || 'mirato')}</span>`
          : '<span class="pill">tutti</span>'}
        <br><small class="muted">${esc(a.body)}</small>
      </div>
      <small class="muted">${new Date(a.created_at).toLocaleString('it-IT')}</small>
    </div>`).join('') || '<p class="muted">Nessun annuncio.</p>';

  const picker = tags.length
    ? `<fieldset class="tag-picker" style="grid-column:1/-1">
         <legend>${esc(tr('Destinatari'))}</legend>
         <label class="bo-check"><input type="checkbox" id="aAll" checked /> Tutti gli iscritti</label>
         <div id="aTags" class="tag-picker-list">
           ${tags.map(tag => `
             <label class="bo-check"><input type="checkbox" class="a-tag" value="${tag.id}" disabled />
               <span class="player-tag" style="color:${esc(tag.color)}">${esc(tag.name)}</span>
               <small class="muted">${tag.player_count}</small></label>`).join('')}
         </div>
         <p class="muted" id="aCount" style="margin:6px 0 0;font-size:.82rem">&nbsp;</p>
       </fieldset>`
    : erroreTag
      ? `<p class="muted" style="grid-column:1/-1;font-size:.85rem;color:var(--danger)">
           Tag non caricati (${esc(erroreTag.message)}): per ora l'annuncio va a tutti
           gli iscritti. Ricarica la scheda per sceglierne i destinatari.</p>`
      : `<p class="muted" style="grid-column:1/-1;font-size:.85rem">
           L'annuncio va a tutti gli iscritti. Per mandarlo a un sottoinsieme, crea dei
           tag in <strong>Community</strong> e assegnali ai giocatori.</p>`;

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Nuovo annuncio'))}</h3>
      <form id="annForm" class="bo-grid">
        <label style="grid-column:1/-1">Titolo<input id="aTitle" required placeholder="Pausa 10 minuti" /></label>
        <label style="grid-column:1/-1">Messaggio<textarea id="aBody" required
          placeholder="Verificate i tavoli, si riprende alle 15:00"></textarea></label>
        ${picker}
        <div class="a-email">
          <label class="bo-check"><input id="aEmail" type="checkbox" /> Invia anche via email</label>
          <small id="aEmailNote" class="muted"></small>
        </div>
        <button class="primary" type="submit" id="aSend">${esc(tr('Invia annuncio'))}</button>
      </form>
    </div>
    <div class="panel"><h3>${esc(tr('Annunci inviati'))}</h3>${inviati}</div>`;

  const boxes = () => [...$('#panel').querySelectorAll('.a-tag')];
  const picked = () => boxes().filter(c => c.checked).map(c => Number(c.value));
  const toEveryone = () => !$('#aAll') || $('#aAll').checked;

  /* Il conteggio arriva dal backend invece di essere stimato qui: e la stessa
     query che decidera i destinatari, quindi non puo divergere da cio che parte. */
  /* L'email parte solo se il server ha un SMTP e il torneo ha le notifiche
     accese. Prima la casella c'era sempre e, senza una delle due, non mandava
     niente senza dirlo. */
  function applicaEmail({ email_status: stato, emails, recipients }) {
    const casella = $('#aEmail');
    const nota = $('#aEmailNote');
    casella.disabled = stato !== 'ok';
    if (casella.disabled) casella.checked = false;
    if (stato === 'no_smtp') {
      nota.textContent = 'Il server non ha un servizio email: l’annuncio arriva in pagina e come notifica, non per email.';
    } else if (stato === 'tournament_off') {
      nota.innerHTML = `${esc(tr('Le email sono spente per questo torneo.'))}
        <button class="mini-button" id="aEmailOn" type="button">${esc(tr('Accendi le email del torneo'))}</button>`;
      $('#aEmailOn').addEventListener('click', async () => {
        try {
          await apiFetch(`/tournaments/${t.id}/controls`, {
            method: 'PATCH', body: JSON.stringify({ email_notifications_enabled: true }),
          });
          // Vale per tutto il torneo, non solo per gli annunci: va detto.
          toast('Email accese: partiranno anche conferme d’iscrizione e abbinamenti.');
          aggiornaConteggio();
        } catch (err) { toast('Errore: ' + err.message); }
      });
    } else if (stato === 'daily_limit') {
      nota.textContent = tr('Hai raggiunto il limite di annunci per email di oggi: questo arriva in pagina e come notifica.');
    } else {
      // Chi non ha confermato la sua email, o non è mai entrato: per email non gli si scrive.
      nota.textContent = emails < recipients
        ? tr("L'email arriva a {n} su {tot}: gli altri non hanno ancora confermato la loro email.", { n: emails, tot: recipients }) : '';
    }
  }

  async function aggiornaConteggio() {
    const box = $('#aCount');   // assente se il negozio non ha tag
    const tagIds = toEveryone() ? [] : picked();
    if (!toEveryone() && !tagIds.length) {
      if (box) box.textContent = 'Nessun tag selezionato: scegline almeno uno, o torna a "Tutti gli iscritti".';
      return;
    }
    if (box) box.textContent = 'Conteggio…';
    try {
      const qs = tagIds.map(id => `tag_ids=${id}`).join('&');
      const r = await apiFetch(`/tournaments/${t.id}/announcements/audience${qs ? '?' + qs : ''}`);
      if (!onScreen()) return;
      applicaEmail(r);
      if (box) {
        box.textContent = r.recipients === r.total
          ? tr('Lo leggono tutti gli iscritti: {tot}.', { tot: r.total })
          : `${tr('Lo leggono {n} iscritti su {tot}.', { n: r.recipients, tot: r.total })}${r.label ? ` (${r.label})` : ''}`;
      }
    } catch (err) {
      if (!onScreen()) return;
      const msg = 'Conteggio non riuscito: ' + err.message;
      if (box) box.textContent = msg; else $('#aEmailNote').textContent = msg;
    }
  }

  $('#aAll')?.addEventListener('change', () => {
    boxes().forEach(c => { c.disabled = toEveryone(); if (toEveryone()) c.checked = false; });
    aggiornaConteggio();
  });
  boxes().forEach(c => c.addEventListener('change', aggiornaConteggio));
  aggiornaConteggio();

  $('#annForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const tagIds = toEveryone() ? [] : picked();
    if (!toEveryone() && !tagIds.length) { toast('Scegli almeno un tag, o manda a tutti.'); return; }
    const invia = $('#aSend');
    invia.disabled = true;
    try {
      await apiFetch(`/tournaments/${t.id}/announcements`, { method: 'POST', body: JSON.stringify({
        title: $('#aTitle').value.trim(),
        body: $('#aBody').value.trim(),
        send_email: $('#aEmail').checked,
        tag_ids: tagIds,
      })});
      toast('Annuncio inviato.');
      renderAnnunci();
    } catch (err) { toast('Errore: ' + err.message); invia.disabled = false; }
  });
}

/* ── RISULTATI ───────────────────────────────────────────
   Classifica e report erano due schede separate sugli stessi dati. La classifica
   sta sopra: durante il torneo e quella che si guarda. */
async function renderRisultati() {
  const onScreen = startDraw(tabScreen(_activeId, 'risultati'));
  if (!onScreen()) return;
  // Arrivando da un'altra scheda; aggiornando questa, i risultati restano in vista.
  if (!$('#metaBox')) $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  if (!await renderReport(onScreen)) return;
  await renderOfficial(onScreen);
  await renderClassifica(onScreen);
}

/** Un riquadro dei risultati che non è arrivato: gli altri restano. */
function failedPanel(err) {
  $('#panel').insertAdjacentHTML('afterbegin', '<div class="panel" style="margin-bottom:16px"></div>');
  showFailure($('#panel').firstElementChild, err, renderRisultati);
}

/* ── Report ufficiale ────────────────────────────────────
   Negli eventi dell'editore (RCQ, Store Championship, premier) o con un ID
   evento: la classifica con gli ID dei giocatori e chi ha l'invito. Chi non ha
   dato l'ID si completa da qui, perché l'invito arriva lì. */
const OFFICIAL_TYPES = new Set(['rcq', 'store_championship', 'premier']);

async function renderOfficial(onScreen) {
  const t = activeT();
  if (!onScreen() || !t || !(OFFICIAL_TYPES.has(t.event_type) || t.sanction_id || t.invites)) return;
  let report;
  try { report = await apiFetch(`/tournaments/${t.id}/official-report`); } catch (err) {
    if (onScreen()) failedPanel(err);
    return;
  }
  if (!onScreen()) return;
  const done = report.status === 'completed';
  const rows = report.rows.map((r) => `<tr>
      <td>${r.position}</td>
      <td><strong>${esc(r.name)}</strong></td>
      <td>${r.publisher_id ? `<span class="handle">${esc(r.publisher_id)}</span>`
        : `<form class="toolbar" data-fix-id="${r.registration_id}">
            <input required maxlength="80" placeholder="${esc(tr('manca'))}" style="width:150px" />
            <button class="mini-button" type="submit">${esc(tr('Salva'))}</button></form>`}</td>
      <td>${esc(r.record)}</td>
      <td>${r.points}</td>
      <td>${r.invited ? `<span class="pill ok">🎟 ${esc(tr('Invito'))}</span>` : ''}</td>
    </tr>`).join('') || `<tr><td colspan="6" class="muted">${esc(tr('Ancora nessun giocatore in classifica.'))}</td></tr>`;
  const missing = report.missing_ids.length
    ? `<div class="bo-warning warn" style="margin-bottom:8px"><span class="bo-warning-icon" aria-hidden="true">⚠</span>
        <span class="bo-warning-text">${esc(tr('Senza {id}: {nomi}.', { id: report.publisher_id_label, nomi: report.missing_ids.join(', ') }))}</span></div>` : '';
  $('#panel').insertAdjacentHTML('afterbegin', `<div class="panel" style="margin-bottom:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Report ufficiale'))}</h3>
      <button class="secondary" id="officialCsv" type="button">${esc(tr('Scarica CSV'))}</button>
    </div>
    <p class="muted" style="margin:0 0 10px">${esc(report.sanction_label)}: <strong>${esc(report.sanction_id || tr('non indicato (Impostazioni)'))}</strong>
      · ${esc(tr('{n} giocatori', { n: report.players }))} · ${esc(report.rounds === 1 ? tr('1 turno') : tr('{n} turni', { n: report.rounds }))}
      · ${esc(!report.invites ? tr('nessun invito') : report.invites === 1 ? tr('invito al primo classificato') : tr('inviti ai primi {n}', { n: report.invites }))}
      ${done ? '' : ` · ${esc(tr('gli inviti si assegnano a torneo concluso'))}`}</p>
    ${missing}
    <div class="table-scroll"><table class="bo"><thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th>
      <th>${esc(report.publisher_id_label)}</th><th>${esc(tr('V/S/P'))}</th><th>${esc(tr('Punti'))}</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
  </div>`);
  $('#officialCsv').addEventListener('click', async () => {
    try {
      await apiDownload(`/tournaments/${t.id}/official-report.csv`, `report-${report.sanction_id || t.id}.csv`);
    } catch (err) { toast(err.message); }
  });
  $('#panel').querySelectorAll('[data-fix-id]').forEach((form) => form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/registrations/${form.dataset.fixId}/publisher-id`, {
        method: 'PUT', body: JSON.stringify({ publisher_id: form.querySelector('input').value.trim() }),
      });
      renderRisultati();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/* ── CLASSIFICA ──────────────────────────────────────── */
async function renderClassifica(onScreen) {
  const t = activeT();
  if (!onScreen() || !t) return;
  let standings;
  let regs;
  let teamRows;
  try {
    [standings, regs, teamRows] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/standings`).then((s) => s || []),
      // I premi non stanno nella classifica pubblica: vengono dagli iscritti.
      t.can_manage ? fetchAllRegs(t.id) : [],
      (t.team_size || 1) > 1 ? apiFetch(`/tournaments/${t.id}/team-standings`) : [],
    ]);
  } catch (err) {
    if (onScreen()) failedPanel(err);
    return;
  }
  const prizeOf = new Map(regs.map((r) => [r.id, r]));
  // Ogni gioco ha i suoi spareggi, nell'ordine in cui contano.
  const columns = tiebreakerColumns((await gameInfo(t.game))?.tiebreakers);
  const rows = standings.map(s => `
    <tr>
      <td>${s.position}</td>
      <td><strong>${esc(s.name)}</strong></td>
      <td>${s.points}</td>
      <td>${esc(s.record)}</td>
      ${columns.map((c) => `<td>${fmtPercent(s[c.key])}</td>`).join('')}
      ${t.can_manage ? `<td>${prizeCell(prizeOf.get(s.registration_id))}</td>` : ''}
    </tr>`).join('') || `<tr><td colspan="${5 + columns.length}" class="muted">Nessun dato: genera un turno e inserisci i risultati.</td></tr>`;
  let teamHtml = '';
  if ((t.team_size || 1) > 1) {
    teamHtml = `<div class="panel" style="margin-bottom:16px"><h3>${esc(tr('Classifica a squadre'))}</h3>
      <table class="bo"><thead><tr><th>#</th><th>${esc(tr('Squadra'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('V/S/P'))}</th><th>OMW%</th><th>${esc(tr('Posti vinti'))}</th></tr></thead>
      <tbody>${teamRows.map((r) => `<tr><td>${r.position}</td><td><strong>${esc(r.name)}</strong></td><td>${r.points}</td><td>${esc(r.record)}</td><td>${fmtPercent(r.opponent_match_win_percentage)}</td><td>${r.seat_wins}</td></tr>`).join('')
        || `<tr><td colspan="6" class="muted">${esc(tr('Nessun incontro concluso.'))}</td></tr>`}</tbody></table></div>`;
  }
  const html = `${teamHtml}<div class="panel" style="margin-bottom:16px"><h3>${esc(tr('Classifica'))}</h3>
    <table class="bo"><thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('V/S/P'))}</th>
      ${columns.map((c) => `<th>${esc(c.label)}</th>`).join('')}${t.can_manage ? `<th>${esc(tr('Premio'))}</th>` : ''}</tr></thead><tbody>${rows}</tbody></table></div>`;
  if (!onScreen()) return;
  $('#panel').insertAdjacentHTML('afterbegin', html);
  $('#panel').querySelectorAll('[data-prize]').forEach((b) => b.addEventListener('click', () => togglePrize(t, b)));
}

/* Il premio consegnato: cosa e quando. Chi l'ha dato resta nel registro. */
function prizeCell(reg) {
  if (!reg) return '';
  if (reg.prize_given_at) {
    return `<span class="pill ok">✓ ${esc(reg.prize_note || tr('consegnato'))}</span>
      <button class="mini-button" data-prize="${reg.id}" data-given="1" type="button">${esc(tr('Annulla'))}</button>`;
  }
  return `<button class="mini-button" data-prize="${reg.id}" type="button">${esc(tr('Consegna'))}</button>`;
}

async function togglePrize(t, button) {
  const given = button.dataset.given !== '1';
  let note = '';
  if (given) {
    note = prompt(tr('Cosa gli consegni? (es. "3 buste", "20 € di credito")'), '');
    if (note === null) return;
  } else if (!confirm(tr('Annullare la consegna del premio?'))) {
    return;
  }
  try {
    await apiFetch(`/tournaments/${t.id}/registrations/${button.dataset.prize}/prize`, {
      method: 'PUT', body: JSON.stringify({ given, note: note.trim() }),
    });
    toast(given ? tr('Premio segnato come consegnato.') : tr('Consegna annullata.'));
    renderRisultati();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* ── REPORT ──────────────────────────────────────────── */
async function renderReport(onScreen) {
  let reports;
  try {
    reports = await apiFetch('/tournaments/reports/mine').catch(orWhenMissing([]));
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderRisultati);
    return false;
  }
  if (!onScreen()) return false;
  const totRev = reports.reduce((s, r) => s + r.revenue_cents, 0);
  const totPlayers = reports.reduce((s, r) => s + r.registrations, 0);
  const rows = reports.map(r => `
    <tr>
      <td><strong>${esc(r.tournament_name)}</strong><br><small class="muted">${esc(r.format)} · ${fmtDate(r.starts_on)}</small></td>
      <td>${r.registrations}</td>
      <td>${r.paid_count}</td>
      <td>${money(r.revenue_cents, r.currency)}</td>
      <td><button class="secondary" data-meta="${r.tournament_id}" type="button">📊 Meta</button></td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">Nessun torneo.</td></tr>';
  $('#panel').innerHTML = `
    <div class="bo-grid" style="margin-bottom:14px">
      <div class="panel" style="text-align:center"><small class="muted">Incasso totale</small><div style="font-size:1.5rem;font-weight:bold">${money(totRev)}</div></div>
      <div class="panel" style="text-align:center"><small class="muted">Presenze totali</small><div style="font-size:1.5rem;font-weight:bold">${totPlayers}</div></div>
      <div class="panel" style="text-align:center"><small class="muted">Tornei</small><div style="font-size:1.5rem;font-weight:bold">${reports.length}</div></div>
    </div>
    <div class="panel"><h3 style="display:flex;justify-content:space-between;align-items:center">Report incassi
      <button class="secondary" id="repCsv" type="button">${esc(tr('Scarica CSV'))}</button></h3>
      <table class="bo"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Iscritti'))}</th><th>${esc(tr('Paganti'))}</th><th>${esc(tr('Incasso'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div id="metaBox"></div>`;
  $('#repCsv').addEventListener('click', () => downloadReportCsv(reports));
  $('#panel').querySelectorAll('[data-meta]').forEach(btn =>
    btn.addEventListener('click', () => loadMetaStats(btn.dataset.meta)));
  return true;
}

/* #41 Statistiche meta: archetipi più giocati + win rate per archetipo. */
async function loadMetaStats(tid) {
  const box = $('#metaBox');
  box.innerHTML = '<div class="panel">Carico statistiche meta…</div>';
  let stats = [];
  try { stats = (await apiFetch(`/tournaments/${tid}/meta-stats`)) || []; }
  catch (err) { box.innerHTML = `<div class="panel muted">Errore: ${esc(err.message)}</div>`; return; }
  if (!stats.length) { box.innerHTML = '<div class="panel muted">Nessun dato meta per questo torneo.</div>'; return; }
  const rows = stats.map(s => `
    <tr>
      <td><strong>${esc(s.archetype)}</strong></td>
      <td>${s.players}</td>
      <td>${s.wins}/${s.losses}/${s.draws}</td>
      <td>${fmtPercent(s.win_rate)}</td>
    </tr>`).join('');
  box.innerHTML = `<div class="panel"><h3>${esc(tr('Statistiche meta'))}</h3>
    <table class="bo"><thead><tr><th>${esc(tr('Archetipo'))}</th><th>${esc(tr('Giocatori'))}</th><th>${esc(tr('V/S/P'))}</th><th>${esc(tr('% vittorie'))}</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;
}

/* Una cella CSV. Le risposte le scrivono i giocatori: un testo che comincia
   con = + - @ un foglio di calcolo lo eseguirebbe come formula, quindi si
   apre con un apice e resta testo. */
function csvCell(value) {
  let s = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return `"${s.replace(/"/g, '""')}"`;
}

function downloadCsv(filename, rows) {
  const blob = new Blob(['\ufeff' + rows.map((row) => row.map(csvCell).join(',')).join('\n')],
    { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/* Gli iscritti con le risposte alle domande: per le magliette, i tavoli, la cassa. */
function downloadPlayersCsv(t) {
  const state = (r) => (r.dropped ? 'drop' : r.waitlisted ? 'attesa' : 'iscritto');
  const header = ['Nome', 'Email', 'ID editore', 'Pagamento', 'Check-in', 'Stato', ..._fields.map((f) => f.label)];
  const rows = _players.map((r) => [
    r.player?.display_name || '', r.player_kind === 'account' ? r.player_email : (r.guardian_email || ''),
    r.wizards_account, r.payment_status,
    r.checked_in ? 'sì' : '', state(r), ..._fields.map((f) => r.answers?.[f.id] || ''),
  ]);
  const name = String(t.name).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  downloadCsv(`iscritti-${name || t.id}.csv`, [header, ...rows]);
}

/* Genera e scarica il report incassi in CSV (lato client). */
function downloadReportCsv(reports) {
  const header = ['Torneo', 'Formato', 'Data', 'Iscritti', 'Paganti', 'Incasso', 'Valuta'];
  const lines = [header.join(',')];
  for (const r of reports) {
    lines.push([r.tournament_name, r.format, r.starts_on, r.registrations, r.paid_count,
                (r.revenue_cents / 100).toFixed(2), r.currency].map(csvCell).join(','));
  }
  const blob = new Blob(['﻿' + lines.join('\n')], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `report-incassi-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

onReady(init);

/* ── TAG ─────────────────────────────────────────────────
   Etichette sui giocatori del negozio, assegnabili in blocco partendo dagli
   iscritti del torneo attivo. */
async function renderTag() {
  const onScreen = startDraw('community');
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento tag…</p>';
  try { await myStore(); } catch (err) {
    if (!onScreen()) return;
    if (err.status === 404) return renderTagNoStore();
    showFailure($('#panel'), err, renderTag);
    return;
  }

  // Community e una sezione di primo livello: non eredita nessun evento attivo.
  // Da quale evento pescare i giocatori si sceglie qui, in chiaro.
  if (!_tagEventId) _tagEventId = _tournaments[0] ? String(_tournaments[0].id) : null;
  const t = _tournaments.find(x => String(x.id) === String(_tagEventId));
  let tags;
  let regs;
  try {
    [tags, regs] = await Promise.all([apiFetch('/tags'), t ? fetchAllRegs(t.id) : []]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderTag);
    return;
  }
  if (!onScreen()) return;

  const tagRows = tags.map(tag => `
    <tr>
      <td><span class="player-tag" style="color:${esc(tag.color)}">${esc(tag.name)}</span></td>
      <td class="muted">${esc(tag.description || '—')}</td>
      <td>${tag.player_count}</td>
      <td class="row-actions">
        <button class="mini-button" data-drop-tag="${tag.id}" type="button" style="color:var(--danger,#ef6a5e)">${esc(tr('Elimina'))}</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="4" class="muted">Nessun tag: creane uno qui sotto.</td></tr>';

  const regRows = regs.map(r => `
    <tr>
      <td><label class="bo-check">
        <input type="checkbox" data-player="${r.player_id}" /> ${esc(r.player?.display_name || r.player_email)}
      </label></td>
      <td>${(r.tags || []).map(x => `<span class="player-tag" style="color:${esc(x.color)}">${esc(x.name)}</span>`).join('') || '<span class="muted">—</span>'}</td>
    </tr>`).join('') || '<tr><td colspan="2" class="muted">Nessun iscritto nel torneo attivo.</td></tr>';

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Tag del negozio'))}</h3>
      <table class="bo"><thead><tr><th>Tag</th><th>${esc(tr('Descrizione'))}</th><th>${esc(tr('Giocatori'))}</th><th></th></tr></thead>
        <tbody>${tagRows}</tbody></table>
      <form id="newTag" class="bo-grid" style="margin-top:12px">
        <label class="span-2">Nome<input id="tgName" required maxlength="60" placeholder="Habitué" /></label>
        <label>Colore<input id="tgColor" type="color" value="#c6ff3d" /></label>
        <label style="grid-column:1/-1">Descrizione<input id="tgDesc" maxlength="240" placeholder="A cosa serve questo tag" /></label>
        <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Crea tag'))}</button>
      </form>
    </div>

    <div class="panel">
      <h3>${esc(tr('Assegna agli iscritti'))}</h3>
      <div class="toolbar" style="margin-bottom:10px">
        <label>Giocatori di
          <select id="tgEvent">${_tournaments.map(x =>
            `<option value="${x.id}" ${String(x.id) === String(_tagEventId) ? 'selected' : ''}>${esc(x.name)}</option>`).join('')
            || '<option value="">— nessun evento —</option>'}</select>
        </label>
        <label>Tag <select id="tgPick" ${tags.length ? '' : 'disabled'}>${tags.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')
          || `<option value="">${esc(tr('— nessun tag —'))}</option>`}</select></label>
        <button class="primary" id="tgAssign" type="button" ${tags.length ? '' : 'disabled'}>${esc(tr('Assegna ai selezionati'))}</button>
      </div>
      <table class="bo"><thead><tr>
        <th><label class="bo-check"><input type="checkbox" id="tgAll" title="Seleziona tutti" /> Giocatore</label></th><th>Tag</th>
      </tr></thead><tbody>${regRows}</tbody></table>
    </div>
    <div id="suspBox"></div>`;
  renderSuspensions();

  $('#newTag').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/tags', { method: 'POST', body: JSON.stringify({
        name: $('#tgName').value.trim(), color: $('#tgColor').value,
        description: $('#tgDesc').value.trim(),
      })});
      toast('Tag creato.');
      renderTag();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#panel').querySelectorAll('[data-drop-tag]').forEach(btn =>
    btn.addEventListener('click', async () => {
      if (!window.confirm('Eliminare il tag? Sparisce da tutti i giocatori.')) return;
      try {
        await apiFetch(`/tags/${btn.dataset.dropTag}`, { method: 'DELETE' });
        toast('Tag eliminato.');
        renderTag();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#tgEvent')?.addEventListener('change', (e) => { _tagEventId = e.target.value; renderTag(); });

  $('#tgAll')?.addEventListener('change', (e) => {
    $('#panel').querySelectorAll('[data-player]').forEach(b => { b.checked = e.target.checked; });
  });

  $('#tgAssign')?.addEventListener('click', async () => {
    const ids = [...$('#panel').querySelectorAll('[data-player]:checked')].map(b => +b.dataset.player);
    if (!ids.length) { toast('Seleziona almeno un giocatore.'); return; }
    try {
      await apiFetch(`/tags/${$('#tgPick').value}/players`, {
        method: 'POST', body: JSON.stringify({ user_ids: ids }),
      });
      toast(`Tag assegnato a ${ids.length} giocatori.`);
      renderTag();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/** I tag sono clienti del negozio e li vede solo il suo staff: senza negozio
    non ce ne sono, e quelli creati prima vengono con chi lo apre. */
function renderTagNoStore() {
  $('#panel').innerHTML = `
    <div class="panel">
      <h3>${esc(tr('Tag del negozio'))}</h3>
      <p class="muted" style="margin-top:0">${esc(tr('I tag etichettano i clienti di un negozio e li vede solo il suo staff: per usarli apri il tuo negozio. I tag che hai creato finora vengono con te.'))}</p>
      <button class="primary" id="tgOpenStore" type="button">${esc(tr('Apri il negozio'))}</button>
    </div>
    <div id="suspBox"></div>`;
  $('#tgOpenStore').addEventListener('click', () =>
    document.querySelector('.bo-nav-item[data-section="negozio"]')?.click());
  renderSuspensions();
}

/* ── SOSPENSIONI ─────────────────────────────────────────
   Un giocatore tenuto fuori dagli eventi del negozio, con il motivo e fino a
   quando. Lo storico resta: anche le revocate servono a decidere la prossima. */
async function renderSuspensions() {
  const box = $('#suspBox');
  if (!box) return;
  let store;
  try { store = await myStore(); } catch {
    box.innerHTML = `<div class="panel" style="margin-top:16px"><h3>${esc(tr('Sospensioni'))}</h3>
      <p class="muted" style="margin:0">${esc(tr('Le sospensioni valgono per gli eventi di un negozio: apri il tuo dalla sezione Negozio.'))}</p></div>`;
    return;
  }
  const base = `/organizations/${encodeURIComponent(store.slug)}/suspensions`;
  let list;
  try { list = await apiFetch(base); } catch (err) { showFailure(box, err, renderSuspensions); return; }
  if (!box.isConnected) return;
  const state = (s) => {
    if (s.active) return `<span class="pill warn">${esc(tr('In corso'))}</span>`;
    if (s.lifted_at) return `<span class="muted">${esc(tr('Revocata il {data}', { data: fmtDate(s.lifted_at) }))}</span>`;
    return `<span class="muted">${esc(tr('Finita'))}</span>`;
  };
  const rows = list.map((s) => `<tr>
      <td>${esc(s.display_name)}<br><small class="muted">${esc(s.email)}</small></td>
      <td>${esc(s.reason)}</td>
      <td>${esc(fmtDate(s.created_at))} → ${s.ends_on ? esc(fmtDate(s.ends_on)) : esc(tr('finché non la revochi'))}
        ${s.created_by_name ? `<br><small class="muted">${esc(tr('da {nome}', { nome: s.created_by_name }))}</small>` : ''}</td>
      <td>${state(s)}</td>
      <td class="row-actions">${s.active ? `<button class="mini-button" data-lift="${s.id}" type="button">${esc(tr('Revoca'))}</button>` : ''}</td>
    </tr>`).join('')
    || `<tr><td colspan="5" class="muted">${esc(tr('Nessuna sospensione.'))}</td></tr>`;
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Sospensioni'))}</h3>
      <button class="secondary" id="suspNew" type="button">${esc(tr('Sospendi un giocatore'))}</button>
    </div>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi è sospeso non si iscrive agli eventi del negozio. Il motivo lo vede solo lo staff; il giocatore sa fino a quando.'))}</p>
    <table class="bo"><thead><tr><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Motivo'))}</th><th>${esc(tr('Periodo'))}</th><th></th><th></th></tr></thead>
      <tbody>${rows}</tbody></table>
  </div>`;
  $('#suspNew').addEventListener('click', () => openSuspendDialog(store.slug, null, renderSuspensions));
  box.querySelectorAll('[data-lift]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Revocare la sospensione? Potrà di nuovo iscriversi agli eventi del negozio.'))) return;
    try {
      await apiFetch(`${base}/${b.dataset.lift}/lift`, { method: 'POST' });
      toast(tr('Sospensione revocata.'));
      renderSuspensions();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/** Sospende un giocatore: dalla riga degli iscritti (si sa già chi) o dalla
    Community (si scrive l'email). */
function openSuspendDialog(slug, who, onDone) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Sospensione'))}</span>
        <h2>${who ? esc(tr('Sospendi {nome}', { nome: who.name })) : esc(tr('Sospendi un giocatore'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        ${who ? '' : `<label style="grid-column:1/-1">Email<input id="spEmail" type="email" required placeholder="${esc(tr('email del suo account'))}" /></label>`}
        <label style="grid-column:1/-1">${esc(tr('Motivo'))}<textarea id="spReason" required minlength="3" maxlength="500" style="min-height:70px" placeholder="${esc(tr('Lo vede solo lo staff del negozio'))}"></textarea></label>
        <label>${esc(tr('Fino al (compreso)'))}<input id="spUntil" type="date" /></label>
        <p class="muted" style="grid-column:1/-1;margin:0;font-size:.82rem">${esc(tr('Senza data vale finché non la revochi. Le iscrizioni che ha già restano: le trovi segnalate negli avvisi dei tornei.'))}</p>
      </div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="spSubmit" type="button">${esc(tr('Sospendi'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#spSubmit').addEventListener('click', async () => {
    const body = {
      reason: $('#spReason').value.trim(),
      ends_on: $('#spUntil').value || null,
      ...(who ? { user_id: who.user_id } : { email: $('#spEmail').value.trim() }),
    };
    if (body.reason.length < 3) { toast(tr('Scrivi il motivo.')); return; }
    if (!who && !body.email) { toast(tr("Scrivi l'email del giocatore.")); return; }
    try {
      await apiFetch(`/organizations/${encodeURIComponent(slug)}/suspensions`, { method: 'POST', body: JSON.stringify(body) });
      dlg.close();
      toast(tr('Giocatore sospeso.'));
      onDone?.();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── MANIFESTAZIONI ──────────────────────────────────────
   Il contenitore di piu tournaments che si svolgono insieme: un weekend con main
   event e side event. Si chiama cosi in interfaccia perche "Eventi", qui in
   back-office, sono gia i singoli tournaments; nel modello resta `Event`.

   Il motivo per cui esiste: lo staff si nomina una volta sola e vale su tutte
   le tappe. */

let _events = [];
let _editEvent = false;     // aprendo la manifestazione, portare subito al modulo di modifica
let _openEventId = null;

async function renderManifestazioni() {
  if (_openEventId) return renderManifestazione(_openEventId);
  const onScreen = startDraw('manifestazioni');
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  try { _events = await apiFetch('/events/mine') || []; }
  catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderManifestazioni);
    return;
  }
  if (!onScreen()) return;

  const card = (e) => `
    <article class="bo-event" data-open-event="${e.id}">
      <div class="bo-event-main">
        <div class="tile-meta">
          <span class="pill ${e.is_public ? 'ok' : 'warn'}">${esc(e.is_public ? tr('pubblica') : tr('privata'))}</span>
          ${warnChip(e.warnings)}
        </div>
        <div class="bo-event-name">${esc(e.name)}</div>
        <div class="tile-meta">
          <span>${fmtDate(e.starts_on)}${e.ends_on ? ' → ' + fmtDate(e.ends_on) : ''}</span>
          ${e.venue ? `<span>${esc(e.venue)}</span>` : ''}
          <span>${esc(stagesText(e.tournament_count))}</span>
        </div>
      </div>
      <div class="bo-event-actions row-actions">
        <button class="mini-button" data-edit-event="${e.id}" type="button">✏ ${esc(tr('Modifica'))}</button>
      </div>
    </article>`;

  $('#panel').innerHTML = `
    <div class="bo-head">
      <h2>${esc(tr('Manifestazioni'))}</h2>
      <button class="primary" id="evNew" type="button">${esc(tr('+ Nuova manifestazione'))}</button>
    </div>
    <p class="muted" style="margin:-8px 0 16px;max-width:64ch">
      ${esc(tr('Raggruppa più tornei che si svolgono insieme. Chi nomini capojudge qui lo è su tutte le tappe, senza rinominarlo torneo per torneo.'))}
    </p>
    ${_events.length
      ? `<div class="bo-event-list">${_events.map(card).join('')}</div>`
      : '<p class="empty">Nessuna manifestazione. Creane una per raggruppare i tornei di un weekend.</p>'}`;

  $('#evNew').addEventListener('click', openManifestazioneDialog);
  $('#panel').querySelectorAll('[data-open-event]').forEach((c) =>
    c.addEventListener('click', (e) => {
      _editEvent = Boolean(e.target.closest('[data-edit-event]'));
      _openEventId = c.dataset.openEvent;
      render();
    }));
}

function openManifestazioneDialog() {
  const dlg = $('#boDialog');
  const oggi = new Date().toISOString().slice(0, 10);
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Manifestazione</span><h2>${esc(tr('Nuova manifestazione'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label style="grid-column:1/-1">Nome<input id="evName" required maxlength="180" placeholder="Weekend di primavera" /></label>
        <label>Dal<input id="evFrom" type="date" required value="${oggi}" /></label>
        <label>Al<input id="evTo" type="date" /></label>
        <label>Luogo<input id="evVenue" maxlength="180" /></label>
        <label>${esc(tr('Città'))}<input id="evCity" maxlength="120" placeholder="Milano" /></label>
        <label style="grid-column:1/-1">Descrizione<textarea id="evDesc" style="min-height:70px"></textarea></label>
        <label class="bo-check"><input id="evPub" type="checkbox" checked /> Pagina pubblica</label>
      </div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="evSave" type="button">${esc(tr('Crea'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#evSave').addEventListener('click', async () => {
    const body = {
      name: $('#evName').value.trim(),
      starts_on: $('#evFrom').value,
      ends_on: $('#evTo').value || null,
      venue: $('#evVenue').value.trim(),
      city: $('#evCity').value.trim(),
      description: $('#evDesc').value.trim(),
      is_public: $('#evPub').checked,
    };
    if (!body.name || !body.starts_on) { toast('Nome e data di inizio obbligatori.'); return; }
    try {
      const created = await apiFetch('/events', { method: 'POST', body: JSON.stringify(body) });
      dlg.close();
      toast('Manifestazione creata.');
      _openEventId = String(created.id);   // si entra subito: il passo dopo e aggiungere tappe
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── Dentro una manifestazione ───────────────────────── */

async function renderManifestazione(eventId) {
  const onScreen = startDraw('manifestazioni');
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  let staff = [];
  try {
    if (!_events.length) _events = await apiFetch('/events/mine') || [];
    staff = await apiFetch(`/events/${eventId}/staff`) || [];
  } catch (err) {
    if (err.status === 404) { _openEventId = null; return renderManifestazioni(); }
    if (onScreen()) showFailure($('#panel'), err, () => renderManifestazione(eventId));
    return;
  }

  if (!onScreen()) return;
  const ev = _events.find((e) => String(e.id) === String(eventId));
  if (!ev) { _openEventId = null; return renderManifestazioni(); }

  const warnings = ev.warnings || [];
  const fuoriPeriodo = new Set(warnings
    .filter(w => w.code === 'stage_outside_period')
    .map(w => String(w.tournament_id)));

  // Le tappe si scelgono fra i propri tornei: quelli gia dentro e quelli liberi.
  const dentro = _tournaments.filter((t) => t.event_slug === ev.slug);
  const fuori = _tournaments.filter((t) => !t.event_slug);

  const tappa = (t, inside) => `
    <tr>
      <td><strong>${esc(t.name)}</strong><br><small class="muted">${esc(t.format)} · ${fmtDate(t.starts_on)}</small>
        ${inside && fuoriPeriodo.has(String(t.id))
          ? '<span class="pill warn" title="La data cade fuori dal periodo della manifestazione">fuori periodo</span>'
          : ''}</td>
      <td><span class="pill ${t.status === 'running' ? 'ok' : 'warn'}">${esc(statusLabel(t.status))}</span></td>
      <td class="row-actions">
        <button class="mini-button" data-${inside ? 'detach' : 'attach'}="${t.id}" type="button">
          ${inside ? 'Togli' : 'Aggiungi'}
        </button>
      </td>
    </tr>`;

  const staffRows = staff.map((m) => `
    <tr>
      <td><strong>${esc(m.display_name)}</strong><br><small class="muted">${esc(m.email)}</small></td>
      <td><span class="pill ${m.role === 'head_judge' ? 'ok' : ''}">${esc(STAFF_LABEL[m.role] || m.role)}</span></td>
      <td class="row-actions">
        <button class="mini-button" data-drop-staff="${m.id}" type="button" style="color:var(--danger)">${esc(tr('Rimuovi'))}</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuno: nomina qui il capojudge del weekend.</td></tr>';

  $('#panel').innerHTML = `
    <div class="bo-crumb">
      <button class="bo-back" id="evBack" type="button">${esc(tr('← Manifestazioni'))}</button>
      <div class="bo-crumb-title">
        <strong>${esc(ev.name)}</strong>
        <span class="muted">${fmtDate(ev.starts_on)}${ev.ends_on ? ' → ' + fmtDate(ev.ends_on) : ''}
          · ${esc(stagesText(ev.tournament_count))}
          <span class="pill ${ev.is_public ? 'ok' : 'warn'}">${esc(ev.is_public ? tr('pubblica') : tr('privata'))}</span></span>
      </div>
      <div class="bo-crumb-actions">
        <button class="mini-button" id="evEdit" type="button">✏ ${esc(tr('Modifica'))}</button>
        ${ev.is_public ? `<a class="mini-button" href="event-page.html?e=${esc(ev.slug)}" target="_blank" rel="noopener">${esc(tr('Pagina pubblica'))} ↗</a>` : ''}
      </div>
    </div>

    ${warnings.length ? `
      <div class="bo-warnings" style="margin-bottom:16px">
        ${warnings.map(w => `
          <div class="bo-warning ${w.level === 'warn' ? 'warn' : 'info'}">
            <span class="bo-warning-icon" aria-hidden="true">${w.level === 'warn' ? '⚠' : 'ℹ'}</span>
            <span class="bo-warning-text">${esc(warningText(w))}</span>
          </div>`).join('')}
      </div>` : ''}

    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Tappe'))} (${dentro.length})</h3>
      <table class="bo"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Stato'))}</th><th></th></tr></thead>
        <tbody>${dentro.map((t) => tappa(t, true)).join('')
          || '<tr><td colspan="3" class="muted">Nessuna tappa.</td></tr>'}</tbody></table>
      ${fuori.length ? `
        <h4 style="margin:16px 0 6px;font-size:.9rem">Tornei liberi</h4>
        <table class="bo"><tbody>${fuori.map((t) => tappa(t, false)).join('')}</tbody></table>` : ''}
    </div>

    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Staff della manifestazione'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">
        Vale su tutte le tappe. Se qualcuno ha anche un incarico su un singolo
        torneo, conta il piu alto dei due.</p>
      <table class="bo"><thead><tr><th>${esc(tr('Persona'))}</th><th>${esc(tr('Ruolo'))}</th><th></th></tr></thead>
        <tbody>${staffRows}</tbody></table>
      <form id="evStaffForm" class="bo-grid" style="margin-top:12px">
        <label>Email<input id="evStaffEmail" type="email" required placeholder="judge@email.com" /></label>
        <label>Ruolo<select id="evStaffRole">
          <option value="judge">Judge</option>
          <option value="scorekeeper">${esc(tr('Scorekeeper'))}</option>
          <option value="head_judge">Capojudge</option>
        </select></label>
        <button class="primary" type="submit">${esc(tr('Nomina'))}</button>
      </form>
    </div>

    <div class="panel">
      <h3>${esc(tr('Anagrafica'))}</h3>
      <form id="evEditForm" class="bo-grid">
        <label style="grid-column:1/-1">Nome<input id="evEName" maxlength="180" value="${esc(ev.name)}" /></label>
        <label>Dal<input id="evEFrom" type="date" value="${esc(String(ev.starts_on).slice(0, 10))}" /></label>
        <label>Al<input id="evETo" type="date" value="${ev.ends_on ? esc(String(ev.ends_on).slice(0, 10)) : ''}" /></label>
        <label>Luogo<input id="evEVenue" maxlength="180" value="${esc(ev.venue)}" /></label>
        <label>${esc(tr('Città'))}<input id="evECity" maxlength="120" value="${esc(ev.city || '')}" /></label>
        <label style="grid-column:1/-1">Descrizione<textarea id="evEDesc" style="min-height:70px">${esc(ev.description)}</textarea></label>
        <label class="bo-check"><input id="evEPub" type="checkbox" ${ev.is_public ? 'checked' : ''} /> Pagina pubblica</label>
        <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Salva'))}</button>
      </form>
    </div>`;

  const reload = async () => {
    _events = await apiFetch('/events/mine') || [];
    await loadTournaments();
    render();
  };

  $('#evBack').addEventListener('click', () => { _openEventId = null; render(); });
  // Il modulo sta in fondo, dopo tappe e staff: "Modifica" ci porta e mette il cursore sul nome.
  const goToEdit = () => {
    $('#evEditForm').scrollIntoView({ behavior: 'smooth', block: 'center' });
    $('#evEName').focus({ preventScroll: true });
  };
  $('#evEdit').addEventListener('click', goToEdit);
  if (_editEvent) { _editEvent = false; goToEdit(); }

  $('#panel').querySelectorAll('[data-attach]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        const r = await apiFetch(`/events/${eventId}/tournaments/${b.dataset.attach}`, { method: 'POST' });
        const fuori = (r?.warnings || []).some(w =>
          w.code === 'stage_outside_period' && String(w.tournament_id) === b.dataset.attach);
        toast(fuori ? 'Tappa aggiunta, ma cade fuori dal periodo della manifestazione.' : 'Tappa aggiunta.');
        await reload();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
  $('#panel').querySelectorAll('[data-detach]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/events/${eventId}/tournaments/${b.dataset.detach}`, { method: 'DELETE' });
        toast('Tappa tolta.');
        await reload();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
  $('#panel').querySelectorAll('[data-drop-staff]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/events/${eventId}/staff/${b.dataset.dropStaff}`, { method: 'DELETE' });
        toast('Rimosso.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#evStaffForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/events/${eventId}/staff`, { method: 'POST', body: JSON.stringify({
        email: $('#evStaffEmail').value.trim(), role: $('#evStaffRole').value,
      })});
      toast('Nominato.');
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#evEditForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/events/${eventId}`, { method: 'PATCH', body: JSON.stringify({
        name: $('#evEName').value.trim(),
        starts_on: $('#evEFrom').value,
        ends_on: $('#evETo').value || null,
        venue: $('#evEVenue').value.trim(),
        description: $('#evEDesc').value.trim(),
        is_public: $('#evEPub').checked,
      })});
      toast('Salvato.');
      await reload();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── IMPOSTAZIONI ────────────────────────────────────────
   Tutto quello che si era deciso alla creazione, modificabile. A torneo avviato
   alcune voci si bloccano (le decide il backend, LOCKED_AFTER_START): qui si
   disattivano con il motivo, così non si prova a cambiarle per niente. */
const LOCKED_AFTER_START = new Set([
  'game', 'format', 'best_of', 'starts_on', 'start_time', 'capacity', 'entry_fee',
  'pay_at_event', 'pay_stripe', 'pay_paypal', 'structure', 'swiss_rounds', 'top_cut_size',
  'decklist_required', 'check_in_required', 'team_size', 'is_online',
]);

async function renderImpostazioni() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'impostazioni'));
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  // Un torneo di un gioco oggi spento lo tiene: tra le scelte c'è anche il suo.
  const enabled = await loadGames();
  if (!onScreen()) return;
  const games = enabled.some((g) => g.code === (t.game || 'mtg')) ? enabled
    : [...enabled, { code: t.game, name: gameLabel(t.game), formats: [], default_best_of: t.best_of || 3 }];
  const started = !['draft', 'published'].includes(t.status);
  const following = followingInSeries(t);
  const lock = (name) => (started && LOCKED_AFTER_START.has(name)
    ? `disabled title="${esc(tr('Non si cambia a torneo avviato'))}"` : '');
  const checked = (v) => (v ? 'checked' : '');
  const option = (value, label, current) =>
    `<option value="${esc(value)}"${String(value) === String(current) ? ' selected' : ''}>${esc(label)}</option>`;

  $('#panel').innerHTML = `
    <form id="setForm" class="settings-form">
      ${started ? `<p class="muted" style="margin:0 0 12px">${esc(tr('Il torneo è avviato: gioco, formato, date, capienza, quota, pagamenti e struttura non si cambiano più.'))}</p>` : ''}

      <div class="panel">
        <h3>${esc(tr('Generale'))}</h3>
        <div class="bo-grid">
          <label style="grid-column:1/-1">Nome<input id="sName" required value="${esc(t.name)}" /></label>
          <label ${games.length > 1 ? '' : 'style="display:none"'}>${esc(tr('Gioco'))}<select id="sGame" ${lock('game')}>
            ${games.map((g) => option(g.code, g.name, t.game || 'mtg')).join('')}</select></label>
          <label>Formato${formatPicker('sFormat', (games.find((g) => g.code === t.game) || games[0])?.formats || [], t.format)}</label>
          <label>Tipo evento<select id="sType">
            ${EVENT_TYPES.map((x) => option(x.value, x.label, t.event_type)).join('')}</select></label>
          <label>Livello (REL)<select id="sRel">
            ${RELS.map((r) => option(r, r, t.rules_enforcement_level)).join('')}</select></label>
          <label>${esc(games.find((g) => g.code === (t.game || 'mtg'))?.sanction_label || tr('ID evento'))}<input id="sSanction" maxlength="60" value="${esc(t.sanction_id || '')}" /></label>
          <label title="${esc(tr('Quanti dei primi in classifica ricevono un invito (1 in un RCQ)'))}">${esc(tr('Inviti'))}<input id="sInvites" type="number" min="0" max="64" value="${t.invites || 0}" /></label>
          <label style="grid-column:1/-1">${esc(tr('Descrizione'))}<textarea id="sDesc" style="min-height:70px">${esc(t.description || '')}</textarea></label>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Quando e dove'))}</h3>
        <div class="bo-grid">
          <label>Data<input id="sDate" type="date" value="${esc(String(t.starts_on).slice(0, 10))}" ${lock('starts_on')} /></label>
          <label>Orario inizio<input id="sTime" type="time" value="${esc(t.start_time || '')}" ${lock('start_time')} /></label>
          <div id="sPlace" style="display:contents">
            <label style="grid-column:1/-1;display:none" id="sLocationWrap">${esc(tr('Sede'))}<select id="sLocation"></select></label>
            <label id="sVenueWrap">Luogo<input id="sVenue" maxlength="180" value="${esc(t.venue || '')}" /></label>
            <label id="sCityWrap">${esc(tr('Città'))}<input id="sTCity" maxlength="120" value="${esc(t.city || '')}" /></label>
          </div>
        <label class="bo-check" style="grid-column:1/-1"><input id="sOnline" type="checkbox" ${checked(t.is_online)} ${lock('is_online')} /> ${esc(tr('Torneo online (MTG Arena, Magic Online, SpellTable…)'))}</label>
        <div class="bo-pair" id="sOnlineFields" style="display:none">
          <label id="sPlatformWrap">${esc(tr('Piattaforma'))}<select id="sPlatform"></select></label>
          <label id="sLinkWrap">${esc(tr('Link per gli iscritti'))}<input id="sLink" type="url" placeholder="${esc(tr('Discord, SpellTable… https://'))}" value="${esc(t.online_link || '')}" /></label>
        </div>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Iscrizioni e pagamento'))}</h3>
        <div class="bo-grid">
          <label>Capienza<input id="sCap" type="number" min="2" value="${t.capacity}" ${lock('capacity')} /></label>
          <label>Quota €<input id="sFee" type="number" min="0" step="0.01" value="${((t.entry_fee_cents || 0) / 100).toFixed(2)}" ${lock('entry_fee')} /></label>
          <label class="bo-check" style="grid-column:1"><input id="sAtEvent" type="checkbox" ${checked(t.pay_at_event)} ${lock('pay_at_event')} /> Pagamento al banco</label>
          <label class="bo-check pay-online"><input id="sStripe" type="checkbox" ${checked(t.pay_stripe)} ${lock('pay_stripe')} /> Online Stripe</label>
          <label class="bo-check pay-online"><input id="sPaypal" type="checkbox" ${checked(t.pay_paypal)} ${lock('pay_paypal')} /> Online PayPal</label>
          <label class="bo-check"><input id="sEmail" type="checkbox" ${checked(t.email_notifications_enabled)} /> ${esc(tr('Notifiche email ai giocatori'))}</label>
          <label style="grid-column:1/-1">${esc(tr('Policy rimborsi'))}<textarea id="sRefund" style="min-height:60px">${esc(t.refund_policy || '')}</textarea></label>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Svolgimento'))}</h3>
        <div class="bo-grid">
          <label>${esc(tr('Struttura'))}<select id="sStructure" ${lock('structure')}>
            ${option('swiss', tr('Svizzera'), t.structure)}
            ${option('swiss_topcut', tr('Svizzera + top cut'), t.structure)}
            ${option('single_elimination', tr('Eliminazione diretta'), t.structure)}
            ${registrationOnly(t) ? option('registration_only', tr('Solo iscrizioni, senza turni'), t.structure) : ''}</select></label>
          <label>${esc(tr('Turni svizzeri (0 = automatico)'))}<input id="sRounds" type="number" min="0" value="${t.swiss_rounds || 0}" ${lock('swiss_rounds')} /></label>
          <label>${esc(tr('Top cut'))}<select id="sCut" ${lock('top_cut_size')}>
            ${[2, 4, 8, 16].map((n) => option(n, `Top ${n}`, t.top_cut_size || 8)).join('')}</select></label>
          <label>${esc(tr('Minuti per turno'))}<input id="sTimer" type="number" min="1" max="120" value="${t.round_timer_minutes || 50}" /></label>
          <label class="bo-check"><input id="sIds" type="checkbox" ${checked(t.allow_intentional_draws !== false)} /> ${esc(tr('Patte intenzionali'))}</label>
          <label class="bo-check"><input id="sDeck" type="checkbox" ${checked(t.decklist_required)} ${lock('decklist_required')} /> Lista obbligatoria</label>
          <label class="bo-check"><input id="sCheckin" type="checkbox" ${checked(t.check_in_required)} ${lock('check_in_required')} /> ${esc(tr('Check-in obbligatorio'))}</label>
          <label class="bo-check"><input id="sSelfCheckin" type="checkbox" ${checked(t.self_check_in_enabled)} /> ${esc(tr('I giocatori fanno il check-in da soli'))}</label>
        </div>
      </div>

      <div class="settings-actions">
        ${following.length ? `<label class="bo-check" style="margin-right:auto"><input id="sSeries" type="checkbox" />
          ${esc(tr('Applica le modifiche anche ai {n} tornei successivi della serie', { n: following.length }))}</label>` : ''}
        <button class="primary" type="submit" id="sSave">${esc(tr('Salva le modifiche'))}</button>
      </div>
    </form>
    <div id="fieldsBox" style="margin-top:16px"></div>
    <div id="codesBox" style="margin-top:16px"></div>`;
  renderFieldsEditor($('#fieldsBox'), t.id);
  renderDiscountCodes(t);

  // Cambiando gioco cambiano i formati proposti. Il formato dei match non si
  // sceglie più (25/11/2026): cambiando gioco lo rimette il backend, quello del gioco.
  const syncFormats = () => {
    const game = games.find((g) => g.code === $('#sGame').value) || games[0];
    if (!game) return;
    $('#sFormat').innerHTML = formatOptions(game.formats, formatValue('sFormat'));
  };
  $('#sGame').addEventListener('change', syncFormats);
  syncFormats();
  bindFormatPicker('sFormat');
  cityInput($('#sTCity'));
  fillLocationChoices('#sLocation', '#sLocationWrap', '#sVenueWrap, #sCityWrap', t.location_id ?? undefined);
  bindOnline('s', t.game, t.online_platform);

  $('#setForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    // Si manda tutto: il backend applica solo quello che è davvero cambiato.
    const body = {
      name: $('#sName').value.trim(),
      game: $('#sGame').value,
      format: formatValue('sFormat'),
      event_type: $('#sType').value,
      rules_enforcement_level: $('#sRel').value,
      sanction_id: $('#sSanction').value.trim(),
      invites: Math.max(0, +$('#sInvites').value || 0),
      description: $('#sDesc').value.trim(),
      starts_on: $('#sDate').value,
      start_time: $('#sTime').value || null,
      // 0 toglie la sede; con una sede il luogo scritto si svuota e vale il suo.
      // Senza l'elenco delle sedi non si manda niente: il torneo tiene la sua.
      location_id: $('#sOnline').checked ? 0 : $('#sLocation').dataset.ready ? +$('#sLocation').value || 0 : undefined,
      venue: $('#sLocation').value || $('#sOnline').checked ? '' : $('#sVenue').value.trim(),
      city: $('#sLocation').value || $('#sOnline').checked ? '' : $('#sTCity').value.trim(),
      ...onlineBody('s'),
      capacity: +$('#sCap').value,
      entry_fee_cents: Math.round((+$('#sFee').value || 0) * 100),
      // Early bird, formato dei match e squadre non si mandano (25/11/2026): il
      // back-office non li offre più, e quello che un torneo ha già resta com'è.
      pay_at_event: $('#sAtEvent').checked,
      pay_stripe: $('#sStripe').checked,
      pay_paypal: $('#sPaypal').checked,
      email_notifications_enabled: $('#sEmail').checked,
      refund_policy: $('#sRefund').value.trim(),
      structure: $('#sStructure').value,
      swiss_rounds: +$('#sRounds').value || 0,
      top_cut_size: +$('#sCut').value,
      round_timer_minutes: +$('#sTimer').value,
      allow_intentional_draws: $('#sIds').checked,
      decklist_required: $('#sDeck').checked,
      check_in_required: $('#sCheckin').checked,
      self_check_in_enabled: $('#sSelfCheckin').checked,
    };
    const save = $('#sSave');
    save.disabled = true;
    try {
      const series = $('#sSeries')?.checked;
      const saved = await apiFetch(`/tournaments/${t.id}${series ? '?series=true' : ''}`, { method: 'PATCH', body: JSON.stringify(body) });
      if (series && saved.series_updated != null) {
        toast(tr('Salvato, anche su {n} tornei della serie.', { n: saved.series_updated })
          + (saved.series_skipped.length ? ' ' + tr('Non cambiati: {elenco}', { elenco: saved.series_skipped.join('; ') }) : ''));
      } else {
        toast(tr('Impostazioni salvate.'));
      }
      await loadTournaments();
      render();
    } catch (err) {
      toast('Errore: ' + err.message);
      save.disabled = false;
    }
  });
}

/* ── Codici sconto ───────────────────────────────────────────
   Un codice per torneo, o una percentuale o un importo. Ritirarne uno già usato
   non lo cancella: resta chiuso, perché chi si è iscritto con quello sconto
   paga quello che gli era stato detto. */

async function renderDiscountCodes(t) {
  const box = $('#codesBox');
  if (!box) return;
  if (!t.entry_fee_cents) { box.innerHTML = ''; return; }   // gratis: niente da scontare

  const draw = async () => {
    let codes;
    try { codes = await apiFetch(`/tournaments/${t.id}/discount-codes`); } catch (err) { showFailure(box, err, draw); return; }
    if (!box.isConnected) return;
    const chiuso = (c) => c.max_uses && c.uses >= c.max_uses;
    box.innerHTML = `<div class="panel">
      <h3>${esc(tr('Codici sconto'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi si iscrive lo scrive nel modulo. Un codice già usato non si cancella: si chiude, e chi l\'ha usato tiene il suo prezzo.'))}</p>
      ${codes.length ? `<div class="table-wrap"><table class="split-table">
        <thead><tr><th>${esc(tr('Codice'))}</th><th>${esc(tr('Sconto'))}</th><th>${esc(tr('Usi'))}</th><th></th></tr></thead>
        <tbody>${codes.map((c) => `<tr>
          <td><strong>${esc(c.code)}</strong>${chiuso(c) ? ` <span class="badge">${esc(tr('chiuso'))}</span>` : ''}
            ${c.valid_until ? `<span class="col-sub">${esc(tr('fino al'))} ${fmtDate(c.valid_until)}</span>` : ''}</td>
          <td>${c.percent_off ? `${c.percent_off}%` : money(c.cents_off)}</td>
          <td>${c.uses}${c.max_uses ? ` / ${c.max_uses}` : ''}</td>
          <td><button class="mini-button" data-drop="${c.id}" type="button" style="color:var(--danger)">${esc(tr('Ritira'))}</button></td>
        </tr>`).join('')}</tbody></table></div>`
        : `<p class="muted">${esc(tr('Nessun codice: la quota è quella per tutti.'))}</p>`}
      <div class="bo-grid" style="margin-top:10px">
        <label>${esc(tr('Codice'))}<input id="cCode" maxlength="32" placeholder="AMICI20" /></label>
        <label>${esc(tr('Sconto %'))}<input id="cPercent" type="number" min="0" max="100" placeholder="20" /></label>
        <label>${esc(tr('oppure €'))}<input id="cCents" type="number" min="0" step="0.01" placeholder="5,00" /></label>
        <label>${esc(tr('Quante volte'))}<input id="cMax" type="number" min="0" placeholder="${esc(tr('0 = sempre'))}" /></label>
        <label>${esc(tr('Valido fino al'))}<input id="cUntil" type="date" /></label>
      </div>
      <div class="row-actions" style="margin-top:8px">
        <button class="secondary" id="cAdd" type="button">${esc(tr('+ Aggiungi codice'))}</button>
      </div>`;

    box.querySelectorAll('[data-drop]').forEach((b) => b.addEventListener('click', async () => {
      if (!window.confirm(tr('Ritirare il codice?'))) return;
      try {
        await apiFetch(`/tournaments/${t.id}/discount-codes/${b.dataset.drop}`, { method: 'DELETE' });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

    $('#cAdd').addEventListener('click', async () => {
      const code = $('#cCode').value.trim();
      const percento = +$('#cPercent').value || 0;
      const euro = Math.round((+$('#cCents').value || 0) * 100);
      if (code.length < 3) { toast('Il codice vuole almeno tre caratteri.'); return; }
      if (!!percento === !!euro) { toast('Scegli uno sconto solo: la percentuale o l\'importo.'); return; }
      try {
        await apiFetch(`/tournaments/${t.id}/discount-codes`, {
          method: 'POST',
          body: JSON.stringify({
            code, percent_off: percento, cents_off: euro,
            max_uses: +$('#cMax').value || 0, valid_until: $('#cUntil').value || null,
          }),
        });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); }
    });
  };
  await draw();
}

/* ── STAFF DEL TORNEO ────────────────────────────────────
   La catena di comando di una singola tappa: l'organizzatore nomina il
   capojudge, il capojudge nomina i judge sotto di lui. Chi ha un incarico
   sulla manifestazione ce l'ha gia qui e non va rinominato.

   Il backend e testato dalla prima iterazione; fino a ora si governava solo
   via API. */

async function renderStaff() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'staff'));
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento staff…</p>';

  let members = [];
  let myRole = 'none';
  try {
    [members, myRole] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/staff`),
      apiFetch(`/tournaments/${t.id}/my-role`).then((r) => r?.role || 'none'),
    ]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderStaff);
    return;
  }
  if (!onScreen()) return;

  // Promuovere e degradare spetta al solo organizzatore: il capojudge non si
  // sceglie un successore. Nominare judge invece lo fa anche lui.
  const isOrganizer = myRole === 'organizer';
  const possoNominare = ['organizer', 'head_judge'].includes(myRole);
  const hasHeadJudge = members.some((m) => m.role === 'head_judge');

  const rows = members.map((m) => `
    <tr>
      <td><strong>${esc(m.display_name)}</strong><br><small class="muted">${esc(m.email)}</small></td>
      <td><span class="pill ${m.role === 'head_judge' ? 'ok' : ''}">
        ${m.role === 'head_judge' ? 'capojudge' : 'judge'}</span></td>
      <td class="row-actions">
        ${isOrganizer ? `<button class="mini-button" data-promote="${m.id}"
          data-to="${m.role === 'head_judge' ? 'judge' : 'head_judge'}" type="button">
          ${m.role === 'head_judge' ? 'Degrada a judge' : 'Promuovi a capojudge'}</button>` : ''}
        ${(isOrganizer || m.role !== 'head_judge')
          ? `<button class="mini-button" data-drop="${m.id}" type="button" style="color:var(--danger)">${esc(tr('Rimuovi'))}</button>`
          : ''}
      </td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuno nello staff di questa tappa.</td></tr>';

  const avviso = isOrganizer && hasHeadJudge
    ? '<p class="muted" style="margin:8px 0 0;font-size:.82rem">Di capojudge ne vale uno: degrada o rimuovi quello attuale prima di nominarne un altro.</p>'
    : '';

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Staff della tappa'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">
        L'organizzatore nomina il capojudge, uno solo per torneo; il capojudge nomina
        i judge. Chi ha un incarico sulla manifestazione lo ha gia qui e non compare
        in questo elenco.</p>
      <table class="bo"><thead><tr><th>${esc(tr('Persona'))}</th><th>${esc(tr('Ruolo'))}</th><th></th></tr></thead>
        <tbody>${rows}</tbody></table>

      ${possoNominare ? `
        <form id="stForm" class="bo-grid" style="margin-top:12px">
          <label>Email<input id="stEmail" type="email" required placeholder="judge@email.com" /></label>
          <label>Ruolo<select id="stRole">
            <option value="judge">Judge</option>
            <option value="scorekeeper">${esc(tr('Scorekeeper'))}</option>
            ${isOrganizer && !hasHeadJudge ? '<option value="head_judge">Capojudge</option>' : ''}
          </select></label>
          <button class="primary" type="submit">${esc(tr('Nomina'))}</button>
        </form>${avviso}`
        : '<p class="muted" style="margin-top:12px;font-size:.85rem">Solo organizzatore e capojudge nominano staff.</p>'}
      ${registrationOnly(t) ? '' : `<p class="muted" style="margin:12px 0 0;font-size:.85rem">
        ${esc(tr('Nel back-office i judge non entrano: la Regia la aprono da qui, col loro account.'))}
        <a class="secondary-link" href="control.html?t=${tournamentRef(t)}" target="_blank" rel="noopener">${esc(`${location.host}/control.html?t=${tournamentRef(t)}`)}</a></p>`}
    </div>`;

  $('#stForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/staff`, { method: 'POST', body: JSON.stringify({
        email: $('#stEmail').value.trim(), role: $('#stRole').value,
      })});
      toast('Nominato.');
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#panel').querySelectorAll('[data-promote]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/tournaments/${t.id}/staff/${b.dataset.promote}`, {
          method: 'PATCH', body: JSON.stringify({ role: b.dataset.to }),
        });
        toast('Ruolo aggiornato.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#panel').querySelectorAll('[data-drop]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/tournaments/${t.id}/staff/${b.dataset.drop}`, { method: 'DELETE' });
        toast('Rimosso.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
}
