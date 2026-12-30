/**
 * early.js — La testata è quella definitiva dal primo disegno.
 *
 * Fino al 24/12/2026 la pagina si vedeva prima com'è scritta nell'HTML (niente striscia,
 * niente account, "Organizza" per tutti) e dopo un attimo com'è davvero. Questo script sta
 * nel <head> e il browser lo aspetta prima di disegnare: è piccolo, non chiede niente alla
 * rete, e lavora appena la testata è arrivata. Lo mette in ogni pagina vite.config.js.
 *
 * Sta prima dei fogli di stile: dopo, li aspetterebbe, e la pagina si vedrebbe mezzo secondo
 * più tardi su un telefono lento. Quindi qui gli stili possono non esserci ancora, e quello
 * che si misura si misura nel primo requestAnimationFrame: scatta a stili pronti, un attimo
 * prima del primo disegno.
 */
import words from 'virtual:frame-words';
import { openAskedTab } from './auth-tabs.js';
import { buildLanguageSelect, detectLanguage } from './languages.js';
import { accountMarkup, bottomBar, drawBell, fitHeader, hideOrganizerLinks, testingBanner } from './page-frame.js';
import { firstData } from './first-data.js';
import { getSession } from './token.js';

// Finché mancano i dati (first-view.js) resta a schermo la pagina di prima, al massimo LIMIT_MS: su una
// rete lenta si deve vedere che sta arrivando qualcosa.
const LIMIT_MS = 700;
const { responseStart = 0 } = performance.getEntriesByType('navigation')[0] || {};
document.documentElement.classList.add('waiting');
setTimeout(() => document.documentElement.classList.remove('waiting'), Math.max(0, LIMIT_MS - (performance.now() - responseStart)));

const fetchNow = (href, attrs) => { if (href) document.head.append(Object.assign(document.createElement('link'), attrs, { href })); };
for (const href of firstData(location)) fetchNow(href, { rel: 'preload', as: 'fetch', crossOrigin: 'anonymous' });

/* Il testo della pagina è in italiano: nelle altre lingue resta nascosto finché lang.js non l'ha
   tradotto. Intanto si chiedono subito il dizionario e il font, che da soli partirebbero per ultimi:
   gli indirizzi li scrive vite.config.js qui sullo script. In italiano il font non si anticipa: la
   pagina non aspetta niente, e uscirebbe un decimo dopo. Se qualcosa va storto, si vede in italiano. */
const language = detectLanguage();
if (language !== 'it') {
  const page = document.documentElement;
  page.classList.add('translating');
  setTimeout(() => page.classList.remove('translating'), 3000);
  const files = document.currentScript?.dataset || {};
  fetchNow(files[language], { rel: 'modulepreload' });
  fetchNow(files.font, { rel: 'preload', as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' });
}

/* Quello che si misura va misurato a stili pronti, prima del primo disegno. Arrivando da un link il
   passaggio animato disegna un fotogramma prima di requestAnimationFrame, e la testata si vedeva su
   una riga e poi su due: lì il momento giusto è `pagereveal`. Dove non c'è, vale l'altro. */
const measures = [];
let revealed = false;
const measure = () => measures.splice(0).forEach((fn) => fn());
addEventListener('pagereveal', () => { revealed = true; measure(); }, { once: true });
function beforePaint(fn) {
  if (revealed) { fn(); return; }
  measures.push(fn);
  requestAnimationFrame(measure);
}

function drawFrame(header) {
  const tr = (text) => words[language]?.[text] || text;
  const session = getSession();
  hideOrganizerLinks(session);
  header.querySelectorAll('.public-nav a').forEach((a) => { a.textContent = tr(a.textContent.trim()); });
  const account = header.querySelector('#publicAuth');
  if (account) account.innerHTML = accountMarkup(session, tr);
  if (!header.querySelector('.lang-select')) header.append(buildLanguageSelect(language, tr('Lingua')));
  if (session) drawBell(header, tr).dataset.early = '1';
  testingBanner(tr, beforePaint);
  bottomBar(session, tr);
  beforePaint(fitHeader);
}

/* Un pezzo di pagina c'è tutto quando dopo di lui è cominciato qualcos'altro. */
const whole = (selector) => { const el = document.querySelector(selector); return el?.nextElementSibling ? el : null; };
const waiting = new MutationObserver(attempt);
let drawn = false;
function attempt() {
  const header = whole('body > .public-header');
  if (!header) return;
  if (!drawn) { drawn = true; drawFrame(header); }
  // Accedi o Registrati: il modulo giusto da subito. In italiano: lo traduce lang.js.
  if (document.body.classList.contains('auth-page')) {
    if (!whole('.auth-main')) return;
    if (document.querySelector('#formRegister')) openAskedTab((text) => text);
  }
  waiting.disconnect();
}
waiting.observe(document.documentElement, { childList: true, subtree: true });
attempt();
