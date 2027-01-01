/**
 * console-timer.test.js — Il tempo del round come si legge in sala.
 *
 * Il segno meno conta: a un judge serve sapere di quanto si è sforato. Ma oltre
 * l'ora i minuti da soli diventano illeggibili, ed è quello che si vedeva in
 * Regia su un round lasciato aperto.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fmt, mountConsole, nextBracketMatches } from '../js/console.js';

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

const round = (number, ends_at = null) => ({ id: number, number, phase: 'swiss', ends_at, pairings: [{
  id: number * 10, table_number: 1, player_a: 'Uno', player_b: 'Due',
  player_a_registration_id: 1, player_b_registration_id: 2, result: '' }] });

/** La Regia con questi turni, vista da un organizzatore. I turni si possono cambiare a partita in corso. */
async function regia(rounds, tournament = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const answers = { '/rounds': rounds, '/my-role': { role: 'organizer' }, '/deck-checks': [], '/standings': [], '/bracket': [] };
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const path = Object.keys(answers).find((end) => String(url).endsWith(end));
    const body = path ? structuredClone(answers[path]) : { id: 24, name: 'Prova', status: 'running', ...tournament };
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  }));
  const host = document.createElement('div');
  const view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table .ctl-name')).not.toBe(null));
  return { host, view };
}

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('il timer è dell\'ultimo turno', () => {
  const buttons = (host) => ['restart', 'stop', 'extend5', 'extend10'].map((n) => host.querySelector(`[data-el="${n}"]`).disabled);
  const open = (host, number) => host.querySelector(`[data-round="${number}"]`).click();

  it('da un turno vecchio i pulsanti sono spenti', async () => {
    // Agivano sempre sull'ultimo: "Stop" guardando il Round 1 fermava il Round 2.
    const { host, view } = await regia([round(1), round(2)]);
    expect(buttons(host)).toEqual([false, false, false, false]);
    open(host, 1);
    expect(buttons(host)).toEqual([true, true, true, true]);
    open(host, 2);
    expect(buttons(host)).toEqual([false, false, false, false]);
    view.destroy();
  });

  it('chi guarda l\'ultimo turno passa a quello nuovo, chi ne rilegge uno vecchio resta lì', async () => {
    const rounds = [round(1), round(2)];
    const { host, view } = await regia(rounds);
    const active = () => host.querySelector('.ctl-tab.active').dataset.round;
    rounds.push(round(3));   // l'ha generato un altro dispositivo
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(active()).toBe('3'));
    open(host, 1);
    rounds.push(round(4));
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(host.querySelector('[data-round="4"]')).not.toBe(null));
    expect(active()).toBe('1');
    view.destroy();
  });
});

describe('il tempo sui tavoli', () => {
  it('non sparisce quando la Regia si ridisegna', async () => {
    // Ogni 4 secondi la Regia rilegge tutto: i tavoli nascevano senza tempo e
    // restavano vuoti fino al giro del conto alla rovescia. Lampeggiavano.
    const ends = new Date(Date.now() + 42 * 60_000 + 19_500).toISOString();
    const { host, view } = await regia([round(1, ends)]);
    expect(host.querySelector('.tbl-clock').textContent).toMatch(/^42:1\d$/);
    view.destroy();
  });
});

describe('quale turno viene dopo', () => {
  /* Un turno con questi tavoli: ogni coppia sono due iscrizioni, null è un bye. */
  const played = (phase, ...tables) => ({ phase, pairings: tables.map(([a, b]) => (
    { player_a_registration_id: a, player_b_registration_id: b })) });
  const eight = played('swiss', [1, 2], [3, 4], [5, 6], [7, 8]);
  const topCut = (swiss_rounds, top_cut_size) => ({ structure: 'swiss_topcut', swiss_rounds, top_cut_size });

  it('otto giocatori, tre turni e Top 4: semifinali, finale, e poi basta', () => {
    const rounds = [eight, eight];
    expect(nextBracketMatches(topCut(3, 4), rounds, [])).toBe(null);
    rounds.push(eight);
    expect(nextBracketMatches(topCut(3, 4), rounds, [])).toBe(2);
    rounds.push(played('topcut', [1, 4], [2, 3]));
    expect(nextBracketMatches(topCut(3, 4), rounds, [])).toBe(1);
    rounds.push(played('topcut', [1, 2]));
    expect(nextBracketMatches(topCut(3, 4), rounds, [])).toBe(0);
  });

  it('senza un numero di turni scelto bastano quelli per i giocatori', () => {
    expect(nextBracketMatches(topCut(0, 8), [eight, eight], [])).toBe(null);
    expect(nextBracketMatches(topCut(0, 8), [eight, eight, eight], [])).toBe(4);
  });

  it('la top cut automatica è a 4 fino a 16 giocatori, a 8 da 17', () => {
    const auto = { structure: 'swiss_topcut', swiss_rounds: 1, top_cut_size: 4, top_cut_auto: true };
    const swiss = (players) => played('swiss', ...Array.from({ length: Math.ceil(players / 2) }, (_, i) => [2 * i + 1, 2 * i + 2 <= players ? 2 * i + 2 : null]));
    expect(nextBracketMatches(auto, [swiss(16)], [])).toBe(2);
    expect(nextBracketMatches(auto, [swiss(17)], [])).toBe(4);
  });

  it('chi si ritira non conta: se restano in due è già la finale', () => {
    const four = played('swiss', [1, 2], [3, 4]);
    const standings = [{ registration_id: 3, dropped: true }, { registration_id: 4, dropped: true }];
    expect(nextBracketMatches(topCut(2, 4), [four, four], standings)).toBe(1);
  });

  it('la svizzera pura non ha tabellone, l\'eliminazione diretta sì', () => {
    expect(nextBracketMatches({ structure: 'swiss', swiss_rounds: 1, top_cut_size: 8 }, [eight], [])).toBe(null);
    const direct = { structure: 'single_elimination', swiss_rounds: 0, top_cut_size: 8 };
    expect(nextBracketMatches(direct, [played('elimination', [1, 8], [4, 5], [2, 7], [3, 6])], [])).toBe(2);
    expect(nextBracketMatches(direct, [], [])).toBe(null);
  });
});

describe('il pulsante del turno dopo', () => {
  const label = (host) => host.querySelector('[data-el="genRound"]');

  it('dice cosa genera, e con la finale sparisce', async () => {
    const swiss = round(1);
    const cut = { structure: 'swiss_topcut', swiss_rounds: 1, top_cut_size: 2 };
    const before = await regia([swiss], cut);
    expect(label(before.host).textContent).toBe('Genera finale');
    before.view.destroy();
    const final = await regia([swiss, { ...round(2), phase: 'topcut' }], cut);
    expect(label(final.host).style.display).toBe('none');
    expect(final.host.querySelector('[data-el="handRound"]').style.display).toBe('none');
    expect(final.host.querySelector('[data-el="closeTournament"]').style.display).toBe('');
    final.view.destroy();
  });

  it('in svizzera resta "Genera il turno successivo"', async () => {
    const { host, view } = await regia([round(1)]);
    expect(label(host).textContent).toBe('Genera il turno successivo');
    view.destroy();
  });
});
