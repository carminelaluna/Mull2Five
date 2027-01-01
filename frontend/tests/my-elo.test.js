/**
 * my-elo.test.js — L'Elo si vede solo nella propria pagina Statistiche, e un guasto non la ferma.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

const html = readFileSync(resolve(process.cwd(), 'player.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const PROFILE = { display_name: 'Ada', role: 'player', wins: 1, draws: 0, losses: 0, total_points: 3, tournaments_played: 1,
  rows: [{ tournament_id: 1, tournament_name: 'FNM', format: 'Modern', starts_on: '2026-12-01', placement: 1, points: 3, record: '1/0/0' }] };
let elo;
let asked;

beforeEach(() => {
  vi.resetModules();
  asked = [];
  document.body.innerHTML = page;
  setToken(`h.${btoa(JSON.stringify({ sub: '7', pid: 'mio', email: 'a@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    asked.push(String(url));
    const mine = String(url).endsWith('/me/elo');
    const ok = !(mine && elo === 'guasto');
    const body = mine ? (ok ? elo : { detail: 'Server in errore' }) : PROFILE;
    return { ok, status: ok ? 200 : 500, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

async function open(pid) {
  vi.stubGlobal('location', { pathname: '/player.html', search: `?p=${pid}`, hash: '', origin: 'http://localhost', href: `http://localhost/player.html?p=${pid}` });
  await import('../js/player.js');
  await vi.waitFor(() => expect(document.querySelector('.history-table')).not.toBeNull());
  return document.querySelector('#myElo');
}

it('nella propria pagina dice il punteggio, e che è provvisorio', async () => {
  elo = { rating: 1532, games: 14, games_to_go: 0, provisional: true };
  const box = await open('mio');
  expect([...box.querySelectorAll('.metric strong')].map((e) => e.textContent)).toEqual(['1532', '14']);
  expect(box.textContent).toContain('provvisorio');
});

it('con poche partite dice quante ne mancano, e a zero non c’è niente', async () => {
  elo = { rating: null, games: 9, games_to_go: 1, provisional: true };
  expect((await open('mio')).textContent).toContain('Ti manca 1 partita');
  const { drawElo } = await import('../js/my-elo.js');
  const box = document.createElement('div');
  drawElo(box, { rating: null, games: 0, games_to_go: 10, provisional: true });
  expect(box.innerHTML).toBe('');
});

it('sul profilo di un altro non si chiede nemmeno', async () => {
  elo = { rating: 1532, games: 14, games_to_go: 0, provisional: true };
  expect(await open('altro')).toBeNull();
  expect(asked.some((url) => url.includes('elo'))).toBe(false);
});

it('se non si carica lo dice, il resto si vede, e si può riprovare', async () => {
  elo = 'guasto';
  const box = await open('mio');
  expect(box.textContent).toContain('Server in errore');
  elo = { rating: 1600, games: 40, games_to_go: 0, provisional: false };
  box.querySelector('[data-retry]').click();
  await vi.waitFor(() => expect(box.textContent).toContain('1600'));
  expect(box.textContent).not.toContain('provvisorio');
});
