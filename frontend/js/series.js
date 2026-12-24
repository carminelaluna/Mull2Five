/**
 * series.js — Pagina pubblica di un circuito: classifica cumulativa e tappe.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { publicGet, esc, eventTile, fmtDate, updateAuthNav } from './catalog.js';
import { bigName } from './escape.js';
import { t as tr } from './i18n.js';
import { showMissing, showPageFailure } from './load-failed.js';

const $ = (s) => document.querySelector(s);

function leaderboardTable(rows, threshold) {
  if (!rows.length) return '<p class="empty">Ancora nessun punto assegnato.</p>';
  const body = rows.map((r) => {
    const qualified = threshold != null && r.points >= threshold;
    return `<tr>
      <td><span class="pos-badge${r.position === 1 ? ' first' : ''}">${r.position}</span></td>
      <td class="col-name">${esc(r.player_name)}
        ${qualified ? '<span class="col-sub dist-badge">Qualificato</span>' : ''}</td>
      <td><strong>${r.points}</strong></td>
      <td>${r.wins}/${r.losses}/${r.draws}</td>
      <td>${r.tournaments_played}</td>
    </tr>`;
  }).join('');
  return `<table class="results-table compact-table">
    <thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('V/S/P'))}</th><th>${esc(tr('Tappe'))}</th></tr></thead>
    <tbody>${body}</tbody>
  </table>`;
}

async function load() {
  const slug = new URLSearchParams(location.search).get('c');
  const host = $('#seriesProfile');
  if (!slug) { showMissing(host, tr('Circuito non indicato.')); return; }

  let data;
  try {
    data = await publicGet(`/seasons/by-slug/${encodeURIComponent(slug)}`);
  } catch (err) {
    showPageFailure(host, err, load);
    return;
  }

  const s = data.season;
  document.title = `${s.name} — Mull2Five`;
  const period = s.starts_on || s.ends_on ? `${fmtDate(s.starts_on)} → ${fmtDate(s.ends_on)}` : '';

  host.innerHTML = `
    <div class="profile-head">
      <div style="flex:1;min-width:240px">
        <span class="eyebrow">${esc(s.is_active ? tr('Circuito · in corso') : tr('Circuito · concluso'))}</span>
        ${bigName(s.name)}
        ${s.description ? `<p style="color:var(--muted);margin:0">${esc(s.description)}</p>` : ''}
        ${period ? `<div class="tile-meta" style="margin-top:8px"><span>${esc(period)}</span></div>` : ''}
        <div class="profile-stats">
          <div class="profile-stat"><strong>${s.tournament_count}</strong><span>${esc(s.tournament_count === 1 ? tr('tappa') : tr('tappe'))}</span></div>
          <div class="profile-stat"><strong>${s.points_win}</strong><span>${esc(tr('punti a vittoria'))}</span></div>
          <div class="profile-stat"><strong>${s.points_draw}</strong><span>${esc(tr('punti a pareggio'))}</span></div>
          ${s.points_participation
            ? `<div class="profile-stat"><strong>${s.points_participation}</strong><span>${esc(tr('punti a tappa'))}</span></div>`
            : ''}
          ${s.points_champion_bonus
            ? `<div class="profile-stat"><strong>+${s.points_champion_bonus}</strong><span>bonus vincitore</span></div>`
            : ''}
          ${s.points_undefeated_bonus
            ? `<div class="profile-stat"><strong>+${s.points_undefeated_bonus}</strong><span>bonus imbattuto</span></div>`
            : ''}
          ${s.drop_worst_scores
            ? `<div class="profile-stat"><strong>−${s.drop_worst_scores}</strong><span>${esc(tr('peggiori scartati oltre {m} tappe', { m: s.drop_above_tournaments }))}</span></div>`
            : ''}
          ${s.qualification_threshold != null
            ? `<div class="profile-stat"><strong>${s.qualification_threshold}</strong><span>soglia qualificazione</span></div>`
            : ''}
        </div>
      </div>
    </div>

    <section class="rail">
      <div class="rail-head"><h2>${esc(tr('Classifica'))}</h2></div>
      <div class="panel" style="padding:4px 8px">
        ${leaderboardTable(data.leaderboard, s.qualification_threshold)}
      </div>
    </section>

    <section class="rail">
      <div class="rail-head"><h2>${esc(tr('Tappe'))}</h2></div>
      ${data.tournaments.length
        ? `<div class="public-events-grid">${data.tournaments.map(eventTile).join('')}</div>`
        : '<p class="empty">Nessuna tappa collegata.</p>'}
    </section>`;
}

onReady(() => { updateAuthNav(); load(); });
