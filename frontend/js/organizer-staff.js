/**
 * organizer-staff.js — La scheda Staff di un torneo.
 *
 * La catena di comando di una singola tappa: l'organizzatore nomina il
 * capojudge, il capojudge nomina i judge sotto di lui. Chi ha un incarico
 * sulla manifestazione ce l'ha gia qui e non va rinominato.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { $, activeT, apiFetch, registrationOnly, render, startDraw, tabScreen } from './organizer-common.js';
import { tournamentRef } from './tournament-link.js';

export async function renderStaff() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'staff'));
  if (!onScreen()) return;
  $('#panel').innerHTML = '<p class="empty">Caricamento staff…</p>';

  let members = [];
  let myRole = 'none';
  try {
    [members, myRole] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/staff`),
      apiFetch(`/tournaments/${t.id}/my-role`).then((r) => r?.role || 'none'),
    ]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderStaff);
    return;
  }
  if (!onScreen()) return;

  // Promuovere e degradare spetta al solo organizzatore: il capojudge non si
  // sceglie un successore. Nominare judge invece lo fa anche lui.
  const isOrganizer = myRole === 'organizer';
  const possoNominare = ['organizer', 'head_judge'].includes(myRole);
  const hasHeadJudge = members.some((m) => m.role === 'head_judge');

  const rows = members.map((m) => `
    <tr>
      <td><strong>${esc(m.display_name)}</strong><br><small class="muted">${esc(m.email)}</small></td>
      <td><span class="pill ${m.role === 'head_judge' ? 'ok' : ''}">
        ${m.role === 'head_judge' ? 'capojudge' : 'judge'}</span></td>
      <td class="row-actions">
        ${isOrganizer ? `<button class="mini-button" data-promote="${m.id}"
          data-to="${m.role === 'head_judge' ? 'judge' : 'head_judge'}" type="button">
          ${m.role === 'head_judge' ? 'Degrada a judge' : 'Promuovi a capojudge'}</button>` : ''}
        ${(isOrganizer || m.role !== 'head_judge')
          ? `<button class="mini-button" data-drop="${m.id}" type="button" style="color:var(--danger)">${esc(tr('Rimuovi'))}</button>`
          : ''}
      </td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">Nessuno nello staff di questa tappa.</td></tr>';

  const avviso = isOrganizer && hasHeadJudge
    ? '<p class="muted" style="margin:8px 0 0;font-size:.82rem">Di capojudge ne vale uno: degrada o rimuovi quello attuale prima di nominarne un altro.</p>'
    : '';

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Staff della tappa'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">
        L'organizzatore nomina il capojudge, uno solo per torneo; il capojudge nomina
        i judge. Chi ha un incarico sulla manifestazione lo ha già qui e non compare
        in questo elenco.</p>
      <table class="bo people"><thead><tr><th>${esc(tr('Persona'))}</th><th>${esc(tr('Ruolo'))}</th><th></th></tr></thead>
        <tbody>${rows}</tbody></table>

      ${possoNominare ? `
        <form id="stForm" class="bo-grid" style="margin-top:12px">
          <label>Email<input id="stEmail" type="email" required placeholder="judge@email.com" /></label>
          <label>Ruolo<select id="stRole">
            <option value="judge">Judge</option>
            <option value="scorekeeper">${esc(tr('Scorekeeper'))}</option>
            ${isOrganizer && !hasHeadJudge ? '<option value="head_judge">Capojudge</option>' : ''}
          </select></label>
          <button class="primary" type="submit">${esc(tr('Nomina'))}</button>
        </form>${avviso}`
        : '<p class="muted" style="margin-top:12px;font-size:.85rem">Solo organizzatore e capojudge nominano staff.</p>'}
      ${registrationOnly(t) ? '' : `<p class="muted" style="margin:12px 0 0;font-size:.85rem">
        ${esc(tr('Nel back-office i judge non entrano: la Regia la aprono da qui, col loro account.'))}
        <a class="secondary-link" href="control.html?t=${tournamentRef(t)}" target="_blank" rel="noopener">${esc(`${location.host}/control.html?t=${tournamentRef(t)}`)}</a></p>`}
    </div>`;

  $('#stForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch(`/tournaments/${t.id}/staff`, { method: 'POST', body: JSON.stringify({
        email: $('#stEmail').value.trim(), role: $('#stRole').value,
      })});
      toast('Nominato.');
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#panel').querySelectorAll('[data-promote]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/tournaments/${t.id}/staff/${b.dataset.promote}`, {
          method: 'PATCH', body: JSON.stringify({ role: b.dataset.to }),
        });
        toast('Ruolo aggiornato.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#panel').querySelectorAll('[data-drop]').forEach((b) =>
    b.addEventListener('click', async () => {
      try {
        await apiFetch(`/tournaments/${t.id}/staff/${b.dataset.drop}`, { method: 'DELETE' });
        toast('Rimosso.');
        render();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
}
