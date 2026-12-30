/**
 * events-page.test.js — Le manifestazioni si trovano: in cima alla ricerca, e dalla pagina di ogni tappa.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const $ = (selector) => document.querySelector(selector);
const fair = { slug: 'fiera-di-prova', name: 'Fiera <b>di prova</b>', starts_on: '2027-01-29', ends_on: '2027-01-31', venue: 'Polo Fiere', city: 'Lucca', tournament_count: 28 };
let events;
let tournament;
let asked;

function openPage(name, search = '') {
  const html = readFileSync(resolve(process.cwd(), `${name}.html`), 'utf-8');
  document.body.innerHTML = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
  vi.stubGlobal('location', { pathname: `/${name}.html`, search, hash: '', origin: 'http://localhost', href: `http://localhost/${name}.html${search}`, replace: vi.fn(), reload: vi.fn() });
}

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  events = [fair];
  asked = [];
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect() {} });
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    asked.push(String(url));
    const body = String(url).includes('/events/public') ? events : String(url).includes('/tournaments/') ? tournament : [];
    return { ok: true, status: 200, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

const drawn = () => vi.waitFor(() => expect($('#resultsBody').textContent).toContain('Nessun evento'));

it('le prossime manifestazioni stanno sopra i tornei, anche se nel periodo non ce n\'è nessuno', async () => {
  openPage('events');
  await import('../js/events.js');
  await drawn();
  expect($('#manifestations').hidden).toBe(false);
  expect($('#manifestations a').getAttribute('href')).toBe('event-page.html?e=fiera-di-prova');
  expect($('#manifestations a').textContent).toBe(fair.name);
  expect($('#manifestations').textContent).toMatch(/28[\s\S]*Polo Fiere, Lucca/);
});

it('senza manifestazioni non resta un titolo vuoto', async () => {
  events = [];
  openPage('events');
  await import('../js/events.js');
  await drawn();
  expect($('#manifestations').hidden).toBe(true);
});

it('la ricerca a parole vale anche per loro, un filtro da tornei le toglie', async () => {
  openPage('events', '?name=lucca');
  await import('../js/events.js');
  await drawn();
  expect(asked.find((url) => url.includes('/events/public'))).toContain('name=lucca');
  expect($('#filterSummary').textContent).toContain('lucca');
  for (const filter of ['?formats=Modern', '?stato=conclusi', '?luogo=online']) {
    vi.resetModules();
    asked = [];
    openPage('events', filter);
    await import('../js/events.js');
    await drawn();
    expect(asked.some((url) => url.includes('/events/public'))).toBe(false);
    expect($('#manifestations').hidden).toBe(true);
  }
});

it('una tappa porta alla sua manifestazione', async () => {
  tournament = { id: 5, name: 'Pauper', format: 'Pauper', event_type: 'other', status: 'published', starts_on: '2027-01-29', capacity: 8, event_slug: fair.slug, event_name: fair.name };
  openPage('event', '?id=5');
  await import('../js/event.js');
  await vi.waitFor(() => expect($('.event-part-of a')).not.toBe(null));
  expect($('.event-part-of a').getAttribute('href')).toBe('event-page.html?e=fiera-di-prova');
  expect($('.event-part-of').textContent).toBe(`Fa parte di ${fair.name}`);
});
