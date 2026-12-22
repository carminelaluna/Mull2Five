/**
 * organizer-teams.js — Squadre e pod di draft, sotto la tabella della scheda
 * Giocatori.
 *
 * Dopo una modifica si ridisegna tutta la scheda: come, lo dice organizer-players.js
 * con `reload`.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { $, apiFetch, loadTournaments, registrationOnly } from './organizer-common.js';

/* ── Squadre ─────────────────────────────────────────────
   Nei tournaments a squadre ogni squadra ha 2 o 3 posti: a ogni turno il posto A
   gioca contro il posto A avversario, e così via. Giocano le squadre complete. */
export const SEAT_LETTER = (seat) => 'ABC'[seat - 1] || String(seat || '');

export async function renderTeams(t, players, reload) {
  const box = $('#teamsBox');
  if (!box) return;
  if ((t.team_size || 1) < 2) { box.innerHTML = ''; return; }
  let teams;
  try { teams = await apiFetch(`/tournaments/${t.id}/teams`); } catch (err) { showFailure(box, err, () => renderTeams(t, players, reload)); return; }
  if (!box.isConnected) return;
  const editable = t.can_manage && ['draft', 'published'].includes(t.status);
  const seats = Array.from({ length: t.team_size }, (_, i) => i + 1);
  const taken = new Set(teams.flatMap((team) => team.members.map((m) => m.registration_id)));
  const free = players.filter((r) => !r.dropped && !r.waitlisted && !taken.has(r.id));
  const seatCell = (team, seat) => {
    const member = team.members.find((m) => m.seat === seat);
    if (!editable) return esc(member?.name || '—');
    return `<select data-team="${team.id}" data-seat="${seat}">
      <option value="">—</option>
      ${member ? `<option value="${member.registration_id}" selected>${esc(member.name)}</option>` : ''}
      ${free.map((r) => `<option value="${r.id}">${esc(r.player?.display_name || r.player_email)}</option>`).join('')}
    </select>`;
  };
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Squadre ({n})', { n: teams.length }))}</h3>
      ${editable ? `<form id="teamForm" class="toolbar">
        <input id="teamName" required maxlength="120" placeholder="${esc(tr('Nome della squadra'))}" style="width:220px" />
        <button class="primary" type="submit">${esc(tr('Aggiungi squadra'))}</button>
      </form>` : ''}
    </div>
    <p class="muted" style="margin:0 0 8px;font-size:.85rem">${esc(tr("A ogni turno il posto A gioca contro il posto A della squadra avversaria, e così via: vince l'incontro chi vince più posti. Giocano solo le squadre complete."))}</p>
    <div class="table-scroll"><table class="bo people">
      <thead><tr><th>${esc(tr('Squadra'))}</th>${seats.map((s) => `<th>${esc(tr('Posto {x}', { x: SEAT_LETTER(s) }))}</th>`).join('')}<th></th></tr></thead>
      <tbody>${teams.map((team) => `<tr>
        <td><strong>${esc(team.name)}</strong> ${team.complete ? '' : `<span class="pill warn">${esc(tr('incompleta'))}</span>`}</td>
        ${seats.map((s) => `<td data-label="${esc(tr('Posto {x}', { x: SEAT_LETTER(s) }))}">${seatCell(team, s)}</td>`).join('')}
        <td class="row-actions">${editable ? `<button class="mini-button danger" data-drop-team="${team.id}" type="button">${esc(tr('Elimina'))}</button>` : ''}</td>
      </tr>`).join('') || `<tr><td colspan="${seats.length + 2}" class="muted">${esc(tr('Nessuna squadra: aggiungine una.'))}</td></tr>`}</tbody>
    </table></div>
  </div>`;
  $('#teamForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/teams`, { method: 'POST', body: JSON.stringify({ name: $('#teamName').value.trim() }) });
      reload();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  box.querySelectorAll('[data-seat]').forEach((sel) => sel.addEventListener('change', async () => {
    try {
      await apiFetch(`/tournaments/${t.id}/teams/${sel.dataset.team}/seats/${sel.dataset.seat}`, {
        method: 'PUT', body: JSON.stringify({ registration_id: +sel.value || null }),
      });
      reload();
    } catch (err) { toast('Errore: ' + err.message); reload(); }
  }));
  box.querySelectorAll('[data-drop-team]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Eliminare la squadra? I suoi giocatori restano iscritti, senza squadra.'))) return;
    try {
      await apiFetch(`/tournaments/${t.id}/teams/${b.dataset.dropTeam}`, { method: 'DELETE' });
      reload();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/* ── Pod di draft ────────────────────────────────────────
   Per un draft i giocatori si dividono in pod (di solito da 8) e si siedono
   in ordine: al primo turno si gioca contro chi siede di fronte, dentro il pod. */
export async function renderPods(t, reload) {
  const box = $('#podsBox');
  if (!box) return;
  const draftLike = /draft/i.test(t.format || '') || t.pod_size > 0;
  if (!draftLike || registrationOnly(t)) { box.innerHTML = ''; return; }
  let pods;
  try { pods = await apiFetch(`/tournaments/${t.id}/pods`); } catch (err) { showFailure(box, err, () => renderPods(t, reload)); return; }
  if (!box.isConnected) return;
  const editable = t.can_manage && ['draft', 'published'].includes(t.status);
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Pod di draft'))}</h3>
      <div class="toolbar">
        ${editable ? `<label>${esc(tr('Giocatori per pod'))} <select id="podSize" style="min-width:72px">
          ${[6, 7, 8, 9, 10, 12].map((n) => `<option value="${n}"${n === (t.pod_size || 8) ? ' selected' : ''}>${n}</option>`).join('')}
        </select></label>
        <button class="primary" id="podMake" type="button">${esc(pods.length ? tr('Rifai i pod') : tr('Crea i pod'))}</button>
        ${pods.length ? `<button class="secondary" id="podClear" type="button">${esc(tr('Togli'))}</button>` : ''}` : ''}
        ${pods.length ? `<button class="secondary" id="podPrint" type="button">${esc(tr('Stampa'))}</button>` : ''}
      </div>
    </div>
    <p class="muted" style="margin:0;font-size:.85rem">${esc(tr('I pod si fanno con chi è pronto a giocare (pagato, presente, con la lista se serve), prima di avviare il torneo. Al primo turno si gioca contro chi siede di fronte, poi svizzera dentro il pod.'))}</p>
    ${pods.length ? `<div class="pod-grid" id="podGrid">${pods.map((p) => `<div class="pod-card">
      <h4>${esc(tr('Pod {n}', { n: p.pod }))}</h4>
      <ol>${p.players.map((s) => `<li value="${s.seat}">${esc(s.name)}</li>`).join('')}</ol>
    </div>`).join('')}</div>` : ''}
  </div>`;
  $('#podMake')?.addEventListener('click', async () => {
    if (pods.length && !confirm(tr('Rifare i pod? Posti e gruppi cambiano.'))) return;
    try {
      await apiFetch(`/tournaments/${t.id}/pods`, { method: 'POST', body: JSON.stringify({ pod_size: +$('#podSize').value }) });
      await loadTournaments();
      reload();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#podClear')?.addEventListener('click', async () => {
    try {
      await apiFetch(`/tournaments/${t.id}/pods`, { method: 'DELETE' });
      await loadTournaments();
      reload();
    } catch (err) { toast('Errore: ' + err.message); }
  });
  $('#podPrint')?.addEventListener('click', () => {
    const w = window.open('', '_blank');
    if (!w) { toast(tr('Il browser ha bloccato la finestra di stampa.')); return; }
    w.document.write(`<!doctype html><title>${esc(t.name)} — pod</title>
      <style>body{font-family:sans-serif;padding:24px} .pod{break-inside:avoid;margin-bottom:24px}
      h1{font-size:20px} h2{font-size:16px;margin:0 0 6px} ol{margin:0;padding-left:24px;line-height:1.7}</style>
      <h1>${esc(t.name)}</h1>
      ${pods.map((p) => `<div class="pod"><h2>${esc(tr('Pod {n}', { n: p.pod }))}</h2><ol>${p.players.map((s) => `<li value="${s.seat}">${esc(s.name)}</li>`).join('')}</ol></div>`).join('')}`);
    w.document.close();
    w.print();
  });
}
