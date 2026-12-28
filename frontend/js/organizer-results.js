/**
 * organizer-results.js — La scheda Risultati di un torneo: classifica e premi,
 * report ufficiale, incassi e statistiche dei mazzi.
 *
 * Classifica e report erano due schede separate sugli stessi dati. La classifica
 * sta sopra: durante il torneo e quella che si guarda.
 */
import { fmtPercent, toast } from './catalog.js';
import { esc } from './escape.js';
import { orWhenMissing, showFailure } from './load-failed.js';
import { gameInfo, tiebreakerColumns } from './games.js';
import { t as tr } from './i18n.js';
import {
  $, activeId, activeT, apiFetch, csvCell, fetchAllRegs, fmtDate, money, panelWaits, startDraw, tabScreen,
} from './organizer-common.js';
import { apiDownload } from './session.js';
import { today } from './when.js';

export async function renderRisultati() {
  const onScreen = startDraw(tabScreen(activeId(), 'risultati'));
  if (!onScreen()) return;
  // Arrivando da un'altra scheda; aggiornando questa, i risultati restano in vista.
  if (!$('#metaBox')) panelWaits(tr('Caricamento…'));
  if (!await renderReport(onScreen)) return;
  await renderOfficial(onScreen);
  await renderClassifica(onScreen);
}

/** Un riquadro dei risultati che non è arrivato: gli altri restano. */
function failedPanel(err) {
  $('#panel').insertAdjacentHTML('afterbegin', '<div class="panel" style="margin-bottom:16px"></div>');
  showFailure($('#panel').firstElementChild, err, renderRisultati);
}

/* ── Report ufficiale ────────────────────────────────────
   Negli eventi dell'editore (RCQ, Store Championship, premier) o con un ID
   evento: la classifica con gli ID dei giocatori e chi ha l'invito. Chi non ha
   dato l'ID si completa da qui, perché l'invito arriva lì. */
const OFFICIAL_TYPES = new Set(['rcq', 'store_championship', 'premier']);

async function renderOfficial(onScreen) {
  const t = activeT();
  if (!onScreen() || !t || !(OFFICIAL_TYPES.has(t.event_type) || t.sanction_id || t.invites)) return;
  let report;
  try { report = await apiFetch(`/tournaments/${t.id}/official-report`); } catch (err) {
    if (onScreen()) failedPanel(err);
    return;
  }
  if (!onScreen()) return;
  const done = report.status === 'completed';
  const rows = report.rows.map((r) => `<tr>
      <td class="rank">${r.position}</td>
      <td class="full"><strong>${esc(r.name)}</strong></td>
      <td data-label="${esc(report.publisher_id_label)}">${r.publisher_id ? `<span class="handle">${esc(r.publisher_id)}</span>`
        : `<form class="toolbar" data-fix-id="${r.registration_id}">
            <input required maxlength="80" placeholder="${esc(tr('manca'))}" style="width:150px" />
            <button class="mini-button" type="submit">${esc(tr('Salva'))}</button></form>`}</td>
      <td data-label="${esc(tr('V/S/P'))}">${esc(r.record)}</td>
      <td data-label="${esc(tr('Punti'))}">${r.points}</td>
      <td class="act">${r.invited ? `<span class="pill ok">${esc(tr('Invito'))}</span>` : ''}</td>
    </tr>`).join('') || `<tr><td colspan="6" class="muted">${esc(tr('Ancora nessun giocatore in classifica.'))}</td></tr>`;
  const missing = report.missing_ids.length
    ? `<div class="bo-warning warn" style="margin-bottom:8px"><span class="bo-warning-icon" aria-hidden="true">⚠</span>
        <span class="bo-warning-text">${esc(tr('Senza {id}: {nomi}.', { id: report.publisher_id_label, nomi: report.missing_ids.join(', ') }))}</span></div>` : '';
  $('#panel').insertAdjacentHTML('afterbegin', `<div class="panel" style="margin-bottom:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Report ufficiale'))}</h3>
      <button class="secondary" id="officialCsv" type="button">${esc(tr('Scarica CSV'))}</button>
    </div>
    <p class="muted" style="margin:0 0 10px">${esc(report.sanction_label)}: <strong>${esc(report.sanction_id || tr('non indicato (Impostazioni)'))}</strong>
      · ${esc(tr('{n} giocatori', { n: report.players }))} · ${esc(report.rounds === 1 ? tr('1 turno') : tr('{n} turni', { n: report.rounds }))}
      · ${esc(!report.invites ? tr('nessun invito') : report.invites === 1 ? tr('invito al primo classificato') : tr('inviti ai primi {n}', { n: report.invites }))}
      ${done ? '' : ` · ${esc(tr('gli inviti si assegnano a torneo concluso'))}`}</p>
    ${missing}
    <div class="table-scroll"><table class="bo slim"><thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th>
      <th>${esc(report.publisher_id_label)}</th><th>${esc(tr('V/S/P'))}</th><th>${esc(tr('Punti'))}</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
  </div>`);
  $('#officialCsv').addEventListener('click', async () => {
    try {
      await apiDownload(`/tournaments/${t.id}/official-report.csv`, `report-${report.sanction_id || t.id}.csv`);
    } catch (err) { toast(err.message); }
  });
  $('#panel').querySelectorAll('[data-fix-id]').forEach((form) => form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/registrations/${form.dataset.fixId}/publisher-id`, {
        method: 'PUT', body: JSON.stringify({ publisher_id: form.querySelector('input').value.trim() }),
      });
      renderRisultati();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/* ── CLASSIFICA ──────────────────────────────────────── */
async function renderClassifica(onScreen) {
  const t = activeT();
  if (!onScreen() || !t) return;
  let standings;
  let regs;
  let teamRows;
  try {
    [standings, regs, teamRows] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/standings`).then((s) => s || []),
      // I premi non stanno nella classifica pubblica: vengono dagli iscritti.
      t.can_manage ? fetchAllRegs(t.id) : [],
      (t.team_size || 1) > 1 ? apiFetch(`/tournaments/${t.id}/team-standings`) : [],
    ]);
  } catch (err) {
    if (onScreen()) failedPanel(err);
    return;
  }
  const prizeOf = new Map(regs.map((r) => [r.id, r]));
  // Ogni gioco ha i suoi spareggi, nell'ordine in cui contano.
  const columns = tiebreakerColumns((await gameInfo(t.game))?.tiebreakers);
  const rows = standings.map(s => `
    <tr>
      <td class="rank">${s.position}</td>
      <td class="full"><strong>${esc(s.name)}</strong></td>
      <td data-label="${esc(tr('Punti'))}">${s.points}</td>
      <td data-label="${esc(tr('V/S/P'))}">${esc(s.record)}</td>
      ${columns.map((c) => `<td data-label="${esc(c.label)}">${fmtPercent(s[c.key])}</td>`).join('')}
      ${t.can_manage ? `<td class="act">${prizeCell(prizeOf.get(s.registration_id))}</td>` : ''}
    </tr>`).join('') || `<tr><td colspan="${5 + columns.length}" class="muted">Nessun dato: genera un turno e inserisci i risultati.</td></tr>`;
  let teamHtml = '';
  if ((t.team_size || 1) > 1) {
    teamHtml = `<div class="panel" style="margin-bottom:16px"><h3>${esc(tr('Classifica a squadre'))}</h3>
      <table class="bo slim"><thead><tr><th>#</th><th>${esc(tr('Squadra'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('V/S/P'))}</th><th>OMW%</th><th>${esc(tr('Posti vinti'))}</th></tr></thead>
      <tbody>${teamRows.map((r) => `<tr><td class="rank">${r.position}</td><td class="full"><strong>${esc(r.name)}</strong></td><td data-label="${esc(tr('Punti'))}">${r.points}</td><td data-label="${esc(tr('V/S/P'))}">${esc(r.record)}</td><td data-label="OMW%">${fmtPercent(r.opponent_match_win_percentage)}</td><td data-label="${esc(tr('Posti vinti'))}">${r.seat_wins}</td></tr>`).join('')
        || `<tr><td colspan="6" class="muted">${esc(tr('Nessun incontro concluso.'))}</td></tr>`}</tbody></table></div>`;
  }
  const html = `${teamHtml}<div class="panel" style="margin-bottom:16px"><h3>${esc(tr('Classifica'))}</h3>
    <table class="bo slim"><thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('V/S/P'))}</th>
      ${columns.map((c) => `<th>${esc(c.label)}</th>`).join('')}${t.can_manage ? `<th>${esc(tr('Premio'))}</th>` : ''}</tr></thead><tbody>${rows}</tbody></table></div>
    ${t.can_manage ? '<div id="eventMeta" style="margin-bottom:16px"></div>' : ''}`;
  if (!onScreen()) return;
  $('#panel').insertAdjacentHTML('afterbegin', html);
  if (t.can_manage) loadMetaStats(t.id, $('#eventMeta'));
  $('#panel').querySelectorAll('[data-prize]').forEach((b) => b.addEventListener('click', () => togglePrize(t, b)));
}

/* Il premio consegnato: cosa e quando. Chi l'ha dato resta nel registro. */
function prizeCell(reg) {
  if (!reg) return '';
  if (reg.prize_given_at) {
    return `<span class="pill ok">✓ ${esc(reg.prize_note || tr('consegnato'))}</span>
      <button class="mini-button" data-prize="${reg.id}" data-given="1" type="button">${esc(tr('Annulla'))}</button>`;
  }
  return `<button class="mini-button" data-prize="${reg.id}" type="button">${esc(tr('Consegna'))}</button>`;
}

async function togglePrize(t, button) {
  const given = button.dataset.given !== '1';
  let note = '';
  if (given) {
    note = prompt(tr('Cosa gli consegni? (es. "3 buste", "20 € di credito")'), '');
    if (note === null) return;
  } else if (!confirm(tr('Annullare la consegna del premio?'))) {
    return;
  }
  try {
    await apiFetch(`/tournaments/${t.id}/registrations/${button.dataset.prize}/prize`, {
      method: 'PUT', body: JSON.stringify({ given, note: note.trim() }),
    });
    toast(given ? tr('Premio segnato come consegnato.') : tr('Consegna annullata.'));
    renderRisultati();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* ── REPORT ──────────────────────────────────────────── */
async function renderReport(onScreen) {
  let reports;
  try {
    reports = await apiFetch('/tournaments/reports/mine').catch(orWhenMissing([]));
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderRisultati);
    return false;
  }
  if (!onScreen()) return false;
  const totRev = reports.reduce((s, r) => s + r.revenue_cents, 0);
  const totPlayers = reports.reduce((s, r) => s + r.registrations, 0);
  const rows = reports.map(r => `
    <tr>
      <td class="full"><strong>${esc(r.tournament_name)}</strong><br><small class="muted">${esc(r.format)} · ${fmtDate(r.starts_on)}</small></td>
      <td data-label="${esc(tr('Iscritti'))}">${r.registrations}</td>
      <td data-label="${esc(tr('Paganti'))}">${r.paid_count}</td>
      <td data-label="${esc(tr('Incasso'))}">${money(r.revenue_cents, r.currency)}</td>
      <td class="act"><button class="secondary" data-meta="${r.tournament_id}" type="button">Meta</button></td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">Nessun torneo.</td></tr>';
  $('#panel').innerHTML = `
    <div class="bo-grid" style="margin-bottom:14px">
      <div class="panel" style="text-align:center"><small class="muted">Incasso totale</small><div style="font-size:1.5rem;font-weight:bold">${money(totRev)}</div></div>
      <div class="panel" style="text-align:center"><small class="muted">Presenze totali</small><div style="font-size:1.5rem;font-weight:bold">${totPlayers}</div></div>
      <div class="panel" style="text-align:center"><small class="muted">Tornei</small><div style="font-size:1.5rem;font-weight:bold">${reports.length}</div></div>
    </div>
    <div class="panel"><div class="bo-head"><h3>Report incassi</h3>
      <button class="secondary" id="repCsv" type="button">${esc(tr('Scarica CSV'))}</button></div>
      <table class="bo slim"><thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Iscritti'))}</th><th>${esc(tr('Paganti'))}</th><th>${esc(tr('Incasso'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
    <div id="metaBox" style="margin-top:16px"></div>`;
  $('#repCsv').addEventListener('click', () => downloadReportCsv(reports));
  $('#panel').querySelectorAll('[data-meta]').forEach(btn =>
    btn.addEventListener('click', async () => {
      const report = reports.find((r) => String(r.tournament_id) === btn.dataset.meta);
      await loadMetaStats(btn.dataset.meta, $('#metaBox'), ` · ${report.tournament_name}`);
      $('#metaBox')?.scrollIntoView({ block: 'nearest' });   // sta sotto la tabella, spesso fuori dallo schermo
    }));
  return true;
}

/* #41 Statistiche meta: archetipi più giocati + win rate per archetipo. */
async function loadMetaStats(tid, box, name = '') {
  box.innerHTML = '<div class="panel">Carico statistiche meta…</div>';
  let stats = [];
  try { stats = (await apiFetch(`/tournaments/${tid}/meta-stats`)) || []; }
  catch (err) { showFailure(box.firstElementChild, err, () => loadMetaStats(tid, box, name)); return; }
  if (!stats.length) { box.innerHTML = '<div class="panel muted">Nessun dato meta per questo torneo.</div>'; return; }
  const rows = stats.map(s => `
    <tr>
      <td class="full"><strong>${esc(s.archetype)}</strong></td>
      <td data-label="${esc(tr('Giocatori'))}">${s.players}</td>
      <td data-label="${esc(tr('V/S/P'))}">${s.wins}/${s.losses}/${s.draws}</td>
      <td data-label="${esc(tr('% vittorie'))}">${fmtPercent(s.win_rate)}</td>
    </tr>`).join('');
  box.innerHTML = `<div class="panel"><h3>${esc(tr('Statistiche meta') + name)}</h3>
    <table class="bo slim"><thead><tr><th>${esc(tr('Archetipo'))}</th><th>${esc(tr('Giocatori'))}</th><th>${esc(tr('V/S/P'))}</th><th style="white-space:nowrap">${esc(tr('% vittorie'))}</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`;
}

/* Genera e scarica il report incassi in CSV (lato client). */
function downloadReportCsv(reports) {
  const header = ['Torneo', 'Formato', 'Data', 'Iscritti', 'Paganti', 'Incasso', 'Valuta'];
  const lines = [header.join(',')];
  for (const r of reports) {
    lines.push([r.tournament_name, r.format, r.starts_on, r.registrations, r.paid_count,
                (r.revenue_cents / 100).toFixed(2), r.currency].map(csvCell).join(','));
  }
  const blob = new Blob(['﻿' + lines.join('\n')], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = `report-incassi-${today()}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
