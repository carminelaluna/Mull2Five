/**
 * console-tables.js — Le schede dei tavoli in Regia.
 *
 * Solo il disegno: cosa si può fare lo decide la console, che ascolta anche i
 * pulsanti. Il risultato si segna con un tocco sulla riga di chi vince, quindi
 * il punteggio si legge sempre dalla parte di quel giocatore. In tre o in quattro
 * (Commander) non c'è punteggio: si tocca chi ha vinto, e basta.
 */
import { esc } from './escape.js';
import { scoreLabel } from './games.js';
import { t as tr } from './i18n.js';
import { isMultiplayer, seatsOf } from './table-seats.js';

const wins = (score) => score.split('-').map(Number);
/** "0-2" visto da chi vince: "2 – 0". */
const fromWinner = (score) => wins(score).sort((a, b) => b - a).join(' – ');

/**
 * I punteggi divisi per come si toccano: due per giocatore, la patta e, in una
 * tendina, quelli rari (1-0 a tempo scaduto, lo 0-0). Nessuno sparisce: negli
 * spareggi un 2-0 e un 2-1 non valgono uguale.
 */
export function resultChoices(scores) {
  const won = (side) => scores.filter((s) => { const [a, b] = wins(s); return side === 'a' ? a > b : b > a; })
    .sort((x, y) => Math.max(...wins(y)) - Math.max(...wins(x)) || Math.min(...wins(x)) - Math.min(...wins(y)));
  const a = won('a').slice(0, 2);
  const b = won('b').slice(0, 2);
  const draws = scores.filter((s) => wins(s)[0] === wins(s)[1]);
  const draw = draws.includes('1-1') ? '1-1' : draws[0] || null;
  return { a, b, draw, rare: scores.filter((s) => ![...a, ...b, draw].includes(s)) };
}

function rareLabel(score, p) {
  const [a, b] = wins(score);
  if (a === b) return scoreLabel(score);
  return tr('{punteggio} per {nome}', { punteggio: fromWinner(score), nome: a > b ? p.player_a : p.player_b });
}

const pointsText = (points) => (points === undefined ? '' : ` <small>${esc(tr('{n} pt', { n: points }))}</small>`);

const scoreButton = (p, score, current, label, spoken) => `<button class="ctl-score${score === current ? ' active' : ''}"
  data-action="score" data-pid="${p.id}" data-score="${score}" type="button"
  aria-pressed="${score === current}" aria-label="${esc(spoken)}">${esc(label)}</button>`;

/* La riga di un giocatore: a destra i punteggi con cui può vincere, o quante ne ha vinte. */
function side(p, which, view) {
  const name = which === 'a' ? p.player_a : p.player_b;
  const points = view.points?.get(which === 'a' ? p.player_a_registration_id : p.player_b_registration_id);
  let right;
  if (view.choices) {
    right = view.choices[which].map((s) => scoreButton(p, s, view.score,
      view.choices[which].length === 1 ? tr('Vince') : fromWinner(s),
      tr('Tavolo {n}: vince {nome} {punteggio}', { n: p.table_number, nome: name, punteggio: fromWinner(s) }))).join('');
  } else {
    right = view.score ? `<span class="ctl-games">${wins(view.score)[which === 'a' ? 0 : 1]}</span>` : '';
  }
  const won = !view.choices && view.score && (which === 'a') === (wins(view.score)[0] > wins(view.score)[1])
    && wins(view.score)[0] !== wins(view.score)[1];
  return `<div class="ctl-side${won ? ' won' : ''}">
    <span class="ctl-name">${esc(name)}${pointsText(points)}</span>
    <span class="ctl-scores">${right}</span></div>`;
}

/* Lo stesso in tre o in quattro: un pulsante solo, e chi ha perso a tavolino non l'ha più. */
function seatRow(p, seat, number, view) {
  const result = `w${number}`;
  const right = seat.lost ? `<span class="badge danger">${esc(tr('Sconfitta'))}</span>`
    : view.choices ? scoreButton(p, result, view.score, tr('Vince'),
      tr('Tavolo {n}: vince {nome}', { n: p.table_number, nome: seat.name })) : '';
  return `<div class="ctl-side${!view.choices && view.score === result ? ' won' : ''}${seat.lost ? ' lost' : ''}">
    <span class="ctl-seat" aria-hidden="true">${number}</span>
    <span class="ctl-name">${esc(seat.name)}${pointsText(view.points?.get(seat.id))}</span>
    <span class="ctl-scores">${right}</span></div>`;
}

function outcome(p, score) {
  if (isMultiplayer(p)) {
    const winner = seatsOf(p)[Number(score.slice(1)) - 1];
    return winner ? tr('Vince {nome}', { nome: winner.name }) : tr('Patta');
  }
  const [a, b] = wins(score);
  return a === b ? tr('Patta') : tr('Vince {nome}', { nome: a > b ? p.player_a : p.player_b });
}

function footer(p, view) {
  if (view.choices) {
    const { draw, rare } = view.choices;
    return `${isMultiplayer(p) ? scoreButton(p, 'w0', view.score, tr('Patta'), tr('Tavolo {n}: patta', { n: p.table_number })) : draw ? scoreButton(p, draw, view.score, draw === '0-0' ? tr('Patta') : `${tr('Patta')} ${scoreLabel(draw)}`,
      tr('Tavolo {n}: patta {punteggio}', { n: p.table_number, punteggio: draw.replace('-', ' – ') })) : ''}
      ${rare.length ? `<select data-action="result" data-pid="${p.id}" aria-label="${esc(tr('Altro risultato del tavolo {n}', { n: p.table_number }))}">
        <option value="">${esc(tr('Altro…'))}</option>
        ${rare.map((s) => `<option value="${s}"${s === view.score ? ' selected' : ''}>${esc(rareLabel(s, p))}</option>`).join('')}</select>` : ''}
      ${view.state === 'editing' ? `<button class="mini-button" data-action="cancel-edit" data-pid="${p.id}" type="button">${esc(tr('Annulla'))}</button>` : ''}`;
  }
  if (view.state === 'proposed') {
    // In due il punteggio proposto sta sulle righe: qui serve dire chi avrebbe vinto.
    return `<span class="badge warn">${esc(tr('Proposto'))}</span>${isMultiplayer(p) ? `
      <span class="ctl-outcome">${esc(outcome(p, view.score))}</span>` : ''}
      ${view.canConfirm
        ? `<button class="primary" data-action="confirm-report" data-pid="${p.id}" type="button">${esc(tr('Conferma'))}</button>`
        : `<span class="muted">${esc(tr('in attesa del tabellone'))}</span>`}`;
  }
  if (!view.score) return `<span class="muted">${esc(tr('Senza risultato'))}</span>`;
  return `<span class="ctl-outcome">${esc(outcome(p, view.score))}</span>
    ${view.canCorrect ? `<button class="mini-button" data-action="edit" data-pid="${p.id}" type="button">${esc(tr('Modifica'))}</button>` : ''}`;
}

/* Gli strumenti di chi arbitra, un giocatore per riga. A tavolo finito quelli che non servono
   più si spengono e basta: togliendoli la scheda si accorcia, e le altre salgono sotto il dito. */
function judgeTools(p, view) {
  const off = view.score && view.state !== 'proposed' ? 'disabled' : '';
  const player = ({ id: rid, name, lost }) => {
    const checked = view.checked(rid);
    const button = (action, cls, label, extra = '', title = '') => `<button class="mini-button ${cls}" data-action="${action}"
      data-pid="${p.id}" data-rid="${rid}" data-name="${esc(name)}" ${extra} type="button"
      aria-label="${esc(`${label}: ${name}`)}"${title ? ` title="${esc(title)}"` : ''}>${esc(label)}</button>`;
    return `<div class="judge-player"><strong>${esc(name)}</strong>
      ${button('penalty', 'warn', 'Warning', 'data-kind="warning"')}
      ${button('penalty', 'danger', 'Game loss', 'data-kind="game_loss"')}
      ${button('deck-check', checked ? 'checked' : '', checked ? 'Deck check ✓' : 'Deck check', '', checked ? tr('Lista già controllata') : '')}
      ${lost ? button('withdraw-loss', '', tr('Togli la sconfitta'), view.canWithdraw ? '' : 'disabled', tr('Il giocatore torna in partita'))
        : button('no-show', 'danger', tr('Non presentato'), off, tr('Non si è presentato: sconfitta a tavolino'))}
    </div>`;
  };
  const next = { playing: 'called', called: 'attention' }[view.status] || 'playing';
  return `<div class="judge-tools">
    ${seatsOf(p).map(player).join('')}
    <div class="judge-player">
      <button class="mini-button" data-action="cycle-status" data-pid="${p.id}" data-next="${next}" type="button" ${off}>${esc(tr('Stato: {stato}', { stato: view.statusLabel || tr('in gioco') }))}</button>
      ${[2, 5].map((min) => `<button class="mini-button" data-action="extend-table" data-pid="${p.id}" data-min="${min}" type="button" ${off}
        aria-label="${esc(tr('{n} minuti in più al tavolo {t}', { n: min, t: p.table_number }))}">+${min}′</button>`).join('')}
    </div>
  </div>`;
}

/**
 * La scheda di un tavolo. `view` dice com'è messo e cosa può farci chi guarda:
 * `state` è open, editing, proposed, done; `choices` c'è solo se si può segnare.
 */
export function tableCard(p, view) {
  const status = view.state === 'done' ? 'done' : view.status;
  const extra = p.extra_seconds || 0;
  const playing = view.state === 'open' || view.state === 'proposed';
  const clock = playing ? `${view.endsAt ? `<span class="tbl-clock" data-ends="${view.endsAt}" data-extra="${extra}"></span>` : ''}
    ${extra ? `<span class="tbl-extra">+${Math.round(extra / 60)}′</span>` : ''}` : '';
  const judge = p.assigned_judge_name
    ? `<button class="mini-button judge-chip${view.mine ? ' mine' : ''}" data-action="unassign" data-pid="${p.id}" type="button" title="${esc(tr('Libera il tavolo'))}">${esc(p.assigned_judge_name)}</button>`
    : playing ? `<button class="mini-button" data-action="assign" data-pid="${p.id}" type="button">${esc(tr('Prendo io'))}</button>` : '';
  return `<article class="ctl-table is-${view.state} status-${esc(status)}" data-table="${p.id}" tabindex="-1"
      aria-label="${esc(`${tr('Tavolo {n}', { n: p.table_number })}: ${seatsOf(p).map((s) => s.name).join(' – ')}`)}">
    <header>
      <span class="ctl-table-num">${esc(tr('Tavolo {n}', { n: p.table_number }))}
        ${view.statusLabel && playing ? `<span class="tbl-state">${esc(view.statusLabel)}</span>` : ''}</span>
      ${clock}
      ${judge}
    </header>
    ${isMultiplayer(p) ? seatsOf(p).map((seat, i) => seatRow(p, seat, i + 1, view)).join('')
      : `${side(p, 'a', view)}
    ${side(p, 'b', view)}`}
    <footer>${footer(p, view)}
      ${view.canJudge ? `<button class="mini-button ctl-flag${view.toolsOpen ? ' active' : ''}" data-action="toggle-penalties" data-pid="${p.id}" type="button"
        aria-expanded="${view.toolsOpen}" aria-label="${esc(tr('Strumenti del judge, tavolo {n}', { n: p.table_number }))}"
        title="${esc(tr('Warning, game loss, deck check, tempo extra e stato del tavolo'))}">⚑</button>` : ''}
    </footer>
    ${view.toolsOpen ? judgeTools(p, view) : ''}
  </article>`;
}

/** Chi salta il turno sta in fondo, in una riga: non c'è niente da segnare. */
export function byeRow(pairings) {
  if (!pairings.length) return '';
  return `<p class="ctl-byes"><span class="badge ok">BYE · 2 – 0</span> ${pairings.map((p) => `<strong>${esc(p.player_a)}</strong>`).join(', ')}</p>`;
}
