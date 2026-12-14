/**
 * console-timer.test.js — Il tempo del round come si legge in sala.
 *
 * Il segno meno conta: a un judge serve sapere di quanto si è sforato. Ma oltre
 * l'ora i minuti da soli diventano illeggibili, ed è quello che si vedeva in
 * Regia su un round lasciato aperto.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fmt, mountConsole } from '../js/console.js';

describe('il tempo del round', () => {
  it('sono minuti e secondi, con lo zero davanti', () => {
    expect(fmt(0)).toBe('00:00');
    expect(fmt(59)).toBe('00:59');
    expect(fmt(50 * 60)).toBe('50:00');
    expect(fmt(9 * 60 + 5)).toBe('09:05');
  });

  it('sforato, porta il meno', () => {
    expect(fmt(-1)).toBe('-00:01');
    expect(fmt(-12 * 60 - 34)).toBe('-12:34');
  });

  it("passata l'ora mostra le ore", () => {
    // Senza, un round aperto da una notte diceva "-18008:27": dodici giorni e
    // mezzo contati in minuti, che nessuno legge a colpo d'occhio.
    expect(fmt(3600)).toBe('1:00:00');
    expect(fmt(-(3600 + 5 * 60 + 7))).toBe('-1:05:07');
    expect(fmt(-(12 * 3600 + 3 * 60))).toBe('-12:03:00');
  });

  it('i secondi a metà si troncano, non si arrotondano', () => {
    // Il conto alla rovescia non deve mostrare un secondo che non è passato.
    expect(fmt(61.9)).toBe('01:01');
  });
});

describe('il tempo sui tavoli', () => {
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it('non sparisce quando la Regia si ridisegna', async () => {
    // Ogni 4 secondi la Regia rilegge tutto: i tavoli nascevano senza tempo e
    // restavano vuoti fino al giro del conto alla rovescia. Lampeggiavano.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const ends = new Date(Date.now() + 42 * 60_000 + 19_500).toISOString();
    const pairing = { id: 1, table_number: 1, player_a: 'Uno', player_b: 'Due',
      player_a_registration_id: 1, player_b_registration_id: 2, result: '' };
    const answers = {
      '/rounds': [{ id: 5, number: 1, phase: 'swiss', ends_at: ends, pairings: [pairing] }],
      '/my-role': { role: 'organizer' }, '/deck-checks': [], '/standings': [], '/bracket': [],
    };
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const path = Object.keys(answers).find((end) => String(url).endsWith(end));
      const body = path ? answers[path] : { id: 24, name: 'Prova', status: 'running' };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    }));
    const host = document.createElement('div');
    const view = mountConsole(host, '24');
    await vi.waitFor(() => expect(host.querySelector('.tbl-clock')).not.toBe(null));
    expect(host.querySelector('.tbl-clock').textContent).toMatch(/^42:1\d$/);
    view.destroy();
  });
});
