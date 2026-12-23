/**
 * speed-alert.test.js — Quando la misura settimanale della velocità scrive su Telegram.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { message, sendTelegram, slower, usual } from '../../scripts/comandi/velocita-avviso.mjs';

const week = (filled, shift = 0.02) => ({ pages: { Home: [900, filled, shift] } });
const now = (filled, shift = 0.02) => ({ Home: [900, filled, shift] });
const past = [week(1400), week(1300), week(1500)];

describe("l'avviso della velocità", () => {
  afterEach(() => vi.unstubAllGlobals());

  it('tace se il sito va come al solito, anche con le misure che ballano', () => {
    expect(slower(now(1400), past)).toEqual([]);
    expect(slower(now(2000), past)).toEqual([]);          // 1,4 volte: può essere la rete
    expect(slower(now(900), [week(400)])).toEqual([]);    // il doppio, ma sono mezzi secondi
    expect(message([])).toBe('');
  });

  it('parla se una pagina è molto più lenta, e dice di quanto', () => {
    const found = slower(now(2600), past);
    expect(found).toHaveLength(1);
    const text = message(found, { commit: 'abcdef1234' });
    expect(text).toContain('Home si completa in 2,6 s (di solito 1,4 s)');
    expect(text).toContain('abcdef1');
    expect(text).not.toContain('abcdef12');
  });

  it('non fa passare per normale una sola settimana storta', () => {
    expect(usual([...past, week(9000)], 'Home')[1]).toBe(1500);
  });

  it('ha un tetto anche la prima volta, e per chi rallenta un poco alla volta', () => {
    expect(slower(now(2600), [])).toEqual([]);
    expect(slower(now(4100), [])).toHaveLength(1);
    expect(slower(now(4100), [week(3900), week(4000)])).toHaveLength(1);
  });

  it('parla se la pagina comincia a saltare, non se saltava già', () => {
    const found = slower(now(1400, 0.3), past);
    expect(found[0].text).toContain('si sposta');
    expect(message(found)).not.toMatch(/lento|completa/);   // i tempi vanno bene: non si dice il contrario
    expect(slower(now(1400, 0.3), [week(1400, 0.3)])).toEqual([]);
  });

  it('la prova scrive anche quando va tutto bene', () => {
    expect(message([], { trial: true })).toMatch(/^🧪/);
  });

  it('se Telegram rifiuta lo dice, senza scrivere il token nel log', async () => {
    const keys = { token: '123:finto', chat: '1' };
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 401 })));
    await expect(sendTelegram('ciao', keys)).rejects.toThrow('Telegram ha rifiutato il messaggio: HTTP 401');
    vi.stubGlobal('fetch', vi.fn(async (url) => { throw new TypeError(`fetch failed ${url}`); }));
    const error = await sendTelegram('ciao', keys).catch((err) => err);
    expect(error.message).toBe('Telegram non raggiungibile: TypeError');
  });
});
