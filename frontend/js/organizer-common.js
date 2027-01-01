/**
 * organizer-common.js — I pezzi che tutte le sezioni del back-office usano.
 *
 * Il back-office ha un file per schermata (organizer-*.js), aperto da organizer.js.
 * Qui sta quello che serve a più di uno: la sessione, la chiamata all'API che porta
 * al login se scade, i tornei caricati, le etichette, gli iscritti e i CSV.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { apiRequest, requireSession } from './session.js';

// Pagina riservata: senza sessione valida si va al login, e poi si torna qui.
export const session = requireSession();

export const apiFetch = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });

/* Quale schermata sta nel pannello. Ognuna carica i suoi dati e disegna quando
   arrivano: se intanto si è passati a un'altra, non deve scriverci sopra (con la
   rete lenta "Impostazioni" mostrava i giocatori). */
let _screen = '';
let _draw = 0;

/** Lo dice render(), a ogni cambio di sezione, torneo o scheda. */
export function setScreen(name) { _screen = name; _draw += 1; }

export const isScreen = (name) => name === _screen;

/** Chi disegna la schermata comincia da qui, e dopo ogni attesa chiede se tocca
    ancora a lui: no, se se n'è aperta un'altra o se questa è già stata ridisegnata. */
export function startDraw(name) {
  if (!isScreen(name)) return () => false;
  _draw += 1;
  const mine = _draw;
  return () => mine === _draw;
}

export const $ = (s) => document.querySelector(s);

/** Mentre la schermata nuova carica resta quella di prima, che non si può toccare: "Caricamento…"
    per un decimo di secondo era un lampo a ogni scheda. Oltre WAIT_MS lo si scrive. */
const WAIT_MS = 400;
let stopWaiting = () => {};
export function panelWaits(note) {
  stopWaiting();
  const panel = $('#panel');
  panel.inert = true;
  panel.setAttribute('aria-busy', 'true');
  const drawn = new MutationObserver(() => stopWaiting());
  const timer = setTimeout(() => { panel.innerHTML = `<p class="empty">${note}</p>`; }, WAIT_MS);
  stopWaiting = () => {
    clearTimeout(timer);
    drawn.disconnect();
    panel.inert = false;
    panel.removeAttribute('aria-busy');
    stopWaiting = () => {};
  };
  drawn.observe(panel, { childList: true });
}
export const money = (c, cur = 'EUR') => ((c || 0) / 100).toLocaleString('it-IT', { style: 'currency', currency: cur });
export const fmtDate = (d) => d ? d.substring(0, 10).split('-').reverse().join('/') : '—';

/* I tornei caricati e quello aperto li tiene organizer.js, che importa tutte le
   schermate: se loro importassero lui, gli import girerebbero in tondo. All'avvio
   dà qui le funzioni per leggerli, ricaricarli e ridisegnare. */
let _office = null;

export function setOffice(office) { _office = office; }

export const tournaments = () => _office.tournaments();
export const activeId = () => _office.activeId();
export const activeT = () => tournaments().find((t) => String(t.id) === String(activeId()));
export const inMyStores = (slug) => _office.inMyStores(slug);
export const loadTournaments = () => _office.loadTournaments();
export const render = () => _office.render();
export const openEvent = (id, tab) => _office.openEvent(id, tab);
export const renderWarnings = (t) => _office.renderWarnings(t);

/** Il nome della schermata di una scheda, per setScreen e startDraw. */
export const tabScreen = (id, tab) => `${id}/${tab}`;

export const isClosed = (t) => ['completed', 'cancelled'].includes(t.status);

/* Non si sceglie più (tolto il 02/12/2026): resta per i tornei nati così. */
export const registrationOnly = (t) => t?.structure === 'registration_only';

/* Il girone è da 3 a 8 giocatori: scelto quello, i posti scendono da soli. Gli stessi
   numeri di services/round_robin.py. */
export function capForRoundRobin(chosen, capacity) {
  capacity.max = chosen ? 8 : '';
  if (chosen && +capacity.value > 8) capacity.value = 8;
}

const STATUS_LABEL = {
  draft: 'Bozza', published: 'Aperto', running: 'In corso',
  completed: 'Concluso', cancelled: 'Annullato',
};
export const statusLabel = (s) => STATUS_LABEL[s] || s;
// Il colore dice cosa guardare: in corso adesso, o bozza che nessuno vede. Il resto è normale.
export const statusTone = (s) => ({ running: 'ok', draft: 'warn' }[s] || '');

/** Un avviso nella lingua di chi legge: il server manda la frase e i suoi valori. */
export const warningText = (w) => (w.text ? tr(w.text, w.params) : w.message);

/** Il contatore sulle schede conta solo gli avvisi veri: le note restano dentro
    il torneo, altrimenti i badge si accendono ovunque e si smette di guardarli. */
export function warnChip(list) {
  const real = (list || []).filter(w => w.level === 'warn');
  if (!real.length) return '';
  return `<span class="warn-chip" title="${esc(real.map(warningText).join('\n'))}">⚠ ${esc(real.length === 1 ? tr('1 avviso') : tr('{n} avvisi', { n: real.length }))}</span>`;
}

/** Tutti gli iscritti di un torneo, una pagina alla volta. */
export async function fetchAllRegs(tid) {
  const all = [];
  for (let page = 1; page < 100; page++) {
    const batch = await apiFetch(`/tournaments/${tid}/registrations?page=${page}&page_size=200`);
    if (!Array.isArray(batch) || !batch.length) break;
    all.push(...batch);
    if (batch.length < 200) break;
  }
  return all;
}

/* Una cella CSV. Le risposte le scrivono i giocatori: un testo che comincia
   con = + - @ un foglio di calcolo lo eseguirebbe come formula, quindi si
   apre con un apice e resta testo. */
export function csvCell(value) {
  let s = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return `"${s.replace(/"/g, '""')}"`;
}

export function downloadCsv(filename, rows) {
  downloadText(filename, '\ufeff' + rows.map((row) => row.map(csvCell).join(',')).join('\n'));
}

export function downloadText(filename, text) {
  const blob = new Blob([text], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
