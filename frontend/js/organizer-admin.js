/**
 * organizer-admin.js — I pannelli che nella sezione Negozio vede solo l'admin.
 *
 * Importare dal Locator di Wizards, le visite al sito, chi può organizzare, i
 * profili dei minori e gli account da eliminare. Per tutti gli altri ognuno è una stringa vuota.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { $, apiFetch, fmtDate, session } from './organizer-common.js';

export function adminPanels() {
  return [locatorPanel(), analyticsPanel(), organizersPanel(), profilesPanel(), deletePanel()].join('\n  ');
}

export function bindAdminPanels() {
  bindLocatorPanel();
  bindAnalyticsPanel();
  bindOrganizersPanel();
  bindProfilesPanel();
  bindDeletePanel();
}

/* ── Wizards Event Locator (solo admin) ──────────────────
   Importa i tornei di Magic di una zona come tornei "vetrina": si trovano qui,
   ci si iscrive presso il negozio. Spenta sul server finché non si imposta
   WIZARDS_LOCATOR_ENABLED (vedi backend/app/services/wizards_locator.py). */
function locatorPanel() {
  if (session.role !== 'admin') return '';
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Tornei dal Wizards Event Locator'))}</h3>
    <p class="muted" id="locatorState" style="margin-top:0;font-size:.85rem">${esc(tr('Caricamento…'))}</p>
    <form id="locatorForm" class="bo-grid">
      <label class="span-2">${esc(tr('Città'))}<input id="locCity" required minlength="2" maxlength="80" placeholder="Milano" /></label>
      <label>${esc(tr('Raggio (km)'))}<input id="locDistance" type="number" min="5" max="200" value="50" /></label>
      <label title="${esc(tr('100 eventi per pagina'))}">${esc(tr('Pagine'))}<input id="locPages" type="number" min="1" max="10" value="3" /></label>
      <button class="primary" id="locSubmit" type="submit" style="grid-column:1/-1">${esc(tr('Importa i tornei'))}</button>
    </form>
    <p class="muted" id="locatorResult" style="margin:10px 0 0;font-size:.85rem" hidden></p>
  </div>`;
}

function bindLocatorPanel() {
  const form = $('#locatorForm');
  if (!form) return;
  const showStatus = (st) => {
    $('#locatorState').textContent = st.enabled
      ? tr('Importati finora: {tornei} tornei di {negozi} negozi. Chi li apre trova il link per iscriversi presso il negozio.', { tornei: st.imported_tournaments, negozi: st.imported_stores })
      : tr("Spenta sul server: si accende con WIZARDS_LOCATOR_ENABLED=true. Le condizioni d'uso di Wizards vietano la raccolta automatica dei dati: prima di accenderla chiedi il permesso a Wizards (WPN).");
    $('#locSubmit').disabled = !st.enabled;
  };
  const loadStatus = () => apiFetch('/admin/wizards-locator').then(showStatus)
    .catch((err) => showFailure($('#locatorState'), err, loadStatus));
  loadStatus();
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const button = $('#locSubmit');
    button.disabled = true;
    button.textContent = tr('Importazione in corso…');
    try {
      const r = await apiFetch('/admin/wizards-locator/import', { method: 'POST', body: JSON.stringify({
        city: $('#locCity').value.trim(),
        distance_km: Number($('#locDistance').value) || 50,
        max_pages: Number($('#locPages').value) || 3,
      }) });
      const result = $('#locatorResult');
      result.hidden = false;
      result.textContent = tr('{letti} eventi letti: {nuovi} nuovi, {aggiornati} aggiornati, {annullati} annullati, {saltati} saltati. Negozi nuovi: {negozi}.', {
        letti: r.fetched, nuovi: r.created, aggiornati: r.updated, annullati: r.cancelled, saltati: r.skipped, negozi: r.stores_created,
      });
      showStatus(await apiFetch('/admin/wizards-locator'));
    } catch (err) {
      toast('Errore: ' + err.message);
    } finally {
      button.disabled = false;
      button.textContent = tr('Importa i tornei');
    }
  });
}

/* ── Account organizzatore (solo admin) ──────────────────
   Dalla registrazione non si sceglie più: chi organizza scrive una segnalazione
   al sito, e l'admin abilita il suo account da qui. */
function organizersPanel() {
  if (session.role !== 'admin') return '';
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Account organizzatore'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi organizza lo sceglie alla registrazione. Da qui abiliti chi si era registrato come giocatore.'))}</p>
    <form id="organizerAdminForm" class="bo-grid">
      <label class="span-2">${esc(tr("Email dell'account"))}<input id="oaEmail" type="email" required /></label>
      <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Abilita a organizzare'))}</button>
    </form>
    <p class="muted" id="oaResult" role="status" style="margin:10px 0 0;font-size:.85rem" hidden></p>
    <div id="oaList" style="margin-top:14px"></div>
  </div>`;
}

/* Chi può organizzare adesso. Prima del 02/12/2026 il ruolo si sceglieva alla
   registrazione: da qui chi è un giocatore torna giocatore. */
async function renderOrganizers() {
  const host = $('#oaList');
  if (!host) return;
  let people;
  try { people = await apiFetch('/admin/organizers'); } catch (err) {
    showFailure(host, err, renderOrganizers);
    return;
  }
  if (!people.length) {
    host.innerHTML = `<p class="muted" style="margin:0">${esc(tr('Nessun account può organizzare, oltre agli admin.'))}</p>`;
    return;
  }
  host.innerHTML = `<div class="table-scroll"><table class="bo people"><thead><tr><th>${esc(tr('Nome'))}</th><th>Email</th>
      <th>${esc(tr('Tornei creati'))}</th><th>${esc(tr('Ancora aperti'))}</th><th></th></tr></thead>
    <tbody>${people.map((p) => `<tr>
      <td>${esc(p.display_name)}</td>
      <td class="muted full">${esc(p.email)}</td>
      <td data-label="${esc(tr('Tornei creati'))}">${p.tournaments}</td>
      <td data-label="${esc(tr('Ancora aperti'))}">${p.open_tournaments}</td>
      <td class="row-actions"><button class="mini-button danger-outline" data-organizer-drop="${p.id}" type="button">${esc(tr('Rendi giocatore'))}</button></td>
    </tr>`).join('')}</tbody></table></div>`;
  host.querySelectorAll('[data-organizer-drop]').forEach((b) => b.addEventListener('click', async () => {
    const person = people.find((p) => String(p.id) === b.dataset.organizerDrop);
    if (!confirm(tr('{nome} non potrà più organizzare e dovrà accedere di nuovo. I tornei già creati restano. Continuare?', { nome: person.display_name }))) return;
    try {
      await apiFetch(`/admin/organizers/${person.id}`, { method: 'DELETE' });
      toast(tr('{nome} ora è un giocatore.', { nome: person.display_name }));
    } catch (err) { toast('Errore: ' + err.message); }
    renderOrganizers();
  }));
}

function bindOrganizersPanel() {
  renderOrganizers();
  $('#organizerAdminForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const result = $('#oaResult');
    try {
      const user = await apiFetch('/admin/organizers', {
        method: 'POST', body: JSON.stringify({ email: $('#oaEmail').value.trim() }),
      });
      result.textContent = tr("{nome} ora può organizzare. Gliel'abbiamo scritto per email.", { nome: user.display_name });
      $('#oaEmail').value = '';
      renderOrganizers();
    } catch (err) {
      result.textContent = err.message;
    }
    result.hidden = false;
  });
}

/* ── Profili dei minori (solo admin) ─────────────────────
   Non si creano più dal proprio profilo: il genitore apre una segnalazione al
   sito e il profilo nasce qui, così qualcuno guarda chi chiede cosa prima che
   esista un account per un minore. */
function profilesPanel() {
  if (session.role !== 'admin') return '';
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Profili dei minori'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Su richiesta del genitore, che arriva come segnalazione al sito.'))}</p>
    <form id="profileAdminForm" class="bo-grid">
      <label class="span-2">${esc(tr('Email del genitore'))}<input id="paEmail" type="email" required /></label>
      <label class="span-2">${esc(tr('Nome e cognome del ragazzo'))}<input id="paName" required minlength="2" maxlength="160" /></label>
      <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Crea il profilo'))}</button>
    </form>
    <p class="muted" id="paResult" style="margin:10px 0 0;font-size:.85rem" hidden></p>
  </div>`;
}

function bindProfilesPanel() {
  $('#profileAdminForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const esito = $('#paResult');
    try {
      const creato = await apiFetch('/admin/profiles', {
        method: 'POST',
        body: JSON.stringify({ guardian_email: $('#paEmail').value.trim(), display_name: $('#paName').value.trim() }),
      });
      esito.hidden = false;
      esito.textContent = tr('Creato: {nome}. Ora il genitore lo vede fra i suoi profili.', { nome: creato.display_name });
      $('#paName').value = '';
    } catch (err) {
      esito.hidden = false;
      esito.textContent = err.message;
    }
  });
}

/* ── Eliminare un account (solo admin) ───────────────────
   Chi non riesce più ad accedere lo chiede per email (elimina-account.html): da
   qui succede quello che succederebbe se lo facesse da sé. */
function deletePanel() {
  if (session.role !== 'admin') return '';
  return `<div class="panel" style="margin-top:16px">
    <h3>${esc(tr('Eliminare un account'))}</h3>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Per chi non riesce più ad accedere e lo chiede dall'indirizzo email dell'account."))}</p>
    <form id="accountDeleteForm" class="bo-grid">
      <label class="span-2">${esc(tr("Email dell'account"))}<input id="adEmail" type="email" required /></label>
      <button class="secondary danger-outline" type="submit" style="grid-column:1/-1">${esc(tr('Elimina account'))}</button>
    </form>
    <p class="muted" id="adResult" role="status" style="margin:10px 0 0;font-size:.85rem" hidden></p>
  </div>`;
}

function bindDeletePanel() {
  $('#accountDeleteForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = $('#adEmail').value.trim();
    if (!confirm(tr("Eliminare per sempre l'account {email}, con i profili dei figli? Lascia i tornei in calendario, e se era da solo nel suo negozio il negozio chiude. Non si può annullare.", { email }))) return;
    const result = $('#adResult');
    const button = e.target.querySelector('button');
    button.disabled = true;
    try {
      await apiFetch('/admin/accounts/delete', { method: 'POST', body: JSON.stringify({ email }) });
      result.textContent = tr('Account eliminato. Rispondi alla persona per dirglielo.');
      $('#adEmail').value = '';
      renderOrganizers();
    } catch (err) {
      result.textContent = err.message;
    }
    button.disabled = false;
    result.hidden = false;
  });
}

/* ── Visite al sito (solo admin) ─────────────────────────
   Statistiche anonime senza cookie (backend/app/routers/site.py): pagine viste,
   visite (gli ingressi nel sito), da dove arrivano e su che schermi. */
function analyticsPanel() {
  if (session.role !== 'admin') return '';
  return `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Visite al sito'))}</h3>
      <div class="row-actions"><select id="anDays" aria-label="${esc(tr('Periodo'))}">
        <option value="7">${esc(tr('Ultimi 7 giorni'))}</option>
        <option value="30" selected>${esc(tr('Ultimi 30 giorni'))}</option>
        <option value="90">${esc(tr('Ultimi 90 giorni'))}</option>
      </select></div>
    </div>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Statistiche anonime, senza cookie: pagine viste e visite, cioè gli ingressi nel sito.'))}</p>
    <div id="anBody"><p class="empty">${esc(tr('Caricamento…'))}</p></div>
  </div>`;
}

function bindAnalyticsPanel() {
  const select = $('#anDays');
  if (!select) return;
  const list = (rows, label = (x) => x) => (rows.length
    ? `<ol class="an-list">${rows.map((r) => `<li><span>${esc(label(r.label))}</span><strong>${r.count}</strong></li>`).join('')}</ol>`
    : `<p class="muted" style="margin:0">${esc(tr('Ancora niente.'))}</p>`);
  const screens = { mobile: tr('Telefono'), tablet: tr('Tablet'), desktop: tr('Computer') };
  const load = async () => {
    try {
      const a = await apiFetch(`/admin/analytics?days=${select.value}`);
      if (!select.isConnected) return;
      const max = Math.max(1, ...a.days.map((d) => d.views));
      const bars = a.days.map((d) => `<div class="an-bar" title="${esc(fmtDate(d.day))}: ${d.views}" style="--h:${Math.round((d.views / max) * 100)}%"></div>`).join('');
      $('#anBody').innerHTML = `
        <div class="an-totals">
          <div><strong>${a.total_visitors}</strong><span>${esc(tr('persone'))}</span></div>
          <div><strong>${a.total_entries}</strong><span>${esc(tr('visite'))}</span></div>
          <div><strong>${a.total_views}</strong><span>${esc(tr('pagine viste'))}</span></div>
        </div>
        <div class="an-chart" role="img" aria-label="${esc(tr('Pagine viste per giorno'))}">${bars}</div>
        <div class="an-cols">
          <div><h4>${esc(tr('Pagine'))}</h4>${list(a.pages)}</div>
          <div><h4>${esc(tr('Da dove arrivano'))}</h4>${list(a.referrers, (x) => x || tr('Diretto'))}</div>
          <div><h4>${esc(tr('Schermi'))}</h4>${list(a.devices, (x) => screens[x] || x)}</div>
        </div>`;
    } catch (err) {
      if (select.isConnected) showFailure($('#anBody'), err, load);
    }
  };
  select.addEventListener('change', load);
  load();
}
