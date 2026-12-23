/**
 * console-board.test.js — Il tabellone della Regia: una scheda per tavolo e il
 * risultato con un tocco.
 *
 * Un tocco solo vuol dire che un errore si paga caro: qui si controlla che parta
 * il punteggio giusto, una volta sola, e che niente si sposti sotto il dito.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { resultChoices } from '../js/console-tables.js';
import { mountConsole } from '../js/console.js';
import { scoresFor } from '../js/games.js';

describe('i punteggi da toccare', () => {
  it('al meglio di 3: due per giocatore, la patta, e gli altri nella tendina', () => {
    expect(resultChoices(scoresFor(3))).toEqual({
      a: ['2-0', '2-1'], b: ['0-2', '1-2'], draw: '1-1', rare: ['1-0', '0-1', '0-0'],
    });
  });
  it('al meglio di 1, di 2 e nei playoff', () => {
    expect(resultChoices(scoresFor(1))).toEqual({ a: ['1-0'], b: ['0-1'], draw: '0-0', rare: [] });
    expect(resultChoices(scoresFor(2))).toEqual({ a: ['2-0', '1-0'], b: ['0-2', '0-1'], draw: '1-1', rare: ['0-0'] });
    expect(resultChoices(scoresFor(3, { playoff: true }))).toEqual({ a: ['2-0', '2-1'], b: ['0-2', '1-2'], draw: null, rare: ['1-0', '0-1'] });
  });
  it('nessun punteggio possibile resta fuori', () => {
    for (const bestOf of [1, 2, 3]) for (const intentionalDraws of [true, false]) for (const playoff of [true, false]) {
      const all = scoresFor(bestOf, { playoff, intentionalDraws });
      const { a, b, draw, rare } = resultChoices(all);
      expect([...a, ...b, ...(draw ? [draw] : []), ...rare].sort()).toEqual([...all].sort());
    }
  });
});

const table = (n, a, b, more = {}) => ({ id: n * 10, table_number: n, player_a: a, player_b: b,
  player_a_registration_id: n * 2 - 1, player_b_registration_id: b ? n * 2 : null, result: '', match_wins_a: 0, match_wins_b: 0, ...more });
const RESULT = { '2-0': 'A', '0-2': 'B', '1-1': 'D' };

let view;
/** Una Regia col suo piccolo server: i risultati si salvano, e si può tenere ferma una risposta. */
async function regia({ tables, number = 1, tournament = {}, role = 'organizer', standings = [] } = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const round = { id: 1, number, phase: 'swiss', ends_at: null, outdated: false,
    pairings: tables || [table(1, 'Ada', 'Bruno'), table(2, 'Carla', 'Dino'), table(3, 'Elsa', null)] };
  const server = { round, writes: [], hold: null, fail: false };
  vi.stubGlobal('fetch', vi.fn(async (url, opts = {}) => {
    const path = String(url);
    const ok = (body) => ({ ok: true, status: 200, json: async () => structuredClone(body) });
    if (opts.method === 'PATCH') {
      const body = JSON.parse(opts.body);
      server.writes.push([path.split('/tournaments/24')[1], `${body.match_wins_a}-${body.match_wins_b}`]);
      if (server.fail) return { ok: false, status: 409, json: async () => ({ detail: 'no' }) };
      const saved = round.pairings.find((p) => path.includes(`/pairings/${p.id}/`));
      Object.assign(saved, body, { result: RESULT[`${body.match_wins_a}-${body.match_wins_b}`] || 'A' });
      const answer = ok(round); const snapshot = structuredClone(round);
      if (server.hold) await server.hold;
      return { ...answer, json: async () => snapshot };
    }
    if (path.endsWith('/rounds')) {
      const snapshot = structuredClone([round]);
      if (server.holdRounds) await server.holdRounds;
      return ok(snapshot);
    }
    if (path.endsWith('/my-role')) return ok({ role });
    if (path.endsWith('/standings')) return ok(standings);
    if (path.endsWith('/deck-checks') || path.endsWith('/bracket')) return ok([]);
    return ok({ id: 24, status: 'running', structure: 'swiss', swiss_rounds: 3, ...tournament });
  }));
  const host = document.createElement('div');
  document.body.append(host);
  view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table')).not.toBe(null));
  const el = (name) => host.querySelector(`[data-el="${name}"]`);
  const card = (n) => host.querySelector(`[data-table="${n * 10}"]`);
  return { host, server, el, card, tap: (n, score) => card(n).querySelector(`[data-score="${score}"]`).click() };
}
const turn = async () => { vi.advanceTimersByTime(4000); await new Promise((resolve) => { setTimeout(resolve, 30); }); };

afterEach(() => { view?.destroy(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

describe('il tabellone', () => {
  it('un tocco segna il tavolo, e a turno finito si accende il passo dopo', async () => {
    const { server, el, card, tap } = await regia();
    expect(el('roundTitle').textContent).toBe('Turno 1 di 3');
    expect(el('roundLabel').textContent).toBe('Partite ancora in gioco: 2 su 2');   // il bye non conta
    expect(el('genRound').disabled).toBe(true);
    expect(el('handRound').disabled).toBe(true);

    tap(1, '0-2');   // sulla riga di Bruno
    await vi.waitFor(() => expect(card(1).querySelector('.ctl-outcome')?.textContent).toBe('Vince Bruno'));
    expect(server.writes).toEqual([['/pairings/10/result', '0-2']]);
    expect(card(1).querySelector('.won').textContent).toContain('Bruno');
    expect(el('roundLabel').textContent).toBe('Partite ancora in gioco: 1 su 2');
    expect(el('genRound').disabled).toBe(true);

    tap(2, '1-1');
    await vi.waitFor(() => expect(el('roundLabel').textContent).toBe('Tutte le partite sono finite'));
    expect(card(2).querySelector('.ctl-outcome').textContent).toBe('Patta');
    expect(card(2).querySelector('.won')).toBe(null);
    expect(el('genRound').disabled).toBe(false);
    expect(el('genRound').className).toBe('primary');
  });

  it('al primo risultato i pulsanti sopra i tavoli si spengono, ma restano', async () => {
    const { host, card, tap } = await regia();
    const tools = () => [...host.querySelectorAll('.ctl-pairing-tools button')].map((b) => [b.dataset.action, b.disabled]);
    expect(tools()).toEqual([['hand-edit', false], ['redo', false]]);
    tap(1, '2-0');
    await vi.waitFor(() => expect(card(1).classList.contains('is-done')).toBe(true));
    expect(tools()).toEqual([['hand-edit', true], ['redo', true]]);
  });

  it('vista judge: un tavolo che finisce adesso resta al suo posto, uno già finito no', async () => {
    const { el, card, tap } = await regia();
    el('judgeToggle').click();
    tap(1, '2-0');
    await vi.waitFor(() => expect(card(1).classList.contains('is-done')).toBe(true));
    el('judgeToggle').click(); el('judgeToggle').click();   // si riapre: ora è finito da prima
    expect(card(1)).toBe(null);
    expect(card(2)).not.toBe(null);
  });

  it('finiti i turni previsti il pulsante in evidenza è Chiudi torneo', async () => {
    const { el, tap } = await regia({ number: 1, tables: [table(1, 'Ada', 'Bruno')], tournament: { swiss_rounds: 1 } });
    expect(el('closeTournament').className).toBe('secondary');
    tap(1, '2-0');
    await vi.waitFor(() => expect(el('closeTournament').className).toBe('primary'));
    expect(el('genRound').className).toBe('secondary');
    expect(el('genRound').disabled).toBe(false);   // un turno in più si può, con la conferma
  });

  it('i pulsanti di ogni riga dicono chi vince, e quelli rari stanno nella tendina', async () => {
    const { card } = await regia();
    const spoken = [...card(1).querySelectorAll('.ctl-score')].map((b) => b.getAttribute('aria-label'));
    expect(spoken).toEqual(['Tavolo 1: vince Ada 2 – 0', 'Tavolo 1: vince Ada 2 – 1',
      'Tavolo 1: vince Bruno 2 – 0', 'Tavolo 1: vince Bruno 2 – 1', 'Tavolo 1: patta 1 – 1']);
    expect([...card(1).querySelectorAll('option')].map((o) => o.textContent))
      .toEqual(['Altro…', '1 – 0 per Ada', '1 – 0 per Bruno', '0 – 0 (patta)']);
  });

  it('due tocchi di fila sullo stesso tavolo ne mandano uno solo', async () => {
    const { server, card, tap } = await regia();
    let go; server.hold = new Promise((resolve) => { go = resolve; });
    tap(1, '2-0');
    tap(1, '2-1');
    tap(1, '0-2');
    go();
    await vi.waitFor(() => expect(card(1).querySelector('.ctl-outcome')).not.toBe(null));
    expect(server.writes).toHaveLength(1);
  });

  it('se il risultato non passa il tavolo torna da segnare', async () => {
    const { server, card, tap } = await regia();
    server.fail = true;
    tap(1, '2-0');
    await vi.waitFor(() => expect(card(1).classList.contains('sending')).toBe(false));
    expect(card(1).querySelector('[data-score="2-0"]').disabled).toBe(false);
  });

  it('due risultati insieme restano tutti e due, anche se le risposte si scavalcano', async () => {
    const { server, el, card, tap } = await regia();
    let first; server.hold = new Promise((resolve) => { first = resolve; });
    tap(1, '2-0');
    await vi.waitFor(() => expect(server.writes).toHaveLength(1));
    server.hold = null;
    tap(2, '0-2');
    await vi.waitFor(() => expect(card(2).querySelector('.ctl-outcome')).not.toBe(null));
    first();   // risponde per ultimo, e non sa del secondo tavolo
    await vi.waitFor(() => expect(el('roundLabel').textContent).toBe('Tutte le partite sono finite'));
    expect(card(2).querySelector('.ctl-outcome').textContent).toBe('Vince Dino');
  });

  it('un elenco chiesto prima del risultato non riapre il tavolo', async () => {
    const { server, card, tap } = await regia();
    let go; server.holdRounds = new Promise((resolve) => { go = resolve; });
    vi.advanceTimersByTime(4000);   // il giro parte e resta per strada
    await Promise.resolve();
    server.holdRounds = null;
    tap(1, '2-0');
    await vi.waitFor(() => expect(card(1).querySelector('.ctl-outcome')).not.toBe(null));
    go();
    await new Promise((resolve) => { setTimeout(resolve, 60); });
    expect(card(1).querySelector('.ctl-outcome')).not.toBe(null);
  });

  it('se non cambia niente le schede restano le stesse, e a dito giù non si tocca niente', async () => {
    const { host, server, card } = await regia();
    const before = card(1);
    await turn();
    expect(card(1)).toBe(before);

    before.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    server.round.pairings[1].table_status = 'called';
    await turn();
    expect(card(1)).toBe(before);
    document.dispatchEvent(new Event('pointerup'));
    await vi.waitFor(() => expect(host.textContent).toContain('chiamato'));
    expect(card(1)).not.toBe(before);
  });

  it('Modifica si può annullare, e lo stesso punteggio non è una correzione', async () => {
    const { server, card, tap } = await regia({ tables: [table(1, 'Ada', 'Bruno', { result: 'A', match_wins_a: 2 })] });
    const edit = () => card(1).querySelector('[data-action="edit"]').click();
    edit();
    expect(card(1).querySelector('[data-score="2-0"]').getAttribute('aria-pressed')).toBe('true');
    card(1).querySelector('[data-action="cancel-edit"]').click();
    expect(card(1).querySelector('.ctl-outcome').textContent).toBe('Vince Ada');
    edit(); tap(1, '2-0');
    expect(card(1).querySelector('.ctl-outcome')).not.toBe(null);
    expect(server.writes).toEqual([]);
    edit(); tap(1, '0-2');
    await vi.waitFor(() => expect(card(1).querySelector('.ctl-outcome')?.textContent).toBe('Vince Bruno'));
    expect(server.writes).toEqual([['/pairings/10/correct', '0-2']]);
  });

  it('dal secondo turno accanto al nome ci sono i punti', async () => {
    const standings = [{ registration_id: 1, position: 1, name: 'Ada', points: 3 }];
    const first = await regia({ standings });
    expect(first.card(1).textContent).not.toContain('3 pt');
    view.destroy();
    const second = await regia({ standings, number: 2 });
    expect(second.card(1).querySelector('.ctl-name').textContent).toBe('Ada 3 pt');
  });

  it('un risultato proposto lo conferma chi può, e non si riscrive', async () => {
    const proposed = [table(1, 'Ada', 'Bruno', { report_status: 'pending', report_score: '2-1' })];
    for (const [role, buttons] of [['scorekeeper', 1], ['judge', 0]]) {
      const { card, el } = await regia({ tables: structuredClone(proposed), role });
      expect([...card(1).querySelectorAll('.ctl-games')].map((n) => n.textContent)).toEqual(['2', '1']);
      expect(card(1).querySelectorAll('[data-action="confirm-report"]')).toHaveLength(buttons);
      expect(card(1).querySelectorAll('[data-score], select')).toHaveLength(0);
      expect(el('roundLabel').textContent).toBe('Partite ancora in gioco: 1 su 1');
      view.destroy();
    }
  });

  it('a torneo chiuso un tavolo senza risultato lo scrive solo chi organizza', async () => {
    for (const [role, buttons] of [['organizer', 5], ['judge', 0]]) {
      const { card } = await regia({ role, tournament: { status: 'completed' } });
      expect(card(1).querySelectorAll('[data-score]')).toHaveLength(buttons);
      view.destroy();
    }
  });
});
