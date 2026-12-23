/**
 * site.js — Quello che serve a ogni pagina pubblica, oltre alla lingua.
 *
 * - Le visite: una richiesta a /api/analytics/hit con pagina, sito di
 *   provenienza e larghezza dello schermo. Niente cookie né identificativi, e
 *   chi ha Do Not Track o Global Privacy Control non viene contato.
 * - L'avviso sulla privacy, una volta sola: il sito usa solo archiviazione
 *   tecnica, quindi è un avviso e non una richiesta di consenso (cookie.html).
 * - La CTA fissa in basso sul telefono (stickyCta), quando quella della pagina
 *   esce dallo schermo.
 * - La campanella delle notifiche, a chi è collegato (inbox.js).
 * - "Salta al contenuto", il primo Tab (skipLink).
 * - Sul telefono la barra in basso (bottomBar) al posto del menu in alto, e la
 *   lingua in fondo alla pagina.
 */
import { onReady } from './lang.js';
import { mountMotion } from './motion.js';
import { languageSelect } from './i18n.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { mountInbox } from './inbox.js';
import { syncPush } from './push.js';
import { SIGNED_UP_KEY, getSession, refreshSession, watchAccount } from './session.js';

watchAccount();   // subito: se l'account cambia, la pagina si ricarica

const NOTICE_KEY = 'mull2five-privacy-notice-v1';
// Finché il sito è in prova lo dice in cima a ogni pagina.
// Quando non lo è più: false, e la striscia sparisce da tutto il sito.
const TESTING = true;

/* L'altezza la misura il browser: sul telefono la frase va a capo, e header e
   filtri devono scendere di altrettanto. */
function testingBanner() {
  document.body.classList.add('banner-ready');   // il posto riservato in app.css non serve più
  if (!TESTING) return;
  const bar = document.createElement('div');
  bar.className = 'testing-banner';
  bar.textContent = tr('Sito in testing: puoi trovare errori o pagine incomplete.');
  document.body.prepend(bar);
  const measure = () => document.documentElement.style.setProperty('--testing-h', `${bar.offsetHeight}px`);
  measure();
  addEventListener('resize', measure);
}

/* Con la tastiera il menu si salta con un tasto. Non un'ancora vera: account, accesso e
   back-office leggono il # dell'indirizzo per scegliere la scheda. */
function skipLink() {
  const main = document.querySelector('main');
  if (!main) return;
  const link = document.createElement('a');
  link.className = 'skip-link';
  link.href = '#';
  link.textContent = tr('Salta al contenuto');
  link.addEventListener('click', (e) => {
    e.preventDefault();
    main.tabIndex = -1;
    main.addEventListener('blur', () => main.removeAttribute('tabindex'), { once: true });
    main.focus();
  });
  document.body.prepend(link);
}

/* L'header prova quattro disposizioni, dalla più larga: tutto in una riga; in una
   riga ma senza l'email; il menu su una riga sua; anche i link del profilo su una
   riga loro. Se ne sceglie una
   misurando, non con una larghezza fissa, perché lingue e link cambiano lo spazio
   che serve: in tedesco e da collegati ne serve molto di più. */
function fitHeader() {
  const header = document.querySelector('.public-header');
  if (!header) return;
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
  document.fonts?.ready.then(fit);
}

/* Il back-office non è per chi gioca: la voce "Organizza" compare solo a chi
   organizza. Chi non è ancora entrato ci arriva accedendo. */
function hideOrganizerLinks() {
  const s = getSession();
  if (s?.role === 'organizer' || s?.role === 'admin') return;
  document.querySelectorAll('a[href="organizer.html"], a[href="/organizer.html"]').forEach((a) => a.remove());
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

function bottomBar() {
  const nav = document.querySelector('.public-header .public-nav');
  if (!nav || !nav.querySelector('a')) return;   // back-office e pagine senza menu
  const s = getSession();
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

  // La lingua scende in fondo alla pagina: in alto, sul telefono, non c'è posto.
  const footer = document.querySelector('.public-footer');
  if (footer && !footer.querySelector('.lang-select')) {
    const select = languageSelect();
    select.classList.add('footer-lang');
    footer.prepend(select);
  }
}

/* Appena registrati: la pagina su cui si arriva dice che c'è un link da aprire. */
async function sayConfirmEmail() {
  const email = sessionStorage.getItem(SIGNED_UP_KEY);
  if (!email || !document.querySelector('#toast')) return;
  sessionStorage.removeItem(SIGNED_UP_KEY);
  const { toast } = await import('./catalog.js');
  toast(tr("Account aperto. Per confermare l'email apri il link che ti abbiamo mandato a {email}.", { email }), 9000);
}

function countVisit() {
  if (navigator.doNotTrack === '1' || window.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  const body = JSON.stringify({ path: location.pathname, referrer: document.referrer, width: window.innerWidth });
  try {
    if (navigator.sendBeacon?.('/api/analytics/hit', new Blob([body], { type: 'application/json' }))) return;
  } catch { /* si riprova con fetch */ }
  fetch('/api/analytics/hit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true })
    .catch(() => {});
}

/* L'altezza dell'avviso sposta in su la CTA fissa, che altrimenti ci finisce sotto. */
function setNoticeHeight(px) {
  document.documentElement.style.setProperty('--notice-h', `${px}px`);
}

function privacyNotice() {
  try {
    if (localStorage.getItem(NOTICE_KEY)) return;
  } catch { return; }
  const bar = document.createElement('div');
  bar.className = 'privacy-notice';
  bar.setAttribute('role', 'region');
  bar.setAttribute('aria-label', tr('Privacy'));
  bar.innerHTML = `<p>${esc(tr('Usiamo solo archiviazione tecnica (accesso e preferenze) e statistiche anonime senza cookie. Nessuna profilazione.'))}
      <a href="/cookie.html">${esc(tr('Dettagli'))}</a></p>
    <button class="primary" type="button">${esc(tr('Ho capito'))}</button>`;
  bar.querySelector('button').addEventListener('click', () => {
    try { localStorage.setItem(NOTICE_KEY, '1'); } catch { /* resta per questa pagina */ }
    bar.remove();
    setNoticeHeight(0);
  });
  document.body.append(bar);
  setNoticeHeight(bar.offsetHeight + 16);
}

/**
 * La CTA della pagina ripetuta in una barra fissa in basso, sul telefono,
 * quando l'originale è uscita dallo schermo verso l'alto. Un link si copia;
 * un pulsante si copia e il clic passa all'originale, che ha già il suo
 * comportamento.
 */
let _sticky = null;
export function stickyCta(source) {
  _sticky?.remove();
  _sticky = null;
  if (!source) return;
  const bar = document.createElement('div');
  bar.className = 'sticky-cta';
  const copy = document.createElement(source.tagName === 'A' ? 'a' : 'button');
  copy.className = 'primary';
  copy.textContent = source.textContent.trim();
  if (source.tagName === 'A') {
    copy.href = source.href;
    if (source.target) copy.target = source.target;
    if (source.rel) copy.rel = source.rel;
  } else {
    copy.type = 'button';
    copy.addEventListener('click', () => source.click());
  }
  bar.append(copy);
  document.body.append(bar);
  _sticky = bar;
  new IntersectionObserver(([entry]) => {
    bar.classList.toggle('show', !entry.isIntersecting && entry.boundingClientRect.top < 0);
  }).observe(source);
}

onReady(() => {
  testingBanner();
  skipLink();         // dopo la striscia, per starle davanti
  hideOrganizerLinks();
  mountInbox();       // prima di fitHeader: la campanella occupa posto nell'header
  bottomBar();
  mountMotion();      // luce sotto il puntatore, fogli che si trascinano
  fitHeader();
  countVisit();
  privacyNotice();
  sayConfirmEmail();
  refreshSession();   // il token si rinnova da solo finché si usa il sito
  syncPush();         // e il server sa in che lingua e a chi mandare le notifiche
  // Le pagine con una CTA fissa nell'HTML la segnano con data-sticky-cta. Con la
  // barra in basso no: in home è "Trova un torneo", che la barra ha già (Eventi).
  // L'"Iscriviti" del torneo invece resta (event.js), appena sopra la barra.
  const marked = document.querySelector('[data-sticky-cta]');
  if (marked && !document.body.classList.contains('has-bottom-bar')) stickyCta(marked);
});
