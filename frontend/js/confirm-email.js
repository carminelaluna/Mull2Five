/**
 * confirm-email.js — Il link che arriva per email, alla registrazione o quando si
 * cambia indirizzo: un clic, e l'indirizzo è confermato. Si conferma col pulsante e non all'apertura, perché
 * alcune caselle aprono da sole i link per controllarli.
 */
import { apiRequest, getToken, setToken } from './session.js';
import { t as tr } from './i18n.js';

const token = new URLSearchParams(location.search).get('token') || '';
const button = document.querySelector('#confirmBtn');
const error = document.querySelector('#confirmError');
const ok = document.querySelector('#confirmOk');

if (!token) {
  error.textContent = tr('Link non valido: manca il codice. Chiedine uno nuovo dal tuo account.');
  button.disabled = true;
}

button.addEventListener('click', async () => {
  error.textContent = '';
  button.disabled = true;
  try {
    const result = await apiRequest('/auth/confirm-email', { method: 'POST', body: JSON.stringify({ token }) });
    // Chi ha la sessione aperta qui riceve un token con l'email nuova.
    if (getToken()) {
      try {
        setToken((await apiRequest('/auth/refresh', { method: 'POST' })).access_token);
      } catch { /* la sessione si rinnova comunque al prossimo accesso */ }
    }
    ok.textContent = tr(result.detail);
    ok.hidden = false;
    button.remove();   // `hidden` non basta: .primary decide il display
  } catch (err) {
    error.textContent = err.message;
    button.disabled = false;
  }
});
