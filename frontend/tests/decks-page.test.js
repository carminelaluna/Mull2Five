/**
 * decks-page.test.js — "Le mie liste" quando il server non risponde.
 *
 * Diceva "Liste salvate (0). Nessuna lista salvata": chi ne aveva dieci pensava
 * di averle perse. Un elenco non arrivato si dice, e si riprova da lì.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

// La pagina vera, senza i suoi script: il modulo lo carica il test.
const html = readFileSync(resolve(process.cwd(), 'decks.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const list = () => document.querySelector('#decksList');
const newDeck = () => document.querySelector('#newDeck');
const burn = { id: 3, name: 'Burn del giovedì', game: 'mtg', format: 'Modern', raw_text: '60 Mountain',
  main_count: 60, side_count: 0, errors: [] };

let down;
beforeEach(() => {
  down = true;
  vi.resetModules();
  document.body.innerHTML = page;
  setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const broken = down && String(url).endsWith('/decks');
    let body = [];
    if (String(url).endsWith('/decks')) body = broken ? { detail: 'Errore interno' } : [burn];
    if (String(url).endsWith('/decks/validate')) body = { errors: [], warnings: [], main_count: 60, side_count: 0 };
    return { ok: !broken, status: broken ? 500 : 200, json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('un guasto non diventa "nessuna lista", e Riprova le fa tornare', async () => {
  await import('../js/decks.js');
  await vi.waitFor(() => expect(list().textContent).not.toContain('Caricamento'));
  expect(list().textContent).not.toContain('Nessuna lista salvata');
  expect(list().textContent).toContain('Errore interno');
  // Senza l'elenco una lista nuova farebbe ricomparire "Liste salvate (0)".
  expect(newDeck().disabled).toBe(true);

  down = false;
  list().querySelector('[data-retry]').click();
  await vi.waitFor(() => expect(list().textContent).toContain('Burn del giovedì'));
  expect(document.querySelector('#dName').value).toBe('Burn del giovedì');
  expect(newDeck().disabled).toBe(false);
});
