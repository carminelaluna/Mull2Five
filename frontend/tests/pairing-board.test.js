/**
 * pairing-board.test.js — Gli abbinamenti a mano: chi si sposta, chi resta senza
 * posto, e cosa parte verso il server.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  addRow, clearBoard, isRematch, makeBoard, openPairingBoard, playedPairs, seat, setTable, toPairings, unplaced,
} from '../js/pairing-board.js';

const DATA = {
  players: [1, 2, 3, 4, 5].map((n) => ({ registration_id: n, name: `Giocatore ${n}` })),
  pairings: [
    { table_number: 1, player_a_registration_id: 1, player_b_registration_id: 2 },
    { table_number: 2, player_a_registration_id: 3, player_b_registration_id: 4 },
    { table_number: 3, player_a_registration_id: 5, player_b_registration_id: null },
  ],
};
const seats = (board) => board.rows.map((r) => [r.table, r.a, r.b]);
let board;
beforeEach(() => { board = makeBoard(DATA); });

describe('la tavola', () => {
  it('scambia due giocatori seduti a tavoli diversi', () => {
    seat(board, 0, 'b', 4);
    expect(seats(board)).toEqual([[1, 1, 4], [2, 3, 2], [3, 5, null]]);
    expect(unplaced(board)).toEqual([]);
  });

  it('scambia anche i due dello stesso tavolo', () => {
    seat(board, 0, 'a', 2);
    expect(seats(board)[0]).toEqual([1, 2, 1]);
  });

  it('dà il bye a chi si scambia col bye', () => {
    seat(board, 0, 'a', 5);
    expect(seats(board)).toEqual([[1, 5, 2], [2, 3, 4], [3, 1, null]]);
  });

  it('chi viene tolto da un tavolo resta da sistemare', () => {
    seat(board, 0, 'b', null);
    expect(unplaced(board).map((p) => p.id)).toEqual([2]);
    seat(board, 2, 'b', 2);
    expect(seats(board)).toEqual([[1, 1, null], [2, 3, 4], [3, 5, 2]]);
    expect(unplaced(board)).toEqual([]);
  });

  it('chi perde il posto per un giocatore in piedi torna in piedi', () => {
    seat(board, 0, 'b', null);
    seat(board, 1, 'a', 2);
    expect(unplaced(board).map((p) => p.id)).toEqual([3]);
  });

  it('svuotata, si riempie da capo', () => {
    clearBoard(board);
    expect(unplaced(board)).toHaveLength(5);
    seat(board, 0, 'a', 3);
    seat(board, 0, 'b', 1);
    expect(unplaced(board).map((p) => p.id)).toEqual([2, 4, 5]);
  });

  it('due tavoli si scambiano il numero, e uno sbagliato non passa', () => {
    setTable(board, 0, 2);
    expect(board.rows.map((r) => r.table)).toEqual([2, 1, 3]);
    setTable(board, 0, 0);
    setTable(board, 0, Number.NaN);
    expect(board.rows[0].table).toBe(2);
  });

  it('manda i tavoli pieni, e chi è solo ha il bye da qualunque lato stia', () => {
    addRow(board);
    expect(board.rows.at(-1).table).toBe(4);
    seat(board, 3, 'b', 5);
    expect(toPairings(board)).toEqual([
      { table_number: 1, player_a_registration_id: 1, player_b_registration_id: 2 },
      { table_number: 2, player_a_registration_id: 3, player_b_registration_id: 4 },
      { table_number: 4, player_a_registration_id: 5, player_b_registration_id: null },
    ]);
  });

  it('riconosce chi si è già affrontato nei turni prima', () => {
    const rounds = [
      { number: 1, pairings: [{ player_a_registration_id: 2, player_b_registration_id: 1 },
        { player_a_registration_id: 5, player_b_registration_id: null }] },
      { number: 2, pairings: [{ player_a_registration_id: 3, player_b_registration_id: 4 }] },
    ];
    const played = playedPairs(rounds, 2);
    expect(isRematch(board.rows[0], played)).toBe(true);
    expect(isRematch(board.rows[1], played)).toBe(false);   // è il turno che si sta scrivendo
    expect(isRematch(board.rows[2], played)).toBe(false);
  });
});

describe('la finestra', () => {
  let host;
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
    HTMLDialogElement.prototype.close = function close() { this.open = false; this.dispatchEvent(new Event('close')); };
    document.body.innerHTML = '<div id="host"></div>';
    host = document.querySelector('#host');
  });
  const open = (onSave) => openPairingBoard(host, { title: 'Round 1', data: DATA, played: new Set(), onSave });
  const pick = (dlg, row, side, value) => {
    const field = dlg.querySelector(`[data-row="${row}"][data-side="${side}"]`);
    field.value = value;
    field.dispatchEvent(new Event('change', { bubbles: true }));
  };
  const save = (dlg) => dlg.querySelector('[data-hand="save"]');

  it('non salva finché qualcuno è senza posto', () => {
    const dlg = open(vi.fn());
    expect(save(dlg).disabled).toBe(false);
    pick(dlg, 0, 'a', '');
    expect(save(dlg).disabled).toBe(true);
    expect(dlg.querySelector('[data-hand="pool"]').textContent).toContain('Giocatore 1');
  });

  it('salva lo scambio e si chiude', async () => {
    const onSave = vi.fn().mockResolvedValue(true);
    const dlg = open(onSave);
    pick(dlg, 0, 'b', '4');
    save(dlg).click();
    await vi.waitFor(() => expect(host.querySelector('.hand-dialog')).toBeNull());
    expect(onSave.mock.calls[0][0][0]).toEqual(
      { table_number: 1, player_a_registration_id: 1, player_b_registration_id: 4 });
  });

  it('se il server rifiuta, resta aperta e dice perché', async () => {
    const dlg = open(vi.fn().mockRejectedValue(new Error('Due tavoli hanno lo stesso numero')));
    save(dlg).click();
    const error = dlg.querySelector('[data-hand="error"]');
    await vi.waitFor(() => expect(error.hidden).toBe(false));
    expect(error.textContent).toBe('Due tavoli hanno lo stesso numero');
    expect(save(dlg).disabled).toBe(false);
  });
});
