/**
 * push.js — Le notifiche del browser, quelle che arrivano a sito chiuso.
 *
 * Registra il service worker (public/sw.js), chiede il permesso e manda al server
 * l'indirizzo di questo browser: da lì in poi riceve tutto quello che finisce
 * nella campanella (services/browser_push.py), nella lingua della pagina.
 * Se il server non ha le chiavi, il pulsante non compare.
 *
 * Su iPhone e iPad funzionano solo col sito aggiunto alla schermata Home: in una
 * scheda di Safari lo stato è 'install', e chi lo mostra porta a iphone.html.
 */
import { getLang } from './i18n.js';
import { getSession, getToken, PUSH_KEY } from './session.js';

const DAY_MS = 24 * 3600 * 1000;

export function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

export function pushSupported() {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
}

/** iPhone o iPad, in una scheda del browser e non dall'icona in Home. */
export function isIosTab(nav = navigator) {
  // Un iPad si presenta come un Mac: lo tradisce lo schermo a più dita.
  const ios = /iPhone|iPad|iPod/.test(nav.userAgent) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1);
  return ios && nav.standalone !== true;
}

async function authFetch(path, opts = {}) {
  const token = getToken();
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch('/api' + path, { ...opts, headers });
}

/** La chiave pubblica del sito, o null se le notifiche del browser sono spente. */
export async function serverKey() {
  try {
    const { public_key: key, enabled } = await (await authFetch('/push/vapid-key')).json();
    return enabled && key ? key : null;
  } catch {
    return null;
  }
}

async function currentSubscription() {
  const reg = await navigator.serviceWorker.getRegistration();
  return (reg && (await reg.pushManager.getSubscription())) || null;
}

/** 'unsupported' | 'disabled' (spente sul server) | 'install' | 'denied' | 'subscribed' | 'default' */
export async function pushStatus() {
  const iosTab = isIosTab();
  if (!iosTab && !pushSupported()) return 'unsupported';
  if (!(await serverKey())) return 'disabled';
  if (iosTab) return 'install';
  if (Notification.permission === 'denied') return 'denied';
  return Notification.permission === 'granted' && (await currentSubscription()) ? 'subscribed' : 'default';
}

/* Cosa sa il server di questo browser: se cambia, glielo si ridice. */
const state = () => [getSession()?.sub, getSession()?.tv, getLang()].join('|');

async function subscribe() {
  const key = await serverKey();
  if (!key) return false;
  await navigator.serviceWorker.register('/sw.js');
  const reg = await navigator.serviceWorker.ready;   // appena registrato non può ancora iscriversi
  const sub = (await reg.pushManager.getSubscription())
    || (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(key) }));
  const resp = await authFetch('/push/subscribe', {
    method: 'POST',
    body: JSON.stringify({ endpoint: sub.endpoint, keys: sub.toJSON().keys, lang: getLang() }),
  });
  if (resp.ok) localStorage.setItem(PUSH_KEY, JSON.stringify({ state: state(), at: Date.now() }));
  return resp.ok;
}

/** Accende le notifiche su questo browser. Va chiamata dal clic: il permesso si
    chiede per prima cosa, perché dopo un'attesa Safari non lo concede più. */
export async function enablePush() {
  if (!pushSupported()) return false;
  if ((await Notification.requestPermission()) !== 'granted') return false;
  return subscribe();
}

/** Spegne le notifiche su questo browser. Anche senza rete: il browser smette comunque. */
export async function disablePush() {
  try { localStorage.removeItem(PUSH_KEY); } catch { /* niente da togliere */ }
  const sub = pushSupported() ? await currentSubscription() : null;
  if (!sub) return;
  await authFetch('/push/unsubscribe', { method: 'POST', body: JSON.stringify({ endpoint: sub.endpoint }) }).catch(() => {});
  await sub.unsubscribe();
}

/**
 * A ogni pagina, dove le notifiche sono accese: se sono cambiati account, lingua o
 * sessione il server lo deve sapere, o scriverebbe alla persona o nella lingua di
 * prima. Se non è cambiato niente basta una volta al giorno.
 */
export async function syncPush(now = Date.now()) {
  let saved;
  try { saved = JSON.parse(localStorage.getItem(PUSH_KEY)); } catch { return; }
  if (!saved || !getSession() || !pushSupported() || Notification.permission !== 'granted') return;
  if (saved.state === state() && now - saved.at < DAY_MS) return;
  await subscribe().catch(() => {});
}
