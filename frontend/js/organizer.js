/**
 * organizer.js — Back-office organizzatore 100% online (nessun localStorage).
 *
 * Tutto passa dal backend: creazione/gestione tornei, iscritti (walk-in, check-in,
 * pagamento contanti, drop), classifica, report incassi. Accessibile da più PC:
 * ogni postazione vede gli stessi dati in tempo reale (refresh su ogni azione).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { seatsText, toast, typeLabel, updateAuthNav } from './catalog.js';
import { mountConsole } from './console.js';
import { esc } from './escape.js';
import { orWhenMissing, showFailure } from './load-failed.js';
import { gameLabel } from './games.js';
import './payment-options.js';   // nasconde Stripe e PayPal se sul sito sono spenti
import { t as tr } from './i18n.js';
import { dayText, whenText } from './when.js';
import {
  $, activeT, apiFetch, isClosed, registrationOnly, session, setOffice, setScreen, statusLabel, statusTone,
  tabScreen, warnChip, warningText,
} from './organizer-common.js';
import { renderNegozio, setStoreReload } from './organizer-store.js';
import { leaveCircuits, renderCircuiti, setCircuitSource } from './organizer-circuits.js';
import { renderAnnunci } from './organizer-announcements.js';
import { renderTag } from './organizer-community.js';
import { openScheduleImportDialog } from './organizer-import.js';
import { leaveManifestazioni, renderManifestazioni } from './organizer-manifestations.js';
import { newEventFromHome, openNewEventDialog, openRepeatDialog, saveAsTemplate } from './organizer-new-event.js';
import { renderGiocatori } from './organizer-players.js';
import { renderRisultati } from './organizer-results.js';
import { renderImpostazioni } from './organizer-settings.js';
import { renderStaff } from './organizer-staff.js';
import { syncRole } from './session.js';
import { confirmStart } from './start-check.js';
import { isTournament, tournamentRef } from './tournament-link.js';

// Ricaricare i tornei dopo un cambio di negozio lo sa fare solo questo file.
setStoreReload(loadTournaments);
// I circuiti scelgono fra i tornei già caricati qui, e li ricaricano dopo una modifica.
setCircuitSource(() => _tournaments, loadTournaments);
// Lo stesso, per tutte le altre schermate.
setOffice({
  tournaments: () => _tournaments,
  activeId: () => _activeId,
  inMyStores: (slug) => _myStores.has(slug),
  loadTournaments, render, openEvent, renderWarnings,
});

let _section = 'eventi';     // eventi | manifestazioni | circuiti | community | negozio
let _myStores = new Map();   // slug -> ruolo, nei negozi di cui si fa parte
let _canCreate = true;       // si può creare un torneo nel negozio per cui si lavora
let _tab = 'giocatori';      // sezione attiva DENTRO un evento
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

  // La sezione accesa si vede in due posti: il menu in alto, e da telefono quello a tendina.
  const navSelect = $('#boNavSelect');
  const markSection = (button) => {
    document.querySelectorAll('.bo-nav-item').forEach((x) => x.removeAttribute('aria-current'));
    button.setAttribute('aria-current', 'page');
    if (navSelect) navSelect.value = button.dataset.section;
  };
  document.querySelectorAll('.bo-nav-item').forEach(b =>
    b.addEventListener('click', (e) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey) return;   // in un'altra scheda, come ogni link
      e.preventDefault();
      scrollTo(0, 0);   // il menu resta in vista anche in fondo a un elenco lungo
      _section = b.dataset.section;
      _activeId = null;            // cambiando sezione si esce dall'evento
      leaveManifestazioni();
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
    if (String(_activeId) !== String(t.id)) return;
    box.style.display = '';
    box.innerHTML = '<div class="bo-warning info"></div>';
    showFailure(box.firstElementChild, err, () => renderWarnings(t), tr('Avvisi non disponibili: {msg}', { msg: err.message }));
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

let _console = null;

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
  // Il titolo della parte aperta, per chi ascolta la pagina: gli altri lo vedono nel menu e nelle schede.
  const heading = _section === 'eventi' ? _activeId && EVENT_TABS.find((x) => x.id === _tab)?.label
    : { community: 'Community', negozio: 'Negozio' }[_section];
  $('#panelTitle').hidden = !heading;
  $('#panelTitle').textContent = heading || '';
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
      if (!await confirmStart(apiFetch, id, _tournaments.find((t) => t.id === +id)?.starts_on)) return;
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

onReady(init);
