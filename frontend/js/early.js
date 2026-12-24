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

/* La testata c'è tutta quando dopo di lei è cominciato qualcos'altro. */
const waiting = new MutationObserver(attempt);
function attempt() {
  const header = document.querySelector('body > .public-header');
  if (!header?.nextElementSibling) return;
  waiting.disconnect();
  drawFrame(header);
}
waiting.observe(document.documentElement, { childList: true, subtree: true });
attempt();
