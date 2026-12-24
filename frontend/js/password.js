/**
 * password.js — Password dimenticata (forgot-password.html) e nuova password dal
 * link dell'email (reset-password.html).
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { getLang, t as tr } from './i18n.js';
import { apiRequest } from './session.js';

const $ = (s) => document.querySelector(s);

/** Collega un modulo: errori sotto i campi, messaggio di riuscita al posto del pulsante. */
function bind(prefix, send) {
  $(`#${prefix}Form`).addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = $(`#${prefix}Btn`);
    const done = $(`#${prefix}Ok`);
    $(`#${prefix}Error`).textContent = '';
    done.hidden = true;
    button.disabled = true;
    try {
      done.textContent = tr(await send());
      done.hidden = false;
      button.hidden = true;
    } catch (err) {
      $(`#${prefix}Error`).textContent = err.message;
      // Link scaduto o già usato: riprovare non serve, ne serve un altro.
      if (prefix === 'reset' && err.status === 400) offerNewLink();
      button.disabled = false;
    }
  });
}

function offerNewLink() {
  $('#resetBack').textContent = tr('Chiedi un nuovo link');
  $('#resetBack').href = 'forgot-password.html';
}

const post = async (path, body) => (await apiRequest(path, { method: 'POST', body: JSON.stringify(body) })).detail;

onReady(() => {
  if ($('#forgotForm')) {
    bind('forgot', () => post('/auth/forgot-password', { email: $('#forgotEmail').value.trim(), language: getLang() }));
  }
  if (!$('#resetForm')) return;

  const token = new URLSearchParams(location.search).get('token') || '';
  if (!token) {
    // Senza il codice il modulo non può funzionare: si dice cosa fare, invece di farlo riempire.
    $('#resetForm').querySelectorAll('label, #resetBtn').forEach((el) => { el.hidden = true; });
    $('#resetError').textContent = tr('Questo link non è completo. Chiedine uno nuovo.');
    offerNewLink();
    return;
  }
  bind('reset', async () => {
    if ($('#resetPassword').value !== $('#resetConfirm').value) throw new Error(tr('Le password non coincidono.'));
    const said = await post('/auth/reset-password', { token, new_password: $('#resetPassword').value });
    setTimeout(() => { location.href = 'login.html'; }, 1800);
    return said;
  });
});
