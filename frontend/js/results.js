/**
 * results.js — Com'è finito un torneo: vincitore, classifica, liste dei mazzi,
 * tabellone e metagame. Sta nella pagina del torneo (event.js), subito sotto il
 * titolo. Si vede solo quello che l'organizzatore ha reso pubblico.
 */
import { apiGet, fmtDate, fmtPercent } from './catalog.js';
import { renderDeck } from './deck-view.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { tournamentRef } from './tournament-link.js';

const hasDeck = (results, row) => Boolean(results.decklists_public && row.decklist);

/** Le righe della classifica. Chi ha una lista ha un pulsante che lo dice, e
 *  anche il resto della riga la apre. */
export function standingsRows(results) {
  return results.standings.map((s) => `
    <tr${hasDeck(results, s) ? ` class="has-deck" data-deck="${s.registration_id}"` : ''}>
      <td class="st-pos"><span class="pos-badge${s.position === 1 ? ' first' : ''}">${s.position}°</span></td>
      <td class="st-player"><strong>${esc(s.name)}</strong><span class="col-sub">${esc(s.archetype || '—')}</span></td>
      <td class="st-score">${esc(s.record)}<span class="col-sub">${esc(tr('{n} punti', { n: s.points }))}</span></td>
      <td class="st-deck">${hasDeck(results, s)
    ? `<button class="secondary" type="button" aria-label="${esc(tr('Vedi la lista di {nome}', { nome: s.name }))}">${esc(tr('Vedi lista'))}</button>`
    : ''}</td>
    </tr>`).join('');
}

/** Cosa dire delle liste, sopra la classifica. */
export function decksNote(results) {
  if (!results.decklists_public) return tr("L'organizzatore non ha reso pubbliche le liste dei mazzi.");
  return results.standings.some((s) => hasDeck(results, s))
    ? tr('Premi un giocatore per vedere la sua lista.')
    : tr('Nessun giocatore ha caricato la lista del mazzo.');
}

export async function showResults(box, tournamentId) {
  // Tabellone e metagame partono insieme alla classifica: si disegnano dopo, ma non la aspettano.
  const bracket = apiGet(`/tournaments/${tournamentId}/public-bracket`).catch(() => []);
  const meta = apiGet(`/tournaments/${tournamentId}/public-meta`).catch(() => []);
  let results;
  try { results = await apiGet(`/tournaments/${tournamentId}/public-results`); } catch (err) {
    box.innerHTML = '<div class="panel"></div>';
    showFailure(box.firstElementChild, err, () => showResults(box, tournamentId));
    return;
  }
  if (!results.standings_public || !results.standings.length) {
    box.innerHTML = `<div class="panel"><h2>${esc(tr('Classifica e liste'))}</h2>
      <p class="empty">${esc(results.standings_public ? tr('Nessun risultato.') : tr('La classifica di questo torneo non è pubblica.'))}</p></div>`;
    return;
  }
  const [winner] = results.standings;
  box.innerHTML = `<div class="panel">
    <h2>${esc(tr('Classifica e liste'))}</h2>
    <p class="my-standing">${esc(tr('Vincitore:'))} <strong>${esc(winner.name)}</strong>${winner.archetype ? ` — ${esc(winner.archetype)}` : ''}</p>
    <p class="results-note">${esc(decksNote(results))}</p>
    <table class="results-table standings-table">
      <thead><tr><th>${esc(tr('Pos.'))}</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Record'))}</th><th></th></tr></thead>
      <tbody>${standingsRows(results)}</tbody>
    </table>
    <p class="results-share"><a class="secondary-link" href="coverage.html?t=${tournamentRef(results)}">Scheda da pubblicare ↗</a></p>
  </div>`;
  box.querySelectorAll('[data-deck]').forEach((row) => row.addEventListener('click', () => {
    showDeck(results.standings.find((s) => String(s.registration_id) === row.dataset.deck), results);
  }));
  drawBracket((await bracket) || [], box);
  drawMeta((await meta) || [], box);
}

/** La finestra della lista: la crea la prima volta. */
function deckDialog() {
  let dialog = document.querySelector('#deckViewDialog');
  if (dialog) return dialog;
  dialog = document.createElement('dialog');
  dialog.id = 'deckViewDialog';
  dialog.className = 'deck-view-dialog';
  dialog.innerHTML = `<form method="dialog" class="modal">
      <header>
        <div><span class="eyebrow">${esc(tr('Lista'))}</span><h2 id="deckViewTitle"></h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button>
      </header>
      <div id="deckViewBody" class="deck-view-body"></div>
      <menu><button class="secondary" value="cancel" formnovalidate>${esc(tr('Chiudi'))}</button></menu>
    </form>`;
  document.body.append(dialog);
  return dialog;
}

async function showDeck(standing, results) {
  const dialog = deckDialog();
  const body = dialog.querySelector('#deckViewBody');
  dialog.querySelector('#deckViewTitle').textContent =
    `${standing.name}${standing.archetype ? ` — ${standing.archetype}` : ''}`;
  body.innerHTML = `<p class="empty">${esc(tr('Caricamento lista…'))}</p>`;
  dialog.showModal();
  await renderDeck(body, standing.decklist, { meta: {
    title: standing.archetype || tr('Lista'), by: standing.name,
    details: [`${standing.position}°`, results.name, fmtDate(String(results.starts_on)), results.format],
  } });
}

function addPanel(box, html) {
  const panel = document.createElement('div');
  panel.className = 'panel';
  panel.innerHTML = html;
  box.append(panel);
}

/** Un incontro del tabellone: due nomi col punteggio, o tutto il tavolo in ordine di posto. */
export function bracketMatch(m) {
  const side = (name, wins = '') => `<div class="${m.winner && m.winner === name ? 'bw' : ''}">${esc(name || 'BYE')} <span class="muted">${wins}</span></div>`;
  return `<div class="bracket-match">${m.players?.length ? m.players.map((name) => side(name)).join('')
    : side(m.player_a, m.match_wins_a) + side(m.player_b, m.match_wins_b)}</div>`;
}

/* Il tabellone delle finali, se gli abbinamenti sono pubblici. */
function drawBracket(matches, box) {
  if (!matches.length) return;
  const byRound = {};
  for (const m of matches) (byRound[m.round_number] ||= []).push(m);
  const cols = Object.keys(byRound).sort((a, b) => a - b).map((number) => {
    const cells = byRound[number].map(bracketMatch).join('');   // già in ordine di tabellone
    return `<div class="bracket-col"><h4>${esc(tr('Turno {n}', { n: number }))}</h4>${cells}</div>`;
  }).join('');
  addPanel(box, `<h3>${esc(tr('Tabellone'))}</h3>
    <div class="bracket-grid">${cols}</div>`);
}

/* Metagame del torneo: quanti hanno giocato cosa, e com'è andata. */
function drawMeta(rows, box) {
  if (!rows.length) return;
  const max = Math.max(...rows.map((r) => r.players));
  const body = rows.map((r) => `
    <tr>
      <td style="min-width:64px;overflow-wrap:anywhere">
        <strong>${esc(r.archetype)}</strong>
        <div class="meta-bar" style="width:${Math.round(r.players / max * 100)}%"></div>
      </td>
      <td>${r.players}</td>
      <td>${r.wins}/${r.losses}/${r.draws}</td>
      <td>${fmtPercent(r.win_rate)}</td>
    </tr>`).join('');
  addPanel(box, `<h3>${esc(tr('Metagame'))}</h3>
    <div class="table-scroll"><table class="data-table" style="width:100%">
      <thead><tr><th>${esc(tr('Archetipo'))}</th><th>${esc(tr('Giocatori'))}</th><th>${esc(tr('V/S/P'))}</th><th>${esc(tr('% vittorie'))}</th></tr></thead>
      <tbody>${body}</tbody>
    </table></div>`);
}
