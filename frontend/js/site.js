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
import { bottomBar, fitHeader, hideOrganizerLinks, testingBanner } from './page-frame.js';
import { mountInbox } from './inbox.js';
import { syncPush } from './push.js';
import { arrivedFrom } from './store-channels.js';
import { SIGNED_UP_KEY, getSession, refreshSession, tellLanguage, watchAccount } from './session.js';

watchAccount();   // subito: se l'account cambia, la pagina si ricarica

const NOTICE_KEY = 'mull2five-privacy-notice-v1';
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

/* La lingua scende in fondo alla pagina: in alto, sul telefono, non c'è posto. */
function footerLanguage() {
  if (!document.body.classList.contains('has-bottom-bar')) return;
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

/* Chrome prepara la pagina prima del clic (speculation-rules.json): quello che conta una visita o
   parla a chi guarda aspetta che si apra davvero. Preparata da più di un minuto, si rifà: i posti
   di un torneo intanto cambiano. */
const STALE_MS = 60_000;
function whenOpened(fn) {
  if (document.prerendering) document.addEventListener('prerenderingchange', fn, { once: true });
  else fn();
}
if (document.prerendering) whenOpened(() => { if (performance.now() > STALE_MS) location.reload(); });

function countVisit() {
  if (navigator.doNotTrack === '1' || window.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  const channel = arrivedFrom();   // da un link del negozio: si conta anche per lui
  const params = new URLSearchParams(location.search);
  const body = JSON.stringify({ path: location.pathname, referrer: document.referrer, width: window.innerWidth,
    ...(channel && { channel, ref: params.get('id') || params.get('s') || '' }) });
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
  testingBanner(tr);  // queste cinque le ha già fatte early.js, dove il browser lo aspetta
  skipLink();         // dopo la striscia, per starle davanti
  hideOrganizerLinks(getSession());
  mountInbox();       // prima di fitHeader: la campanella occupa posto nell'header
  bottomBar(getSession(), tr);
  footerLanguage();
  mountMotion();      // luce sotto il puntatore, fogli che si trascinano
  fitHeader();
  whenOpened(() => {
    countVisit();
    privacyNotice();
    sayConfirmEmail();
    refreshSession();   // il token si rinnova da solo finché si usa il sito
    syncPush();         // e il server sa in che lingua e a chi mandare le notifiche
    tellLanguage();     // e le email
  });
  // Le pagine con una CTA fissa nell'HTML la segnano con data-sticky-cta. Con la
  // barra in basso no: in home è "Trova un torneo", che la barra ha già (Eventi).
  // L'"Iscriviti" del torneo invece resta (event.js), appena sopra la barra.
  const marked = document.querySelector('[data-sticky-cta]');
  if (marked && !document.body.classList.contains('has-bottom-bar')) stickyCta(marked);
});
