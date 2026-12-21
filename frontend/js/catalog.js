/**
 * catalog.js — Vocabolario e pezzi condivisi fra Discover, ricerca, negozi e circuiti.
 *
 * Tiene in un posto solo le etichette dei tipi evento, i preset di distanza e
 * periodo e il rendering delle schede, così le quattro pagine pubbliche parlano
 * la stessa lingua senza duplicare markup.
 */
import { esc } from './escape.js';
import { gameLabel } from './games.js';
import { getLang, t as tr } from './i18n.js';
import { TOKEN_KEY, askLogout, getSession, getToken, request, responseError } from './session.js';
import { tournamentRef } from './tournament-link.js';
import { dayText } from './when.js';

export const API = '/api';
// La sessione la tiene session.js: qui si riespongono perché le pagine
// pubbliche importano tutto da catalog.
export { TOKEN_KEY, getSession };

export const EVENT_TYPES = [
  { value: 'locals',             label: 'Serate di gioco' },
  { value: 'prerelease',         label: 'Prerelease' },
  { value: 'rcq',                label: 'RCQ' },
  { value: 'store_championship', label: 'Store Championship' },
  { value: 'premier',            label: 'Eventi premier' },
  { value: 'other',              label: 'Altro' },
];

// I formati di Magic, uguali a quelli di backend/app/games.py (lo controlla
// tests/test_page_head.py): la ricerca eventi li mostra subito, senza aspettarli.
export const FORMATS = [
  'Standard', 'Pioneer', 'Modern', 'Legacy', 'Vintage', 'Pauper',
  'Premodern', 'Commander', 'Sealed', 'Draft',
];

export const RELS = ['Regular', 'Competitive', 'Professional'];

/** Raggi in km: quelli che un giocatore considera davvero per spostarsi. */
export const DISTANCES = [
  { value: 10,   label: '10 km' },
  { value: 25,   label: '25 km' },
  { value: 50,   label: '50 km' },
  { value: 100,  label: '100 km' },
  { value: 250,  label: '250 km' },
  { value: 1000, label: 'Tutta Italia' },
];

export const DATE_RANGES = [
  { value: 1,   label: 'Oggi' },
  { value: 7,   label: 'Una settimana' },
  { value: 14,  label: 'Due settimane' },
  { value: 30,  label: 'Un mese' },
  { value: 180, label: 'Sei mesi' },
  { value: 365, label: 'Un anno' },
];

const TYPE_LABEL = Object.fromEntries(EVENT_TYPES.map((t) => [t.value, t.label]));
export const typeLabel = (value) => TYPE_LABEL[value] || 'Evento';

// Riesportato: le pagine pubbliche lo importano da qui.
export { esc };

export function fmtDate(iso) {
  if (!iso) return '—';
  const [y, m, d] = String(iso).substring(0, 10).split('-');
  return `${d}/${m}/${y}`;
}

/** Una percentuale nella lingua della pagina: "31,2%", non "31.2%". */
export const fmtPercent = (n) => `${(+n || 0).toLocaleString(getLang(), { maximumFractionDigits: 1 })}%`;

export function fmtMoney(cents) {
  return ((+cents || 0) / 100).toLocaleString(getLang(), { style: 'currency', currency: 'EUR' });
}

export async function apiGet(path) {
  const token = getToken();
  const r = await request(API + path, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!r.ok) throw await responseError(r);
  return r.json();
}

/* Il messaggio in basso: una riga, e sparisce da solo. Da popover sta sopra
   anche alle finestre aperte: prima ci finiva dietro, e un "Nome e data
   obbligatori" non si leggeva (14/12/2026). Riaprirlo lo riporta davanti. */
export function toast(message, ms = 3200) {
  const el = document.querySelector('#toast');
  if (!el) return;
  if (el.showPopover) {
    el.popover = 'manual';
    if (el.matches(':popover-open')) el.hidePopover();
    el.showPopover();
  }
  // Il messaggio del server arriva già tradotto: resta da tradurre chi lo introduce.
  const text = String(message);
  const done = /✓\s*$/.test(text);
  el.classList.toggle('ok', done);
  el.textContent = (done ? text.replace(/\s*✓\s*$/, '') : text).replace(/^Errore(?=: )/, tr('Errore'));
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), ms);
}

/* ── Barra di navigazione ──────────────────────────────────── */

export function updateAuthNav() {
  const el = document.querySelector('#publicAuth');
  if (!el) return;
  const s = getSession();
  if (!s) {
    el.innerHTML = `<a class="secondary-link" href="login.html">Accedi</a>
       <a class="primary-btn" href="login.html#registrati">Registrati</a>`;
    return;
  }
  el.innerHTML = accountMenu(s);
  mountAccountMenu(el.querySelector('.account-menu'));
}

/* Il menu sul nome: tutto quello che è del giocatore in un posto solo. Prima
   Profilo, Segnalazioni ed Esci stavano sciolti nell'header, e iscrizioni,
   liste e account si trovavano solo dentro il profilo (18/12/2026). */
function accountMenu(s) {
  const staff = s.role === 'organizer' || s.role === 'admin';
  const item = (href, label) => `<a role="menuitem" href="${href}">${esc(tr(label))}</a>`;
  const initial = (s.email || '?').trim().charAt(0).toUpperCase();
  return `<div class="account-menu">
      <button class="account-button" type="button" aria-haspopup="menu" aria-expanded="false" aria-controls="accountMenuList">
        <span class="account-avatar" aria-hidden="true">${esc(initial)}</span>
        <span class="account-label">${esc(tr('Il mio account'))}</span>
      </button>
      <div class="account-menu-list" id="accountMenuList" role="menu" hidden>
        <p class="account-menu-who">${esc(s.email || '')}</p>
        ${item(`player.html?p=${encodeURIComponent(s.pid || '')}`, 'Profilo e statistiche')}
        ${item('my-registrations.html', 'Le mie iscrizioni')}
        ${item('decks.html', 'Le mie liste')}
        ${item('account.html', 'Account e lingua')}
        ${item('tickets.html', 'Segnalazioni')}
        ${staff ? item('organizer.html', 'Organizza') : ''}
        <hr>
        <button role="menuitem" type="button" data-logout>${esc(tr('Esci'))}</button>
      </div>
    </div>`;
}

function mountAccountMenu(menu) {
  const button = menu.querySelector('.account-button');
  const list = menu.querySelector('.account-menu-list');
  const setOpen = (open) => {
    list.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) list.querySelector('[role="menuitem"]')?.focus({ preventScroll: true });
  };
  button.addEventListener('click', () => setOpen(list.hidden));
  document.addEventListener('click', (e) => { if (!menu.contains(e.target)) setOpen(false); });
  menu.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !list.hidden) { setOpen(false); button.focus(); return; }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const items = [...list.querySelectorAll('[role="menuitem"]')];
    const at = items.indexOf(document.activeElement);
    if (at < 0) return;
    e.preventDefault();
    items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
  });
  list.querySelector('[data-logout]').addEventListener('click', () => askLogout(leavesOnLogout() ? 'index.html' : null));
}

// Le pagine che senza account non hanno niente da mostrare.
const PERSONAL_PAGES = ['my-registrations.html', 'decks.html', 'account.html', 'tickets.html', 'organizer.html', 'control.html'];

/** Uscendo dal proprio profilo o da una pagina riservata si torna alla home;
 *  da una pagina pubblica (un torneo, un negozio) si resta dove si è. */
function leavesOnLogout() {
  const page = location.pathname.split('/').pop();
  if (PERSONAL_PAGES.includes(page)) return true;
  if (page !== 'player.html') return false;
  const own = getSession()?.pid;
  return !!own && new URLSearchParams(location.search).get('p') === own;
}

/* ── Schede ────────────────────────────────────────────────── */

/** Quanto costa iscriversi adesso: con l'early bird aperto è meno della quota
    piena. Lo conta il backend (entry_fee_now), qui si legge e basta — due conti
    dello stesso prezzo finiscono per divergere, e a divergere sarebbero i soldi. */
export function feeNow(t) {
  return t.entry_fee_now_cents ?? t.entry_fee_cents ?? 0;
}

/** L'early bird è aperto? Allora la quota piena va detta, o sembra il prezzo di sempre. */
export function earlyBirdOn(t) {
  return !!t.early_bird_until && feeNow(t) < (t.entry_fee_cents || 0);
}

/** Dove si gioca, in una riga: il luogo e la città, separati da una virgola.
    La sede scelta dal negozio porta già la città in fondo ("Sala, Via Roma 1,
    Torino"): aggiungerla di nuovo scriveva "Torino, Torino". */
export function placeLabel(t) {
  const venue = (t.venue || '').trim();
  const city = (t.city || '').trim();
  const said = venue.toLowerCase();
  const cityKnown = !city || said === city.toLowerCase() || said.endsWith(`, ${city.toLowerCase()}`);
  return [venue, cityKnown ? '' : city].filter(Boolean).join(', ') || city;
}


/** Se c'è posto, detto uguale in home, ricerca, negozi e circuiti. */
export function seatsText(t) {
  if (t.source === 'wizards') return tr('Iscrizione in negozio');
  const over = { running: 'In corso', completed: 'Concluso', cancelled: 'Annullato' }[t.status];
  if (over) return tr(over);
  const free = Math.max((t.capacity || 0) - (t.registered_players || 0), 0);
  if (!free) return tr("Lista d'attesa");
  return free === 1 ? tr('1 posto') : tr('{n} posti', { n: free });
}

export function eventTile(t) {
  return `<a class="tile" href="event.html?id=${tournamentRef(t)}" data-vt="t-${esc(tournamentRef(t))}" data-dot="${esc(t.name)}">
    <div class="tile-meta">
      <span class="type-badge type-${esc(t.event_type || 'other')}">${esc(typeLabel(t.event_type))}</span>
      <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span>
      ${t.distance_km != null ? `<span class="dist-badge">${t.distance_km} km</span>` : ''}
    </div>
    <div class="tile-title">${esc(t.name)}</div>
    <div class="tile-meta">
      <span>${esc(dayText(t.starts_on))}${t.start_time ? ` · ${esc(t.start_time)}` : ''}</span>
      <span>${esc(t.format)}</span>
    </div>
    <div class="tile-meta">${t.is_online ? '<span class="online-badge">Online</span>' : esc(placeLabel(t) || t.organization_name || '')}</div>
    <div class="tile-foot">
      <span>${feeNow(t) ? fmtMoney(feeNow(t)) : esc(tr('Gratis'))}${earlyBirdOn(t) ? ` <s>${fmtMoney(t.entry_fee_cents)}</s>` : ''}</span>
      <span style="color:var(--muted)">${esc(seatsText(t))}</span>
    </div>
  </a>`;
}

export function storeTile(o) {
  return `<a class="tile" href="store.html?s=${encodeURIComponent(o.slug)}" data-vt="s-${esc(o.slug)}" data-dot="${esc(o.name)}">
    <div class="tile-meta">
      ${o.is_premium ? '<span class="type-badge type-rcq">Premium</span>' : ''}
      ${o.distance_km != null ? `<span class="dist-badge">${o.distance_km} km</span>` : ''}
    </div>
    <div class="tile-title">${esc(o.name)}</div>
    <div class="tile-meta">${esc(o.city || o.address || '')}</div>
    <div class="tile-foot">
      <span>${esc(tr('{n} in programma', { n: o.upcoming_count }))}</span>
      <span style="color:var(--muted)">${esc(o.past_count === 1 ? tr('1 concluso') : tr('{n} conclusi', { n: o.past_count }))}</span>
    </div>
  </a>`;
}

/** "1 tappa", "3 tappe": circuiti e manifestazioni lo dicono in quattro pagine. */
export const stagesText = (n) => (n === 1 ? tr('1 tappa') : tr('{n} tappe', { n }));
export const tournamentsText = (n) => (n === 1 ? tr('1 torneo') : tr('{n} tornei', { n }));

export function seriesTile(s) {
  const period = s.starts_on || s.ends_on
    ? `${fmtDate(s.starts_on)} → ${fmtDate(s.ends_on)}`
    : tr('Periodo non definito');
  return `<a class="tile" href="series.html?c=${encodeURIComponent(s.slug)}" data-dot="${esc(s.name)}">
    <div class="tile-meta">
      <span class="type-badge ${s.is_active ? 'type-locals' : 'type-other'}">
        ${s.is_active ? 'In corso' : 'Concluso'}
      </span>
    </div>
    <div class="tile-title">${esc(s.name)}</div>
    <div class="tile-meta">${esc(period)}</div>
    <div class="tile-foot">
      <span>${esc(stagesText(s.tournament_count))}</span>
      ${s.qualification_threshold ? `<span style="color:var(--muted)">${esc(tr('Qualificazione a {n} pt', { n: s.qualification_threshold }))}</span>` : ''}
    </div>
  </a>`;
}

/** Messaggio di stato dentro un contenitore, con lo stesso tono ovunque. */
export function placeholder(el, message) {
  el.innerHTML = `<p class="empty">${esc(message)}</p>`;
}

/* Mentre si carica: schede finte che tengono il posto di quelle vere, così la
   pagina non salta quando arrivano. Per le righe di una fila o di una griglia. */
export function loadingTiles(el, count = 4) {
  el.innerHTML = Array.from({ length: count }, () => `<div class="tile skeleton" aria-hidden="true">
      <span class="skeleton-line short"></span><span class="skeleton-line wide"></span>
      <span class="skeleton-line"></span><span class="skeleton-line short"></span></div>`).join('')
    + `<span class="visually-hidden">${esc(tr('Caricamento…'))}</span>`;
}

/* ── Posizione del giocatore ───────────────────────────────── */

const GEO_KEY = 'mull2five-geo-v1';

/** Ultima posizione concessa. Resta in locale: non la mandiamo a nessuno
    se non come parametro di ricerca al nostro backend. */
export function savedPosition() {
  try {
    const raw = JSON.parse(localStorage.getItem(GEO_KEY) || 'null');
    return raw && Number.isFinite(raw.lat) && Number.isFinite(raw.lng) ? raw : null;
  } catch { return null; }
}

export function askPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new Error('Geolocalizzazione non disponibile')); return; }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const at = { lat: +pos.coords.latitude.toFixed(4), lng: +pos.coords.longitude.toFixed(4) };
        try { localStorage.setItem(GEO_KEY, JSON.stringify(at)); } catch { /* modalità privata */ }
        resolve(at);
      },
      () => reject(new Error('Permesso negato: cerca per città')),
      { timeout: 8000, maximumAge: 600000 },
    );
  });
}

export function forgetPosition() {
  try { localStorage.removeItem(GEO_KEY); } catch { /* niente da dimenticare */ }
}
