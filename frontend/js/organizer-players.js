/**
 * organizer-players.js — La scheda Giocatori di un torneo.
 *
 * Iscritti, liste e penalità erano tre schede sulle stesse persone: si finiva
 * per rimbalzare fra loro per capire se Tizio aveva pagato, consegnato la lista
 * e preso un warning. Qui è una riga sola per giocatore, con tutto sopra.
 *
 * Le azioni che richiedono spazio (iscrizione al banco, lista, penalità) stanno in
 * modali: così la tabella resta leggibile anche con sessanta iscritti. Squadre e
 * pod stanno in organizer-teams.js, il banco in organizer-desk.js, l'import da file
 * in organizer-import.js.
 */
import { toast } from './catalog.js';
import { renderDeck } from './deck-view.js';
import { bindDeckName, deckNamePicker, deckNameValue, fillDeckNames, focusDeckName } from './deck-name.js';
import { entryChoices } from './entry-options.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import {
  $, activeT, apiFetch, downloadCsv, fetchAllRegs, fmtDate, inMyStores, isClosed, isScreen, loadTournaments,
  registrationOnly, render, renderWarnings, panelWaits, startDraw, tabScreen,
} from './organizer-common.js';
import { openSuspendDialog } from './organizer-community.js';
import { openDeskDialog } from './organizer-desk.js';
import { openEventLinkDialog } from './organizer-eventlink.js';
import { openImportDialog } from './organizer-import.js';
import { renderPods, renderTeams, SEAT_LETTER } from './organizer-teams.js';
import { withRenamed } from './saved-decks.js';

let _suspendSlug = null;     // il negozio del torneo aperto, se lo si gestisce: da lì si sospende
let _byesEditable = false;   // i bye si assegnano prima dell'inizio, e solo se ci sono turni

let _players = [];          // iscrizioni, complete di tag e stato lista
let _fields = [];           // domande all'iscrizione del torneo aperto
let _tickets = [];          // i biglietti del torneo, per chi lo gestisce
let _penalties = [];        // penalità del torneo, per contarle sulla riga

const DECK_BADGE = { valid: 'ok', invalid: 'warn', submitted: 'ok', missing: '' };
const PENALTY_LABEL = {
  warning: 'Warning', game_loss: 'Game Loss', match_loss: 'Match Loss',
  disqualification: 'Squalifica', note: 'Nota',
};

export async function renderGiocatori() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'giocatori'));
  if (!onScreen()) return;
  panelWaits(tr('Caricamento giocatori…'));
  try {
    const loaded = await Promise.all([
      fetchAllRegs(t.id),
      apiFetch(`/tournaments/${t.id}/penalties`),
      apiFetch(`/tournaments/${t.id}/fields`),
      t.can_manage && t.entry_fee_cents > 0 ? apiFetch(`/tournaments/${t.id}/entry-options/sold`) : [],
    ]);
    if (!onScreen()) return;   // anche i dati: potrebbero essere di un altro torneo
    [_players, _penalties, _fields, _tickets] = loaded;
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderGiocatori);
    return;
  }
  drawGiocatori(t);
}

function penaltiesOf(regId) {
  return _penalties.filter(p => String(p.registration_id) === String(regId));
}

/** Le risposte alle domande del torneo, in una riga sotto il nome. */
function answersLine(r) {
  const parts = _fields.filter((f) => r.answers?.[f.id]).map((f) => `${esc(f.label)}: ${esc(r.answers[f.id])}`);
  return parts.length ? `<br><small class="muted">${parts.join(' · ')}</small>` : '';
}

const PAYMENT_LABELS = {
  paid: 'Pagato', confirmed: 'Pagato', pending: 'Da pagare', processing: 'Pagamento in corso', failed: 'Non riuscito',
  refunded: 'Rimborsato', refund_requested: 'Rimborso richiesto',
};
const DECK_LABELS = { missing: 'Mancante', submitted: 'Consegnata', valid: 'Valida', invalid: 'Non valida' };

/* Una cella della tabella giocatori: lo stato sopra, le azioni sotto, le note in fondo. */
const cell = (top, bottom = '', note = '') =>
  `<div class="cell"><div class="cell-top">${top}</div><div class="cell-bottom">${bottom}</div></div>${note}`;

/* Come si raggiunge il giocatore: la sua email, quella del genitore per un
   minore, nessuna per un ospite. */
function contactLine(r) {
  if (r.player_kind === 'guest') return `<span class="pill">${esc(tr('ospite'))}</span>`;
  if (r.player_kind === 'profile') {
    return `<small class="muted">${esc(tr('minore · genitore: {nome}', { nome: r.guardian_name || '' }))}${r.guardian_email ? ' · ' + esc(r.guardian_email) : ''}</small>`;
  }
  return `<small class="muted">${esc(r.player_email)}${r.game_handle ? ` · <span class="handle">${esc(r.game_handle)}</span>` : ''}</small>`;
}

function playerRow(r) {
  // A torneo chiuso si guardano: il server non cambia più check-in, ritiri e liste.
  const closed = isClosed(activeT());
  const name = r.player?.display_name || r.player_email;
  const paid = ['paid', 'confirmed'].includes(r.payment_status);
  // Niente da incassare (torneo gratuito, o un codice che copre tutto): non si segna pagato.
  const free = !paid && r.amount_due_cents === 0 && !['refund_requested', 'refunded'].includes(r.payment_status);
  const deck = r.decklist_status || 'missing';
  const hasDeck = deck !== 'missing';
  const pen = penaltiesOf(r.id);
  const tags = (r.tags || []).map(x =>
    `<span class="player-tag" style="color:${esc(x.color)}">${esc(x.name)}</span>`).join('');

  // Segmenti di lista mancanti ed errori: note sotto, fuori dai due piani.
  const deckNotes = (() => {
    const notes = [];
    const attesi = activeT()?.decklist_formats || [''];
    if (attesi.length > 1) {
      const avute = new Set(r.decklist_formats || []);
      const mancanti = attesi.filter((f) => !avute.has(f)).map((f) => f || 'Costruito');
      notes.push(mancanti.length
        ? `<div class="cell-note" style="color:var(--warn)">${esc(tr('manca: {cosa}', { cosa: mancanti.map((f) => tr(f)).join(', ') }))}</div>`
        : '<div class="cell-note" style="color:var(--green)">tutti i segmenti</div>');
    }
    if (r.decklist_errors) notes.push(`<div class="cell-note" style="color:var(--danger)">${esc(r.decklist_errors)}</div>`);
    return notes.join('');
  })();
  const answers = answersLine(r).replace('<br>', '');

  return `<tr data-reg="${r.id}">
    <td class="pick-cell"><input type="checkbox" class="pick"${closed ? ' disabled' : ''} data-pick="${r.id}"
      data-paid="${paid ? '1' : ''}" aria-label="${esc(tr('Seleziona {nome}', { nome: name }))}" /></td>
    <td>
      ${cell(
        `<strong>${esc(name)}</strong>
         ${r.waitlisted ? '<span class="pill warn">attesa</span>' : ''}${r.dropped ? '<span class="pill">drop</span>' : ''}
         ${r.byes && !_byesEditable ? `<span class="pill ok">${esc(tr('{n} bye', { n: r.byes }))}</span>` : ''}
         ${r.pod ? `<span class="pill">${esc(tr('pod {p} · posto {s}', { p: r.pod, s: r.pod_seat }))}</span>` : ''}
         ${r.fixed_table ? `<span class="pill ok">${esc(tr('tavolo {n}', { n: r.fixed_table }))}</span>` : ''}
         ${r.entry_option ? `<span class="pill">${esc(r.entry_option)}</span>` : ''}
         ${r.team_name ? `<span class="pill">${esc(r.team_name)} · ${esc(SEAT_LETTER(r.team_seat))}</span>` : ''}`,
        contactLine(r),
        `${answers ? `<div class="cell-note">${answers}</div>` : ''}${tags ? `<div class="cell-note">${tags}</div>` : ''}`,
      )}
    </td>
    <td data-label="${esc(tr('Pagamento'))}">
      ${cell(
        `<span class="pill ${paid || free ? 'ok' : 'warn'}">${esc(free ? tr('Gratis') : tr(PAYMENT_LABELS[r.payment_status] || r.payment_status))}</span>`,
        r.payment_status === 'refund_requested'
          ? `<button class="mini-button" data-act="refund-ok" type="button">${esc(tr('Rimborsa'))}</button>
             <button class="mini-button" data-act="refund-no" type="button">${esc(tr('Rifiuta'))}</button>`
          : paid || free ? '' : `<button class="mini-button" data-act="pay" type="button">${esc(tr('Segna pagato'))}</button>`,
      )}
    </td>
    <td data-label="${esc(tr('Check-in'))}">
      ${cell(
        r.checked_in ? `<span class="pill ok">${esc(tr('Presente'))}</span>` : '<span class="muted">—</span>',
        closed ? '' : `<button class="mini-button" data-act="checkin" data-val="${!r.checked_in}" type="button">${esc(r.checked_in ? tr('Annulla') : tr('Check-in'))}</button>`,
      )}
    </td>
    <td data-label="${esc(tr('Lista'))}">
      ${cell(
        `<span class="pill ${DECK_BADGE[deck] || 'warn'}">${esc(tr(DECK_LABELS[deck] || deck))}</span>`,
        `${hasDeck ? `<button class="mini-button" data-act="deck-view" type="button">${esc(tr('Vedi'))}</button>` : ''}
         ${closed && hasDeck ? '' : `<button class="mini-button" data-act="deck-edit" type="button">${esc(hasDeck ? tr('Modifica') : tr('Carica'))}</button>`}`,
        deckNotes,
      )}
    </td>
    <td data-label="${esc(tr('Penalità'))}">
      ${cell(
        `${pen.length ? `<span class="pill warn">${pen.length}</span>` : '<span class="muted">—</span>'}
         ${r.prior_penalties ? `<span class="pill" title="${esc(tr('Penalità prese in altri tornei'))}">${esc(r.prior_penalties === 1 ? tr('1 precedente') : tr('{n} precedenti', { n: r.prior_penalties }))}</span>` : ''}`,
        `<button class="mini-button" data-act="penalty" type="button">${esc(tr('Gestisci'))}</button>`,
      )}
    </td>
    <td>
      ${cell('', `${closed ? '' : `<button class="mini-button" data-act="drop" data-val="${!r.dropped}" type="button">${esc(r.dropped ? tr('Reintegra') : tr('Ritira'))}</button>`}
        ${_byesEditable ? `<select data-byes title="${esc(tr('Bye assegnati: salta i primi turni e li vince'))}">
          ${[0, 1, 2, 3].map((n) => `<option value="${n}"${(r.byes || 0) === n ? ' selected' : ''}>${esc(tr('{n} bye', { n }))}</option>`).join('')}
        </select>` : ''}
        ${closed && !(_suspendSlug && r.player_id) ? '' : `<details class="row-menu"><summary class="mini-button" title="${esc(tr('Altre azioni'))}">⋯</summary>
          <div class="row-menu-list">
            ${closed ? '' : `<button class="mini-button" data-act="fixed-table" type="button">${esc(r.fixed_table ? tr('Cambia tavolo fisso') : tr('Tavolo fisso…'))}</button>`}
            ${closed || !_tickets.length || !['pending', 'failed'].includes(r.payment_status) ? ''
              : `<button class="mini-button" data-act="ticket" type="button">${esc(tr('Cambia biglietto…'))}</button>`}
            ${_suspendSlug && r.player_id ? `<button class="mini-button" data-act="suspend" type="button">${esc(tr('Sospendi dal negozio'))}</button>` : ''}
            ${closed || !activeT()?.can_manage ? '' : `<button class="mini-button danger" data-act="remove" type="button">${esc(tr('Rimuovi dal torneo'))}</button>`}
          </div>
        </details>`}`)}
    </td>
  </tr>`;
}

/* ── Azioni su più iscritti ───────────────────────────────
   Al banco la fila non aspetta un clic per volta. Chi ha pagato non si toglie
   con una spunta: prima lo si rimborsa, e il server lo rifiuta comunque. */
function bindBulkActions(t) {
  const barra = $('#gBulk');
  const scelti = () => [...document.querySelectorAll('#gBody .pick:checked')];

  const aggiorna = () => {
    const presi = scelti();
    barra.hidden = !presi.length;
    if (!presi.length) return;
    const paganti = presi.filter((c) => c.dataset.paid).length;
    $('#gBulkCount').textContent = tr('{n} selezionati', { n: presi.length });
    // Se sono tutti paganti non c'è niente da togliere: meglio dirlo prima.
    $('#gBulkDrop').disabled = paganti === presi.length;
    $('#gBulkDrop').title = paganti
      ? tr('Chi ha pagato resta: prima va rimborsato.')
      : '';
  };

  $('#gPickAll').addEventListener('change', (e) => {
    // Solo le righe visibili: se c'è un filtro, "tutti" vuol dire quelli lì.
    document.querySelectorAll('#gBody tr:not([hidden]) .pick')
      .forEach((c) => { c.checked = e.target.checked; });
    aggiorna();
  });
  $('#gBody').addEventListener('change', (e) => {
    if (e.target.classList.contains('pick')) aggiorna();
  });

  const manda = async (percorso, conferma) => {
    const ids = scelti().map((c) => Number(c.dataset.pick));
    if (!ids.length || (conferma && !confirm(conferma(ids.length)))) return;
    try {
      const esito = await apiFetch(`/tournaments/${t.id}/registrations/${percorso}`, {
        method: 'POST', body: JSON.stringify({ registration_ids: ids }),
      });
      toast(esito.skipped.length
        ? tr('Fatti {n}. Fuori: {chi}', { n: esito.done, chi: esito.skipped.join(', ') })
        : tr('Fatti {n}.', { n: esito.done }));
      await loadTournaments();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  };

  $('#gBulkCheckIn').addEventListener('click', () => manda('bulk-check-in'));
  $('#gBulkDrop').addEventListener('click', () => manda('bulk-drop',
    (n) => tr('Ritirare {n} iscritti dal torneo?', { n })));
}

function drawGiocatori(t) {
  _suspendSlug = t.can_manage && inMyStores(t.organization_slug) ? t.organization_slug : null;
  _byesEditable = t.can_manage && ['draft', 'published'].includes(t.status) && !registrationOnly(t);
  const rows = _players.map(playerRow).join('')
    || '<tr><td colspan="7" class="muted">Nessun iscritto: usa "Iscrivi al banco".</td></tr>';
  const conLista = _players.filter(r => (r.decklist_status || 'missing') !== 'missing').length;
  const pagati = _players.filter(r => ['paid', 'confirmed'].includes(r.payment_status)).length;
  const presenti = _players.filter(r => r.checked_in).length;

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <div class="bo-head" style="margin-bottom:12px">
        <h3 style="margin:0">${esc(tr('Giocatori ({n})', { n: _players.length }))}</h3>
        <div class="row-actions">
          <button class="secondary" id="gCsv" type="button">${esc(tr('Esporta CSV'))}</button>
          ${(t.game || 'mtg') === 'mtg' ? `<button class="secondary" id="gEventLink" type="button">${esc(tr('File per EventLink'))}</button>` : ''}
          ${isClosed(t) ? '' : `<button class="secondary" id="gImport" type="button">${esc(tr('Importa da file'))}</button>`}
          ${['draft', 'published'].includes(t.status) && t.entry_fee_cents > 0
            ? `<button class="secondary" id="gUnpaid" type="button">${esc(tr('Togli chi non ha pagato'))}</button>` : ''}
          ${isClosed(t) ? '' : `<button class="primary" id="gWalkIn" type="button">${esc(tr('+ Iscrivi al banco'))}</button>`}
        </div>
      </div>
      <div class="profile-stats" style="margin-bottom:14px">
        <div class="profile-stat"><strong>${pagati}</strong><span>paganti</span></div>
        <div class="profile-stat"><strong>${presenti}</strong><span>presenti</span></div>
        <div class="profile-stat"><strong>${conLista}</strong><span>liste consegnate</span></div>
        <div class="profile-stat"><strong>${_penalties.length}</strong><span>penalità</span></div>
      </div>

      <details class="bo-more" style="margin-bottom:12px"${t.decklist_required && t.decklist_locked && t.status === 'published' ? ' open' : ''}>
        <summary>${esc(tr('Controlli liste — scadenza e visibilità'))}</summary>
        <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;margin-top:10px">
          <label>Scadenza invio liste
            <input id="ctlDeadline" type="datetime-local" value="${t.decklist_deadline ? toLocalInput(t.decklist_deadline) : ''}" />
          </label>
          <label class="bo-check">
            <input id="ctlDeckPub" type="checkbox" ${t.decklists_public ? 'checked' : ''} /> Liste pubbliche nello Storico
          </label>
          <button class="primary" id="ctlSaveControls" type="button">${esc(tr('Salva'))}</button>
        </div>
        <p class="muted" style="margin:8px 0 0;font-size:.85rem">
          ${t.decklist_locks_at
            ? esc((t.decklist_locked ? tr('Le liste sono chiuse dal {data}.', { data: fmtLocal(t.decklist_locks_at) })
              : tr('Le liste si chiudono il {data}.', { data: fmtLocal(t.decklist_locks_at) })))
            : esc(tr('Nessuna scadenza: le liste si chiudono quando avvii il torneo.'))}
          ${t.decklist_locks_at ? esc(tr("Senza scadenza esplicita le liste chiudono 30 minuti prima dell'orario di inizio.")) : ''}
          ${t.decklist_locked && t.status === 'published' ? esc(tr('Per riaprirle, scegli una scadenza più avanti e salva.')) : ''}
        </p>
      </details>

      <input id="gFilter" placeholder="${esc(tr('Filtra per nome, email o tag…'))}" aria-label="${esc(tr('Filtra per nome, email o tag…'))}" style="width:100%;margin-bottom:10px" />
      <div class="bulk-bar" id="gBulk" hidden>
        <span id="gBulkCount"></span>
        <button class="secondary" id="gBulkCheckIn" type="button">${esc(tr('Check-in'))}</button>
        <button class="secondary danger-outline" id="gBulkDrop" type="button">${esc(tr('Ritira'))}</button>
      </div>
<div class="table-scroll">      <table class="bo players">
        <thead><tr>
          <th class="pick-cell"><input type="checkbox" id="gPickAll"${isClosed(t) ? ' disabled' : ''} aria-label="${esc(tr('Seleziona tutti'))}" /></th>
          <th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Pagamento'))}</th><th>${esc(tr('Check-in'))}</th><th>${esc(tr('Lista'))}</th><th>${esc(tr('Penalità'))}</th><th></th>
        </tr></thead>
        <tbody id="gBody">${rows}</tbody>
      </table></div>
    </div>
    <div id="teamsBox"></div>
    <div id="podsBox"></div>`;

  bindBulkActions(t);
  $('#gWalkIn')?.addEventListener('click', () => openDeskDialog(t, render));
  renderTeams(t, _players, renderGiocatori);
  renderPods(t, renderGiocatori);
  $('#gCsv').addEventListener('click', () => downloadPlayersCsv(t));
  $('#gEventLink')?.addEventListener('click', () => openEventLinkDialog(t, _players, csvName('eventlink', t)));
  $('#gBody').querySelectorAll('[data-byes]').forEach((sel) => sel.addEventListener('change', async () => {
    const rid = sel.closest('[data-reg]').dataset.reg;
    try {
      const updated = await apiFetch(`/tournaments/${t.id}/registrations/${rid}/byes`, {
        method: 'PUT', body: JSON.stringify({ byes: +sel.value }),
      });
      const reg = _players.find((r) => String(r.id) === String(rid));
      if (reg) reg.byes = updated.byes;
      toast(tr('Bye aggiornati.'));
    } catch (err) { toast('Errore: ' + err.message); }
  }));
  $('#gImport')?.addEventListener('click', () => openImportDialog(t, renderGiocatori));
  $('#gUnpaid')?.addEventListener('click', () => dropUnpaid(t));
  $('#ctlSaveControls').addEventListener('click', () => saveDecklistControls(t.id));
  $('#gFilter').addEventListener('input', (e) => {
    const q = e.target.value.toLowerCase();
    $('#gBody').querySelectorAll('tr').forEach(tr =>
      tr.style.display = tr.textContent.toLowerCase().includes(q) ? '' : 'none');
  });

  $('#gBody').querySelectorAll('[data-act]').forEach(btn =>
    btn.addEventListener('click', () => {
      const regId = btn.closest('[data-reg]').dataset.reg;
      const reg = _players.find(r => String(r.id) === String(regId));
      const act = btn.dataset.act;
      if (act === 'deck-view')  return openDeckViewDialog(reg, t);
      if (act === 'deck-edit')  return openDeckDialog(t.id, reg);
      if (act === 'penalty')    return openPenaltyDialog(t.id, reg);
      if (act === 'fixed-table') return setFixedTable(t, reg);
      if (act === 'ticket')     return openTicketDialog(t, reg);
      if (act === 'remove')     return removePlayer(t, reg);
      if (act === 'refund-ok' || act === 'refund-no') return decideRefund(t, reg, act === 'refund-ok');
      if (act === 'suspend')    return openSuspendDialog(_suspendSlug, {
        user_id: reg.player_id, name: reg.player?.display_name || reg.player_email,
      }, () => renderWarnings(t));
      return regAction(t.id, act, regId, btn.dataset.val);
    }));
}

/* Chi ha annullato in tempo e aveva pagato al banco, o sul PayPal del negozio,
   o il cui rimborso online non è partito, aspetta qui: lo decide l'organizzatore.
   "Rimborsa" fa partire il rimborso online dove può; al banco i soldi li ridà
   il negozio, e qui si registra. */
async function decideRefund(t, reg, approve) {
  const nome = reg.player?.display_name || reg.player_email;
  const ask = approve
    ? tr('Rimborsare {nome}? Se ha pagato online il rimborso parte subito; se ha pagato al banco, i soldi glieli ridai tu.', { nome })
    : tr('Rifiutare il rimborso a {nome}? Il pagamento resta incassato.', { nome });
  if (!window.confirm(ask)) return;
  try {
    await apiFetch(`/tournaments/${t.id}/payments/${reg.payment_id}/refund`, {
      method: 'POST', body: JSON.stringify({ approve }),
    });
    reg.payment_status = approve ? 'refunded' : 'paid';
    drawGiocatori(t);
    toast(approve ? tr('Rimborso registrato.') : tr('Rimborso rifiutato: il pagamento resta incassato.'));
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Prima dell'inizio, chi occupa un posto senza aver pagato lo lascia a chi
   aspetta. Prima si vede chi, poi si conferma. */
async function dropUnpaid(t) {
  try {
    const plan = await apiFetch(`/tournaments/${t.id}/drop-unpaid`, { method: 'POST' });
    if (!plan.dropped.length) { toast(tr('Hanno pagato tutti.')); return; }
    const question = (plan.dropped.length === 1
      ? tr('Togliere 1 iscritto che non ha pagato?')
      : tr('Togliere {n} iscritti che non hanno pagato?', { n: plan.dropped.length }))
      + '\n\n' + plan.dropped.join(', ')
      + '\n\n' + tr("I posti liberati vanno a chi è in lista d'attesa.");
    if (!confirm(question)) return;
    const done = await apiFetch(`/tournaments/${t.id}/drop-unpaid?dry_run=false`, { method: 'POST' });
    toast(tr('Iscrizioni tolte: {n}.', { n: done.dropped.length })
      + (done.promoted ? ' ' + tr("Entrano dalla lista d'attesa: {p}.", { p: done.promoted }) : ''));
    await loadTournaments();
    renderGiocatori();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* "Ritira" lascia la riga, coi risultati fatti; questo la cancella. Chi ha pagato
   o ha già giocato il server lo rifiuta, e dice perché. */
async function removePlayer(t, reg) {
  const nome = reg.player?.display_name || reg.player_email;
  if (!confirm(tr('Rimuovere {nome} dal torneo? Si cancellano iscrizione e lista, e potrà iscriversi di nuovo. Per toglierlo solo dai prossimi turni usa «Ritira».', { nome }))) return;
  try {
    await apiFetch(`/tournaments/${t.id}/registrations/${reg.id}`, { method: 'DELETE' });
    toast(tr('{nome} non è più nel torneo.', { nome }));
    await loadTournaments();
    renderGiocatori();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Un tavolo fisso per chi ne ha bisogno (sedia a rotelle, vicino all'uscita):
   i suoi match si giocano lì dal turno dopo. Vuoto per toglierlo. */
async function setFixedTable(t, reg) {
  const answer = prompt(tr('Tavolo fisso per {nome} (vuoto per toglierlo):', { nome: reg.player?.display_name || '' }),
    reg.fixed_table || '');
  if (answer === null) return;
  const table = answer.trim() ? +answer : null;
  if (answer.trim() && !(table >= 1)) { toast(tr('Scrivi un numero di tavolo.')); return; }
  try {
    await apiFetch(`/tournaments/${t.id}/registrations/${reg.id}/fixed-table`, { method: 'PUT', body: JSON.stringify({ table }) });
    toast(table ? tr('Tavolo fisso: {n}.', { n: table }) : tr('Tavolo fisso tolto.'));
    renderGiocatori();
  } catch (err) { toast('Errore: ' + err.message); }
}

/** Il biglietto si cambia finché non ha pagato. Quello che ha già resta fra le voci, anche se è chiuso. */
function openTicketDialog(t, reg) {
  const dlg = $('#boDialog');
  const options = _tickets.filter((o) => !o.closed || o.id === reg.entry_option_id);
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Biglietto'))}</span><h2 translate="no">${esc(reg.player?.display_name || reg.player_email)}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <label>${esc(tr('Biglietto'))}<select id="tkChoice">${entryChoices(t, options, reg.entry_option_id)}</select></label>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="tkSave" type="button">${esc(tr('Salva'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#tkSave').addEventListener('click', async (e) => {
    e.target.disabled = true;
    try {
      await apiFetch(`/tournaments/${t.id}/registrations/${reg.id}/entry-option`, {
        method: 'PUT', body: JSON.stringify({ entry_option_id: +$('#tkChoice').value || null }),
      });
      dlg.close();
      toast(tr('Biglietto cambiato.'));
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); e.target.disabled = false; }
  });
}

/* ── Modali ──────────────────────────────────────────── */

async function openDeckViewDialog(reg, t) {
  const body = $('#deckViewBody');
  $('#deckViewTitle').textContent = reg.player?.display_name || reg.player_email;
  body.innerHTML = '<p class="empty">Caricamento lista…</p>';
  $('#deckViewDialog').showModal();
  await renderDeck(body, reg.decklist_raw_text, {
    title: reg.archetype || '',
    meta: { by: reg.player?.display_name || '', details: [t?.name, t?.format] },
  });
}

function openDeckDialog(tid, reg) {
  const dlg = $('#boDialog');
  const name = reg.player?.display_name || reg.player_email;
  // I segmenti del torneo: con uno solo la scelta non si mostra nemmeno.
  const segmenti = activeT()?.decklist_formats?.length ? activeT().decklist_formats : [''];
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Decklist</span><h2>${esc(tr('Lista di {nome}', { nome: name }))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      ${segmenti.length > 1 ? `<label>Segmento<select id="duFormat">
        ${segmenti.map((f) => `<option value="${esc(f)}">${esc(f || 'Costruito')}</option>`).join('')}
      </select></label>` : ''}
      <label>Carica da file (.txt/.dec)<input id="duFile" type="file" accept=".txt,.dec,.csv,text/plain" /></label>
      <label>…oppure incolla
        <textarea id="duText" style="min-height:220px">${esc(reg.decklist_raw_text || '')}</textarea></label>
      <label>${esc(tr('Nome del mazzo *'))}${deckNamePicker('duName')}</label>
      <p class="muted" style="font-size:.85rem;margin:6px 0 0">
        Caricata dallo staff: non è soggetta alla scadenza che vale per i giocatori.</p>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="duSubmit" type="button">${esc(tr('Salva lista'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  const fillNames = (current) => fillDeckNames('duName', {
    game: activeT()?.game, format: $('#duFormat')?.value || segmenti[0] || activeT()?.format, current,
  });
  bindDeckName('duName');
  fillNames(reg.archetype || '');
  $('#duFormat')?.addEventListener('change', () => fillNames(deckNameValue('duName')));
  $('#duFile').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (f) $('#duText').value = await f.text();
  });
  $('#duSubmit').addEventListener('click', async () => {
    const raw = $('#duText').value.trim();
    if (raw.length < 5) { toast('Incolla o carica una lista valida.'); return; }
    const name = deckNameValue('duName');
    if (!name) { toast(tr('Scegli il nome del mazzo.')); focusDeckName('duName'); return; }
    const btn = $('#duSubmit');
    btn.disabled = true;
    try {
      const sent = await apiFetch(`/tournaments/${tid}/registrations/${reg.id}/decklist`, {
        method: 'POST',
        body: JSON.stringify({
          raw_text: raw,
          archetype: name,
          format: $('#duFormat')?.value || '',
        }),
      });
      dlg.close();
      toast(...withRenamed(tr('Lista salvata.'), sent?.renamed));
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); btn.disabled = false; }
  });
}

function openPenaltyDialog(tid, reg) {
  const dlg = $('#boDialog');
  const name = reg.player?.display_name || reg.player_email;
  const storico = penaltiesOf(reg.id).map(p => `
    <tr>
      <td><span class="pill warn">${esc(PENALTY_LABEL[p.kind] || p.kind)}</span></td>
      <td>${esc(p.note || '—')}</td>
      <td><small class="muted">${new Date(p.created_at).toLocaleString('it-IT')}</small></td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuna penalità.</td></tr>';

  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Penalità</span><h2>${esc(name)}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label>Tipo<select id="pKind">
          ${Object.entries(PENALTY_LABEL).map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}
        </select></label>
        <label>Nota<input id="pNote" placeholder="Slow play, deck error…" /></label>
      </div>
      <button class="primary" id="pSubmit" type="button" style="width:100%;margin-top:8px">${esc(tr('Registra penalità'))}</button>
      <h3 style="margin:18px 0 6px">${esc(tr('In questo torneo'))}</h3>
      <table class="bo"><thead><tr><th>${esc(tr('Tipo'))}</th><th>${esc(tr('Nota'))}</th><th>${esc(tr('Quando'))}</th></tr></thead><tbody>${storico}</tbody></table>
      <h3 style="margin:18px 0 6px">${esc(tr('Negli altri tornei'))}</h3>
      <div id="pHistory"><p class="muted">${esc(tr('Caricamento…'))}</p></div>
      <menu><button class="secondary" value="cancel" formnovalidate>${esc(tr('Chiudi'))}</button></menu>
    </form>`;
  dlg.showModal();
  // Lo storico negli altri tornei: chi arbitra ora capisce se è recidivo.
  const loadPast = () => apiFetch(`/tournaments/${tid}/registrations/${reg.id}/penalty-history`).then((rows) => {
    $('#pHistory').innerHTML = rows.length
      ? `<table class="bo slim"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Turno'))}</th><th>${esc(tr('Tipo'))}</th><th>${esc(tr('Nota'))}</th><th>Judge</th></tr></thead><tbody>
        ${rows.map((p) => `<tr>
          <td class="full">${esc(p.tournament_name)}<br><small class="muted">${esc(fmtDate(p.starts_on))}${p.store_name ? ' · ' + esc(p.store_name) : ''}</small></td>
          <td data-label="${esc(tr('Turno'))}">${p.round_number ?? '—'}</td>
          <td><span class="pill warn">${esc(PENALTY_LABEL[p.kind] || p.kind)}</span></td>
          <td class="${p.note ? 'full' : 'blank'}">${esc(p.note || '—')}</td>
          <td data-label="Judge"><small class="muted">${esc(p.judge_name || '—')}</small></td>
        </tr>`).join('')}</tbody></table>`
      : `<p class="muted">${esc(tr('Nessuna penalità negli altri tornei.'))}</p>`;
  }).catch((err) => showFailure($('#pHistory'), err, loadPast));
  loadPast();
  $('#pSubmit').addEventListener('click', async () => {
    try {
      await apiFetch(`/tournaments/${tid}/penalties`, {
        method: 'POST',
        body: JSON.stringify({ registration_id: reg.id, kind: $('#pKind').value, note: $('#pNote').value.trim() }),
      });
      toast($('#pKind').value === 'disqualification'
        ? tr('Squalifica registrata: {nome} esce dal torneo.', { nome: name }) : tr('Penalità registrata.'));
      dlg.close();
      renderGiocatori();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

async function regAction(tid, act, rid, val) {
  const on = (val === 'true' || val === true);
  const reg = _players.find(r => String(r.id) === String(rid));
  if (!reg) return;
  // Aggiornamento ottimistico: al banco il feedback dev'essere immediato.
  // Se la chiamata fallisce si torna indietro e si dice perché.
  const prev = { payment_status: reg.payment_status, checked_in: reg.checked_in, dropped: reg.dropped };
  if (act === 'pay')     reg.payment_status = 'paid';
  if (act === 'checkin') reg.checked_in = on;
  if (act === 'drop')    reg.dropped = on;
  drawGiocatori(activeT());
  try {
    if (act === 'pay')     await apiFetch(`/tournaments/${tid}/registrations/${rid}/mark-paid`, { method: 'POST' });
    if (act === 'checkin') await apiFetch(`/tournaments/${tid}/registrations/${rid}/check-in?checked_in=${on}`, { method: 'PATCH' });
    if (act === 'drop')    await apiFetch(`/tournaments/${tid}/registrations/${rid}/drop?dropped=${on}`, { method: 'PATCH' });
  } catch (err) {
    Object.assign(reg, prev);
    if (isScreen(tabScreen(tid, 'giocatori'))) drawGiocatori(activeT());
    toast('Errore: ' + err.message);
  }
}

function toLocalInput(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtLocal(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—'
    : d.toLocaleString('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

async function saveDecklistControls(tid) {
  const raw = $('#ctlDeadline').value;
  try {
    await apiFetch(`/tournaments/${tid}/controls`, {
      method: 'PATCH',
      body: JSON.stringify({
        decklist_deadline: raw ? new Date(raw).toISOString() : null,
        decklists_public: $('#ctlDeckPub').checked,
      }),
    });
    toast('Controlli liste salvati.');
    await loadTournaments();
    render();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

const csvName = (prefix, t) =>
  `${prefix}-${String(t.name).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || t.id}.csv`;

/* Gli iscritti con le risposte alle domande: per le magliette, i tavoli, la cassa. */
function downloadPlayersCsv(t) {
  const state = (r) => (r.dropped ? 'drop' : r.waitlisted ? 'attesa' : 'iscritto');
  const header = ['Nome', 'Email', 'ID editore', 'Pagamento', 'Check-in', 'Stato', ..._fields.map((f) => f.label)];
  const rows = _players.map((r) => [
    r.player?.display_name || '', r.player_kind === 'account' ? r.player_email : (r.guardian_email || ''),
    r.wizards_account, r.payment_status,
    r.checked_in ? 'sì' : '', state(r), ..._fields.map((f) => r.answers?.[f.id] || ''),
  ]);
  downloadCsv(csvName('iscritti', t), [header, ...rows]);
}
