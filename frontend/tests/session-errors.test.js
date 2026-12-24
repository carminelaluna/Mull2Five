/**
 * session-errors.test.js — Un errore dice sempre qualcosa.
 *
 * Su HTTP/2 `statusText` è vuoto: un 429 o un riavvio del sito arrivavano
 * all'utente come un messaggio senza testo.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiGet } from '../js/catalog.js';
import { apiRequest } from '../js/session.js';

afterEach(() => vi.unstubAllGlobals());

const answer = (status, body) => vi.stubGlobal('fetch', vi.fn(async () => ({
  ok: false, status, statusText: '',
  json: async () => { if (body === undefined) throw new SyntaxError('HTML'); return body; },
})));

describe('gli errori del server', () => {
  it.each([[429, 'Troppe richieste'], [502, 'riavviando'], [500, 'Qualcosa non ha funzionato'], [418, '418']])(
    'un %i senza testo ne ha uno nostro', async (status, text) => {
      answer(status);
      await expect(apiRequest('/x')).rejects.toMatchObject({ status, message: expect.stringContaining(text) });
      await expect(apiGet('/x')).rejects.toMatchObject({ status, message: expect.stringContaining(text) });
    });

  it('la pagina del Wi-Fi al posto dei dati si dice con parole nostre', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError("Unexpected token '<'"); } })));
    await expect(apiRequest('/x')).rejects.toThrow('Wi-Fi');
    await expect(apiGet('/x')).rejects.toThrow('Wi-Fi');
  });

  it('quello che dice il server vince', async () => {
    answer(409, { detail: 'Sei già iscritto' });
    await expect(apiRequest('/x')).rejects.toThrow('Sei già iscritto');
  });

  it('senza rete lo dice', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(apiRequest('/x')).rejects.toThrow('Nessuna connessione');
  });
});
