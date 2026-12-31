/**
 * pairing-board.js — Gli abbinamenti di un turno scritti a mano.
 *
 * Serve a copiare un turno fatto altrove (EventLink): si parte dalla proposta
 * del sito e si sistema. Scegliere un giocatore che sta già a un tavolo lo
 * scambia con chi c'era: nessuno può finire in due posti, e nessuno si perde.
 * Chi resta senza posto è elencato in alto, e finché c'è qualcuno non si salva.
 *
 * La finestra ha uno stato suo: la Regia si ridisegna ogni quattro secondi e
 * altrimenti cancellerebbe quello che si sta scrivendo.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { seatsOf } from './table-seats.js';

/* ── La tavola, senza schermo ──────────────────────────── */

const SIDES = ['a', 'b', 'c', 'd'];
const field = (side) => `player_${side}_registration_id`;
const seated = (board, row) => board.sides.map((side) => row[side]).filter((id) => id !== null);

/** `size` è quanti si siedono a un tavolo: due, o quattro in Commander.
    @param {{players: {registration_id: number, name: string}[], pairings: object[]}} data */
export function makeBoard(data, size = 2) {
  const sides = SIDES.slice(0, size);
  return {
    sides,
    players: data.players.map((p) => ({ id: p.registration_id, name: p.name })),
    rows: data.pairings.map((p) => ({
      table: p.table_number,
      ...Object.fromEntries(sides.map((side) => [side, p[field(side)] ?? null])),
    })),
  };
}

/** Chi non ha ancora un posto. */
export function unplaced(board) {
  const seduti = new Set(board.rows.flatMap((r) => seated(board, r)));
  return board.players.filter((p) => !seduti.has(p.id));
}

/** Mette un giocatore in un posto (o lo svuota, con null). Se stava già
    altrove, al suo posto va chi c'era qui. */
export function seat(board, index, side, id) {
  const qui = board.rows[index];
  const prima = qui[side];
  if (id !== null) {
    for (const row of board.rows) {
      const era = board.sides.find((s) => row[s] === id);
      if (era) row[era] = prima;
    }
  }
  qui[side] = id;
}

/** Cambia il numero del tavolo; se è già preso, i due tavoli se lo scambiano. */
export function setTable(board, index, number) {
  if (!Number.isInteger(number) || number < 1) return;
  const row = board.rows[index];
  const altro = board.rows.find((r) => r !== row && r.table === number);
  if (altro) altro.table = row.table;
  row.table = number;
}

const empty = (board) => Object.fromEntries(board.sides.map((side) => [side, null]));

export function addRow(board) {
  board.rows.push({ table: Math.max(0, ...board.rows.map((r) => r.table)) + 1, ...empty(board) });
}

/** Tutti in piedi: si riparte dai tavoli vuoti. */
export function clearBoard(board) {
  for (const row of board.rows) Object.assign(row, empty(board));
}

/** I tavoli da mandare al server: quelli vuoti spariscono, chi è solo ha il bye. */
export function toPairings(board) {
  return board.rows
    .filter((r) => seated(board, r).length)
    .map((r) => ({
      table_number: r.table,
      // Un posto vuoto in mezzo si chiude: chi viene dopo avanza.
      ...Object.fromEntries(board.sides.map((side, i) => [field(side), seated(board, r)[i] ?? null])),
    }));
}

/** In quattro un tavolo da due non si gioca: servono tre giocatori, o uno solo che riposa. */
export const isShort = (board, row) => board.sides.length > 2 && seated(board, row).length === 2;

const pairKey = (a, b) => [a, b].sort((x, y) => x - y).join('-');

/** Le coppie che si sono già affrontate nei turni prima di `beforeNumber`. */
export function playedPairs(rounds, beforeNumber) {
  return new Set(rounds
    .filter((r) => r.number < beforeNumber)
    .flatMap((r) => r.pairings)
    .flatMap((p) => pairsOf(seatsOf(p).map((s) => s.id))));
}

/** Tutte le coppie di un tavolo: una in due, sei in quattro. */
const pairsOf = (ids) => ids.flatMap((a, i) => ids.slice(i + 1).map((b) => pairKey(a, b)));

export function isRematch(row, played) {
  return pairsOf(SIDES.map((side) => row[side]).filter(Boolean)).some((pair) => played.has(pair));
}

/* ── La finestra ───────────────────────────────────────── */

/**
 * @param {HTMLElement} host dove appendere la finestra
 * @param {{title: string, data: object, size?: number, played: Set<string>, onSave: (pairings: object[]) => Promise<boolean>}} options
 *   `onSave` salva e restituisce true se è andata; un errore resta scritto nella finestra.
 */
export function openPairingBoard(host, { title, data, size = 2, played, onSave }) {
  host.querySelector('.hand-dialog')?.remove();
  const board = makeBoard(data, size);
  let changed = false;
  let saving = false;

  const dlg = document.createElement('dialog');
  dlg.className = 'hand-dialog bo-dialog';
  dlg.innerHTML = `
    <div class="modal">
      <header>
        <div><span class="eyebrow">${esc(tr('Abbinamenti a mano'))}</span><h2>${esc(title)}</h2></div>
        <button class="icon-button" data-hand="close" type="button" aria-label="${esc(tr('Chiudi'))}">&times;</button>
      </header>
      <p class="muted hand-help">${esc(tr('Scegli chi gioca a ogni tavolo. Se un giocatore è già seduto, i due si scambiano il posto.'))}
        ${esc(data.round_id
          ? tr('Quando salvi, chi cambia tavolo o avversario riceve un avviso.')
          : tr('I giocatori vedono il turno solo quando salvi.'))}</p>
      <div data-hand="pool"></div>
      <div class="hand-rows" data-hand="rows"></div>
      <div class="hand-tools">
        <button class="mini-button" data-hand="add" type="button">${esc(tr('+ Tavolo'))}</button>
        <button class="mini-button" data-hand="clear" type="button">${esc(tr('Svuota i tavoli'))}</button>
      </div>
      <p class="badge warn" data-hand="error" role="alert" hidden></p>
      <menu>
        <button class="secondary" data-hand="cancel" type="button">${esc(tr('Annulla'))}</button>
        <button class="primary" data-hand="save" type="button">${esc(tr('Salva abbinamenti'))}</button>
      </menu>
    </div>`;
  host.appendChild(dlg);
  const el = (name) => dlg.querySelector(`[data-hand="${name}"]`);

  function options(selected) {
    const liberi = unplaced(board);
    const idLiberi = new Set(liberi.map((p) => p.id));
    const voce = (p) => `<option value="${p.id}"${p.id === selected ? ' selected' : ''}>${esc(p.name)}</option>`;
    const perNome = (a, b) => a.name.localeCompare(b.name);
    const gruppo = (label, list) => (list.length
      ? `<optgroup label="${esc(label)}">${list.sort(perNome).map(voce).join('')}</optgroup>` : '');
    return `<option value="">${esc(board.sides.length > 2 ? tr('— nessuno —') : tr('— nessuno (bye)'))}</option>`
      + gruppo(tr('Da sistemare'), liberi)
      + gruppo(tr('Già a un tavolo'), board.players.filter((p) => !idLiberi.has(p.id)));
  }

  function renderRows() {
    const liberi = unplaced(board);
    el('pool').innerHTML = liberi.length
      ? `<p class="badge warn hand-pool">${esc(tr('Da sistemare: {nomi}', { nomi: liberi.map((p) => p.name).join(', ') }))}</p>`
      : `<p class="badge ok hand-pool">${esc(tr('Ogni giocatore ha il suo posto.'))}</p>`;
    el('rows').innerHTML = board.rows.map((row, i) => {
      const nota = seated(board, row).length === 1 ? `<span class="badge ok">BYE</span>`
        : isShort(board, row) ? `<span class="badge warn">${esc(tr('servono tre giocatori'))}</span>`
        : isRematch(row, played) ? `<span class="badge warn">${esc(tr('già giocato'))}</span>` : '';
      const posto = (side) => `<select data-row="${i}" data-side="${side}" aria-label="${esc(tr('Tavolo'))} ${row.table}, ${side.toUpperCase()}">${options(row[side])}</select>`;
      return `<div class="hand-row${board.sides.length > 2 ? ' four' : ''}">
        <input type="number" min="1" data-row="${i}" data-side="table" value="${row.table}" aria-label="${esc(tr('Tavolo'))}" />
        ${board.sides.length > 2 ? `<div class="hand-seats">${board.sides.map(posto).join('')}</div>`
          : `${posto('a')}<span class="hand-vs">vs</span>${posto('b')}`}
        <span class="hand-note">${nota}</span>
      </div>`;
    }).join('');
    el('save').disabled = saving || liberi.length > 0 || board.rows.some((row) => isShort(board, row));
  }

  function fail(message) {
    el('error').textContent = message;
    el('error').hidden = !message;
  }

  function close() {
    if (changed && !window.confirm(tr('Chiudere senza salvare gli abbinamenti?'))) return;
    dlg.close();
  }

  el('rows').addEventListener('change', (e) => {
    const { row, side } = e.target.dataset;
    if (row === undefined) return;
    if (side === 'table') setTable(board, +row, Number(e.target.value));
    else seat(board, +row, side, e.target.value ? Number(e.target.value) : null);
    changed = true;
    fail('');
    renderRows();
    // Ridisegnando si perde il campo su cui si stava: con la tastiera si riparte da lì.
    el('rows').querySelector(`[data-row="${row}"][data-side="${side}"]`)?.focus();
  });
  el('add').addEventListener('click', () => { addRow(board); changed = true; renderRows(); });
  el('clear').addEventListener('click', () => { clearBoard(board); changed = true; fail(''); renderRows(); });
  el('close').addEventListener('click', close);
  el('cancel').addEventListener('click', close);
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); close(); });
  dlg.addEventListener('close', () => dlg.remove());
  el('save').addEventListener('click', async () => {
    saving = true;
    fail('');
    renderRows();
    try {
      if (await onSave(toPairings(board))) { dlg.close(); return; }
    } catch (e) {
      fail(e.message);
    }
    saving = false;
    renderRows();
  });

  renderRows();
  dlg.showModal();
  return dlg;
}
