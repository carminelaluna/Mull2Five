/**
 * tournament-link.test.js — Il torneo nei link: il codice, e i numeri di prima.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { isTournament, tournamentFromUrl, tournamentOfPage, tournamentRef } from '../js/tournament-link.js';

const CODE = 'k7m2qx9dfa';

/* La pagina aperta a questo indirizzo, con il server che risponde così. */
function open(address, { status = 200, body = { id: 24, public_id: CODE } } = {}) {
  const page = new URL(address, 'https://mull2five.it');
  vi.stubGlobal('location', page);
  vi.stubGlobal('history', { state: null, replaceState: (_state, _title, url) => { page.href = new URL(url, page).href; } });
  const spy = vi.fn(async () => ({ ok: status < 400, status, statusText: 'Not Found', json: async () => body }));
  vi.stubGlobal('fetch', spy);
  return spy;
}

const address = () => location.pathname + location.search;

afterEach(() => vi.unstubAllGlobals());

describe('il torneo in un link', () => {
  it('è il codice; senza, il numero', () => {
    expect(tournamentRef({ id: 24, public_id: CODE })).toBe(CODE);
    expect(tournamentRef({ id: 24, public_id: null })).toBe(24);
    expect(tournamentRef({ tournament_id: 24 })).toBe(24);
  });

  it('si riconosce da tutti e due', () => {
    const t = { id: 24, public_id: CODE };
    expect(isTournament(t, CODE)).toBe(true);
    expect(isTournament(t, '24')).toBe(true);
    expect(isTournament(t, '2')).toBe(false);
  });

  it('senza niente nell\'indirizzo non è nessun torneo, nemmeno uno senza codice', () => {
    expect(isTournament({ id: 24, public_id: null }, null)).toBe(false);
    expect(isTournament({ id: 24, public_id: '' }, '')).toBe(false);
  });
});

describe('il torneo dall\'indirizzo', () => {
  it('col codice dà il numero e non tocca la barra', async () => {
    const fetched = open(`/event.html?id=${CODE}&iscriviti=1`);
    expect(await tournamentFromUrl('id')).toBe(24);
    expect(fetched.mock.calls[0][0]).toBe(`/api/tournaments/by-ref/${CODE}`);
    expect(address()).toBe(`/event.html?id=${CODE}&iscriviti=1`);
  });

  it('col numero mette il codice nella barra e tiene il resto', async () => {
    open('/event.html?id=24&iscriviti=1');
    expect(await tournamentFromUrl('id')).toBe(24);
    expect(address()).toBe(`/event.html?id=${CODE}&iscriviti=1`);
  });

  it('un torneo senza codice resta col numero', async () => {
    open('/display.html?t=24', { body: { id: 24, public_id: null } });
    expect(await tournamentFromUrl('t')).toBe(24);
    expect(address()).toBe('/display.html?t=24');
  });

  it('senza torneo non chiede niente, con uno che non c\'è dà l\'errore del server', async () => {
    const fetched = open('/display.html');
    expect(await tournamentFromUrl('t')).toBe(null);
    expect(fetched).not.toHaveBeenCalled();
    open('/display.html?t=999', { status: 404, body: { detail: 'Torneo non trovato' } });
    await expect(tournamentFromUrl('t')).rejects.toThrow('Torneo non trovato');
  });

  it('per la pagina si chiede intero, con una richiesta sola', async () => {
    const spy = open('/event.html?id=24&iscriviti=1', { body: { id: 24, public_id: CODE, name: 'Modern' } });
    expect((await tournamentOfPage('id')).name).toBe('Modern');
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy.mock.calls[0][0]).toContain('/tournaments/by-ref/24/detail');
    expect(address()).toBe(`/event.html?id=${CODE}&iscriviti=1`);
  });
});
