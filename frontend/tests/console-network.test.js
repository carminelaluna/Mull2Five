/**
 * console-network.test.js — La Regia quando la rete va e viene.
 *
 * Ogni quattro secondi si riallinea: se una richiesta cadeva si svuotava, e il
 * menu del risultato si chiudeva in mano a chi lo stava usando.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mountConsole } from '../js/console.js';

const round = { id: 1, number: 1, phase: 'swiss', ends_at: null, outdated: false, pairings: [{
  id: 11, table_number: 1, player_a: 'Ada', player_b: 'Bruno', result: '',
  player_a_registration_id: 1, player_b_registration_id: 2, match_wins_a: 0, match_wins_b: 0 }] };

let view;
async function regia({ role = 'organizer', pairing = {} } = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const net = { status: 200, polls: 0 };
  const table = { ...round.pairings[0], ...pairing };
  const answers = { '/rounds': [{ ...round, pairings: [table] }], '/my-role': { role }, '/deck-checks': [], '/standings': [], '/bracket': [] };
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    if (net.status === 0) throw new TypeError('Failed to fetch');
    const path = Object.keys(answers).find((end) => String(url).endsWith(end));
    if (path === '/bracket') net.polls += 1;   // l'ultima richiesta del giro
    return { ok: net.status === 200, status: net.status, json: async () => (path ? structuredClone(answers[path]) : { id: 24, status: 'running' }) };
  }));
  const host = document.createElement('div');
  document.body.append(host);
  view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table .ctl-name')).not.toBe(null));
  return { host, net, table, offline: () => host.querySelector('[data-el="offline"]') };
}

afterEach(() => {
  view?.destroy(); vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = '';
});

describe('la Regia', () => {
  it.each([0, 502])('tiene gli ultimi dati se la risposta non arriva (%i)', async (status) => {
    const { host, net, offline } = await regia();
    expect(offline().style.display).toBe('none');
    net.status = status;
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(offline().style.display).toBe('block'));
    expect(host.querySelector('.ctl-name').textContent).toContain('Ada');
    expect(host.querySelector('[data-el="genRound"]').style.display).toBe('');
    net.status = 200;
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(offline().style.display).toBe('none'));
  });

  it('aperta senza rete non dice che il torneo non è iniziato', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    const host = document.createElement('div');
    document.body.append(host);
    view = mountConsole(host, '24');
    await vi.waitFor(() => expect(host.querySelector('[data-el="offline"]').style.display).toBe('block'));
    expect(host.querySelector('[data-el="roundLabel"]').textContent).toBe('');
  });

  it('cambiata scheda subito dopo un risultato, non si disegna più', async () => {
    const { host } = await regia();
    host.querySelector('[data-score="2-0"]').click();
    await vi.waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).endsWith('/result'))).toBe(true));
    view.destroy();
    fetch.mockClear();
    // La classifica si rilegge poco più di mezzo secondo dopo il risultato.
    await new Promise((resolve) => { setTimeout(resolve, 800); });
    expect(fetch).not.toHaveBeenCalled();
    expect(host.innerHTML).toBe('');
  });

  it.each([['organizer', 1], ['head_judge', 0], ['scorekeeper', 0], ['judge', 0]])(
    'un risultato già scritto lo corregge solo chi organizza (%s)', async (role, buttons) => {
      const { host } = await regia({ role, pairing: { result: 'A', match_wins_a: 2 } });
      expect([...host.querySelectorAll('.ctl-games')].map((n) => n.textContent)).toEqual(['2', '0']);
      expect(host.querySelector('.ctl-outcome').textContent).toBe('Vince Ada');
      expect(host.querySelectorAll('[data-action="edit"]')).toHaveLength(buttons);
    });

  it('non ridisegna il menu del risultato mentre lo si usa', async () => {
    const { host, net, table } = await regia();
    const menu = host.querySelector('select[data-action="result"]');
    menu.focus();
    table.table_status = 'called';   // da un altro dispositivo
    const before = net.polls;
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(net.polls).toBe(before + 1));
    await Promise.resolve();
    expect(host.querySelector('select[data-action="result"]')).toBe(menu);
    menu.blur();
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(host.querySelector('select[data-action="result"]')).not.toBe(menu));
  });
});
