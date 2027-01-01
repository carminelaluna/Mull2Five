import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { apiGet, fmtPercent, getSession, toast, updateAuthNav } from './catalog.js';
import { bigName, esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showMissing, showPageFailure } from './load-failed.js';
import { dayText } from './when.js';
import { askElo, drawElo } from './my-elo.js';
import { renderProfileTabs } from './profile-tabs.js';
import { tournamentRef } from './tournament-link.js';

const params    = new URLSearchParams(location.search);
// URL: /player.html?p=abc123 (mai l'email). Senza codice, chi è entrato vede il suo.
const PUBLIC_ID = params.get('p') || getSession()?.pid || '';
const OWN = PUBLIC_ID && PUBLIC_ID === getSession()?.pid;

/* ── Load profile ─────────────────────────────────────── */
async function loadProfile() {
  const container = document.querySelector('#playerProfile');
  if (!PUBLIC_ID) { showMissing(container, tr('Profilo non trovato')); return; }

  try {
    /* Profilo pubblico calcolato dal backend (solo tornei con classifica pubblica) */
    const [profile, elo] = await Promise.all([
      apiGet(`/tournaments/players/${encodeURIComponent(PUBLIC_ID)}/public-history`),
      OWN ? askElo() : null,
    ]);
    const playerName = profile.display_name || 'Giocatore';
    const totalW = profile.wins, totalD = profile.draws, totalL = profile.losses;
    const totalPts = profile.total_points, totalTournaments = profile.tournaments_played;

    // Inviti dei programmi ufficiali (un RCQ vinto, per esempio).
    const invites = (profile.rows || []).filter((r) => r.invited).length;
    const winPct = (totalW+totalD+totalL) > 0 ? Math.round(totalW/(totalW+totalD+totalL)*100) : 0;
    const initials = playerName.split(' ').map(w=>w[0]).slice(0,2).join('').toUpperCase();
    const isOrganizer = profile.role === 'organizer' || profile.role === 'admin';
    const organized = profile.organized || [];

    const tableRows = (profile.rows || []).map(r => `
      <tr>
        <td class="h-name"><strong>${esc(r.tournament_name)}</strong></td>
        <td class="h-format">${esc(r.format)}</td>
        <td class="h-day">${esc(dayText(r.starts_on))}</td>
        <td class="h-place"><strong>${r.placement ? r.placement + '°' : '—'}</strong>${r.invited ? ' <span class="badge ok">Invito</span>' : ''}</td>
        <td class="h-points"><strong>${r.points}</strong></td>
        <td class="h-record">${esc(r.record || '—')}</td>
      </tr>`).join('');

    /* Dove vince davvero: la percentuale complessiva nasconde il formato in cui
       è forte e quello in cui non lo è. L'archetipo c'è solo se l'ha scritto. */
    const breakdown = (titolo, colonna, righe) => !righe.length ? '' : `
      <div>
        <h3 style="margin:0 0 6px">${esc(titolo)}</h3>
        <div class="table-wrap"><table class="split-table">
          <thead><tr>
            <th>${esc(colonna)}</th><th>${esc(tr('% vittorie'))}</th>
            <th>${esc(tr('V/S/P'))}</th><th>${esc(tr('Tornei'))}</th>
          </tr></thead>
          <tbody>${righe.map((r) => `
            <tr>
              <td><strong>${esc(r.label)}</strong></td>
              <td><strong>${fmtPercent(r.win_rate)}</strong></td>
              <td>${r.wins}/${r.losses}/${r.draws}</td>
              <td>${r.tournaments}</td>
            </tr>`).join('')}</tbody>
        </table></div>
      </div>`;

    const splits = [
      breakdown(tr('Per formato'), tr('Formato'), profile.by_format || []),
      breakdown(tr('Per archetipo'), tr('Archetipo'), profile.by_archetype || []),
    ].join('');
    const splitSection = splits
      ? `<div style="display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));margin-top:16px">
           ${splits}
         </div>`
      : '';

    const statusLabel = { published: 'Aperto', running: 'In corso', completed: 'Concluso' };
    const orgRows = organized.map(o => {
      return `<tr>
        <td class="h-name"><a class="row-link" href="event.html?id=${tournamentRef(o)}"><strong>${esc(o.name)}</strong></a></td>
        <td class="h-format">${esc(o.format)}</td>
        <td class="h-day">${esc(dayText(o.starts_on))}</td>
        <td class="h-place"><span class="badge ${o.status === 'completed' ? '' : 'ok'}">${statusLabel[o.status] || o.status}</span></td>
        <td class="h-record">${o.registered_players}</td>
      </tr>`;
    }).join('');

    /* Sezione "score" mostrata se ha giocato; sezione "tornei organizzati" se è organizzatore. */
    const scoreSection = (profile.rows || []).length ? `
      <h2 style="margin:24px 0 8px">${esc(tr('Risultati da giocatore'))}</h2>
      <div class="stats-grid" style="margin-bottom:16px">
        <article class="metric"><span>Punti totali</span><strong>${totalPts}</strong></article>
        <article class="metric"><span>${esc(tr('Record totale'))} (${esc(tr('V/S/P'))})</span><strong>${totalW}/${totalL}/${totalD}</strong></article>
        <article class="metric"><span>${esc(tr('% vittorie'))}</span><strong>${winPct}%</strong></article>
        <article class="metric"><span>Tornei giocati</span><strong>${totalTournaments}</strong></article>
        ${invites ? `<article class="metric"><span>Inviti ottenuti</span><strong>${invites}</strong></article>` : ''}
      </div>
      <div class="table-wrap"><table class="history-table">
        <thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Formato'))}</th><th>${esc(tr('Data'))}</th><th>${esc(tr('Piazzamento'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('Record'))}</th></tr></thead>
        <tbody>${tableRows}</tbody></table></div>
      ${splitSection}` : '';

    const orgSection = organized.length ? `
      <h2 style="margin:24px 0 8px">${esc(tr('Tornei organizzati'))}</h2>
      <div class="table-wrap"><table class="history-table">
        <thead><tr><th>${esc(tr('Torneo'))}</th><th>${esc(tr('Formato'))}</th><th>${esc(tr('Data'))}</th><th>${esc(tr('Stato'))}</th><th>${esc(tr('Iscritti'))}</th></tr></thead>
        <tbody>${orgRows}</tbody></table></div>` : '';

    const tabs = document.querySelector('#profileTabs');   // le schede stanno sotto il nome, come nelle altre pagine
    container.innerHTML = `
      <div class="profile-head">
        <div class="profile-logo blank" aria-hidden="true">${esc(initials)}</div>
        <div>
          <span class="eyebrow">${esc(isOrganizer ? tr('Organizzatore') : tr('Giocatore'))}</span>
          ${bigName(playerName)}
        </div>
      </div>

      ${OWN ? '<section id="myElo"></section>' : ''}
      ${scoreSection}
      ${orgSection}
      ${!scoreSection && !orgSection ? '<p class="empty">Nessun dato pubblico disponibile per questo profilo.</p>' : ''}

      <p style="margin-top:16px">
        <button class="secondary" id="copyProfileLink" type="button">
          Copia link profilo
        </button>
      </p>`;
    if (tabs) container.querySelector('.profile-head').after(tabs);
    if (OWN) drawElo(container.querySelector('#myElo'), elo);
    // Collegato da qui e non con onclick: la CSP del sito (script-src 'self')
    // blocca il codice scritto dentro l'HTML, e il pulsante non faceva niente.
    container.querySelector('#copyProfileLink').addEventListener('click', () => {
      navigator.clipboard.writeText(`${location.origin}/player.html?p=${encodeURIComponent(PUBLIC_ID)}`)
        .then(() => toast(tr('Link copiato!')))
        .catch(() => toast(tr('Copia non riuscita')));
    });

  } catch (err) {
    showPageFailure(container, err, loadProfile);
  }
}

onReady(() => {
  updateAuthNav();
  // Il proprio profilo ha le schede: statistiche, iscrizioni, liste, account.
  if (OWN) renderProfileTabs(PUBLIC_ID, 'stats');
  loadProfile();
});
