/**
 * organizers-page.test.js — «Per chi organizza»: quello che dice dei soldi viene dal server, e il
 * pulsante porta al passo giusto per chi guarda.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const $ = (selector) => document.querySelector(selector);
const load = (name) => {
  const html = readFileSync(resolve(process.cwd(), name), 'utf-8');
  document.body.innerHTML = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
};
let options;

const token = (role) => ['{}', JSON.stringify({ sub: 'a@example.com', name: 'A', role, exp: Date.now() / 1000 + 3600 }), 'x']
  .map((part) => btoa(part)).join('.');

async function openPage(role = null) {
  vi.resetModules();
  localStorage.clear();
  if (role) localStorage.setItem((await import('../js/token.js')).TOKEN_KEY, token(role));
  load('organizers.html');
  await import('../js/info-page.js');
  await vi.waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).includes('/payments/options'))).toBe(true));
  await new Promise((done) => { setTimeout(done, 20); });
}

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    if (String(url).includes('/payments/options') && !options) throw new TypeError('rete');
    const body = String(url).includes('/payments/options') ? options : [];
    return { ok: true, status: 200, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); location.hash = ''; document.body.innerHTML = ''; });

it('dice che i pagamenti online sono spenti, o quanto si trattiene; se non lo sa tace', async () => {
  options = { online: false, platform_fee_percent: 5 };
  await openPage();
  expect($('#feeNow').hidden).toBe(false);
  expect($('#feeNow').textContent).toContain('non sono ancora attivi');
  expect($('#feeNow').textContent).not.toContain('5');
  options = { online: true, platform_fee_percent: 4.5 };
  await openPage();
  expect($('#feeNow').textContent).toContain('4,5%');
  for (const unknown of [{ online: true, platform_fee_percent: 0 }, null]) {
    options = unknown;
    await openPage();
    expect($('#feeNow').hidden).toBe(true);
  }
});

it('la pagina dice sempre che sulle quote pagate online c\'è una percentuale', () => {
  load('organizers.html');
  expect($('#costo').textContent).toMatch(/percentuale/);
  expect($('#costo').textContent).toMatch(/al banco/);
});

it('il pulsante: si registra chi non è entrato, chiede il giocatore, apre il back-office chi organizza', async () => {
  options = { online: false, platform_fee_percent: 0 };
  const links = () => [...new Set([...document.querySelectorAll('[data-start]')].map((a) => a.getAttribute('href')))];
  await openPage();
  expect(links()).toEqual(['login.html#organizza']);
  await openPage('player');
  expect(links()).toEqual(['account.html?organizza=1']);
  await openPage('organizer');
  expect(links()).toEqual(['organizer.html']);
});

it('login.html#organizza apre la registrazione già su «organizzare tornei», anche con Google', async () => {
  vi.resetModules();
  load('login.html');
  location.hash = '#organizza';
  const { openAskedTab } = await import('../js/auth-tabs.js');
  openAskedTab((text) => text);
  expect($('#formRegister').classList.contains('hidden')).toBe(false);
  expect([$('#regRole').value, $('#googleRole').value]).toEqual(['organizer', 'organizer']);
  expect($('#formRegister .reg-store-note').hidden).toBe(false);
  expect($('#authSay').textContent).toContain('organizza il tuo primo torneo');
});
