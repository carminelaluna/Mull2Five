/**
 * organizer-template.test.js — Un evento nuovo da un modello tiene anche quello che il modulo non mostra.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));
vi.mock('../js/organizer-common.js', async (original) => ({
  ...await original(), apiFetch, loadTournaments: vi.fn(), openEvent: vi.fn(), render: vi.fn(),
}));
vi.mock('../js/games.js', async (original) => ({ ...await original(), loadGames: async () => [
  { code: 'mtg', name: 'Magic', formats: ['Modern', 'Commander'], default_best_of: 3, tables_of_four: true, online_platforms: [] }] }));
vi.mock('../js/organizer-place.js', () => ({ bindOnline: async () => {}, fillLocationChoices: async () => {}, onlineBody: () => ({ is_online: false }) }));

import { openNewEventDialog } from '../js/organizer-new-event.js';

const $ = (selector) => document.querySelector(selector);
const RCQ = { name: 'RCQ di sempre', format: 'Modern', game: 'mtg', event_type: 'rcq', rules_enforcement_level: 'Competitive', best_of: 3,
  team_size: 1, table_size: 2, points_win: 3, points_draw: 1, points_loss: 0, structure: 'swiss_topcut', swiss_rounds: 5, top_cut_size: 8,
  start_time: '10:00', capacity: 32, entry_fee_cents: 2500, is_online: false, check_in_required: true, late_registration_enabled: true,
  round_timer_minutes: 40, refund_policy: 'Fino al giorno prima', description: 'Premi in buste', invites: 2, pay_at_event: true };

let sent;
async function fromTemplate(payload, change = () => {}) {
  sent = null;
  apiFetch.mockImplementation(async (path, options) => {
    if (path === '/tournaments/templates') return [{ id: 7, name: 'Modello', payload }];
    if (options?.method === 'POST') { sent = JSON.parse(options.body); return { id: 1 }; }
    return [];
  });
  openNewEventDialog();
  await vi.waitFor(() => expect($('#nTemplateWrap').hidden).toBe(false));
  await vi.waitFor(() => expect($('#nFourWrap').dataset.on).toBe('1'));
  const pick = (value) => { $('#nTemplate').value = value; $('#nTemplate').dispatchEvent(new Event('change')); };
  pick('7');
  await vi.waitFor(() => expect($('#nName').value).toBe(payload.name));
  await new Promise((done) => { setTimeout(done); });
  $('#nDate').value = '2030-01-05';
  change(pick);
  $('#nSubmit').click();
  await vi.waitFor(() => expect(sent).not.toBe(null));
  return sent;
}
const tick = (selector, on) => { $(selector).checked = on; $(selector).dispatchEvent(new Event('change')); };

beforeEach(() => {
  apiFetch.mockReset();
  document.body.innerHTML = '<div id="toast"></div><dialog id="newEventDialog"></dialog>';
  const dialog = $('#newEventDialog');
  dialog.showModal = () => {};
  dialog.close = () => {};
});

describe('un evento da un modello', () => {
  it('tiene struttura, turni e le altre impostazioni che nel modulo non si vedono', async () => {
    const body = await fromTemplate(RCQ);
    expect(body).toMatchObject({ structure: 'swiss_topcut', swiss_rounds: 5, check_in_required: true, late_registration_enabled: true,
      round_timer_minutes: 40, refund_policy: 'Fino al giorno prima', description: 'Premi in buste', invites: 2, starts_on: '2030-01-05' });
  });

  it('la Top 4 e la Top 8 tornano a seguire i giocatori, una scelta diversa resta', async () => {
    expect((await fromTemplate(RCQ)).top_cut_size).toBe(0);
    expect((await fromTemplate({ ...RCQ, top_cut_size: 4 })).top_cut_size).toBe(0);
    expect((await fromTemplate({ ...RCQ, top_cut_size: 16 })).top_cut_size).toBe(16);
  });

  it('quello che si cambia nel modulo vince sul modello', async () => {
    const body = await fromTemplate(RCQ, () => { $('#nCap').value = 24; $('#nType').value = 'locals'; });
    expect(body).toMatchObject({ capacity: 24, event_type: 'locals', structure: 'swiss_topcut' });
    expect(body).not.toHaveProperty('invites');   // gli inviti erano dell'RCQ
    expect((await fromTemplate(RCQ, () => tick('#nRobin', true))).structure).toBe('round_robin');
    expect((await fromTemplate({ ...RCQ, structure: 'round_robin', capacity: 8 }, () => tick('#nRobin', false))).structure).toBe('swiss');
  });

  it('cambiando i giocatori per tavolo, punti e struttura ripartono', async () => {
    const four = { ...RCQ, format: 'Commander', table_size: 4, points_win: 7, top_cut_size: 16 };
    expect(await fromTemplate(four)).toMatchObject({ table_size: 4, points_win: 7, structure: 'swiss_topcut', top_cut_size: 16 });
    const two = await fromTemplate(four, () => tick('#nFour', false));
    expect(two).toMatchObject({ table_size: 2, structure: 'swiss' });
    for (const key of ['points_win', 'points_draw', 'points_loss', 'top_cut_size', 'swiss_rounds']) expect(two).not.toHaveProperty(key);
  });

  it('tornando a «nessuno» il modello non porta più niente', async () => {
    const body = await fromTemplate(RCQ, (pick) => pick(''));
    expect(body.structure).toBe('swiss');
    expect(body).not.toHaveProperty('check_in_required');
  });
});
