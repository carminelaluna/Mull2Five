/**
 * console-four.test.js — La Regia ai tavoli da quattro (Commander).
 *
 * Non c'è un punteggio: si tocca chi ha vinto. Chi perde a tavolino esce e gli altri continuano.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mountConsole, nextBracketMatches, plannedSwissRounds } from '../js/console.js';
import { isRematch, isShort, makeBoard, playedPairs, seat, toPairings } from '../js/pairing-board.js';

const NAMES = ['Ada', 'Bruno', 'Carla', 'Dino', 'Elsa', 'Fabio', 'Gaia'];
const table = (n, first, count, more = {}) => ({ id: n * 10, table_number: n, result: '', match_wins_a: 0, match_wins_b: 0,
  player_a: NAMES[first], player_b: NAMES[first + 1], player_a_registration_id: first + 1, player_b_registration_id: first + 2,
  seats: Array.from({ length: count }, (_, i) => ({ registration_id: first + i + 1, name: NAMES[first + i] })),
  winner_seat: null, lost_seats: [], report_winner_seat: null, ...more });

let view;
async function regia({ tables, phase = 'swiss', bracket = [], answer = (p, body) => ({ result: body.winner_seat ? 'W' : 'D', winner_seat: body.winner_seat || null }) } = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const round = { id: 1, number: 1, phase, ends_at: null, outdated: false, pairings: tables || [table(1, 0, 4), table(2, 4, 3)] };
  const writes = [];
  vi.stubGlobal('fetch', vi.fn(async (url, opts = {}) => {
    const path = String(url);
    const ok = (body) => ({ ok: true, status: 200, json: async () => structuredClone(body) });
    const pairing = round.pairings.find((p) => path.includes(`/pairings/${p.id}/`));
    if (opts.method) writes.push([opts.method, path.split('/tournaments/24')[1], opts.body ? JSON.parse(opts.body) : null]);
    if (opts.method === 'PATCH') { Object.assign(pairing, answer(pairing, JSON.parse(opts.body))); return ok(round); }
    if (opts.method === 'DELETE') { pairing.lost_seats = []; return ok(round); }
    if (path.endsWith('/rounds')) return ok([round]);
    if (path.endsWith('/my-role')) return ok({ role: 'organizer' });
    if (path.endsWith('/bracket')) return ok(bracket);
    if (path.endsWith('/standings') || path.endsWith('/deck-checks')) return ok([]);
    return ok({ id: 24, status: 'running', structure: 'swiss_topcut', swiss_rounds: 3, top_cut_size: 4, best_of: 1, table_size: 4 });
  }));
  document.body.innerHTML = '<div id="toast"></div>';
  const host = document.createElement('div');
  document.body.append(host);
  view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table')).not.toBe(null));
  const card = (n) => host.querySelector(`[data-table="${n * 10}"]`);
  return { host, writes, card, texts: (n, what) => [...card(n).querySelectorAll(what)].map((x) => x.textContent.trim()) };
}

afterEach(() => { view?.destroy(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

describe('un tavolo da quattro in Regia', () => {
  it('mostra tutti i nomi, e un tocco dice chi ha vinto', async () => {
    const { card, texts, writes } = await regia();
    expect(texts(1, '.ctl-name')).toEqual(['Ada', 'Bruno', 'Carla', 'Dino']);
    expect(texts(2, '.ctl-name')).toEqual(['Elsa', 'Fabio', 'Gaia']);
    expect(card(1).getAttribute('aria-label')).toBe('Tavolo 1: Ada – Bruno – Carla – Dino');
    card(1).querySelector('[data-score="w3"]').click();
    await vi.waitFor(() => expect(texts(1, '.ctl-outcome')).toEqual(['Vince Carla']));
    expect(writes).toEqual([['PATCH', '/pairings/10/result', { winner_seat: 3 }]]);
    expect(texts(1, '.won .ctl-name')).toEqual(['Carla']);
    expect(texts(1, '.ctl-name')).toHaveLength(4);   // la scheda tiene righe e altezza
    card(2).querySelector('[data-score="w0"]').click();
    await vi.waitFor(() => expect(texts(2, '.ctl-outcome')).toEqual(['Patta']));
    expect(card(2).querySelector('.won')).toBe(null);
  });

  it('una correzione passa da /correct, e ritoccare lo stesso nome non manda niente', async () => {
    const { card, writes } = await regia({ tables: [table(1, 0, 4, { result: 'W', winner_seat: 2 })] });
    card(1).querySelector('[data-action="edit"]').click();
    expect(card(1).querySelector('[data-score="w2"]').getAttribute('aria-pressed')).toBe('true');
    card(1).querySelector('[data-score="w2"]').click();
    expect(writes).toEqual([]);
    card(1).querySelector('[data-action="edit"]').click();
    card(1).querySelector('[data-score="w4"]').click();
    await vi.waitFor(() => expect(writes).toEqual([['PATCH', '/pairings/10/correct', { winner_seat: 4 }]]));
  });

  it('un risultato proposto dice chi avrebbe vinto', async () => {
    const { texts, card } = await regia({ tables: [table(1, 0, 4, { report_status: 'pending', report_winner_seat: 2 })] });
    expect(texts(1, '.ctl-outcome')).toEqual(['Vince Bruno']);
    expect(card(1).querySelector('[data-action="confirm-report"]')).not.toBe(null);
  });

  it('chi ha perso a tavolino non può vincere, e la sconfitta si toglie', async () => {
    vi.stubGlobal('confirm', () => true);
    const { host, card, texts, writes } = await regia({ tables: [table(1, 0, 4, { lost_seats: [1] })] });
    expect(texts(1, '.lost .ctl-name')).toEqual(['Ada']);
    expect(card(1).querySelector('[data-score="w1"]')).toBe(null);
    expect(host.querySelector('[data-action="redo"]').disabled).toBe(true);
    card(1).querySelector('[data-action="toggle-penalties"]').click();
    expect(card(1).querySelectorAll('[data-action="no-show"]')).toHaveLength(3);
    card(1).querySelector('[data-action="withdraw-loss"]').click();
    await vi.waitFor(() => expect(writes).toEqual([['DELETE', '/pairings/10/lost-seats/1', null]]));
    await vi.waitFor(() => expect(card(1).querySelector('[data-score="w1"]')).not.toBe(null));
  });

  it('in finale una patta è già del meglio classificato, e si dice', async () => {
    const { card, texts } = await regia({ phase: 'topcut', tables: [table(1, 0, 4)], answer: () => ({ result: 'W', winner_seat: 1 }),
      bracket: [{ round_number: 1, player_a: 'Ada', player_b: 'Bruno', players: NAMES.slice(0, 4), winner: 'Ada', match_wins_a: 0, match_wins_b: 0 }] });
    expect([...document.querySelectorAll('.br-side')].map((x) => x.textContent)).toEqual(NAMES.slice(0, 4));
    card(1).querySelector('[data-score="w0"]').click();
    await vi.waitFor(() => expect(texts(1, '.ctl-outcome')).toEqual(['Vince Ada']));
    expect(document.querySelector('#toast').textContent).toContain('Patta in finale: vince Ada');
  });
});

describe('i turni a quattro', () => {
  const four = (extra) => ({ table_size: 4, structure: 'swiss_topcut', swiss_rounds: 1, top_cut_size: 4, ...extra });
  const round = (phase, tables) => ({ phase, pairings: Array.from({ length: tables }, (_, n) => ({ player_a_registration_id: n * 4 + 1,
    player_b_registration_id: n * 4 + 2, seats: [1, 2, 3, 4].map((i) => ({ registration_id: n * 4 + i, name: `P${i}` })) })) });
  it('ne bastano meno che a due', () => {
    expect([4, 5, 8, 9, 32, 33].map((n) => plannedSwissRounds({ table_size: 4 }, [round('swiss', n)]))).toEqual([3, 4, 4, 5, 5, 6]);
  });
  it('dopo la svizzera la finale, o quattro tavoli per i primi sedici', () => {
    expect(nextBracketMatches(four(), [round('swiss', 4)], [])).toBe(1);
    expect(nextBracketMatches(four({ top_cut_size: 16 }), [round('swiss', 4)], [])).toBe(4);
    expect(nextBracketMatches(four({ top_cut_size: 16 }), [round('swiss', 2)], [])).toBe(1);   // sotto i dodici solo la finale
    expect(nextBracketMatches(four(), [round('swiss', 4), round('topcut', 4)], [])).toBe(1);
    expect(nextBracketMatches(four(), [round('swiss', 4), round('topcut', 1)], [])).toBe(0);
  });
});

describe('gli abbinamenti a mano a quattro', () => {
  const data = { players: NAMES.map((name, i) => ({ registration_id: i + 1, name })), pairings: [
    { table_number: 1, player_a_registration_id: 1, player_b_registration_id: 2, player_c_registration_id: 3, player_d_registration_id: 4 },
    { table_number: 2, player_a_registration_id: 5, player_b_registration_id: 6, player_c_registration_id: 7, player_d_registration_id: null }] };
  it('si scambia fra i tavoli, un buco si chiude, e in due non si gioca', () => {
    const board = makeBoard(data, 4);
    seat(board, 0, 'd', 7);   // Gaia al posto di Dino, che va al tavolo 2
    expect(toPairings(board).map((p) => Object.values(p))).toEqual([[1, 1, 2, 3, 7], [2, 5, 6, 4, null]]);
    seat(board, 1, 'a', null);
    expect(toPairings(board)[1]).toMatchObject({ player_a_registration_id: 6, player_b_registration_id: 4, player_c_registration_id: null });
    expect(isShort(board, board.rows[1])).toBe(true);
    expect(isShort(board, board.rows[0])).toBe(false);
  });
  it('dice se due di loro si sono già incontrati', () => {
    const played = playedPairs([{ number: 1, pairings: [table(1, 0, 4)] }], 2);
    expect(isRematch({ a: 5, b: 1, c: 6, d: 3 }, played)).toBe(true);
    expect(isRematch({ a: 5, b: 1, c: 6, d: null }, played)).toBe(false);
  });
});
