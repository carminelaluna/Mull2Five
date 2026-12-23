/**
 * console-redo.test.js — L'avviso di un turno abbinato prima di una correzione.
 *
 * Il 14/12/2026 un risultato del terzo turno è stato corretto a semifinali già
 * fatte: la Regia non diceva niente, e sono rimaste col giocatore sbagliato.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { mountConsole, roundToWarnAbout } from '../js/console.js';

const table = (id, a, b, result = '', more = {}) => ({
  id, table_number: id % 10, player_a: `P${a}`, player_b: `P${b}`, result,
  player_a_registration_id: a, player_b_registration_id: b,
  match_wins_a: result === 'A' ? 2 : 0, match_wins_b: result === 'B' ? 2 : 0, ...more,
});
const round = (number, pairings, more = {}) => ({ id: number * 100, number, phase: 'swiss', ends_at: null, outdated: false, pairings, ...more });

const swiss = () => round(1, [table(11, 1, 2, 'A'), table(12, 3, 4, 'A')]);
const semis = (more = {}, result = '') => round(2, [table(21, 1, 4, result), table(22, 3, 2)], { phase: 'topcut', ...more });

/** La Regia con questi turni. `onCall` risponde alle chiamate che cambiano qualcosa. */
async function regia(rounds, { role = 'organizer', status = 'running', onCall = () => ({}) } = {}) {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  const answers = { '/rounds': rounds, '/my-role': { role }, '/deck-checks': [], '/standings': [], '/bracket': [] };
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET', body } = {}) => {
    const path = Object.keys(answers).find((end) => String(url).endsWith(end));
    const answer = method !== 'GET' ? onCall(method, String(url), JSON.parse(body))
      : path ? answers[path] : { id: 24, name: 'Finals', status };
    const copy = structuredClone(answer);
    return { ok: true, status: 200, json: async () => copy, text: async () => JSON.stringify(copy) };
  }));
  const host = document.createElement('div');
  document.body.append(host);
  const view = mountConsole(host, '24');
  await vi.waitFor(() => expect(host.querySelector('.ctl-table .ctl-name')).not.toBe(null));
  return {
    host, view,
    notice: () => host.querySelector('[data-el="outdated"]').textContent.replace(/\s+/g, ' ').trim(),
    noticeButton: () => host.querySelector('[data-el="outdated"] [data-action="redo"]'),
    tableButton: () => host.querySelector('[data-el="tables"] [data-action="redo"]'),
    open: (number) => host.querySelector(`[data-round="${number * 100}"]`).click(),
  };
}

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

describe('di quale turno si avvisa', () => {
  const old = (number, phase) => ({ number, phase, outdated: true, pairings: [] });
  const fine = (number, phase) => ({ number, phase, outdated: false, pairings: [] });

  it('in svizzera solo dell\'ultimo: quello dopo tiene già conto della correzione', () => {
    expect(roundToWarnAbout([])).toBe(null);
    expect(roundToWarnAbout([fine(1, 'swiss'), old(2, 'swiss')]).number).toBe(2);
    expect(roundToWarnAbout([fine(1, 'swiss'), old(2, 'swiss'), fine(3, 'swiss')])).toBe(null);
  });

  it('nel tabellone anche di uno passato', () => {
    expect(roundToWarnAbout([fine(1, 'topcut'), old(2, 'topcut'), fine(3, 'topcut')]).number).toBe(2);
  });
});

describe('correggere un risultato col turno dopo già fatto', () => {
  it('fa comparire l\'avviso, e il pulsante rifà le semifinali dopo la conferma', async () => {
    const rounds = [swiss(), semis()];
    const calls = [];
    const page = await regia(rounds, { onCall: (method, url, body) => {
      calls.push([method, url.split('/tournaments/24')[1], body]);
      if (url.endsWith('/correct')) { rounds[0] = { ...swiss() }; rounds[1] = semis({ outdated: true }); return rounds[0]; }
      rounds[1] = { ...round(2, [table(21, 2, 4), table(22, 3, 1)], { phase: 'topcut' }), id: 201 };
      return rounds[1];
    } });
    expect(page.notice()).toBe('');

    page.open(1);
    page.host.querySelector('[data-action="edit"]').click();
    page.host.querySelector('[data-score="0-2"]').click();
    await vi.waitFor(() => expect(page.notice()).toContain('Semifinali: un risultato è stato corretto dopo gli abbinamenti.'));
    // Sopra i tavoli, anche guardando il turno appena corretto.
    expect(page.host.querySelector('.ctl-tab.active').dataset.round).toBe('100');
    const box = page.host.querySelector('[data-el="outdated"]');
    expect(box.compareDocumentPosition(page.host.querySelector('[data-el="tables"]'))
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    expect(page.noticeButton().textContent).toBe('Rifai le semifinali');
    page.noticeButton().click();
    expect(ask.mock.calls[0][0]).toMatch(/^Rifai le semifinali\?/);
    expect(ask.mock.calls[0][0]).toContain('Chi esce dal tabellone non riceve nessun avviso');
    expect(calls).toHaveLength(1);   // senza conferma non parte niente

    ask.mockReturnValue(true);
    page.noticeButton().click();
    await vi.waitFor(() => expect(page.notice()).toBe(''));
    expect(calls[1]).toEqual(['POST', '/rounds/regenerate', { round_id: 200 }]);
    expect(page.host.querySelector('.ctl-tab.active').dataset.round).toBe('201');
    expect([...page.host.querySelectorAll('.ctl-table')][0].getAttribute('aria-label')).toContain('P2 – P4');
    page.view.destroy();
  });

  it('se il turno ha già dei risultati dice che non si rifà più, e cosa fare', async () => {
    const cut = await regia([swiss(), semis({ outdated: true }, 'A')]);
    expect(cut.notice()).toContain('non si può più rifare: nel tabellone va avanti chi è già stato abbinato');
    expect(cut.noticeButton()).toBe(null);
    cut.view.destroy();

    const second = await regia([swiss(), round(2, [table(21, 1, 3, 'A'), table(22, 2, 4)], { outdated: true })]);
    expect(second.notice()).toContain('Turno 2');
    expect(second.notice()).toContain('il prossimo turno ne tiene conto');
    expect(second.noticeButton()).toBe(null);
    second.view.destroy();
  });

  it('un judge lo legge, ma il turno lo rifà chi può', async () => {
    const page = await regia([swiss(), semis({ outdated: true })], { role: 'judge' });
    expect(page.notice()).toContain('l\'organizzatore o il capojudge deve rifare il turno');
    expect(page.noticeButton()).toBe(null);
    expect(page.tableButton()).toBe(null);
    page.view.destroy();
  });

  it('"Lascia così" toglie l\'avviso, e il giro dei 4 secondi non lo rimette', async () => {
    const page = await regia([swiss(), semis({ outdated: true })]);
    const shown = page.host.querySelector('.ctl-outdated');
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/bracket'))).toHaveLength(2));
    // Lo stesso avviso non si ridisegna: un lettore di schermo lo rileggerebbe ogni volta.
    expect(page.host.querySelector('.ctl-outdated')).toBe(shown);
    page.host.querySelector('[data-action="leave"]').click();
    expect(page.notice()).toBe('');
    vi.advanceTimersByTime(4000);
    await vi.waitFor(() => expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/bracket'))).toHaveLength(3));
    expect(page.notice()).toBe('');
    expect(page.tableButton().textContent).toBe('↻ Rifai le semifinali');   // si può ancora, dai tavoli
    page.view.destroy();
  });

  it('a torneo chiuso non c\'è niente da rifare', async () => {
    const page = await regia([swiss(), semis({ outdated: true })], { status: 'completed' });
    expect(page.notice()).toBe('');
    expect(page.tableButton()).toBe(null);
    page.view.destroy();
  });
});

describe('rifare il turno senza una correzione', () => {
  const second = (result, more) => round(2, [table(21, 1, 3, result, more), table(22, 2, 4)]);

  it('il pulsante sta sui tavoli dell\'ultimo turno, finché nessuno ha un risultato', async () => {
    for (const role of ['organizer', 'head_judge']) {
      const page = await regia([swiss(), second('')], { role });
      expect(page.tableButton().textContent).toBe('↻ Rifai il turno 2');
      page.open(1);
      expect(page.tableButton()).toBe(null);
      page.view.destroy();
    }
    const played = await regia([swiss(), second('A')]);
    expect(played.tableButton().disabled).toBe(true);   // spento e non tolto: le schede salirebbero
    played.view.destroy();
  });

  it('un risultato solo segnato da un giocatore non ferma, ma la conferma dice che si perde', async () => {
    const page = await regia([swiss(), second('', { report_status: 'pending', report_score: '2-0' })]);
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    page.tableButton().click();
    expect(ask.mock.calls[0][0]).toContain('non ancora confermati: 1. Si perdono.');
    page.view.destroy();
  });
});
