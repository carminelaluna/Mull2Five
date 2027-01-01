/**
 * round-robin.test.js — Il girone in Regia e nei moduli: i turni sono contati dall'inizio, e finiti quelli si chiude.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));

import { mountConsole, plannedSwissRounds } from '../js/console.js';
import { capForRoundRobin } from '../js/organizer-common.js';

const NAMES = ['Ada', 'Bruno', 'Carla', 'Dino', 'Elsa'];
const match = (id, a, b, result = 'A') => ({ id, table_number: id % 10, result, match_wins_a: result ? 2 : 0, match_wins_b: 0,
  player_a: NAMES[a], player_a_registration_id: a + 1, player_b: NAMES[b] ?? null, player_b_registration_id: b == null ? null : b + 1,
  seats: [a, b].filter((i) => i != null).map((i) => ({ registration_id: i + 1, name: NAMES[i] })), winner_seat: null, lost_seats: [] });
const round = (number, results = 'A') => ({ id: number, number, phase: 'swiss', ends_at: null, outdated: false,
  pairings: [match(number * 10 + 1, 0, 1, results), match(number * 10 + 2, 2, 3, results)] });

let view;
async function regia(rounds, tournament = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const path = String(url);
    const ok = (body) => ({ ok: true, status: 200, json: async () => structuredClone(body) });
    if (path.endsWith('/rounds')) return ok(rounds);
    if (path.endsWith('/my-role')) return ok({ role: 'organizer' });
    if (/(standings|deck-checks|bracket)$/.test(path)) return ok([]);
    return ok({ id: 24, status: 'running', structure: 'round_robin', swiss_rounds: 0, best_of: 3, ...tournament });
  }));
  document.body.innerHTML = '<div id="toast"></div>';
  const host = document.createElement('div');
  document.body.append(host);
  view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table')).not.toBe(null));
  return (name) => host.querySelector(`[data-el="${name}"]`);
}

afterEach(() => { view?.destroy(); vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ''; });

describe('il girone in Regia', () => {
  it('conta un turno per avversario, e uno in più se sono dispari', () => {
    const robin = { structure: 'round_robin', swiss_rounds: 9 };
    expect(plannedSwissRounds(robin, [round(1)])).toBe(3);
    const five = { pairings: [match(1, 0, 1), match(2, 2, 3), match(3, 4, null)] };
    expect(plannedSwissRounds(robin, [five])).toBe(5);
  });

  it('dice a che turno è, e gli abbinamenti a mano non li offre', async () => {
    const el = await regia([round(1, '')]);
    expect(el('roundTitle').textContent).toBe('Turno 1 di 3');
    expect(el('genRound').style.display).toBe('');
    expect(el('handRound').style.display).toBe('none');
    expect(document.querySelector('[data-action="hand-edit"]')).toBe(null);
  });

  it('quando tutti hanno incontrato tutti resta solo da chiudere', async () => {
    const el = await regia([round(1), round(2), round(3)]);
    expect(el('genRound').style.display).toBe('none');
    expect(el('closeTournament').className).toBe('primary');
  });

  it('una svizzera con gli stessi turni può ancora farne uno in più', async () => {
    const el = await regia([round(1), round(2), round(3)], { structure: 'swiss' });
    expect(el('genRound').style.display).toBe('');
    expect(el('handRound').style.display).toBe('');
  });
});

describe('i posti di un girone', () => {
  it('scendono a otto, e tornano liberi se si cambia idea', () => {
    const seats = Object.assign(document.createElement('input'), { type: 'number', value: '64' });
    capForRoundRobin(true, seats);
    expect([seats.value, seats.max]).toEqual(['8', '8']);
    capForRoundRobin(false, seats);
    expect(seats.max).toBe('');
    seats.value = '6';
    capForRoundRobin(true, seats);
    expect(seats.value).toBe('6');
  });
});
