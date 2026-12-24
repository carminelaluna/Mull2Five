/**
 * organizer-manifestations.js — La sezione Manifestazioni.
 *
 * Il contenitore di piu tornei che si svolgono insieme: un weekend con main event
 * e side event. Si chiama cosi in interfaccia perche "Eventi", qui in back-office,
 * sono gia i singoli tornei; nel modello resta `Event`.
 *
 * Il motivo per cui esiste: lo staff si nomina una volta sola e vale su tutte
 * le tappe.
 */
import { stagesText, toast } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import {
  $, apiFetch, fmtDate, loadTournaments, render, startDraw, statusLabel, tournaments, warnChip, warningText,
} from './organizer-common.js';
import { today } from './when.js';

const STAFF_LABEL = { head_judge: 'capojudge', scorekeeper: 'scorekeeper', judge: 'judge' };

let _events = [];
let _editEvent = false;     // aprendo la manifestazione, portare subito al modulo di modifica
let _openEventId = null;

/** Cambiando sezione si torna all'elenco, come per i circuiti. */
export function leaveManifestazioni() { _openEventId = null; }

export async function renderManifestazioni() {
  if (_openEventId) return renderManifestazione(_openEventId);
  const onScreen = startDraw('manifestazioni');
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  try { _events = await apiFetch('/events/mine') || []; }
  catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderManifestazioni);
    return;
  }
  if (!onScreen()) return;

  const card = (e) => `
    <article class="bo-event" data-open-event="${e.id}">
      <div class="bo-event-main">
        <div class="tile-meta">
          <span class="pill ${e.is_public ? 'ok' : 'warn'}">${esc(e.is_public ? tr('pubblica') : tr('privata'))}</span>
          ${warnChip(e.warnings)}
        </div>
        <div class="bo-event-name">${esc(e.name)}</div>
        <div class="tile-meta">
          <span>${fmtDate(e.starts_on)}${e.ends_on ? ' → ' + fmtDate(e.ends_on) : ''}</span>
          ${e.venue ? `<span>${esc(e.venue)}</span>` : ''}
          <span>${esc(stagesText(e.tournament_count))}</span>
        </div>
      </div>
      <div class="bo-event-actions row-actions">
        <button class="mini-button" data-edit-event="${e.id}" type="button">${esc(tr('Modifica'))}</button>
      </div>
    </article>`;

  $('#panel').innerHTML = `
    <div class="bo-head">
      <h2>${esc(tr('Manifestazioni'))}</h2>
      <button class="primary" id="evNew" type="button">${esc(tr('+ Nuova manifestazione'))}</button>
    </div>
    <p class="muted" style="margin:-8px 0 16px;max-width:64ch">
      ${esc(tr('Raggruppa più tornei che si svolgono insieme. Chi nomini capojudge qui lo è su tutte le tappe, senza rinominarlo torneo per torneo.'))}
    </p>
    ${_events.length
      ? `<div class="bo-event-list">${_events.map(card).join('')}</div>`
      : '<p class="empty">Nessuna manifestazione. Creane una per raggruppare i tornei di un weekend.</p>'}`;

  $('#evNew').addEventListener('click', openManifestazioneDialog);
  $('#panel').querySelectorAll('[data-open-event]').forEach((c) =>
    c.addEventListener('click', (e) => {
      _editEvent = Boolean(e.target.closest('[data-edit-event]'));
      _openEventId = c.dataset.openEvent;
      render();
    }));
}

function openManifestazioneDialog() {
  const dlg = $('#boDialog');
  const oggi = today();
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Manifestazione</span><h2>${esc(tr('Nuova manifestazione'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label style="grid-column:1/-1">Nome<input id="evName" required maxlength="180" placeholder="Weekend di primavera" /></label>
        <label>Dal<input id="evFrom" type="date" required value="${oggi}" /></label>
        <label>Al<input id="evTo" type="date" /></label>
        <label>Luogo<input id="evVenue" maxlength="180" /></label>
        <label>${esc(tr('Città'))}<input id="evCity" maxlength="120" placeholder="Milano" /></label>
        <label style="grid-column:1/-1">Descrizione<textarea id="evDesc" style="min-height:70px"></textarea></label>
        <label class="bo-check"><input id="evPub" type="checkbox" checked /> Pagina pubblica</label>
      </div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="evSave" type="button">${esc(tr('Crea'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#evSave').addEventListener('click', async () => {
    const body = {
      name: $('#evName').value.trim(),
      starts_on: $('#evFrom').value,
      ends_on: $('#evTo').value || null,
      venue: $('#evVenue').value.trim(),
      city: $('#evCity').value.trim(),
      description: $('#evDesc').value.trim(),
      is_public: $('#evPub').checked,
    };
    if (!body.name || !body.starts_on) { toast('Nome e data di inizio obbligatori.'); return; }
    try {
      const created = await apiFetch('/events', { method: 'POST', body: JSON.stringify(body) });
      dlg.close();
      toast('Manifestazione creata.');
      _openEventId = String(created.id);   // si entra subito: il passo dopo e aggiungere tappe
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/* ── Dentro una manifestazione ───────────────────────── */

async function renderManifestazione(eventId) {
  const onScreen = startDraw('manifestazioni');
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento…</p>';
  let staff = [];
  try {
    if (!_events.length) _events = await apiFetch('/events/mine') || [];
    staff = await apiFetch(`/events/${eventId}/staff`) || [];
  } catch (err) {
    if (err.status === 404) { _openEventId = null; return renderManifestazioni(); }
    if (onScreen()) showFailure($('#panel'), err, () => renderManifestazione(eventId));
    return;
  }

  if (!onScreen()) return;
  const ev = _events.find((e) => String(e.id) === String(eventId));
  if (!ev) { _openEventId = null; return renderManifestazioni(); }

  const warnings = ev.warnings || [];
  const fuoriPeriodo = new Set(warnings
    .filter(w => w.code === 'stage_outside_period')
    .map(w => String(w.tournament_id)));

  // Le tappe si scelgono fra i propri tornei: quelli gia dentro e quelli liberi.
  const dentro = tournaments().filter((t) => t.event_slug === ev.slug);
  const fuori = tournaments().filter((t) => !t.event_slug);

  const tappa = (t, inside) => `
    <tr>
      <td><strong>${esc(t.name)}</strong><br><small class="muted">${esc(t.format)} · ${fmtDate(t.starts_on)}</small>
        ${inside && fuoriPeriodo.has(String(t.id))
          ? '<span class="pill warn" title="La data cade fuori dal periodo della manifestazione">fuori periodo</span>'
          : ''}</td>
      <td><span class="pill ${t.status === 'running' ? 'ok' : 'warn'}">${esc(statusLabel(t.status))}</span></td>
      <td class="row-actions">
        <button class="mini-button" data-${inside ? 'detach' : 'attach'}="${t.id}" type="button">
          ${inside ? 'Togli' : 'Aggiungi'}
        </button>
      </td>
    </tr>`;

  const staffRows = staff.map((m) => `
    <tr>
      <td><strong>${esc(m.display_name)}</strong><br><small class="muted">${esc(m.email)}</small></td>
      <td><span class="pill ${m.role === 'head_judge' ? 'ok' : ''}">${esc(STAFF_LABEL[m.role] || m.role)}</span></td>
      <td class="row-actions">
        <button class="mini-button" data-drop-staff="${m.id}" type="button" style="color:var(--danger)">${esc(tr('Rimuovi'))}</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuno: nomina qui il capojudge del weekend.</td></tr>';

  $('#panel').innerHTML = `
    <div class="bo-crumb">
      <button class="bo-back" id="evBack" type="button">${esc(tr('← Manifestazioni'))}</button>
      <div class="bo-crumb-title">
        <strong>${esc(ev.name)}</strong>
        <span class="muted">${fmtDate(ev.starts_on)}${ev.ends_on ? ' → ' + fmtDate(ev.ends_on) : ''}
          · ${esc(stagesText(ev.tournament_count))}
          <span class="pill ${ev.is_public ? 'ok' : 'warn'}">${esc(ev.is_public ? tr('pubblica') : tr('privata'))}</span></span>
      </div>
      <div class="bo-crumb-actions">
        <button class="mini-button" id="evEdit" type="button">${esc(tr('Modifica'))}</button>
        ${ev.is_public ? `<a class="mini-button" href="event-page.html?e=${esc(ev.slug)}" target="_blank" rel="noopener">${esc(tr('Pagina pubblica'))} ↗</a>` : ''}
      </div>
    </div>

    ${warnings.length ? `
      <div class="bo-warnings" style="margin-bottom:16px">
        ${warnings.map(w => `
          <div class="bo-warning ${w.level === 'warn' ? 'warn' : 'info'}">
            <span class="bo-warning-icon" aria-hidden="true">${w.level === 'warn' ? '⚠' : 'ℹ'}</span>
            <span class="bo-warning-text">${esc(warningText(w))}</span>
          </div>`).join('')}
      </div>` : ''}

    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Tappe'))} (${dentro.length})</h3>
      <table class="bo people"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Stato'))}</th><th></th></tr></thead>
        <tbody>${dentro.map((t) => tappa(t, true)).join('')
          || '<tr><td colspan="3" class="muted">Nessuna tappa.</td></tr>'}</tbody></table>
      ${fuori.length ? `
        <h4 style="margin:16px 0 6px;font-size:.9rem">Tornei liberi</h4>
        <table class="bo people"><tbody>${fuori.map((t) => tappa(t, false)).join('')}</tbody></table>` : ''}
    </div>

    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Staff della manifestazione'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">
        Vale su tutte le tappe. Se qualcuno ha anche un incarico su un singolo
        torneo, conta il più alto dei due.</p>
      <table class="bo people"><thead><tr><th>${esc(tr('Persona'))}</th><th>${esc(tr('Ruolo'))}</th><th></th></tr></thead>
        <tbody>${staffRows}</tbody></table>
      <form id="evStaffForm" class="bo-grid" style="margin-top:12px">
        <label>Email<input id="evStaffEmail" type="email" required placeholder="judge@email.com" /></label>
        <label>Ruolo<select id="evStaffRole">
          <option value="judge">Judge</option>
          <option value="scorekeeper">${esc(tr('Scorekeeper'))}</option>
          <option value="head_judge">Capojudge</option>
        </select></label>
        <button class="primary" type="submit">${esc(tr('Nomina'))}</button>
      </form>
    </div>

    <div class="panel">
      <h3>${esc(tr('Anagrafica'))}</h3>
      <form id="evEditForm" class="bo-grid">
        <label style="grid-column:1/-1">Nome<input id="evEName" maxlength="180" value="${esc(ev.name)}" /></label>
        <label>Dal<input id="evEFrom" type="date" value="${esc(String(ev.starts_on).slice(0, 10))}" /></label>
        <label>Al<input id="evETo" type="date" value="${ev.ends_on ? esc(String(ev.ends_on).slice(0, 10)) : ''}" /></label>
        <label>Luogo<input id="evEVenue" maxlength="180" value="${esc(ev.venue)}" /></label>
        <label>${esc(tr('Città'))}<input id="evECity" maxlength="120" value="${esc(ev.city || '')}" /></label>
        <label style="grid-column:1/-1">Descrizione<textarea id="evEDesc" style="min-height:70px">${esc(ev.description)}</textarea></label>
        <label class="bo-check"><input id="evEPub" type="checkbox" ${ev.is_public ? 'checked' : ''} /> Pagina pubblica</label>
        <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Salva'))}</button>
      </form>
    </div>`;

  const reload = async () => {
    _events = await apiFetch('/events/mine') || [];
    await loadTournaments();
    render();
  };

  $('#evBack').addEventListener('click', () => { _openEventId = null; render(); });
  // Il modulo sta in fondo, dopo tappe e staff: "Modifica" ci porta e mette il cursore sul nome.
  const goToEdit = () => {
    $('#evEditForm').scrollIntoView({ behavior: 'smooth', block: 'center' });
    $('#evEName').focus({ preventScroll: true });
  };
  $('#evEdit').addEventListener('click', goToEdit);
  if (_editEvent) { _editEvent = false; goToEdit(); }

  $('#panel').querySelectorAll('[data-attach]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        const r = await apiFetch(`/events/${eventId}/tournaments/${b.dataset.attach}`, { method: 'POST' });
        const fuori = (r?.warnings || []).some(w =>
          w.code === 'stage_outside_period' && String(w.tournament_id) === b.dataset.attach);
        toast(fuori ? 'Tappa aggiunta, ma cade fuori dal periodo della manifestazione.' : 'Tappa aggiunta.');
        await reload();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
  $('#panel').querySelectorAll('[data-detach]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/events/${eventId}/tournaments/${b.dataset.detach}`, { method: 'DELETE' });
        toast('Tappa tolta.');
        await reload();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
  $('#panel').querySelectorAll('[data-drop-staff]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/events/${eventId}/staff/${b.dataset.dropStaff}`, { method: 'DELETE' });
        toast('Rimosso.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#evStaffForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/events/${eventId}/staff`, { method: 'POST', body: JSON.stringify({
        email: $('#evStaffEmail').value.trim(), role: $('#evStaffRole').value,
      })});
      toast('Nominato.');
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#evEditForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/events/${eventId}`, { method: 'PATCH', body: JSON.stringify({
        name: $('#evEName').value.trim(),
        starts_on: $('#evEFrom').value,
        ends_on: $('#evETo').value || null,
        venue: $('#evEVenue').value.trim(),
        description: $('#evEDesc').value.trim(),
        is_public: $('#evEPub').checked,
      })});
      toast('Salvato.');
      await reload();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}
