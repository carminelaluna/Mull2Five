/**
 * account-page.test.js — Nelle finestre dell'account la X e "Annulla" chiudono e basta.
 *
 * Erano pulsanti d'invio: con i campi pieni "Annulla" cambiava davvero la password (30/12/2026).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

const html = readFileSync(resolve(process.cwd(), 'account.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const $ = (selector) => document.querySelector(selector);
const sent = () => fetch.mock.calls.filter(([, opts]) => opts?.method === 'POST').map(([url]) => String(url))
  .filter((url) => /organizer-request|me\/password|me\/email/.test(url));
const WINDOWS = [
  ['#organizeAction', '#organizeDialog', { '#organizeStore': 'Fumetteria di prova', '#organizeCity': 'Pisa' }],
  ['#changePassword', '#passwordDialog', { '#pwCurrent': 'vecchia-prova', '#pwNew': 'nuova-prova', '#pwConfirm': 'nuova-prova' }],
  ['#changeEmail', '#emailDialog', { '#emailNew': 'altra@example.com', '#emailPassword': 'vecchia-prova' }],
];

beforeEach(async () => {
  vi.resetModules();
  document.body.innerHTML = page;
  setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  // jsdom non apre le finestre.
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  HTMLDialogElement.prototype.close = function close() { this.open = false; };
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const body = String(url).endsWith('/auth/me') ? { email: 'prova@example.com', role: 'player', email_confirmed: true } : [];
    return { ok: true, status: 200, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
  await import('../js/account.js');
  await vi.waitFor(() => expect($('#organizeAction').hidden).toBe(false));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('X e Annulla chiudono senza inviare niente, anche coi campi pieni', async () => {
  for (const [opener, dialog, fields] of WINDOWS) {
    for (const cancel of ['header button', 'menu .secondary']) {
      $(opener).click();
      expect($(dialog).open, dialog).toBe(true);
      for (const [field, value] of Object.entries(fields)) $(field).value = value;
      $(`${dialog} ${cancel}`).click();
      await new Promise((done) => { setTimeout(done, 5); });
      expect(sent(), `${dialog} ${cancel}`).toEqual([]);
      expect($(dialog).open, `${dialog} ${cancel}`).toBe(false);
    }
  }
});

it('Invio dalla tastiera manda il modulo, non lo chiude', () => {
  // Il browser preme il primo pulsante d'invio che trova.
  for (const [, dialog] of WINDOWS) {
    expect([...$(`${dialog} form`).elements].find((el) => el.type === 'submit').className, dialog).toBe('primary');
  }
});
