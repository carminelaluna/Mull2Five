/**
 * my-push.js — Il pulsante delle notifiche nella pagina Iscrizioni.
 */
import { toast } from './catalog.js';
import { t as tr } from './i18n.js';

/* ── Notifiche Web Push ──────────────────────────────── */
export async function setupPushToggle() {
  const btn = document.querySelector('#pushToggle');
  if (!btn) return;
  let push;
  try { push = await import('./push.js'); } catch { return; }
  const status = await push.pushStatus();
  if (status === 'unsupported' || status === 'disabled') return;  // niente bottone
  if (status === 'install') {   // iPhone in Safari: prima serve l'icona in Home
    btn.textContent = 'Notifiche su iPhone';
    btn.hidden = false;
    btn.addEventListener('click', () => location.assign('/iphone.html'));
    return;
  }

  const paint = (s) => {
    if (s === 'subscribed') { btn.textContent = 'Disattiva notifiche'; btn.dataset.on = '1'; }
    else if (s === 'denied') { btn.textContent = 'Notifiche bloccate'; btn.disabled = true; }
    else { btn.textContent = 'Attiva notifiche'; btn.dataset.on = ''; }
    btn.hidden = false;
  };
  paint(status);

  btn.addEventListener('click', async () => {
    btn.disabled = true;
    try {
      if (btn.dataset.on) { await push.disablePush(); toast('Notifiche disattivate.'); paint('default'); }
      else {
        const ok = await push.enablePush();
        if (ok) { toast('Notifiche attivate su questo dispositivo.'); paint('subscribed'); }
        else { toast('Permesso negato o non disponibile.'); paint(await push.pushStatus()); }
      }
    } catch (err) { toast(tr('Errore notifiche: {msg}', { msg: err.message })); }
    finally { btn.disabled = false; }
  });
}
