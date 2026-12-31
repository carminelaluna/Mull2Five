/**
 * judge-call.test.js — "Chiama il judge" sul proprio tavolo, in "Le mie iscrizioni".
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

const html = readFileSync(resolve(process.cwd(), 'my-registrations.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const mine = [{
  tournament: { id: 5, public_id: 'abc', name: 'Modern del venerdì', game: 'mtg', format: 'Modern', status: 'running',
    starts_on: '2099-01-10', start_time: '20:00', entry_fee_cents: 0, currency: 'EUR', best_of: 3 },
  registration: { id: 9, status: 'confirmed', payment_status: 'paid', decklist_formats: [] },
}];

let table;    // il tavolo come lo manda il server
let calls;    // le chiamate al judge partite dalla pagina
let refusal;  // la risposta del server, se dice no
beforeEach(() => {
  vi.resetModules();
  document.body.innerHTML = page;
  calls = [];
  refusal = null;
  table = { id: 31, table_number: 4, player_a: 'Anna', player_a_registration_id: 9, player_b: 'Bruno',
    player_b_registration_id: 10, result: '', table_status: 'playing', judge_called_by_me: false };
  setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    let status = 200;
    let body = [];
    if (String(url).includes('/judge-call')) {
      calls.push(`${options.method} ${String(url).replace(/^.*\/tournaments/, '')}`);
      if (refusal) { status = 409; body = { detail: refusal }; } else {
        status = 204;
        const called = options.method === 'POST';
        Object.assign(table, { table_status: called ? 'attention' : 'playing', judge_called_by_me: called });
      }
    } else if (String(url).includes('/me/registrations')) body = mine;
    else if (String(url).includes('/my-pairings')) body = [{ id: 1, number: 2, phase: 'swiss', pairings: [table] }];
    return { ok: status < 400, status, json: async () => body, text: async () => (status === 204 ? '' : JSON.stringify(body)) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

const button = () => document.querySelector('[data-action="judge-call"]');
const card = () => document.querySelector('.my-pairing')?.textContent ?? '';

it('chi gioca chiama il judge e può ripensarci', async () => {
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(button().textContent).toBe('Chiama il judge'));
  button().click();
  await vi.waitFor(() => expect(card()).toContain('Judge chiamato'));
  expect(button().textContent).toBe('Annulla la chiamata');
  button().click();
  await vi.waitFor(() => expect(button().textContent).toBe('Chiama il judge'));
  expect(calls).toEqual(['POST /5/pairings/31/judge-call', 'DELETE /5/pairings/31/judge-call']);
});

it("la chiamata dell'avversario si vede ma non si annulla", async () => {
  table.table_status = 'attention';
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(card()).toContain('Judge chiamato'));
  expect(button()).toBeNull();
});

it('quando il judge chiude la chiamata la pagina se ne accorge da sola', async () => {
  vi.useFakeTimers({ toFake: ['setInterval'] });
  Object.assign(table, { table_status: 'attention', judge_called_by_me: true });
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(card()).toContain('Judge chiamato'));
  Object.assign(table, { table_status: 'playing', judge_called_by_me: false });
  await vi.advanceTimersByTimeAsync(30_000);
  await vi.waitFor(() => expect(button().textContent).toBe('Chiama il judge'));
  vi.useRealTimers();
});

it("l'avversario che chiama appena aperta la pagina si vede al primo giro", async () => {
  vi.useFakeTimers({ toFake: ['setInterval'] });
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(button().textContent).toBe('Chiama il judge'));
  table.table_status = 'attention';
  await vi.advanceTimersByTimeAsync(30_000);
  await vi.waitFor(() => expect(card()).toContain('Judge chiamato'));
  expect(button()).toBeNull();
  vi.useRealTimers();
});

it('a tavolo finito o in bye non c\'è niente da chiamare', async () => {
  Object.assign(table, { result: 'A', match_wins_a: 2, match_wins_b: 0 });
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(card()).toContain('Risultato confermato'));
  expect(button()).toBeNull();
});

it('se il server dice no la pagina lo scrive e il pulsante torna premibile', async () => {
  refusal = 'Il torneo è chiuso';
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect(button()).not.toBeNull());
  button().click();
  await vi.waitFor(() => expect(document.body.textContent).toContain('Il torneo è chiuso'));
  await vi.waitFor(() => expect(button().disabled).toBe(false));
  expect(card()).not.toContain('Judge chiamato');
});
