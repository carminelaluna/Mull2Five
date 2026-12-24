/**
 * session.js — La sessione e le chiamate all'API, in un posto solo.
 *
 * Il token di accesso (JWT) sta nel localStorage sotto TOKEN_KEY. Qui lo si
 * legge, lo si decodifica per sapere chi è collegato, lo si rinnova a metà vita
 * (refreshSession, chiamata da site.js a ogni pagina) e lo si manda all'API.
 * Le pagine usano apiRequest con due scelte:
 *   acting        — per chi gestisce il profilo di un figlio: agisce per lui (X-Act-As);
 *   requireLogin  — senza sessione valida si torna al login, e poi di nuovo qui.
 */
import { pageWaits } from './first-view.js';
import { actingHeaders, setActing } from './acting.js';
import { getLang, t as tr } from './i18n.js';
import { TOKEN_KEY, decodeToken, getSession, getToken } from './token.js';

export { TOKEN_KEY, decodeToken, getSession, getToken };

// C'è se questo browser riceve le notifiche a sito chiuso (push.js).
export const PUSH_KEY = 'mull2five-push';
// L'email di chi si è appena registrato, finché una pagina non gli dice del link.
export const SIGNED_UP_KEY = 'mull2five-signed-up';
// L'ultima lingua detta al server da questo browser, e per quale account.
const TOLD_KEY = 'mull2five-lang-told';
const API = '/api';
// Il token vale tre giorni: dopo mezza giornata se ne chiede uno nuovo.
const REFRESH_AFTER_SECONDS = 12 * 3600;

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

/** Chiude la sessione. Il profilo che si stava gestendo è di quell'account: va via con lui. */
export function clearToken() {
  try { localStorage.removeItem(TOKEN_KEY); } catch { /* niente da togliere */ }
  setActing(null);
}

/* L'account del token, anche scaduto: un token scaduto non è un altro account. */
const accountId = () => String(decodeToken()?.sub ?? '');

/**
 * Una pagina mostra i dati di chi era collegato quando si è aperta. Se l'account
 * cambia in un'altra scheda, o il tasto Indietro ripesca la pagina com'era, quei
 * dati sono di qualcun altro: si nascondono subito e la pagina si ricarica. Fino
 * al 03/12/2026 restavano lì, e un giocatore vedeva gli eventi dell'organizzatore.
 * @returns {() => void} smette di guardare
 */
export function watchAccount() {
  const openedBy = accountId();
  const stop = new AbortController();
  const { signal } = stop;
  const check = () => {
    if (accountId() === openedBy) return;
    document.documentElement.style.visibility = 'hidden';
    location.reload();
  };
  addEventListener('storage', (e) => { if (e.key === TOKEN_KEY || e.key === null) check(); }, { signal });
  addEventListener('pageshow', (e) => { if (e.persisted) check(); }, { signal });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); }, { signal });
  return () => stop.abort();
}

/* Il login, e al ritorno di nuovo la pagina di adesso. */
export function loginUrl() {
  return `login.html?next=${encodeURIComponent(location.pathname.replace(/^\//, '') + location.search)}`;
}

/** Per le pagine riservate: la sessione, o il login se manca o è scaduta. */
export function requireSession() {
  const session = getSession();
  if (session) return session;
  clearToken();
  location.replace(loginUrl());
  // `location.replace` avvia la navigazione ma non ferma lo script: senza
  // questo il modulo proseguiva con `session` a null, e la riga dopo esplodeva
  // su `.role`, `.email` o `.pid` prima che il browser cambiasse pagina. Chi
  // capitava su una pagina riservata senza essere entrato vedeva una pagina
  // rotta invece dell'invito ad accedere.
  throw new Error('Sessione assente: vado al login');
}

export async function logout(to = null) {
  if (hasPush()) await stopPush();
  clearToken();
  if (to) location.replace(to);
  else location.reload();
}

function hasPush() {
  try { return Boolean(localStorage.getItem(PUSH_KEY)); } catch { return false; }
}

/* Chi esce non deve più ricevere notifiche qui: il browser può essere di tutti.
   Finché si è dentro, perché serve la sessione; ma uscire non può restare appeso. */
async function stopPush() {
  try {
    const stopped = import('./push.js').then((push) => push.disablePush());
    await Promise.race([stopped, new Promise((done) => { setTimeout(done, 3000); })]);
  } catch { /* si esce lo stesso */ }
}

/** "Esci", da qualunque pagina: prima chiede, perché un tocco per sbaglio butta fuori. */
export function askLogout(to = null) {
  if (confirm(tr('Uscire dal tuo account?'))) logout(to);
}

/** Il messaggio d'errore del server nella lingua della pagina: una frase, o la lista di FastAPI. */
export function errorText(detail, fallback = '', errors = []) {
  // I campi di un modulo arrivano anche a pezzi (core/validation.py): così si traducono.
  if (errors?.length) {
    return errors.map((e) => {
      // `campi` è un elenco di nomi di caselle: si traducono anche loro.
      const params = e.params?.campi
        ? { ...e.params, campi: e.params.campi.split(', ').map((c) => tr(c)).join(', ') } : e.params;
      return `${e.label ? `${tr(e.label)}: ` : ''}${tr(e.text, params)}`;
    }).join(' · ');
  }
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(' · ') || fallback;
  return detail ? tr(String(detail)) : fallback;
}

/**
 * Cosa dire quando la risposta non ha un testo suo. Su HTTP/2, quindi in
 * produzione, `statusText` è sempre vuoto: un 429 o un riavvio non dicevano
 * niente, e il pulsante tornava normale come se fosse andata.
 */
export function statusMessage(status) {
  if (status === 429) return tr('Troppe richieste in poco tempo: aspetta un minuto e riprova.');
  if (status === 413) return tr('Quello che hai mandato è troppo grande.');
  if ([502, 503, 504].includes(status)) return tr('Il sito si sta riavviando: riprova fra un minuto.');
  if (status >= 500) return tr('Qualcosa non ha funzionato sul sito: riprova fra poco.');
  return tr('La richiesta non è riuscita ({codice}).', { codice: status });
}

/** L'errore di una risposta andata male, con il suo `status`. */
export async function responseError(r) {
  const body = await r.json().catch(() => ({}));
  const err = new Error(errorText(body.detail, statusMessage(r.status), body.errors));
  err.status = r.status;
  return err;
}

/** fetch, ma senza rete dice cosa succede invece di "Failed to fetch". */
export async function request(url, opts) {
  const arrived = pageWaits(url);
  try {
    return await fetch(url, opts);
  } catch {
    throw new Error(tr('Nessuna connessione: controlla la rete e riprova.'));
  } finally {
    arrived();
  }
}

/** I dati di una risposta. Il Wi-Fi di un albergo, finché non ci si entra, risponde a tutto
    con la sua pagina: arriva un 200 che non è nostro. */
export async function readJson(r) {
  try {
    return await r.json();
  } catch {
    throw new Error(tr('La rete ha risposto con una pagina sua: se il Wi-Fi chiede di accedere, fallo e riprova.'));
  }
}

export async function apiRequest(path, { acting = false, requireLogin = false, ...opts } = {}) {
  const token = getToken();
  const headers = { 'Content-Type': 'application/json', ...(acting && token ? actingHeaders() : {}), ...(opts.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const r = await request(API + path, { ...opts, headers });
  if (r.status === 401 && requireLogin) {
    clearToken();
    location.replace(loginUrl());
    throw new Error(tr('Sessione scaduta'));
  }
  if (!r.ok) throw await responseError(r);
  return r.status === 204 ? null : readJson(r);
}

/**
 * La pagina a cui tornare dopo l'accesso, se è una pagina di questo sito.
 * `next` arriva dall'indirizzo: "https://altrove" o "javascript:…" non si seguono.
 */
export function safeNext(value, fallback = '') {
  // Le pagine mandano anche la barra davanti ("/event.html?id=3", da location.pathname):
  // la si toglie. Due barre ("//altro.sito") sono un altro sito, e restano rifiutate.
  const next = String(value || '').trim().replace(/^\/(?!\/)/, '');
  return next.length <= 300 && /^[A-Za-z0-9_-][A-Za-z0-9_\-./?=&%+]*$/.test(next) ? next : fallback;
}

/* ── Accesso con Google ──────────────────────────────────────────────────
   Il giro lo fa il server (routers/google_auth.py): qui si chiede l'indirizzo
   di Google, ci si va, e al ritorno si ritira il token di accesso. Il token
   non passa mai dall'indirizzo: sta in un cookie che solo il server legge. */

/** Accesso o registrazione con Google: porta il browser da Google. */
export async function startGoogleLogin(next = '') {
  const { authorization_url: url } = await apiRequest('/auth/google/start', {
    method: 'POST', body: JSON.stringify({ next: safeNext(next) }),
  });
  location.assign(url);
}

/** Dal profilo: collega Google all'account con cui si è dentro. */
export async function startGoogleLink() {
  const { authorization_url: url } = await apiRequest('/auth/google/link', { method: 'POST', requireLogin: true });
  location.assign(url);
}

/**
 * Di ritorno da Google. Se si entra, salva il token e restituisce la risposta
 * con `access_token`; se l'account è da creare, `signup_email` e `signup_name`.
 */
export async function finishGoogleLogin() {
  const result = await apiRequest('/auth/google/finish', { method: 'POST' });
  if (result.access_token) setToken(result.access_token);
  return result;
}

/** Chi è nuovo: nome, ruolo, età e termini, e l'account nasce. */
export async function completeGoogleSignup(data) {
  const { access_token: token } = await apiRequest('/auth/google/complete', {
    method: 'POST', body: JSON.stringify(data),
  });
  setToken(token);
}

/** Perché l'accesso con Google non è andato, dal codice che il server mette nell'indirizzo. */
export function googleErrorText(code) {
  const texts = {
    annullato: tr('Accesso con Google annullato.'),
    stato: tr("L'accesso con Google è scaduto o è partito da un'altra finestra: riprova."),
    rifiutato: tr("Google non ha confermato l'accesso: riprova."),
    non_verificata: tr('Il tuo indirizzo Google non è verificato: verificalo su Google, o registrati con email e password.'),
    disattivato: tr('Questo account è disattivato.'),
    gia_collegato: tr('Questo account Google è già collegato a un altro account Mull2Five.'),
    altro_google: tr('Al tuo account è già collegato un altro account Google: entra con quello o con la password.'),
    non_disponibile: tr("L'accesso con Google non è attivo."),
  };
  return texts[code] || tr('Accesso con Google non riuscito: riprova.');
}

/**
 * Scarica un file dall'API. Come apiRequest, ma il corpo e un file e non JSON:
 * serve per i CSV che genera il server (il report ufficiale del torneo).
 */
export async function apiDownload(path, filename) {
  const token = getToken();
  const r = await fetch(API + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!r.ok) throw new Error(tr('Download non riuscito'));
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/**
 * Rinnova il token quando ha più di mezza giornata: chi usa il sito resta
 * collegato, un token rubato scade in pochi giorni. Se il server lo rifiuta
 * (password cambiata, uscita da tutti i dispositivi) la sessione si chiude.
 */
export async function refreshSession(now = Date.now()) {
  const payload = decodeToken();
  if (!payload || payload.exp * 1000 <= now) return false;
  if (!payload.iat || now / 1000 - payload.iat < REFRESH_AFTER_SECONDS) return false;
  return renewToken();
}

/**
 * Il ruolo sta scritto nel token: chi è appena stato abilitato a organizzare ha
 * ancora quello di prima. Vero se è cambiato e il token nuovo è già al suo posto.
 */
export async function syncRole() {
  const before = getSession()?.role;
  return Boolean(before) && await renewToken() && getSession()?.role !== before;
}

/**
 * Dice al server in che lingua scrivere le email: quella di questa pagina, una volta
 * sola finché non cambia. Così chi la cambia su un altro dispositivo non se la ritrova
 * com'era, solo perché qui è rimasta l'altra.
 */
export async function tellLanguage() {
  const session = getSession();
  if (!session) return;
  const now = `${session.sub}:${getLang()}`;
  try {
    if (localStorage.getItem(TOLD_KEY) === now) return;
    await apiRequest('/auth/me/language', { method: 'PUT', body: JSON.stringify({ language: getLang() }) });
    localStorage.setItem(TOLD_KEY, now);
  } catch { /* si riprova alla prossima pagina */ }
}

async function renewToken() {
  const token = getToken();
  try {
    const r = await fetch(`${API}/auth/refresh`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } });
    const renewed = r.ok ? (await r.json()).access_token : null;
    // Mentre si aspettava si è usciti, o entrati con un altro account: si lascia stare.
    if (getToken() !== token) return false;
    if (r.status === 401) { clearToken(); return false; }
    if (!renewed) return false;
    setToken(renewed);
    return true;
  } catch {
    return false;   // offline: si riprova alla prossima pagina
  }
}
