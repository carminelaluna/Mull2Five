/**
 * page-frame.js — La cornice di ogni pagina: striscia, menu, account, campanella, barra del
 * telefono, e come si dispongono nella testata.
 *
 * La disegna early.js prima che la pagina si veda, e la completano site.js, catalog.js e
 * inbox.js quando arrivano: con le stesse funzioni, così le due versioni sono uguali e niente
 * salta. Per questo qui si importa solo escape.js, e la traduzione arriva come argomento.
 */
import { esc } from './escape.js';

// Finché il sito è in prova lo dice in cima a ogni pagina.
// Quando non lo è più: false, e la striscia sparisce da tutto il sito.
const TESTING = true;

/* L'altezza la misura il browser: sul telefono la frase va a capo, e header e
   filtri devono scendere di altrettanto. */
export function testingBanner(tr, whenStyled = (measure) => measure()) {
  document.body.classList.add('banner-ready');   // il posto riservato in app.css non serve più
  if (!TESTING || document.querySelector('.testing-banner')) return;
  const bar = document.createElement('div');
  bar.className = 'testing-banner';
  bar.textContent = tr('Sito in testing: puoi trovare errori o pagine incomplete.');
  document.body.prepend(bar);
  const measure = () => document.documentElement.style.setProperty('--testing-h', `${bar.offsetHeight}px`);
  whenStyled(measure);
  addEventListener('resize', measure);
}

/* Il back-office non è per chi gioca: la voce "Organizza" compare solo a chi
   organizza. Chi non è ancora entrato ci arriva accedendo. */
export function hideOrganizerLinks(s) {
  if (s?.role === 'organizer' || s?.role === 'admin') return;
  document.querySelectorAll('a[href="organizer.html"], a[href="/organizer.html"], .bo-nav-item').forEach((a) => a.remove());
}

/** Cosa c'è a destra nella testata: il menu sul nome, o come si entra. */
export function accountMarkup(s, tr) {
  if (s) return accountMenu(s, tr);
  return `<a class="secondary-link" href="login.html">${esc(tr('Accedi'))}</a>
       <a class="primary-btn" href="login.html#registrati">${esc(tr('Registrati'))}</a>`;
}

/* Il menu sul nome: tutto quello che è del giocatore in un posto solo. Prima
   Profilo, Segnalazioni ed Esci stavano sciolti nell'header, e iscrizioni,
   liste e account si trovavano solo dentro il profilo (18/12/2026). */
function accountMenu(s, tr) {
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

const BELL = `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none"
  stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>`;

/** La campanella, prima della lingua. A farla suonare ci pensa inbox.js. */
export function drawBell(header, tr) {
  const wrap = document.createElement('div');
  wrap.className = 'inbox';
  wrap.innerHTML = `<button class="inbox-bell" type="button" aria-haspopup="true" aria-expanded="false"
      aria-controls="inboxPanel" title="${esc(tr('Notifiche'))}">${BELL}<span class="inbox-count" hidden></span></button>`;
  header.insertBefore(wrap, header.querySelector('.lang-select'));
  return wrap;
}

/* Sul telefono il menu in alto non ci stava ("Organizza" finiva fuori dallo
   schermo) e con la striscia del testing si mangiava un quarto della pagina. Le
   quattro cose di chi gioca vanno in una barra in basso, sotto il pollice; il
   resto (Circuiti, Negozi, Organizza) resta nel menu in alto dei computer e nei
   link delle pagine. La barra la mostra app.css solo sotto i 760 px. */
const BAR_ICONS = {
  events: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  registrations: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  meta: '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
  profile: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
};

export function bottomBar(s, tr) {
  const nav = document.querySelector('.public-header .public-nav');
  if (!nav || !nav.querySelector('a') || document.querySelector('.bottom-bar')) return;   // back-office e pagine senza menu
  const page = location.pathname.split('/').pop() || 'index.html';
  const ownProfile = page === 'player.html' && !!s?.pid && new URLSearchParams(location.search).get('p') === s.pid;
  const items = [
    ['events', 'events.html', 'Eventi', ['events.html', 'event.html', 'event-page.html']],
    ['registrations', 'my-registrations.html', 'Iscrizioni', ['my-registrations.html']],
    ['meta', 'decklists.html', 'Metagame', ['decklists.html']],
    s ? ['profile', `player.html?p=${encodeURIComponent(s.pid || '')}`, 'Profilo', ['decks.html', 'account.html', 'tickets.html']]
      : ['profile', 'login.html', 'Accedi', ['login.html']],
  ];
  const bar = document.createElement('nav');
  bar.className = 'bottom-bar';
  bar.setAttribute('aria-label', tr('Navigazione'));
  bar.innerHTML = items.map(([icon, href, label, pages]) => {
    const here = pages.includes(page) || (icon === 'profile' && ownProfile);
    // Il pallino sopra la voce accesa ha un nome per le transizioni: cambiando
    // pagina scivola dalla voce di prima a quella nuova (app.css, bar-dot).
    return `<a href="${esc(href)}"${here ? ' aria-current="page"' : ''}>${here ? '<span class="bar-dot" aria-hidden="true"></span>' : ''}
      <svg viewBox="0 0 24 24" aria-hidden="true">${BAR_ICONS[icon]}</svg><span>${esc(tr(label))}</span></a>`;
  }).join('');
  document.body.append(bar);
  document.body.classList.add('has-bottom-bar');
}

/* L'header prova quattro disposizioni, dalla più larga: tutto in una riga; in una
   riga ma senza l'email; il menu su una riga sua; anche i link del profilo su una
   riga loro. Se ne sceglie una
   misurando, non con una larghezza fissa, perché lingue e link cambiano lo spazio
   che serve: in tedesco e da collegati ne serve molto di più. */
export function fitHeader() {
  const header = document.querySelector('.public-header');
  if (!header || header.dataset.fitted) return;
  header.dataset.fitted = '1';
  const overflows = () => {
    if (header.scrollWidth > header.clientWidth + 1) return true;
    // Nella seconda disposizione la prima riga non deve andare a capo.
    const row = [...header.children].filter((el) => !el.matches('.public-nav') && el.offsetParent);
    const top = Math.min(...row.map((el) => el.getBoundingClientRect().bottom));
    return row.some((el) => el.getBoundingClientRect().top >= top);
  };
  const fit = () => {
    header.classList.remove('is-tight', 'is-stacked', 'is-compact');
    if (getComputedStyle(header).flexDirection === 'column') return;   // la colonna del computer: c'è posto
    if (overflows()) header.classList.add('is-tight');
    if (overflows()) header.classList.add('is-stacked');
    if (overflows()) header.classList.add('is-compact');
  };
  fit();
  addEventListener('resize', fit);
  // I link del profilo arrivano dopo, e cambiano con la lingua.
  new MutationObserver(fit).observe(header, { childList: true, subtree: true, characterData: true });
  // Il font vero è più largo o più stretto di quello di riserva.
  document.fonts?.ready.then(fit);
  document.fonts?.addEventListener?.('loadingdone', fit);
}
