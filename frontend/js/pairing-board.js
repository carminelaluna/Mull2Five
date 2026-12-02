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

/* ── La tavola, senza schermo ──────────────────────────── */

/** @param {{players: {registration_id: number, name: string}[], pairings: object[]}} data */
export function makeBoard(data) {
  return {
    players: data.players.map((p) => ({ id: p.registration_id, name: p.name })),
    rows: data.pairings.map((p) => ({
      table: p.table_number,
      a: p.player_a_registration_id,
      b: p.player_b_registration_id ?? null,
    })),
  };
}

/** Chi non ha ancora un posto. */
export function unplaced(board) {
  const seduti = new Set(board.rows.flatMap((r) => [r.a, r.b]));
  return board.players.filter((p) => !seduti.has(p.id));
}

/** Mette un giocatore in un posto (o lo svuota, con null). Se stava già
    altrove, al suo posto va chi c'era qui. */
export function seat(board, index, side, id) {
  const qui = board.rows[index];
  const prima = qui[side];
  if (id !== null) {
    for (const row of board.rows) {
      if (row.a === id) row.a = prima;
      else if (row.b === id) row.b = prima;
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

export function addRow(board) {
  board.rows.push({ table: Math.max(0, ...board.rows.map((r) => r.table)) + 1, a: null, b: null });
}

/** Tutti in piedi: si riparte dai tavoli vuoti. */
export function clearBoard(board) {
  for (const row of board.rows) { row.a = null; row.b = null; }
}

/** I tavoli da mandare al server: quelli vuoti spariscono, chi è solo ha il bye. */
export function toPairings(board) {
  return board.rows
    .filter((r) => r.a !== null || r.b !== null)
    .map((r) => ({
      table_number: r.table,
      player_a_registration_id: r.a ?? r.b,
      player_b_registration_id: r.a === null ? null : r.b,
    }));
}

const pairKey = (a, b) => [a, b].sort((x, y) => x - y).join('-');

/** Le coppie che si sono già affrontate nei turni prima di `beforeNumber`. */
export function playedPairs(rounds, beforeNumber) {
  return new Set(rounds
    .filter((r) => r.number < beforeNumber)
    .flatMap((r) => r.pairings)
    .filter((p) => p.player_b_registration_id)
    .map((p) => pairKey(p.player_a_registration_id, p.player_b_registration_id)));
}

export function isRematch(row, played) {
  return row.a !== null && row.b !== null && played.has(pairKey(row.a, row.b));
}

/* ── La finestra ───────────────────────────────────────── */

/**
 * @param {HTMLElement} host dove appendere la finestra
 * @param {{title: string, data: object, played: Set<string>, onSave: (pairings: object[]) => Promise<boolean>}} options
 *   `onSave` salva e restituisce true se è andata; un errore resta scritto nella finestra.
 */
export function openPairingBoard(host, { title, data, played, onSave }) {
  host.querySelector('.hand-dialog')?.remove();
  const board = makeBoard(data);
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
    return `<option value="">${esc(tr('— nessuno (bye)'))}</option>`
      + gruppo(tr('Da sistemare'), liberi)
      + gruppo(tr('Già a un tavolo'), board.players.filter((p) => !idLiberi.has(p.id)));
  }

  function renderRows() {
    const liberi = unplaced(board);
    el('pool').innerHTML = liberi.length
      ? `<p class="badge warn hand-pool">${esc(tr('Da sistemare: {nomi}', { nomi: liberi.map((p) => p.name).join(', ') }))}</p>`
      : `<p class="badge ok hand-pool">${esc(tr('Ogni giocatore ha il suo posto.'))}</p>`;
    el('rows').innerHTML = board.rows.map((row, i) => {
      const solo = (row.a === null) !== (row.b === null);
      const nota = solo ? `<span class="badge ok">BYE</span>`
        : isRematch(row, played) ? `<span class="badge warn">${esc(tr('già giocato'))}</span>` : '';
      return `<div class="hand-row">
        <input type="number" min="1" data-row="${i}" data-side="table" value="${row.table}" aria-label="${esc(tr('Tavolo'))}" />
        <select data-row="${i}" data-side="a" aria-label="${esc(tr('Tavolo'))} ${row.table}, A">${options(row.a)}</select>
        <span class="hand-vs">vs</span>
        <select data-row="${i}" data-side="b" aria-label="${esc(tr('Tavolo'))} ${row.table}, B">${options(row.b)}</select>
        <span class="hand-note">${nota}</span>
      </div>`;
    }).join('');
    el('save').disabled = saving || liberi.length > 0;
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
