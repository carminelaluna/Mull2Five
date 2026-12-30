/**
 * info-page.js — Le pagine di servizio (404, privacy, termini, cookie, per chi organizza): il menu
 * dell'account e, nei testi legali, i dati di chi gestisce il sito (LEGAL_* sul
 * server) e l'età minima per aprire un account.
 */
import { onReady } from './lang.js';
import { apiGet, esc, fmtPercent, updateAuthNav } from './catalog.js';
import { t as tr } from './i18n.js';
import { serverKey } from './push.js';
import { getSession } from './session.js';

async function fillLegal() {
  const slots = document.querySelectorAll('[data-legal]');
  const ages = document.querySelectorAll('[data-min-age]');
  if (!slots.length && !ages.length) return;
  const [legal, rules] = await Promise.all([
    slots.length ? apiGet('/site/legal').catch(() => null) : null,
    ages.length ? apiGet('/auth/rules').catch(() => null) : null,
  ]);
  if (legal) {
    slots.forEach((el) => {
      const value = legal[el.dataset.legal];
      if (!value) return;
      if (el.dataset.legal === 'email') el.innerHTML = `<a href="mailto:${esc(value)}">${esc(value)}</a>`;
      else el.textContent = value;
    });
    const todo = document.querySelector('#legalTodo');
    if (todo) todo.hidden = legal.complete;
    // Una frase che ha senso solo se il dato c'è (l'email per chiedere aiuto):
    // senza, resta nascosta invece di mostrare un segnaposto.
    document.querySelectorAll('[data-legal-if]').forEach((el) => { el.hidden = !legal[el.dataset.legalIf]; });
  }
  if (rules?.min_account_age) ages.forEach((el) => { el.textContent = rules.min_account_age; });
}

/* Il passaggio sulle notifiche c'è solo se il sito le può mandare. */
async function showPushSteps() {
  const steps = document.querySelectorAll('[data-needs-push]');
  if (steps.length && await serverKey()) steps.forEach((el) => { el.hidden = false; });
}

/* «Per chi organizza»: il pulsante porta al passo giusto per chi guarda. */
function startOrganizing() {
  const role = getSession()?.role;
  if (!role) return;
  const [href, text] = role === 'player' ? ['account.html?organizza=1', tr('Chiedi di organizzare')] : ['organizer.html', tr('Apri il back-office')];
  document.querySelectorAll('[data-start]').forEach((a) => { a.href = href; a.textContent = text; });
}

/* Quanto si trattiene lo dice il server. Se non risponde resta la regola, che è scritta nella pagina. */
async function fillFee() {
  const line = document.querySelector('#feeNow');
  if (!line) return;
  const options = await apiGet('/payments/options').catch(() => null);
  if (options?.online === false) line.textContent = tr('I pagamenti online non sono ancora attivi: per ora si paga solo al banco, e tutta la quota resta a te.');
  else if (options?.platform_fee_percent) line.textContent = tr('Oggi la percentuale è del {n} su ogni quota pagata online.', { n: fmtPercent(options.platform_fee_percent) });
  else return;
  line.hidden = false;
}

onReady(() => {
  updateAuthNav();
  startOrganizing();
  fillFee();
  fillLegal();
  showPushSteps();
  // In un'altra lingua, la nota che il testo legale che fa fede è quello italiano.
  const note = document.querySelector('.legal-lang-note');
  if (note) note.hidden = document.documentElement.lang === 'it';
});
