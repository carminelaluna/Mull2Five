/**
 * my-history.js — Lo storico dei tornei giocati, nella pagina Iscrizioni.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { apiFetch } from './my-common.js';
import { isMultiplayer, opponentsOf, seatNumber, seatsOf } from './table-seats.js';
import { tournamentRef } from './tournament-link.js';
import { dayText } from './when.js';

/* ── Storico tornei (tornei conclusi a cui ho partecipato) ──
   La tabella e un indice: piazzamento e record stanno li, il resto — i round
   giocati, con avversario e punteggio — si apre cliccando la riga. */
let _history = [];
let _showDeck = () => {};   // apre la propria lista: la finestra è della pagina

export async function loadHistory(showDeck) {
  _showDeck = showDeck;
  const box = document.querySelector('#historyList');
  if (!box) return;
  try {
    _history = ((await apiFetch('/tournaments/me/history')) || []).filter((r) => r.status === 'completed');
    if (!_history.length) { box.innerHTML = '<p class="empty">Nessun torneo concluso ancora.</p>'; return; }
    box.innerHTML = `<div class="table-scroll"><table class="data-table history-table" style="width:100%">
      <thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Data'))}</th><th>${esc(tr('Formato'))}</th><th>${esc(tr('Piazzamento'))}</th><th>${esc(tr('Record'))}</th><th>${esc(tr('Punti'))}</th></tr></thead>
      <tbody>${_history.map(r => `<tr data-tid="${r.tournament_id}" tabindex="0" role="button">
        <td class="h-name"><strong>${esc(r.tournament_name)}</strong></td>
        <td class="h-day">${esc(dayText(r.starts_on))}</td>
        <td class="h-format">${esc(r.format)}</td>
        <td class="h-place">${r.placement ? `${r.placement}°` : '—'}</td>
        <td class="h-record">${esc(r.record || '—')}</td>
        <td class="h-points"><strong>${r.points}</strong></td>
      </tr>`).join('')}</tbody></table></div>`;

    box.querySelectorAll('[data-tid]').forEach(tr => {
      const open = () => showTournamentDetail(+tr.dataset.tid);
      tr.addEventListener('click', open);
      // Con tabindex la riga e raggiungibile da tastiera: deve anche attivarsi.
      tr.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
      });
    });
  } catch (err) { showFailure(box, err, () => loadHistory(showDeck)); }
}

/** Com'è andata a me, a un tavolo da tre o da quattro: chi ha perso a tavolino ha perso anche se è patta. */
function seatOutcome(p, seat) {
  if (seatsOf(p)[seat - 1].lost) return 'lost';
  if (!p.result) return '';
  return !p.winner_seat ? 'draw' : p.winner_seat === seat ? 'won' : 'lost';
}

export function matchRow(round, pairing, myRegId) {
  const isA = pairing.player_a_registration_id === myRegId;
  const opponent = opponentsOf(pairing, myRegId);
  if (!opponent) {
    return `<tr><td>${round.number}</td><td>—</td><td class="muted">BYE</td>
      <td><span class="badge ok">Vittoria</span></td></tr>`;
  }
  const mine = isA ? pairing.match_wins_a : pairing.match_wins_b;
  const theirs = isA ? pairing.match_wins_b : pairing.match_wins_a;
  const table = isMultiplayer(pairing);
  const outcome = table ? seatOutcome(pairing, seatNumber(pairing, myRegId))
    : !pairing.result ? '' : mine > theirs ? 'won' : mine < theirs ? 'lost' : 'draw';
  const [cls, label] = { won: ['ok', tr('Vittoria')], lost: ['warn', tr('Sconfitta')], draw: ['', tr('Patta')] }[outcome] || [];
  const esito = label ? `<span class="badge ${cls}">${esc(label)}${table ? '' : ` ${mine} – ${theirs}`}</span>` : '<span class="muted">—</span>';
  return `<tr>
    <td>${round.number}</td>
    <td>T${pairing.table_number}</td>
    <td><strong>${esc(opponent)}</strong></td>
    <td>${esito}</td>
  </tr>`;
}

async function showTournamentDetail(tid) {
  const row = _history.find(r => r.tournament_id === tid);
  const body = document.querySelector('#historyBody');
  document.querySelector('#historyTitle').textContent = row?.tournament_name || 'Torneo';
  document.querySelector('#historyFull').href = `event.html?id=${row ? tournamentRef(row) : tid}`;
  body.innerHTML = '<p class="empty">Caricamento…</p>';
  const dialog = document.querySelector('#historyDialog');
  if (!dialog.open) dialog.showModal();

  const stats = `<div class="profile-stats" style="margin-bottom:18px">
    <div class="profile-stat"><strong>${row?.placement ? row.placement + '°' : '—'}</strong><span>piazzamento</span></div>
    <div class="profile-stat"><strong>${esc(row?.record || '—')}</strong><span>${esc(tr('V/S/P'))}</span></div>
    <div class="profile-stat"><strong>${row?.points ?? 0}</strong><span>punti</span></div>
    <div class="profile-stat"><strong>${esc(row?.format || '—')}</strong><span>formato</span></div>
  </div>`;

  let rounds = [];
  let reg = null;
  try {
    [rounds, reg] = await Promise.all([
      apiFetch(`/tournaments/${tid}/my-pairings`),
      apiFetch(`/tournaments/${tid}/my-registration`),
    ]);
  } catch (err) {
    body.innerHTML = `${stats}<div></div>`;
    showFailure(body.lastElementChild, err, () => showTournamentDetail(tid));
    return;
  }

  const four = (rounds || []).some((round) => round.pairings?.some(isMultiplayer));
  const rows = (rounds || [])
    .sort((a, b) => a.number - b.number)
    .flatMap(round => (round.pairings || [])
      .filter((p) => seatNumber(p, reg.id))
      .map(p => matchRow(round, p, reg.id)))
    .join('');

  body.innerHTML = stats + (rows
    ? `<h3 style="margin:0 0 8px">${esc(tr('I tuoi match'))}</h3>
       <table class="data-table" style="width:100%">
         <thead><tr><th>${esc(tr('Turno'))}</th><th>${esc(tr('Tavolo'))}</th><th>${esc(four ? tr('Avversari') : tr('Avversario'))}</th><th>${esc(tr('Esito'))}</th></tr></thead>
         <tbody>${rows}</tbody>
       </table>`
    : '<p class="empty">Nessun match registrato per questo torneo.</p>');
  // La propria lista resta a portata anche se il torneo non le ha rese pubbliche.
  if (reg?.decklist_status && reg.decklist_status !== 'missing') {
    body.insertAdjacentHTML('beforeend', `<p><button class="secondary" type="button" data-my-deck>${esc(tr('Vedi la mia lista'))}</button></p>`);
    body.querySelector('[data-my-deck]').addEventListener('click', () => _showDeck(tid, row?.tournament_name || '', reg.decklist_formats?.[0] || ''));
  }
}
