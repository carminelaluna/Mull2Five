/**
 * my-registrations-failure.test.js — "Le mie iscrizioni" quando il server non risponde.
 *
 * Mostrava l'errore senza un modo per riprovare, e nella finestra della lista
 * diceva "Nessuna lista salvata" a chi ne aveva.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

// La pagina vera, senza i suoi script: il modulo lo carica il test.
const html = readFileSync(resolve(process.cwd(), 'my-registrations.html'), 'utf-8');
const page = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
const $ = (selector) => document.querySelector(selector);
const mine = [{
  tournament: { id: 5, public_id: 'abc', name: 'Modern del venerdì', game: 'mtg', format: 'Modern', status: 'published',
    starts_on: '2099-01-10', start_time: '20:00', entry_fee_cents: 0, currency: 'EUR', decklist_locked: false },
  registration: { id: 9, status: 'confirmed', payment_status: 'paid', decklist_formats: [] },
}];

let broken;   // i pezzi di indirizzo che rispondono 500
beforeEach(() => {
  vi.resetModules();
  document.body.innerHTML = page;
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const ko = broken.some((path) => String(url).includes(path));
    const body = ko ? { detail: 'Errore interno' } : String(url).includes('/me/registrations') ? mine : [];
    return { ok: !ko, status: ko ? 500 : 200, json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('ogni parte che non si carica si può riprovare', async () => {
  broken = ['/me/registrations', '/me/history', '/me/profiles'];
  await import('../js/my-registrations.js');
  const boxes = ['#registrationsList', '#historyList', '#profilesBox'];
  await vi.waitFor(() => boxes.forEach((box) => expect($(box).textContent).toContain('Errore interno')));
  broken = [];
  for (const box of boxes) $(`${box} [data-retry]`).click();
  await vi.waitFor(() => expect($('#registrationsList').textContent).toContain('Modern del venerdì'));
  await vi.waitFor(() => expect($('#historyList').textContent).toContain('Nessun torneo concluso'));
  await vi.waitFor(() => expect($('#profilesBox').textContent).toContain('Chiedi un profilo'));
});

it('chi ha pagato con un metodo lento non trova un secondo «Paga»', async () => {
  broken = [];
  const row = { ...mine[0], tournament: { ...mine[0].tournament, entry_fee_cents: 1000, pay_stripe: true } };
  const show = async (payment_status) => {
    vi.resetModules();
    mine.splice(0, 1, { ...row, registration: { ...row.registration, amount_due_cents: 1000, payment_status, payment_due_by: '2026-12-30T10:00:00Z' } });
    await import('../js/my-registrations.js');
    await vi.waitFor(() => expect($('#registrationsList').textContent).toContain(payment_status === 'pending' ? 'paga entro' : 'Il posto è tuo'));
    return document.querySelectorAll('#registrationsList [data-action="pay"]').length;
  };
  expect(await show('processing')).toBe(0);
  expect($('#registrationsList').textContent).not.toContain('Da pagare');
  document.body.innerHTML = page;
  expect(await show('pending')).toBe(1);
});

it('se le liste salvate non arrivano non dice che non ce ne sono', async () => {
  broken = ['/api/decks'];
  await import('../js/my-registrations.js');
  await vi.waitFor(() => expect($('[data-action="upload-deck"]')).not.toBe(null));
  $('[data-action="upload-deck"]').click();
  await vi.waitFor(() => expect($('#deckSaved').textContent).not.toContain('Caricamento'));
  expect($('#deckSaved').textContent).toBe('Non si è caricato: Errore interno');
});
