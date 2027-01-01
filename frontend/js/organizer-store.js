/**
 * organizer-store.js — La sezione Negozio del back-office.
 *
 * Il profilo pubblico che i giocatori vedono su store.html, le sedi dove si
 * gioca, lo staff, gli incassi online e le chiavi dell'API; i pannelli da
 * amministratore stanno in organizer-admin.js. Sta fuori da organizer.js perche
 * e una sezione intera e non tocca i tornei: parla solo con /organizations.
 */
import { toast } from './catalog.js';
import { cityInput } from './city-input.js';
import { esc } from './escape.js';
import { busy } from './form-state.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { adminPanels, bindAdminPanels } from './organizer-admin.js';
import { $, apiFetch, session, panelWaits, startDraw } from './organizer-common.js';
import { CHANNELS, channelLabel, withChannel } from './store-channels.js';
import { tournamentRef } from './tournament-link.js';
import { dayText } from './when.js';

/* Dopo aver cambiato o modificato il negozio i tornei in lista cambiano: chi
   ci porta qui dice come ricaricarli. */
let _reload = async () => {};
export function setStoreReload(fn) { _reload = fn; }

/* ── Sedi ─────────────────────────────────────────────────
   Il negozio di chi è collegato e i posti dove gioca. Il torneo sceglie una
   sede e ne eredita indirizzo e coordinate; "Altro luogo" lascia scrivere a mano. */
let _myStore = null;
export function myStore() {
  _myStore ??= apiFetch('/organizations/mine').then((org) => {
    document.documentElement.dataset.cards = org.takes_cards ? 'on' : 'off';   // payment-options.js
    return org;
  }).catch((err) => { _myStore = null; throw err; });
  return _myStore;
}

export async function myLocations() {
  const store = await myStore();
  return apiFetch(`/organizations/${encodeURIComponent(store.slug)}/locations`);
}

/* Coordinate da un indirizzo. Nominatim: servizio pubblico OSM, nessuna chiave;
   una richiesta per clic, come chiedono le sue regole d'uso. */
async function geocode(query) {
  const r = await fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(query)}`);
  const [hit] = await r.json();
  return hit ? { lat: (+hit.lat).toFixed(4), lng: (+hit.lon).toFixed(4) } : null;
}

/* ── NEGOZIO ─────────────────────────────────────────────
   Il profilo che i giocatori vedono su store.html. Le coordinate servono alla
   ricerca per distanza: senza, il negozio non compare in "vicino a me". */
export async function renderNegozio() {
  const onScreen = startDraw('negozio');
  if (!onScreen()) return;
  panelWaits(tr('Caricamento profilo…'));
  let org = null;
  try {
    org = await myStore();
  } catch (err) {
    if (!onScreen()) return;
    if (err.status === 404) return renderNoStore(onScreen);
    showFailure($('#panel'), err, renderNegozio);
    return;
  }
  if (!onScreen()) return;
  if (!org) { $('#panel').innerHTML = '<p class="empty">Nessun negozio configurato.</p>'; return; }
  const slug = encodeURIComponent(org.slug);
  const owner = org.my_role === 'owner';
  let loaded;
  try {
    loaded = await Promise.all([
      myLocations(),
      apiFetch(`/organizations/${slug}/members`),
      apiFetch('/organizations/memberships'),
      owner ? apiFetch(`/organizations/${slug}/api-keys`) : [],
      // Gli incassi chiedono a Stripe: se non risponde, il resto del negozio si vede.
      owner ? apiFetch(`/organizations/${slug}/payments`).catch((err) => ({ failed: err })) : null,
      org.is_default ? null : apiFetch(`/organizations/${slug}/channels`),
      org.is_default ? null : apiFetch(`/organizations/${slug}/profile`),
    ]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderNegozio);
    return;
  }
  const [locations, members, stores, apiKeys, payments, channels, profile] = loaded;
  if (!onScreen()) return;

  $('#panel').innerHTML = `${storeSwitcher(stores)}
  <div class="panel">
    <h3>${esc(tr('Profilo pubblico — {nome}', { nome: org.name }))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">
      Visibile su <a class="secondary-link" href="store.html?s=${esc(org.slug)}" target="_blank" rel="noopener">store.html?s=${esc(org.slug)}</a><br>
      ${esc(tr('Persone che seguono il negozio: {n}. Ricevono un avviso quando pubblichi un torneo nuovo.', { n: org.followers_count ?? 0 }))}
    </p>
    <form id="storeForm" class="bo-grid">
      <label class="span-2">Nome<input id="sName" maxlength="160" value="${esc(org.name)}" /></label>
      <label class="span-2">Città<input id="sCity" maxlength="120" value="${esc(org.city)}" /></label>
      <label style="grid-column:1/-1">Indirizzo<input id="sAddr" maxlength="240" value="${esc(org.address)}" /></label>
      <label style="grid-column:1/-1">Descrizione
        <textarea id="sDesc" style="min-height:90px">${esc(org.description)}</textarea></label>
      <label>Sito web<input id="sSite" maxlength="240" value="${esc(org.website)}" placeholder="https://…" /></label>
      <label>Logo (URL)<input id="sLogo" maxlength="400" value="${esc(org.logo_url)}" placeholder="https://…" /></label>
      <label>Latitudine<input id="sLat" type="number" step="0.0001" value="${org.latitude ?? ''}" /></label>
      <label>Longitudine<input id="sLng" type="number" step="0.0001" value="${org.longitude ?? ''}" /></label>
      <div style="grid-column:1/-1;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <button class="secondary" id="sGeocode" type="button">${esc(tr('Trova coordinate dall\'indirizzo'))}</button>
        <span class="muted" style="font-size:.82rem">Senza coordinate il negozio non esce nella ricerca per distanza.</span>
      </div>
      <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Salva profilo'))}</button>
    </form>
  </div>
  ${locationsPanel(locations)}
  ${sharePanel(org)}
  ${channels ? channelsPanel(org, channels, profile.upcoming) : ''}
  ${discordPanel(org)}
  ${paymentsPanel(org, payments)}
  ${staffPanel(org, members)}
  ${apiPanel(org, apiKeys)}
  ${adminPanels()}`;
  cityInput($('#sCity'));
  bindStoreSwitcher();
  bindAdminPanels();
  bindLocationsPanel(org, locations);
  copyButtons($('#sharePanel'));
  bindChannelsPanel();
  bindDiscordPanel(org);
  bindStaffPanel(org, members);
  bindApiPanel(org);
  bindPaymentsPanel(org);
  if (payments?.failed) showFailure($('#paymentsFailed'), payments.failed, renderNegozio);

  $('#sGeocode').addEventListener('click', async () => {
    const q = [$('#sAddr').value, $('#sCity').value].filter(Boolean).join(', ');
    if (!q) { toast('Inserisci prima indirizzo o città.'); return; }
    try {
      const hit = await geocode(q);
      if (!hit) { toast('Indirizzo non trovato.'); return; }
      $('#sLat').value = hit.lat;
      $('#sLng').value = hit.lng;
      toast('Coordinate trovate: controlla e salva.');
    } catch { toast('Geocoding non disponibile: inserisci le coordinate a mano.'); }
  });

  $('#storeForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const num = (id) => ($(id).value === '' ? null : +$(id).value);
    try {
      await apiFetch(`/organizations/${encodeURIComponent(org.slug)}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: $('#sName').value.trim(), city: $('#sCity').value.trim(),
          address: $('#sAddr').value.trim(), description: $('#sDesc').value.trim(),
          website: $('#sSite').value.trim(), logo_url: $('#sLogo').value.trim(),
          latitude: num('#sLat'), longitude: num('#sLng'),
        }),
      });
      toast('Profilo salvato.');
      storeChanged();   // il nome sta anche nel titolo qui sopra e sui tornei
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── Negozio e staff ──────────────────────────────────────
   Far parte di un negozio è esplicito: chi non ne ha uno lo apre (e ne è il
   titolare) o si fa aggiungere dal titolare di uno che c'è già. */
const STORE_ROLES = { owner: 'Titolare', organizer: 'Staff' };
const storeRoleLabel = (role) => tr(STORE_ROLES[role] || role);

/** Dopo aver cambiato negozio cambiano i tornei in lista e quello attivo. */
async function storeChanged() {
  _myStore = null;
  await _reload();
  renderNegozio();
}

async function renderNoStore(onScreen) {
  let stores;
  try { stores = await apiFetch('/organizations/memberships'); } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderNegozio);
    return;
  }
  if (!onScreen()) return;
  $('#panel').innerHTML = `${storeSwitcher(stores, true)}
  <div class="panel">
    <h3>${esc(tr('Il tuo negozio'))}</h3>
    <p class="muted" style="margin-top:0">${esc(tr('Non fai ancora parte di un negozio. Aprilo qui con il nome e la città che vuoi, oppure crea il primo torneo: il negozio nasce da solo, col nome del tuo account, e lo cambi quando vuoi. Hai una pagina tua, le tue sedi e uno staff che gestisce i tornei con te.'))}</p>
    <p class="muted">${esc(tr('Lavori per un negozio che è già qui? Chiedi al titolare di aggiungerti allo staff con la tua email.'))}</p>
    <form id="newStore" class="bo-grid">
      <label class="span-2">${esc(tr('Nome del negozio'))}<input id="nsName" required minlength="2" maxlength="120" /></label>
      <label class="span-2">${esc(tr('Città'))}<input id="nsCity" maxlength="120" /></label>
      <div class="row-actions" style="grid-column:1/-1">
        <button class="primary" type="submit">${esc(tr('Apri il negozio'))}</button>
        <button class="secondary" type="button" id="nsLater">${esc(tr('Lo scelgo dopo'))}</button>
      </div>
    </form>
  </div>
  ${adminPanels()}`;
  cityInput($('#nsCity'));
  bindStoreSwitcher();
  bindAdminPanels();
  $('#nsLater').addEventListener('click', () => $('.bo-nav-item[data-section="eventi"]').click());
  $('#newStore').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/organizations/mine', { method: 'POST', body: JSON.stringify({
        name: $('#nsName').value.trim(), city: $('#nsCity').value.trim(),
      })});
      toast(tr('Negozio aperto: ne sei il titolare.'));
      storeChanged();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/** Chi lavora per più negozi sceglie per quale: i tornei nuovi nascono lì. */
function storeSwitcher(stores, always = false) {
  if (stores.length < (always ? 1 : 2)) return '';
  return `<div class="panel" style="margin-bottom:16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <span>${esc(tr('Stai lavorando per'))}</span>
    <select id="storePick">
      ${always && !stores.some((s) => s.current) ? `<option value="">${esc(tr('— nessun negozio —'))}</option>` : ''}
      ${stores.map((s) => `<option value="${esc(s.slug)}"${s.current ? ' selected' : ''}>${esc(s.name)} · ${esc(storeRoleLabel(s.role))}</option>`).join('')}
    </select>
  </div>`;
}

function bindStoreSwitcher() {
  $('#storePick')?.addEventListener('change', async (e) => {
    if (!e.target.value) return;
    try {
      await apiFetch(`/organizations/${encodeURIComponent(e.target.value)}/use`, { method: 'POST' });
      storeChanged();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

function staffPanel(org, members) {
  const owner = org.my_role === 'owner';
  const rows = members.map((m) => {
    const me = String(m.user_id) === String(session.sub);
    const role = owner
      ? `<select data-member-role="${m.user_id}" aria-label="${esc(tr('Ruolo'))}">${Object.keys(STORE_ROLES).map((r) =>
          `<option value="${r}"${r === m.role ? ' selected' : ''}>${esc(storeRoleLabel(r))}</option>`).join('')}</select>`
      : esc(storeRoleLabel(m.role));
    const action = me
      ? `<button class="mini-button" data-member-drop="${m.user_id}" data-self="1" type="button">${esc(tr('Esci dallo staff'))}</button>`
      : owner ? `<button class="mini-button danger-outline" data-member-drop="${m.user_id}" type="button">${esc(tr('Togli'))}</button>` : '';
    return `<tr>
      <td>${esc(m.display_name)}${me ? ` <span class="muted">(${esc(tr('tu'))})</span>` : ''}</td>
      <td class="muted full">${esc(m.email)}</td>
      <td>${role}</td>
      <td class="row-actions">${action}</td>
    </tr>`;
  }).join('');
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Staff del negozio'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Chi fa parte dello staff gestisce tutti i tornei del negozio; crearli, e decidere chi è nello staff, spetta al titolare. Per i judge di un solo torneo c'è la scheda Staff del torneo."))}</p>
    <table class="bo people"><thead><tr><th>${esc(tr('Nome'))}</th><th>Email</th><th>${esc(tr('Ruolo'))}</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table>
    ${owner ? `<form id="memberForm" class="bo-grid" style="margin-top:12px">
      <label class="span-2">Email<input id="mEmail" type="email" required placeholder="${esc(tr('email del suo account'))}" /></label>
      <label>${esc(tr('Ruolo'))}<select id="mRole">
        ${Object.keys(STORE_ROLES).map((r) => `<option value="${r}"${r === 'organizer' ? ' selected' : ''}>${esc(storeRoleLabel(r))}</option>`).join('')}
      </select></label>
      <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Aggiungi allo staff'))}</button>
      <p class="muted" style="grid-column:1/-1;margin:0;font-size:.82rem">${esc(tr('Deve avere già un account. Se era solo giocatore, gli si apre il back-office.'))}</p>
    </form>` : ''}
  </div>`;
}

/* ── Incassi online ──────────────────────────────────────
   Dove arrivano le quote pagate online: il conto Stripe del negozio (carta,
   con Stripe Connect) e, dove PayPal è acceso, la sua email PayPal. Li gestisce
   il titolare. Stripe risponde a lui dal suo pannello, non dal nostro. */
function paymentsPanel(org, pay) {
  if (org.my_role !== 'owner' || !pay) return '';
  if (pay.failed) return '<div class="panel" id="paymentsFailed"></div>';
  const [stateLabel, stateClass] = {
    none: [tr('Non collegato'), ''], pending: [tr('Da completare'), 'warn'], active: [tr('Attivo'), 'ok'],
  }[pay.stripe_status] || ['', ''];
  let stripeActions;
  if (!pay.stripe_available) {
    stripeActions = `<span class="muted">${esc(tr('Stripe non è configurato sul server.'))}</span>`;
  } else if (pay.stripe_status === 'none') {
    stripeActions = `<button class="primary" id="stripeConnect" type="button">${esc(tr('Collega Stripe'))}</button>`;
  } else {
    stripeActions = `${pay.stripe_status === 'pending' ? `<button class="primary" id="stripeConnect" type="button">${esc(tr('Completa la configurazione'))}</button>` : ''}
      <a class="secondary-link" href="https://dashboard.stripe.com/" target="_blank" rel="noopener">${esc(tr('Dashboard Stripe ↗'))}</a>
      <button class="secondary danger-outline" id="stripeDisconnect" type="button">${esc(tr('Scollega'))}</button>`;
  }
  const fee = pay.platform_fee_percent ? ` ${tr('Commissione della piattaforma: {n}%.', { n: pay.platform_fee_percent })}` : '';
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Incassi online'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Collega Stripe e le quote pagate con carta arrivano sul conto del negozio, meno le commissioni di Stripe. Senza, si paga solo al banco.') + fee)}</p>
    <div class="pay-rows">
      <div class="pay-row">
        <span class="pay-label">Stripe</span>
        ${pay.stripe_available
          ? `<span><span class="pill ${stateClass}">${esc(stateLabel)}</span></span><span class="pay-actions">${stripeActions}</span>`
          : `<span style="grid-column:2/-1">${stripeActions}</span>`}
      </div>
      ${pay.paypal_available ? `<form class="pay-row pay-row-form" id="paypalForm">
        <span class="pay-label">PayPal</span>
        <input id="paypalEmail" aria-label="${esc(tr('email del conto PayPal del negozio'))}" type="email" maxlength="254" placeholder="${esc(tr('email del conto PayPal del negozio'))}" value="${esc(pay.paypal_email || '')}" />
        <button class="secondary" type="submit">${esc(tr('Salva'))}</button>
      </form>` : ''}
    </div>
    <p class="muted" style="margin:10px 0 0;font-size:.82rem">${esc(tr('I rimborsi con carta partono da qui, dal conto Stripe del negozio.')
      + (pay.paypal_available ? ' ' + tr('Quelli PayPal li fai dal conto PayPal del negozio.') : ''))}</p>
  </div>`;
}

function bindPaymentsPanel(org) {
  const base = `/organizations/${encodeURIComponent(org.slug)}`;
  $('#stripeConnect')?.addEventListener('click', async () => {
    try {
      const { url } = await apiFetch(`${base}/stripe/connect`, { method: 'POST' });
      location.href = url;
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#stripeDisconnect')?.addEventListener('click', async () => {
    if (!confirm(tr('Scollegare Stripe? Nei tornei del negozio si pagherà solo al banco.'))) return;
    try {
      await apiFetch(`${base}/stripe`, { method: 'DELETE' });
      toast(tr('Stripe scollegato.'));
      _myStore = null;
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#paypalForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`${base}/paypal`, { method: 'PUT', body: JSON.stringify({ paypal_email: $('#paypalEmail').value.trim() }) });
      toast(tr('Salvato.'));
    } catch (err) { toast('Errore: ' + err.message); }
  });
  // Di ritorno da Stripe: si chiede subito se l'account può incassare.
  const back = new URLSearchParams(location.search).get('stripe');
  if (back) {
    history.replaceState(null, '', location.pathname);
    apiFetch(`${base}/stripe/refresh`, { method: 'POST' })
      .then((pay) => {
        toast(pay.stripe_status === 'active' ? tr('Stripe collegato: i pagamenti con carta arrivano al negozio.')
          : tr('Stripe non ha ancora finito le verifiche: riprova tra poco.'));
        _myStore = null;
        renderNegozio();
      })
      .catch((err) => toast('Errore: ' + err.message));
  }
}

/* ── I tornei fuori da qui ───────────────────────────────
   Il calendario da collegare e il riquadro per il sito del negozio: due indirizzi
   pubblici (routers/store_calendar.py), da copiare. */
export function sharePanel(org) {
  const base = `${location.origin}/api/organizations/${encodeURIComponent(org.slug)}`;
  const widget = `${base}/widget.html`;
  const code = `<iframe src="${widget}" title="${esc(tr('Tornei di {nome}', { nome: org.name }))}" width="100%" height="480" style="border:0" loading="lazy"></iframe>`;
  const block = (title, help, text, more = '') => `<h4>${esc(title)}</h4>
    <p class="muted" style="margin:0;font-size:.85rem">${esc(help)}</p>
    <pre class="code-block" style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(text)}</pre>
    <div class="row-actions" style="justify-content:flex-start;margin-top:8px">
      <button class="secondary" type="button" data-copy="${esc(text)}">${esc(tr('Copia'))}</button>${more}</div>`;
  return `<div class="panel" id="sharePanel" style="margin-top:16px">
    <h3>${esc(tr('I tornei sul tuo sito e nel calendario'))}</h3>
    ${block(tr('Calendario del negozio'), tr("Chi lo collega a Google Calendar o al telefono vede i tornei pubblicati, e quelli nuovi compaiono da soli. In Google Calendar: Altri calendari, Da URL."), `${base}/calendar.ics`)}
    ${block(tr('Riquadro per il tuo sito'), tr('I prossimi dieci tornei, sempre aggiornati. Incolla questo codice nella pagina del tuo sito.'), code,
      `<a class="secondary-link" href="${esc(widget)}" target="_blank" rel="noopener">${esc(tr('Guarda come viene'))}</a>`)}
  </div>`;
}

function copyButtons(panel) {
  panel.addEventListener('click', async (e) => {
    const text = e.target.closest('[data-copy]')?.dataset.copy;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      toast(tr('Copiato.'));
    } catch { toast(tr('Copia non riuscita: seleziona il testo e copialo a mano.')); }
  });
}

/* ── Da dove arrivano ────────────────────────────────────
   Un link diverso per ogni canale, e quante visite e iscrizioni porta (services/store_channels.py). */
export function channelsPanel(org, rows, tournaments) {
  const pages = [[`${location.origin}/store.html?s=${encodeURIComponent(org.slug)}`, tr('La pagina del negozio')],
    ...tournaments.map((t) => [`${location.origin}/event.html?id=${encodeURIComponent(tournamentRef(t))}`, `${t.name} · ${dayText(t.starts_on)}`, tournamentRef(t)])];
  return `<div class="panel" id="channelsPanel" style="margin-top:16px">
    <h3>${esc(tr('Da dove arrivano i giocatori'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Metti un link diverso su ogni canale: qui vedi quante visite e quante iscrizioni porta ognuno. Sono solo numeri, non si vede chi.'))}</p>
    <div class="bo-grid">
      <label>${esc(tr('Il link porta a'))}<select id="chPage">${pages.map(([link, label, ref = '']) => `<option value="${esc(link)}" data-ref="${esc(ref)}">${esc(label)}</option>`).join('')}</select></label>
      <label>${esc(tr('Dove lo metti'))}<select id="chChannel">${CHANNELS.map((c) => `<option value="${c}">${esc(channelLabel(c))}</option>`).join('')}</select></label>
    </div>
    <pre class="code-block" id="chLink" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>
    <div class="row-actions" style="justify-content:flex-start;margin-top:8px">
      <button class="secondary" id="chCopy" type="button">${esc(tr('Copia'))}</button>
      <a class="secondary-link" id="chQr" target="_blank" rel="noopener">${esc(tr('QR da stampare'))}</a></div>
    <h4>${esc(tr('Negli ultimi 30 giorni'))}</h4>
    ${rows.length ? `<table class="bo slim"><thead><tr><th>${esc(tr('Canale'))}</th><th>${esc(tr('Visite'))}</th><th>${esc(tr('Iscrizioni'))}</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><td class="full">${esc(channelLabel(r.channel))}</td><td data-label="${esc(tr('Visite'))}">${r.visits}</td><td data-label="${esc(tr('Iscrizioni'))}">${r.signups}</td></tr>`).join('')}</tbody></table>`
      : `<p class="muted">${esc(tr('Ancora nessuna visita da questi link.'))}</p>`}
  </div>`;
}

export function bindChannelsPanel() {
  const panel = $('#channelsPanel');
  if (!panel) return;
  const draw = () => {
    const channel = $('#chChannel').value;
    const ref = $('#chPage').selectedOptions[0].dataset.ref;
    const link = withChannel($('#chPage').value, channel);
    $('#chLink').textContent = link;
    $('#chCopy').dataset.copy = link;
    $('#chQr').hidden = !ref;   // il foglio QR è dell'iscrizione a un torneo
    $('#chQr').href = withChannel(`qr.html?t=${encodeURIComponent(ref)}`, channel);
  };
  panel.addEventListener('change', draw);
  copyButtons(panel);
  draw();
}

/* ── Discord ─────────────────────────────────────────────
   Il canale dove arrivano i tornei nuovi e i turni (services/discord.py). Lo collega il
   titolare; l'indirizzo è un segreto e dal server non torna più indietro. */
export function discordPanel(org) {
  if (org.my_role !== 'owner') return '';
  const [label, look] = {
    on: [tr('Collegato'), 'ok'], gone: [tr('Da ricollegare'), 'warn'],
  }[org.discord] || [tr('Non collegato'), ''];
  return `<div class="panel" id="discordPanel" style="margin-top:16px">
    <h3>${esc(tr('Avvisi su Discord'))} <span class="pill ${look}">${esc(label)}</span></h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Nel canale del negozio arrivano da soli i turni, appena escono, e i tornei nuovi, circa mezz\'ora dopo l\'ultimo pubblicato. I nomi di chi gioca non ci vanno.'))}</p>
    ${org.discord === 'gone' ? `<p role="alert">${esc(tr('Su Discord il canale collegato non c\'è più: incolla un indirizzo nuovo.'))}</p>` : ''}
    ${org.discord === 'on' ? `<button class="secondary danger-outline" id="discordDisconnect" type="button">${esc(tr('Scollega'))}</button>`
      : `<form id="discordForm">
      <label>${esc(tr('Indirizzo del webhook'))}<input id="discordUrl" type="url" required maxlength="300" autocomplete="off" placeholder="https://discord.com/api/webhooks/…" /></label>
      <p class="muted" style="font-size:.85rem">${esc(tr('In Discord: Modifica canale, Integrazioni, Webhook, Nuovo webhook, Copia URL webhook. Non darlo a nessuno: chi ce l\'ha può scrivere nel canale.'))}</p>
      <button class="primary" type="submit">${esc(tr('Collega'))}</button>
    </form>`}
  </div>`;
}

function bindDiscordPanel(org) {
  const change = async (button, options, done) => {
    busy(button, true);
    try {
      await apiFetch(`/organizations/${encodeURIComponent(org.slug)}/discord`, options);
      toast(done);
      _myStore = null;
      renderNegozio();
    } catch (err) {
      busy(button, false);
      toast('Errore: ' + err.message);
    }
  };
  $('#discordForm')?.addEventListener('submit', (e) => {
    e.preventDefault();
    change(e.target.querySelector('button'), { method: 'PUT', body: JSON.stringify({ webhook_url: $('#discordUrl').value.trim() }) },
      tr('Canale collegato: guarda su Discord, è arrivato un messaggio.'));
  });
  $('#discordDisconnect')?.addEventListener('click', (e) => {
    if (confirm(tr('Scollegare il canale Discord? I tornei nuovi e i turni non ci arrivano più.'))) {
      change(e.currentTarget, { method: 'DELETE' }, tr('Canale scollegato.'));
    }
  });
}

/* ── API pubblica ────────────────────────────────────────
   Le chiavi con cui il sito del negozio, un bot o un overlay di streaming leggono
   i suoi tournaments. Le gestisce il titolare; una chiave si vede solo appena creata. */
function apiPanel(org, keys) {
  if (org.my_role !== 'owner') return '';
  const when = (iso) => new Date(iso).toLocaleString('it-IT', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  const rows = keys.map((k) => `<tr>
      <td><strong>${esc(k.name)}</strong></td>
      <td><span class="handle">${esc(k.prefix)}…</span></td>
      <td class="muted full" data-label="${esc(tr('Creata'))}">${esc(when(k.created_at))}${k.created_by ? ` · ${esc(k.created_by)}` : ''}</td>
      <td class="muted" data-label="${esc(tr('Ultimo uso'))}">${k.last_used_at ? esc(when(k.last_used_at)) : esc(tr('mai'))}</td>
      <td class="row-actions"><button class="mini-button danger-outline" data-revoke-key="${k.id}" type="button">${esc(tr('Revoca'))}</button></td>
    </tr>`).join('') || `<tr><td colspan="5" class="muted">${esc(tr('Nessuna chiave.'))}</td></tr>`;
  const base = `${location.origin}/api/v1`;
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('API per il sito del negozio'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Con una chiave il tuo sito, un bot o un overlay di streaming leggono tornei, iscritti, abbinamenti e classifiche del negozio. Sola lettura, senza email né dati di pagamento.'))}</p>
    <div class="table-scroll"><table class="bo people"><thead><tr><th>${esc(tr('Nome'))}</th><th>${esc(tr('Chiave'))}</th>
      <th>${esc(tr('Creata'))}</th><th>${esc(tr('Ultimo uso'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <form id="apiKeyForm" class="toolbar" style="margin-top:12px">
      <input id="apiKeyName" aria-label="${esc(tr('A cosa serve, es. Sito del negozio'))}" required maxlength="80" placeholder="${esc(tr('A cosa serve, es. Sito del negozio'))}" style="width:280px" />
      <button class="primary" type="submit">${esc(tr('Crea chiave'))}</button>
    </form>
    <div id="apiKeyNew"></div>
    <details class="bo-more" style="margin-top:12px"><summary>${esc(tr('Come si usa'))}</summary>
      <pre class="code-block">curl -H "X-API-Key: m2f_…" ${esc(base)}/tournaments
${esc(base)}/tournaments/{id}
${esc(base)}/tournaments/{id}/players
${esc(base)}/tournaments/{id}/pairings?round=2
${esc(base)}/tournaments/{id}/standings</pre>
    </details>
  </div>`;
}

function bindApiPanel(org) {
  const base = `/organizations/${encodeURIComponent(org.slug)}/api-keys`;
  $('#apiKeyForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const created = await apiFetch(base, { method: 'POST', body: JSON.stringify({ name: $('#apiKeyName').value.trim() }) });
      await renderNegozio();
      $('#apiKeyNew').innerHTML = `<div class="bo-warning warn" style="margin-top:12px">
        <span class="bo-warning-icon" aria-hidden="true">🔑</span>
        <span class="bo-warning-text">${esc(tr('Copiala adesso: poi non la vedrai più.'))} <span class="handle">${esc(created.key)}</span></span>
        <button class="mini-button" id="apiKeyCopy" type="button">${esc(tr('Copia'))}</button></div>`;
      $('#apiKeyCopy').addEventListener('click', () => navigator.clipboard.writeText(created.key).then(() => toast(tr('Chiave copiata'))));
      $('#apiKeyNew').scrollIntoView({ block: 'nearest' });
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#panel').querySelectorAll('[data-revoke-key]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Revocare la chiave? Chi la usa smette subito di leggere i dati.'))) return;
    try {
      await apiFetch(`${base}/${b.dataset.revokeKey}`, { method: 'DELETE' });
      toast(tr('Chiave revocata.'));
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

function bindStaffPanel(org, members) {
  const base = `/organizations/${encodeURIComponent(org.slug)}/members`;
  $('#memberForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(base, { method: 'POST', body: JSON.stringify({
        email: $('#mEmail').value.trim(), role: $('#mRole').value,
      })});
      toast(tr('Aggiunto allo staff.'));
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#panel').querySelectorAll('[data-member-role]').forEach((sel) => sel.addEventListener('change', async () => {
    try {
      await apiFetch(`${base}/${sel.dataset.memberRole}`, { method: 'PATCH', body: JSON.stringify({ role: sel.value }) });
      toast(tr('Ruolo aggiornato.'));
      if (String(sel.dataset.memberRole) === String(session.sub)) _myStore = null;
    } catch (err) {
      toast('Errore: ' + err.message);
    }
    renderNegozio();
  }));
  $('#panel').querySelectorAll('[data-member-drop]').forEach((b) => b.addEventListener('click', async () => {
    const self = b.dataset.self === '1';
    const member = members.find((m) => String(m.user_id) === b.dataset.memberDrop);
    const question = self
      ? tr('Uscire dallo staff di {negozio}? Non gestirai più i suoi tornei. Se non lavori per altri negozi l\'account torna giocatore e devi rientrare.', { negozio: org.name })
      : tr('Togliere {nome} dallo staff? I tornei che ha creato restano al negozio. Se non lavora per altri negozi torna giocatore.', { nome: member?.display_name || '' });
    if (!confirm(question)) return;
    try {
      await apiFetch(`${base}/${b.dataset.memberDrop}`, { method: 'DELETE' });
      if (self) { storeChanged(); return; }
      toast(tr('Tolto dallo staff.'));
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

function locationsPanel(locations) {
  const rows = locations.map((loc) => `
    <tr>
      <td><strong>${esc(loc.name)}</strong>${loc.notes ? `<div class="muted" style="font-size:.82rem">${esc(loc.notes)}</div>` : ''}</td>
      <td class="muted ${loc.address || loc.city ? 'full' : 'blank'}">${esc([loc.address, loc.city].filter(Boolean).join(', ') || '—')}</td>
      <td data-label="${esc(tr('Coordinate'))}">${loc.latitude != null ? esc(tr('Sì')) : `<span class="muted">${esc(tr('No: non esce nella ricerca per distanza'))}</span>`}</td>
      <td class="row-actions">
        <button class="mini-button" data-edit-loc="${loc.id}" type="button">${esc(tr('Modifica'))}</button>
        <button class="mini-button danger-outline" data-drop-loc="${loc.id}" type="button">${esc(tr('Elimina'))}</button>
      </td>
    </tr>`).join('')
    || `<tr><td colspan="4" class="muted">${esc(tr("Nessuna sede: i tornei usano l'indirizzo del negozio o il luogo scritto a mano."))}</td></tr>`;
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Sedi'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Dove si gioca: un secondo punto vendita, una sala per gli eventi grandi. Ogni torneo sceglie la sua sede e ne prende indirizzo e posizione sulla mappa.'))}</p>
    <table class="bo people"><thead><tr><th>${esc(tr('Sede'))}</th><th>${esc(tr('Indirizzo'))}</th><th>${esc(tr('Coordinate'))}</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table>
    <form id="locForm" class="bo-grid" style="margin-top:12px">
      <input type="hidden" id="lId" />
      <label class="span-2">${esc(tr('Nome'))}<input id="lName" required minlength="2" maxlength="120" placeholder="${esc(tr('Sala eventi'))}" /></label>
      <label class="span-2">${esc(tr('Città'))}<input id="lCity" maxlength="120" /></label>
      <label style="grid-column:1/-1">${esc(tr('Indirizzo'))}<input id="lAddr" maxlength="240" /></label>
      <label class="span-2">${esc(tr('Latitudine'))}<input id="lLat" type="number" step="0.0001" /></label>
      <label class="span-2">${esc(tr('Longitudine'))}<input id="lLng" type="number" step="0.0001" /></label>
      <label style="grid-column:1/-1">${esc(tr('Note per chi arriva'))}<input id="lNotes" placeholder="${esc(tr('Piano, parcheggio, accessibilità'))}" /></label>
      <div style="grid-column:1/-1;display:flex;gap:8px;flex-wrap:wrap">
        <button class="secondary" id="lGeocode" type="button">${esc(tr('Trova coordinate dall\'indirizzo'))}</button>
        <button class="primary" id="lSave" type="submit">${esc(tr('Aggiungi sede'))}</button>
        <button class="secondary" id="lCancel" type="button" style="display:none">${esc(tr('Annulla'))}</button>
      </div>
    </form>
  </div>`;
}

function bindLocationsPanel(org, locations) {
  const base = `/organizations/${encodeURIComponent(org.slug)}/locations`;
  const num = (id) => ($(id).value === '' ? null : +$(id).value);
  const fill = (loc) => {
    $('#lId').value = loc?.id ?? '';
    $('#lName').value = loc?.name ?? '';
    $('#lCity').value = loc?.city ?? '';
    cityInput($('#lCity'));
    $('#lAddr').value = loc?.address ?? '';
    $('#lLat').value = loc?.latitude ?? '';
    $('#lLng').value = loc?.longitude ?? '';
    $('#lNotes').value = loc?.notes ?? '';
    $('#lSave').textContent = loc ? tr('Salva sede') : tr('Aggiungi sede');
    $('#lCancel').style.display = loc ? '' : 'none';
  };
  $('#panel').querySelectorAll('[data-edit-loc]').forEach((b) => b.addEventListener('click', () => {
    fill(locations.find((loc) => String(loc.id) === b.dataset.editLoc));
    $('#lName').focus();
  }));
  $('#panel').querySelectorAll('[data-drop-loc]').forEach((b) => b.addEventListener('click', async () => {
    const loc = locations.find((l) => String(l.id) === b.dataset.dropLoc);
    if (!confirm(tr('Eliminare la sede "{nome}"? I tornei che la usavano tengono scritto dove si sono giocati.', { nome: loc.name }))) return;
    try {
      await apiFetch(`${base}/${loc.id}`, { method: 'DELETE' });
      toast(tr('Sede eliminata.'));
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
  $('#lCancel').addEventListener('click', () => fill(null));
  $('#lGeocode').addEventListener('click', async () => {
    const q = [$('#lAddr').value, $('#lCity').value].filter(Boolean).join(', ');
    if (!q) { toast('Inserisci prima indirizzo o città.'); return; }
    try {
      const hit = await geocode(q);
      if (!hit) { toast('Indirizzo non trovato.'); return; }
      $('#lLat').value = hit.lat;
      $('#lLng').value = hit.lng;
    } catch { toast('Geocoding non disponibile: inserisci le coordinate a mano.'); }
  });
  $('#locForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const id = $('#lId').value;
    const body = {
      name: $('#lName').value.trim(), city: $('#lCity').value.trim(),
      address: $('#lAddr').value.trim(), notes: $('#lNotes').value.trim(),
      latitude: num('#lLat'), longitude: num('#lLng'),
    };
    try {
      await apiFetch(id ? `${base}/${id}` : base, { method: id ? 'PUT' : 'POST', body: JSON.stringify(body) });
      toast(id ? tr('Sede salvata.') : tr('Sede aggiunta.'));
      renderNegozio();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}
