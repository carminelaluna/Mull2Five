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
import { getSession } from './token.js';

function drawFrame(header) {
  const lang = detectLanguage();
  const tr = (text) => words[lang]?.[text] || text;
  const session = getSession();
  hideOrganizerLinks(session);
  header.querySelectorAll('.public-nav a').forEach((a) => { a.textContent = tr(a.textContent.trim()); });
  const account = header.querySelector('#publicAuth');
  if (account) account.innerHTML = accountMarkup(session, tr);
  if (!header.querySelector('.lang-select')) header.append(buildLanguageSelect(lang, tr('Lingua')));
  if (session) drawBell(header, tr).dataset.early = '1';
  testingBanner(tr, requestAnimationFrame);
  bottomBar(session, tr);
  requestAnimationFrame(fitHeader);
}

/* Un pezzo di pagina c'è tutto quando dopo di lui è cominciato qualcos'altro. */
const whole = (selector) => { const el = document.querySelector(selector); return el?.nextElementSibling ? el : null; };
const waiting = new MutationObserver(attempt);
let drawn = false;
function attempt() {
  const header = whole('body > .public-header');
  if (!header) return;
  if (!drawn) { drawn = true; drawFrame(header); }
  // Accedi o Registrati: il modulo giusto da subito. In italiano, come il resto della pagina.
  if (document.body.classList.contains('auth-page')) {
    if (!whole('.auth-main')) return;
    if (document.querySelector('#formRegister')) openAskedTab((text) => text);
  }
  waiting.disconnect();
}
waiting.observe(document.documentElement, { childList: true, subtree: true });
attempt();
