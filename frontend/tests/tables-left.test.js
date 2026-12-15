/**
 * tables-left.test.js — Il conto delle partite che mancano alla fine del turno.
 */
import { describe, expect, it } from 'vitest';
import { tablesLeft, tablesLeftText } from '../js/tables-left.js';

const table = (result = '', player_b = 'Bruno', extra = {}) => ({ player_a: 'Ada', player_b, result, ...extra });

describe('tablesLeft', () => {
  it('conta i tavoli senza risultato, e il bye non è una partita', () => {
    const pairings = [table('2-0'), table(), table(), table('bye', null)];
    expect(tablesLeft(pairings)).toEqual({ left: 2, total: 3 });
    expect(tablesLeftText(pairings)).toBe('Partite ancora in gioco: 2 su 3');
  });

  it('un risultato proposto non chiude la partita', () => {
    expect(tablesLeft([table('', 'Bruno', { report_status: 'pending' })]).left).toBe(1);
  });

  it('dice quando hanno finito tutti, e tace se non si gioca', () => {
    expect(tablesLeftText([table('2-1'), table('1-1')])).toBe('Tutte le partite sono finite');
    expect(tablesLeftText([table('bye', null)])).toBe('');
    expect(tablesLeftText(undefined)).toBe('');
  });
});
