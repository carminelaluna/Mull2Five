/**
 * event-page.test.js — Il programma di una manifestazione: una fiera si legge un giorno alla volta,
 * un weekend piccolo tutto insieme.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const stage = (id, day, more = {}) => ({ id, public_id: `t${id}`, name: `Torneo ${id}`, format: 'Modern', event_type: 'locals', status: 'published',
  starts_on: day, start_time: '14:00', capacity: 64, registered_players: 0, entry_fee_cents: 1000, entry_fee_now_cents: 1000, venue: 'Polo Fiere', city: 'Lucca', ...more });
const many = (day, from, n) => Array.from({ length: n }, (_, i) => stage(from + i, day));
let tournaments;

async function openPage(search = '?e=fiera') {
  vi.resetModules();
  const html = readFileSync(resolve(process.cwd(), 'event-page.html'), 'utf-8');
  document.body.innerHTML = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
  vi.stubGlobal('location', { pathname: '/event-page.html', search, hash: '', origin: 'http://localhost', href: `http://localhost/event-page.html${search}` });
  await import('../js/event-page.js');
  await vi.waitFor(() => expect($('.profile-head')).not.toBe(null));
}
const shown = () => $$('.program-row').length;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2027-01-10T12:00') });
  vi.stubGlobal('history', { replaceState: vi.fn() });
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const body = String(url).includes('/by-slug/')
      ? { event: { slug: 'fiera', name: 'Fiera', starts_on: '2027-01-29', ends_on: '2027-01-31', venue: 'Polo Fiere', city: 'Lucca', tournament_count: tournaments.length }, tournaments } : [];
    return { ok: true, status: 200, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('una fiera si legge un giorno alla volta, e il giorno resta nell\'indirizzo', async () => {
  tournaments = [...many('2027-01-29', 1, 6), ...many('2027-01-30', 10, 12), ...many('2027-01-31', 30, 10)];
  await openPage();
  const days = () => $$('[data-day]');
  expect(days().map((b) => b.textContent.replace(/\s+/g, ' ').trim())).toEqual(['ven 29 gen 6 tornei', 'sab 30 gen 12 tornei', 'dom 31 gen 10 tornei']);
  expect(shown()).toBe(6);
  days()[1].click();
  expect(shown()).toBe(12);
  expect(days().map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'true', 'false']);
  expect(history.replaceState.mock.calls.at(-1)[2]).toContain('giorno=2027-01-30');
  await openPage('?e=fiera&giorno=2027-01-31');
  expect(shown()).toBe(10);
});

it('a fiera cominciata si apre sul giorno di oggi, a fiera finita sul primo', async () => {
  tournaments = [...many('2027-01-29', 1, 6), ...many('2027-01-30', 10, 12)];
  vi.setSystemTime(new Date('2027-01-30T08:00'));
  await openPage();
  expect(shown()).toBe(12);
  vi.setSystemTime(new Date('2027-03-01T08:00'));
  await openPage('?e=fiera&giorno=mai');
  expect(shown()).toBe(6);
});

it('un weekend piccolo si vede tutto, senza pulsanti', async () => {
  tournaments = [stage(1, '2027-01-29'), stage(2, '2027-01-30')];
  await openPage();
  expect($$('[data-day]')).toEqual([]);
  expect(shown()).toBe(2);
  expect($$('#programme h2').map((h) => h.textContent)).toEqual(['Venerdì 29 gennaio', 'Sabato 30 gennaio']);
});

it('la riga dice ora, nome, posti e prezzo; il luogo solo se non è uguale per tutti', async () => {
  tournaments = [stage(1, '2027-01-29', { name: 'Main <b>Event</b>' }), stage(2, '2027-01-29', { start_time: null, entry_fee_cents: 0, entry_fee_now_cents: 0, registered_players: 62 })];
  await openPage();
  const [first, second] = $$('.program-row');
  expect(first.querySelector('a').getAttribute('href')).toBe('event.html?id=t1');
  expect(first.textContent.replace(/\s+/g, ' ')).toMatch(/14:00.*Main <b>Event<\/b>.*Modern.*64 posti liberi.*10,00/);
  expect(second.textContent.replace(/\s+/g, ' ')).toMatch(/—.*2 posti liberi.*Gratis/);
  expect(second.querySelector('.few')).not.toBe(null);
  expect(first.textContent).not.toContain('Polo Fiere');
  tournaments[1].venue = 'Bar Sport';
  await openPage();
  expect($$('.program-row')[1].textContent).toContain('Bar Sport, Lucca');
});
