/**
 * player-four.test.js — Un tavolo da quattro visto da chi ci gioca: chi c'è, chi ha vinto, chi conferma.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { matchRow } from '../js/my-history.js';
import { myTable } from '../js/next-up.js';
import { bracketMatch } from '../js/results.js';
import { setToken } from '../js/session.js';

const html = readFileSync(resolve(process.cwd(), 'my-registrations.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const ME = 11;
const four = (changes = {}) => ({
  id: 31, table_number: 2, player_a: 'Anna', player_a_registration_id: 10, player_b: 'Bruno', player_b_registration_id: ME,
  result: '', match_wins_a: 0, match_wins_b: 0, report_status: '', report_score: '', report_reporter_registration_id: null,
  seats: [[10, 'Anna'], [ME, 'Bruno'], [12, 'Carla <b>'], [13, 'Dario']].map(([registration_id, name]) => ({ registration_id, name, handle: '' })),
  winner_seat: null, lost_seats: [], report_winner_seat: null, table_status: 'playing', ...changes,
});

describe('«Le mie iscrizioni»', () => {
  let table;
  let sent;
  beforeEach(() => {
    vi.resetModules();
    document.body.innerHTML = page;
    HTMLDialogElement.prototype.showModal ??= function showModal() { this.open = true; };
    HTMLDialogElement.prototype.close ??= function close() { this.open = false; };
    table = four();
    sent = null;
    setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
    vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
      let body = [];
      if (String(url).endsWith('/player-result')) sent = JSON.parse(options.body);
      else if (String(url).includes('/me/registrations')) {
        body = [{ tournament: { id: 5, name: 'Commander', game: 'mtg', format: 'Commander', status: 'running', table_size: 4,
          starts_on: '2099-01-10', start_time: '20:00', entry_fee_cents: 0, currency: 'EUR', best_of: 1 },
        registration: { id: ME, status: 'confirmed', payment_status: 'paid', decklist_formats: [] } }];
      } else if (/\/(my-pairings|rounds)$/.test(String(url))) body = [{ id: 1, number: 2, phase: 'swiss', pairings: [table] }];
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
    }));
  });
  afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });
  const card = () => document.querySelector('.my-pairing');
  const open = async (changes) => {
    table = four(changes);
    await import('../js/my-registrations.js');
    await vi.waitFor(() => expect(card()).not.toBeNull());
    return card();
  };

  it('mostra tutto il tavolo in ordine di posto, col proprio in evidenza', async () => {
    const seats = [...(await open()).querySelectorAll('.my-seats li')];
    expect(seats.map((s) => s.textContent.trim())).toEqual(['Anna', 'Bruno (tu)', 'Carla <b>', 'Dario']);
    expect(seats.map((s) => s.classList.contains('me'))).toEqual([false, true, false, false]);
  });

  it('si segna chi ha vinto, o la patta, e non un punteggio', async () => {
    (await open({ lost_seats: [4] })).querySelector('[data-action="submit-result"]').click();
    const select = document.querySelector('#resultSelect');
    expect([...select.options].slice(1).map((o) => [o.value, o.textContent]))
      .toEqual([['w1', 'Vince Anna'], ['w2', 'Hai vinto'], ['w3', 'Vince Carla <b>'], ['w0', 'Patta']]);
    select.value = 'w3';
    document.querySelector('#submitResult').click();
    await vi.waitFor(() => expect(sent).toEqual({ winner_seat: 3 }));
  });

  it('chi non ha segnato conferma, e legge chi ha scritto cosa', async () => {
    const box = await open({ report_status: 'pending', report_reporter_registration_id: 12, report_reporter_name: 'Carla', report_winner_seat: 2 });
    expect(box.textContent).toContain('Carla ha inserito: Hai vinto');
    expect(box.querySelector('[data-action="confirm-result"]')).not.toBeNull();
  });

  it('chi ha segnato aspetta, e il risultato confermato si legge', async () => {
    expect((await open({ report_status: 'pending', report_reporter_registration_id: ME, report_winner_seat: 0 })).textContent)
      .toContain('Risultato inviato: Patta');
    vi.resetModules();
    document.body.innerHTML = page;
    expect((await open({ result: 'W', winner_seat: 1 })).textContent).toContain('Risultato confermato: Vince Anna');
  });

  it('chi ha perso a tavolino lo legge e non segna niente', async () => {
    const box = await open({ lost_seats: [2] });
    expect(box.querySelector('[data-action="submit-result"]')).toBeNull();
    expect(box.textContent).toContain('Sconfitta');
  });
});

it('la prossima partita: tavolo, posto, e gli altri', () => {
  const rounds = (changes) => [{ number: 2, ends_at: null, pairings: [four(changes)] }];
  expect(myTable(rounds(), 12)).toMatchObject({ table: 2, seat: 3, opponent: 'Anna, Bruno e Dario', done: false });
  expect(myTable(rounds({ lost_seats: [3] }), 12).done).toBe(true);
  expect(myTable(rounds(), 99)).toBeNull();
});

it("lo storico dice com'è andata a me, non ai primi due posti", () => {
  const cells = (changes, me = 13) => {
    const body = document.createElement('tbody');
    body.innerHTML = matchRow({ number: 1 }, four(changes), me);
    return [...body.querySelectorAll('td')].slice(2).map((td) => td.textContent.trim());
  };
  expect(cells({ result: 'W', winner_seat: 4 })).toEqual(['Anna, Bruno e Carla <b>', 'Vittoria']);
  expect(cells({ result: 'W', winner_seat: 1 })[1]).toBe('Sconfitta');
  expect(cells({ result: 'D' })[1]).toBe('Patta');
  expect(cells({ result: 'D', lost_seats: [4] })[1]).toBe('Sconfitta');
});

it('il tabellone pubblico ha quattro nomi e un vincitore', () => {
  const box = document.createElement('div');
  box.innerHTML = bracketMatch({ player_a: 'Anna', player_b: 'Bruno', match_wins_a: 0, match_wins_b: 0, winner: 'Carla', players: ['Anna', 'Bruno', 'Carla', 'Dario'] });
  expect([...box.querySelectorAll('.bracket-match > div')].map((d) => d.textContent.trim())).toEqual(['Anna', 'Bruno', 'Carla', 'Dario']);
  expect(box.querySelector('.bw').textContent.trim()).toBe('Carla');
});
