/**
 * organizer-events.test.js — L'elenco dei tornei nel back-office.
 *
 * Un torneo annullato con dei pagamenti non si può eliminare: restava per sempre
 * in mezzo ai conclusi. Ora gli annullati stanno in fondo, in un elenco chiuso.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

// La pagina vera, senza i suoi script: il modulo lo carica il test.
const html = readFileSync(resolve(process.cwd(), 'organizer.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');

const event = (id, status) => ({ id, name: `Torneo ${id}`, status, starts_on: '2026-12-03', format: 'Standard',
  capacity: 64, registered_players: 6, can_manage: true, players: [], staff: [] });

const names = (root) => [...root.querySelectorAll('.bo-event-name')].map((n) => n.textContent);
const box = () => document.querySelector('#boCancelled');

/** Il back-office con questi tornei, aperto sull'elenco. */
async function backOffice(tournaments, slow = {}) {
  vi.resetModules();
  document.body.innerHTML = page;
  vi.stubGlobal('location', { ...location, pathname: '/organizer.html', search: '', origin: 'http://localhost' });
  vi.stubGlobal('CSS', { escape: String });   // jsdom non ce l'ha
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const body = String(url).includes('/tournaments/mine') ? tournaments : [];
    const wait = Object.keys(slow).find((path) => String(url).includes(path));
    if (wait) await slow[wait];
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  }));
  await import('../js/organizer.js');
  await vi.waitFor(() => expect(document.querySelector('#panel h2')).not.toBe(null));
}

beforeEach(() => {
  const claims = { sub: '7', email: 'a@b.it', role: 'organizer', exp: Math.floor(Date.now() / 1000) + 3600 };
  setToken(`h.${btoa(JSON.stringify(claims))}.s`);
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('gli annullati stanno in fondo e chiusi, non fra i conclusi', async () => {
  await backOffice([event(22, 'cancelled'), event(23, 'completed'), event(24, 'running')]);
  expect(names(box())).toEqual(['Torneo 22']);
  expect(box().open).toBe(false);
  expect(box().querySelector('summary').textContent).toBe('Annullati (1)');
  expect(names(document)).toEqual(['Torneo 24', 'Torneo 23', 'Torneo 22']);
  expect(document.querySelector('#panel').textContent).toContain('Conclusi');
});

it('chi li apre e torna all\'elenco li ritrova aperti', async () => {
  await backOffice([event(22, 'cancelled')]);
  // Solo annullati: niente "Conclusi" vuoto.
  expect(document.querySelector('#panel').textContent).not.toContain('Conclusi');
  box().open = true;
  box().dispatchEvent(new Event('toggle'));
  box().querySelector('[data-open]').click();
  await vi.waitFor(() => expect(box()).toBe(null));
  document.querySelector('#boBack').click();
  await vi.waitFor(() => expect(box()).not.toBe(null));
  expect(box().open).toBe(true);
});

it('senza annullati la sezione non c\'è', async () => {
  await backOffice([event(23, 'completed')]);
  expect(box()).toBe(null);
});

/* Con la rete lenta la scheda lasciata a metà finiva di caricare e si disegnava
   sopra quella nuova: "Impostazioni" accesa, e sotto i giocatori. */
const later = () => { let done; const wait = new Promise((resolve) => { done = resolve; }); return { wait, done }; };
const settle = () => new Promise((resolve) => { setTimeout(resolve, 30); });
const tab = (id) => document.querySelector(`[data-tab="${id}"]`);

it('una scheda che finisce di caricare tardi non copre quella aperta dopo', async () => {
  const players = later();
  await backOffice([event(24, 'published')], { '/registrations': players.wait });
  document.querySelector('[data-open="24"]').click();
  tab('impostazioni').click();
  await vi.waitFor(() => expect(document.querySelector('#setForm')).not.toBe(null));
  players.done();
  await settle();
  expect(document.querySelector('#setForm')).not.toBe(null);
  expect(document.querySelector('#gBody')).toBe(null);
  tab('giocatori').click();
  await vi.waitFor(() => expect(document.querySelector('#gBody')).not.toBe(null));
});

it('tornando all\'elenco mentre il torneo carica, resta l\'elenco', async () => {
  const players = later();
  await backOffice([event(24, 'published')], { '/registrations': players.wait });
  document.querySelector('[data-open="24"]').click();
  document.querySelector('#boBack').click();
  players.done();
  await settle();
  expect(names(document)).toEqual(['Torneo 24']);
});

it('premuta due volte, "Risultati" mostra la classifica una volta sola', async () => {
  await backOffice([event(23, 'completed')]);
  document.querySelector('[data-open="23"]').click();
  tab('risultati').click();
  tab('risultati').click();
  await vi.waitFor(() => expect(document.querySelector('#panel').textContent).toContain('Classifica'));
  await settle();
  expect([...document.querySelectorAll('#panel h3')].filter((h) => h.textContent === 'Classifica')).toHaveLength(1);
});
