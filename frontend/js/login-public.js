import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { openAskedTab, openTab, sayWhy } from './auth-tabs.js';
import { busy, clearErrors, fieldError } from './form-state.js';
import { getLang, t } from './i18n.js';
import { sentence, strong } from './sentence.js';
import {
  SIGNED_UP_KEY,
  apiRequest,
  completeGoogleSignup,
  finishGoogleLogin,
  getSession,
  googleErrorText,
  safeNext,
  setToken,
  startGoogleLogin,
} from './session.js';

const params = new URLSearchParams(location.search);
// `next` arriva dall'indirizzo: solo pagine di questo sito.
const NEXT = safeNext(params.get('next'));
const REDIRECT = NEXT || 'my-registrations.html';
const fromGoogle = params.has('google') || params.has('google_error');

/* Dopo l'accesso: la pagina chiesta; senza, gli organizzatori partono dal back-office. */
function goOn() {
  const role = getSession()?.role;
  location.replace(NEXT ? REDIRECT : (role === 'organizer' || role === 'admin' ? 'organizer.html' : REDIRECT));
}

/* Se già autenticato, vai alla pagina di destinazione */
if (getSession() && !fromGoogle) location.replace(REDIRECT);

onReady(() => {
  const tabLogin    = document.querySelector('#tabLogin');
  const tabRegister = document.querySelector('#tabRegister');
  const formLogin   = document.querySelector('#formLogin');
  const formReg     = document.querySelector('#formRegister');
  const formGoogle  = document.querySelector('#formGoogle');
  const googleBox   = document.querySelector('#googleBox');
  const googleBtn   = document.querySelector('#googleBtn');

  tabLogin.addEventListener('click', () => {
    document.querySelector('#errLogin').textContent = '';
    openTab(false, t);
  });
  tabRegister.addEventListener('click', () => {
    document.querySelector('#errRegister').textContent = '';
    openTab(true, t);
  });
  document.querySelector('#regRole').addEventListener('change', () => sayWhy(t));
  openAskedTab(t);

  formLogin.addEventListener('submit', async e => {
    e.preventDefault();
    const btn = formLogin.querySelector('button');
    const email    = document.querySelector('#loginEmail').value.trim();
    const password = document.querySelector('#loginPassword').value;
    const errEl    = document.querySelector('#errLogin');
    busy(btn, true, 'Accesso in corso…');
    errEl.textContent = '';
    try {
      const { access_token } = await apiRequest('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      setToken(access_token);
      goOn();
    } catch (err) {
      errEl.textContent = err.message;
      busy(btn, false);
    }
  });

  // Chi organizza sa subito che il negozio lo sistema dopo.
  for (const form of [formReg, formGoogle]) {
    form.querySelector('select').addEventListener('change', (e) => {
      form.querySelector('.reg-store-note').hidden = e.target.value !== 'organizer';
    });
  }

  formReg.addEventListener('submit', async e => {
    e.preventDefault();
    const btn     = formReg.querySelector('button');
    const errEl   = document.querySelector('#errRegister');
    const name     = document.querySelector('#regName').value.trim();
    const email    = document.querySelector('#regEmail').value.trim();
    const password = document.querySelector('#regPassword').value;
    const confirm  = document.querySelector('#regConfirm').value;
    const role     = document.querySelector('#regRole').value;
    errEl.textContent = '';
    clearErrors(formReg);

    // Ogni errore accanto al suo campo: si vede subito cosa correggere.
    if (password.length < 8) { fieldError(document.querySelector('#regPassword'), 'Minimo 8 caratteri.'); return; }
    if (password !== confirm) { fieldError(document.querySelector('#regConfirm'), 'Le password non coincidono.'); return; }
    if (!checkAgeAndTerms('#regAge', '#regTerms')) return;

    busy(btn, true, 'Registrazione in corso…');
    try {
      const { access_token } = await apiRequest('/auth/register', {
        method: 'POST',
        body: JSON.stringify({ display_name: name, email, password, role, age_confirmed: true, terms_accepted: true, language: getLang() }),
      });
      setToken(access_token);
      sessionStorage.setItem(SIGNED_UP_KEY, email);   // lo dice la prossima pagina (site.js)
      goOn();
    } catch (err) {
      if (err.status === 409) fieldError(document.querySelector('#regEmail'), 'Questa email ha già un account: accedi.');
      else errEl.textContent = err.message;
      busy(btn, false);
    }
  });

  /* ── Con Google ───────────────────────────────────────────────────── */

  googleBtn.addEventListener('click', async () => {
    // Non busy(): rimetterebbe il testo del bottone e toglierebbe il logo.
    googleBtn.disabled = true;
    googleBtn.setAttribute('aria-busy', 'true');
    try {
      await startGoogleLogin(NEXT);
    } catch (err) {
      const errEl = formLogin.classList.contains('hidden') ? '#errRegister' : '#errLogin';
      document.querySelector(errEl).textContent = err.message;
      googleBtn.disabled = false;
      googleBtn.removeAttribute('aria-busy');
    }
  });

  formGoogle.addEventListener('submit', async e => {
    e.preventDefault();
    const btn   = formGoogle.querySelector('button[type="submit"]');
    const errEl = document.querySelector('#errGoogle');
    const name  = document.querySelector('#googleName').value.trim();
    const role  = document.querySelector('#googleRole').value;
    errEl.textContent = '';
    clearErrors(formGoogle);
    if (!checkAgeAndTerms('#googleAge', '#googleTerms')) return;

    busy(btn, true, 'Registrazione in corso…');
    try {
      await completeGoogleSignup({ display_name: name, role, age_confirmed: true, terms_accepted: true, language: getLang() });
      goOn();
    } catch (err) {
      errEl.textContent = err.message;
      busy(btn, false);
    }
  });

  /* Di ritorno da Google: si entra, o si completa la registrazione. */
  if (fromGoogle) {
    // L'indirizzo torna pulito: un ricaricamento non rifà il giro.
    history.replaceState(null, '', location.pathname + (NEXT ? `?next=${encodeURIComponent(NEXT)}` : ''));
    const code = params.get('google_error');
    if (code) document.querySelector('#errLogin').textContent = googleErrorText(code);
    else returnFromGoogle();
  }

  async function returnFromGoogle() {
    try {
      const result = await finishGoogleLogin();
      if (result.access_token) { goOn(); return; }
      document.querySelector('.auth-tabs').classList.add('hidden');
      formLogin.classList.add('hidden');
      formReg.classList.add('hidden');
      googleBox.classList.add('hidden');
      formGoogle.classList.remove('hidden');
      document.querySelector('#authSay').innerHTML = sentence(t('Manca {cosa}'), { cosa: strong(t('solo un passo')) });
      document.querySelector('#googleEmail').textContent = result.signup_email || '';
      document.querySelector('#googleName').value = result.signup_name || '';
    } catch (err) {
      document.querySelector('#errLogin').textContent = err.message;
    }
  }
});

/* Età minima e termini, come nella registrazione con la password. */
function checkAgeAndTerms(ageSelector, termsSelector) {
  if (!document.querySelector(ageSelector).checked) {
    fieldError(document.querySelector(ageSelector),
      `Per aprire un account servono almeno ${document.querySelector('.age-years').textContent} anni: `
      + 'un genitore può aggiungerti come profilo dal suo account.');
    return false;
  }
  if (!document.querySelector(termsSelector).checked) {
    fieldError(document.querySelector(termsSelector), "Per aprire un account accetta i termini e l'informativa privacy.");
    return false;
  }
  return true;
}

// L'età minima la decide il server (MIN_ACCOUNT_AGE). Il bottone Google c'è da subito, così il
// modulo non scende quando arriva la risposta: si toglie se il server non ha le credenziali.
fetch('/api/auth/rules').then((r) => r.json()).then((rules) => {
  if (rules.min_account_age) {
    document.querySelectorAll('.age-years').forEach((el) => { el.textContent = rules.min_account_age; });
  }
  if (!rules.google_login) document.querySelector('#googleBox')?.classList.add('hidden');
}).catch(() => {});
