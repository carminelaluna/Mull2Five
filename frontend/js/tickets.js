/**
 * tickets.js — Le segnalazioni: quelle che ho aperto e quelle che ricevo.
 *
 * Due livelli, come il backend: una segnalazione va a chi organizza un torneo
 * oppure a chi tiene il sito. La stessa pagina serve il giocatore ("Le mie") e
 * chi le riceve ("Ricevute"); la scheda "Ricevute" compare solo a chi ne ha.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { toast, updateAuthNav } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { apiRequest, requireSession, syncRole } from './session.js';

const session = requireSession();
const $ = (s) => document.querySelector(s);
const apiFetch = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });

const STATI = {
  open: { label: 'In attesa', cls: 'warn' },
  answered: { label: 'Risposta', cls: 'ok' },
  closed: { label: 'Chiusa', cls: '' },
};

let _box = 'mine';
let _tickets = { mine: [], inbox: [] };
let _aperta = null;      // id della segnalazione espansa

const quando = (iso) => new Date(iso).toLocaleString('it-IT', { dateStyle: 'short', timeStyle: 'short' });

function messaggio(m) {
  const mio = String(m.author_id) === String(session.sub);
  return `<div class="ticket-msg${mio ? ' mine' : ''}">
    <div class="muted" style="font-size:.78rem">${esc(m.author_name)} · ${esc(quando(m.created_at))}</div>
    <div class="ticket-text">${esc(m.body)}</div>
  </div>`;
}

/* Una richiesta di account organizzatore: l'admin la accetta da qui. */
const daAbilitare = (t) => _box === 'inbox' && session.role === 'admin'
  && t.kind === 'organizer' && t.status !== 'closed';

async function abilita(id) {
  const t = _tickets.inbox.find((x) => x.id === id);
  if (!confirm(tr('Abilitare {nome} a organizzare tornei? Glielo diciamo noi, per email e nelle notifiche.', { nome: t.opened_by_name }))) return;
  await azione(id, '/approve');
}

/* Chiusa, si cancella da sola: due anni, tranne quelle che chi le riceve mette da parte. */
function quantoResta(t) {
  const frase = t.expires_on
    ? tr('Si cancella da sola il {data}.', { data: t.expires_on.split('-').reverse().join('/') })
    : tr('Messa da parte: non si cancella da sola.');
  const perche = _box === 'inbox' && !t.keep ? ` ${tr('Conservala se riguarda una contestazione, un rimborso o una causa.')}` : '';
  return `<p class="muted">${esc(frase + perche)}</p>`;
}

function scheda(t) {
  const stato = STATI[t.status] || STATI.open;
  const aperta = t.id === _aperta;
  return `<article class="panel" style="margin-bottom:12px">
    <div class="ticket-head">
      <div>
        <strong>${esc(t.subject)}</strong>
        <div class="muted">
          ${esc(t.tournament_name || tr('Segnalazione al sito'))} ·
          ${esc(tr('aperta da'))} ${esc(t.opened_by_name)} · ${esc(quando(t.created_at))}
        </div>
      </div>
      <span class="pill ${stato.cls}">${esc(tr(stato.label))}</span>
    </div>
    <div class="ticket-actions">
      <button class="mini-button" data-open="${t.id}" type="button">
        ${esc(aperta ? tr('Chiudi conversazione') : tr('Apri conversazione ({n})', { n: t.messages.length }))}
      </button>
      ${daAbilitare(t) ? `<button class="mini-button primary" data-approve="${t.id}" type="button">${esc(tr('Abilita a organizzare'))}</button>` : ''}
    </div>
    ${aperta ? `<div class="ticket-thread">${t.messages.map(messaggio).join('')}
      ${t.status === 'closed'
        ? `${quantoResta(t)}<div class="ticket-actions">
             <button class="secondary" data-reopen="${t.id}" type="button">${esc(tr('Riapri'))}</button>
             ${_box === 'inbox' ? `<button class="secondary" data-keep="${t.id}" type="button">${esc(t.keep ? tr('Non conservarla più') : tr('Conserva'))}</button>` : ''}
           </div>`
        : `<label>${esc(tr('Rispondi'))}<textarea data-reply="${t.id}" maxlength="4000" style="min-height:90px"></textarea></label>
           <div class="ticket-actions">
             <button class="primary" data-send="${t.id}" type="button">${esc(tr('Invia'))}</button>
             <button class="secondary" data-close="${t.id}" type="button">${esc(tr('Chiudi la segnalazione'))}</button>
           </div>`}
    </div>` : ''}
  </article>`;
}

function render() {
  const lista = _tickets[_box];
  $('#ticketList').innerHTML = lista.length
    ? lista.map(scheda).join('')
    : `<p class="empty">${esc(_box === 'mine'
        ? tr('Non hai aperto nessuna segnalazione.')
        : tr('Nessuna segnalazione ricevuta.'))}</p>`;
  document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('active', b.dataset.box === _box));
}

async function load() {
  let mine, inbox;
  try {
    [mine, inbox] = await Promise.all([apiFetch('/tickets/mine'), apiFetch('/tickets/inbox')]);
  } catch (err) { showFailure($('#ticketList'), err, load); return; }
  _tickets = { mine: mine || [], inbox: inbox || [] };
  // La scheda "Ricevute" esiste solo per chi organizza o tiene il sito.
  $('[data-box="inbox"]').hidden = !_tickets.inbox.length;
  render();
  // Richiesta accettata: il ruolo nuovo entra nel menu senza uscire e rientrare.
  if (session.role === 'player' && _tickets.mine.some((t) => t.kind === 'organizer' && t.status === 'closed')
      && await syncRole()) location.reload();
}

async function azione(id, path, body) {
  try {
    await apiFetch(`/tickets/${id}${path}`, body ? { method: 'POST', body: JSON.stringify(body) } : { method: 'POST' });
    await load();
  } catch (err) { toast(err.message); }
}

async function openDialog() {
  $('#tkError').textContent = '';
  $('#tkSubject').value = '';
  $('#tkBody').value = '';
  await fillTournaments();
  $('#ticketDialog').showModal();
}

async function fillTournaments() {
  let miei = [];
  let failed = null;
  try { miei = await apiFetch('/tournaments/me/registrations'); } catch (err) { failed = err; }
  const scelte = (miei || []).map((r) => r.tournament);
  $('#tkTournament').innerHTML = scelte.length
    ? scelte.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join('')
    : `<option value="">${failed ? '—' : esc(tr('Nessun torneo a cui sei iscritto'))}</option>`;
  // Senza tornei resta solo la segnalazione al sito: non c'è un organizzatore a cui scrivere.
  $('#tkScope').value = scelte.length ? 'organizer' : 'admin';
  syncScope();
  $('#tkError').textContent = '';
  if (failed) {
    showFailure($('#tkError'), failed, fillTournaments, tr('I tuoi tornei non si sono caricati: {errore}', { errore: failed.message }));
  }
}

function syncScope() {
  $('#tkTournamentRow').style.display = $('#tkScope').value === 'organizer' ? '' : 'none';
}

async function send() {
  const scope = $('#tkScope').value;
  const body = {
    scope,
    subject: $('#tkSubject').value.trim(),
    body: $('#tkBody').value.trim(),
    tournament_id: scope === 'organizer' ? Number($('#tkTournament').value) || null : null,
  };
  if (body.subject.length < 3 || body.body.length < 3) {
    $('#tkError').textContent = tr('Scrivi un oggetto e cosa è successo.');
    return;
  }
  try {
    await apiFetch('/tickets', { method: 'POST', body: JSON.stringify(body) });
    $('#ticketDialog').close();
    toast(tr('Segnalazione inviata.'));
    _box = 'mine';
    await load();
  } catch (err) { $('#tkError').textContent = err.message; }
}

onReady(async () => {
  updateAuthNav();
  $('#newTicket').addEventListener('click', openDialog);
  $('#tkScope').addEventListener('change', syncScope);
  $('#tkSend').addEventListener('click', send);
  $('#ticketTabs').addEventListener('click', (e) => {
    const tab = e.target.closest('.tab');
    if (!tab) return;
    _box = tab.dataset.box;
    _aperta = null;
    render();
  });
  $('#ticketList').addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    if (btn.dataset.open) {
      _aperta = _aperta === +btn.dataset.open ? null : +btn.dataset.open;
      render();
    } else if (btn.dataset.send) {
      const testo = document.querySelector(`[data-reply="${btn.dataset.send}"]`).value.trim();
      if (testo) azione(btn.dataset.send, '/messages', { body: testo });
    } else if (btn.dataset.approve) {
      abilita(+btn.dataset.approve);
    } else if (btn.dataset.close) {
      azione(btn.dataset.close, '/close');
    } else if (btn.dataset.keep) {
      azione(btn.dataset.keep, '/keep', { keep: !_tickets.inbox.find((x) => x.id === +btn.dataset.keep).keep });
    } else if (btn.dataset.reopen) {
      azione(btn.dataset.reopen, '/reopen');
    }
  });
  await load();
});
