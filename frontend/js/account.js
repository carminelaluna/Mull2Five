/**
 * account.js — La scheda "Account" del profilo: i diritti sui dati (scaricarli,
 * eliminare l'account), le sessioni, password, email e accesso con Google.
 * Stava in fondo a "Le mie iscrizioni"; ora è una scheda del profilo, dove si
 * cerca la privacy.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { busy } from './form-state.js';
import { t as tr } from './i18n.js';
import { actingAs, actingBanner, bindActingBanner } from './acting.js';
import { fmtDate, toast, updateAuthNav } from './catalog.js';
import { mountFollowed } from './follow.js';
import { renderProfileTabs } from './profile-tabs.js';
import { apiRequest, clearToken, googleErrorText, logout, requireSession, setToken, startGoogleLink, syncRole } from './session.js';

const session = requireSession();
// Come in "Le mie iscrizioni": chi gestisce il profilo di un figlio scarica,
// chiude le sessioni ed elimina per lui (X-Act-As). Password, email e Google
// invece sono sempre del proprio account.
const apiFetch = (path, opts = {}) => apiRequest(path, { acting: true, requireLogin: true, ...opts });

/* I diritti sui dati (GDPR): scaricarli ed eliminare l'account, qui dove si
   gestisce il resto. L'eliminazione anonimizza: le classifiche restano giuste. */
function setupAccount() {
  const exportBtn = document.querySelector('#exportData');
  exportBtn?.addEventListener('click', async () => {
    busy(exportBtn, true);
    try {
      const data = await apiFetch('/auth/me/export');
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const link = Object.assign(document.createElement('a'), { href: url, download: 'mull2five-i-miei-dati.json' });
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      toast(err.message);
    } finally {
      busy(exportBtn, false);
    }
  });
  const allBtn = document.querySelector('#logoutAll');
  allBtn?.addEventListener('click', async () => {
    if (!confirm(tr('Uscire da tutti i dispositivi? Le sessioni aperte su telefoni e computer si chiudono, anche questa.'))) return;
    busy(allBtn, true);
    try {
      await apiFetch('/auth/logout-all', { method: 'POST' });
      toast(tr('Sei uscito da tutti i dispositivi.'));
      setTimeout(() => logout('login.html'), 1200);
    } catch (err) {
      toast(err.message);
      busy(allBtn, false);
    }
  });
  document.querySelector('#deleteAccount')?.addEventListener('click', async () => {
    if (!confirm(tr("Eliminare l'account? Email, nome e ID vengono cancellati e non si può tornare indietro. Le iscrizioni ai tornei non ancora iniziati vengono annullate, anche quelle dei figli. Se il negozio lo gestisci solo tu, chiude: i suoi tornei in calendario vengono annullati e gli iscritti rimborsati."))) return;
    try {
      await apiFetch('/auth/me', { method: 'DELETE' });
      clearToken();
      location.replace('index.html');
    } catch (err) { toast(err.message); }
  });
}

/* L'accesso con Google: collegarlo, scollegarlo, e la password per chi è nato
   con Google. Vale per il proprio account, non per il profilo di un figlio:
   per questo le chiamate non passano da apiFetch (niente X-Act-As). */
async function setupGoogle() {
  const params = new URLSearchParams(location.search);
  const code = params.get('google_error');
  if (params.get('google') === 'collegato') toast(tr('Google collegato: da adesso puoi entrare anche con Google.'));
  else if (code) toast(googleErrorText(code));
  if (params.has('google') || code) history.replaceState(null, '', location.pathname);

  const info = document.querySelector('#googleInfo');
  const stateText = document.querySelector('#googleState');
  const btn = document.querySelector('#googleAction');
  if (!info || !btn) return;
  const own = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });
  let status;
  try { status = await own('/auth/google/me'); } catch { return; }

  function render(next) {
    status = next;
    info.hidden = btn.hidden = !(status.available || status.linked);
    if (!status.linked) {
      stateText.textContent = tr('Collega il tuo account Google per entrare senza password.');
      btn.textContent = tr('Collega Google');
    } else if (status.has_password) {
      stateText.textContent = tr('Collegato a {email}: entri con Google o con la password.', { email: status.email });
      btn.textContent = tr('Scollega Google');
    } else {
      stateText.textContent = tr('Collegato a {email}. È il tuo unico modo di entrare: per scollegarlo scegli prima una password.', { email: status.email });
      btn.textContent = tr('Scegli una password');
    }
  }
  render(status);

  btn.addEventListener('click', async () => {
    if (status.linked && status.has_password
        && !confirm(tr('Scollegare Google? Potrai entrare solo con email e password.'))) return;
    busy(btn, true);
    try {
      if (!status.linked) {
        await startGoogleLink();   // si va da Google, e si torna qui
      } else if (!status.has_password) {
        // Come «Password dimenticata»: il link arriva all'email dell'account.
        await own('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: session.email }) });
        toast(tr("Ti abbiamo mandato un'email con il link per scegliere la password."));
      } else {
        const next = await own('/auth/google/me', { method: 'DELETE' });
        busy(btn, false);   // prima di render: busy() rimetterebbe l'etichetta di prima
        render(next);
        toast(tr('Google scollegato.'));
      }
    } catch (err) {
      toast(err.message);
    } finally {
      if (btn.hasAttribute('aria-busy')) busy(btn, false);
    }
  });
}

/* Chi è giocatore chiede di organizzare: il modulo arriva fra le segnalazioni
   di chi tiene il sito, che lo accetta da lì. È del proprio account: mentre si
   gestisce il profilo di un figlio non compare. */
async function setupOrganizer() {
  if (session.role !== 'player' || actingAs()) return;
  if (await syncRole()) { location.reload(); return; }   // abilitato da poco
  const own = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });
  const $ = (s) => document.querySelector(s);
  const btn = $('#organizeAction');
  const dialog = $('#organizeDialog');
  const error = $('#organizeError');
  let pending;

  function render(request) {
    pending = request;
    $('#organizeState').textContent = pending
      ? tr('Richiesta inviata il {data}. La risposta arriva nelle notifiche e in Segnalazioni.', { data: fmtDate(pending.created_at) })
      : tr('Hai un negozio o un gruppo di gioco? Chiedi di creare e gestire i tuoi tornei.');
    btn.textContent = pending ? tr('Vedi la richiesta') : tr('Chiedi di organizzare');
    $('#organizeInfo').hidden = btn.hidden = false;
  }
  function open() {
    $('#organizeForm').reset();
    error.textContent = '';
    dialog.showModal();
  }

  let mine;
  try { mine = await own('/tickets/mine'); } catch { return; }
  render(mine.find((t) => t.kind === 'organizer' && t.status !== 'closed'));
  btn.addEventListener('click', () => { if (pending) location.href = 'tickets.html'; else open(); });
  $('#organizeForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    error.textContent = '';
    busy($('#organizeSubmit'), true);
    try {
      render(await own('/tickets/organizer-request', {
        method: 'POST',
        body: JSON.stringify({
          store_name: $('#organizeStore').value.trim(),
          city: $('#organizeCity').value.trim(),
          message: $('#organizeMessage').value.trim(),
        }),
      }));
      dialog.close();
      toast(tr('Richiesta inviata. Ti rispondiamo in Segnalazioni.'));
    } catch (err) {
      error.textContent = err.message;
    } finally {
      busy($('#organizeSubmit'), false);
    }
  });
  if (new URLSearchParams(location.search).has('organizza')) {
    history.replaceState(null, '', location.pathname);
    if (!pending) open();
  }
}

/* Password ed email, da dentro l'account: sempre il proprio, non quello di un
   figlio (niente X-Act-As). Entrambe chiedono la password di adesso; l'email
   cambia solo col clic sul link che arriva alla casella nuova. */
async function setupCredentials() {
  const own = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });
  const emailNow = document.querySelector('#emailNow');
  const showEmail = (email) => {
    emailNow.textContent = tr('Adesso accedi con {email}. Quella nuova vale dopo il clic sul link che le mandiamo.', { email });
  };
  showEmail(session.email);
  own('/auth/me').then((me) => { showEmail(me.email); showConfirm(me); }).catch(() => {});

  const again = document.querySelector('#confirmAgain');
  function showConfirm(me) {
    document.querySelector('#confirmState').textContent = tr(
      'Apri il link che abbiamo mandato a {email}. Fino ad allora dei tuoi tornei ti avvisa solo la campanella.', { email: me.email });
    document.querySelector('#confirmInfo').hidden = again.hidden = me.email_confirmed;
  }
  again.addEventListener('click', async () => {
    busy(again, true);
    try {
      toast(tr((await own('/auth/me/confirm-email', { method: 'POST' })).detail), 6000);
    } catch (err) {
      toast(err.message, 6000);
    } finally {
      busy(again, false);
    }
  });

  function wire(buttonId, dialogId, formId, errorId, submitId, send) {
    const dialog = document.querySelector(dialogId);
    const form = document.querySelector(formId);
    const error = document.querySelector(errorId);
    const submit = document.querySelector(submitId);
    document.querySelector(buttonId)?.addEventListener('click', () => {
      form.reset();
      error.textContent = '';
      dialog.showModal();
    });
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      error.textContent = '';
      busy(submit, true);
      try {
        const message = await send();
        dialog.close();
        toast(message);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        busy(submit, false);
      }
    });
  }

  wire('#changePassword', '#passwordDialog', '#passwordForm', '#pwError', '#pwSubmit', async () => {
    const next = document.querySelector('#pwNew').value;
    if (next !== document.querySelector('#pwConfirm').value) throw new Error(tr('Le password non coincidono.'));
    const result = await own('/auth/me/password', {
      method: 'POST',
      body: JSON.stringify({ current_password: document.querySelector('#pwCurrent').value, new_password: next }),
    });
    setToken(result.access_token);   // gli altri dispositivi sono usciti, questo no
    return tr(result.detail);
  });

  wire('#changeEmail', '#emailDialog', '#emailForm', '#emailError', '#emailSubmit', async () => {
    const result = await own('/auth/me/email', {
      method: 'POST',
      body: JSON.stringify({
        new_email: document.querySelector('#emailNew').value.trim(),
        password: document.querySelector('#emailPassword').value,
      }),
    });
    return tr(result.detail);
  });
}

onReady(() => {
  updateAuthNav();
  renderProfileTabs(session.pid, 'account');
  // X e "Annulla" non sono pulsanti d'invio: mandavano il modulo, password nuova compresa.
  document.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => btn.closest('dialog').close()));
  if (actingAs()) {
    document.querySelector('#actingBar').innerHTML = actingBanner();
    bindActingBanner(document.querySelector('#actingBar'));
  } else {
    document.querySelector('#followedSection').hidden = false;
    mountFollowed(document.querySelector('#followedStores'));
  }
  setupAccount();
  setupOrganizer();
  setupCredentials();
  setupGoogle();
});
