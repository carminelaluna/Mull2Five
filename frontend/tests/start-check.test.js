/**
 * start-check.test.js — Prima di "Avvia" si dice chi resta fuori.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { confirmStart } from '../js/start-check.js';
import { today } from '../js/when.js';

afterEach(() => vi.restoreAllMocks());

const answer = (check) => vi.fn(async () => check);

describe('confirmStart', () => {
  it('non chiede niente se ci sono tutti, o se si è in meno di due', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    expect(await confirmStart(answer({ playing: 4, left_out: [] }), 7)).toBe(true);
    // Qui risponde il server, che dice cosa manca.
    expect(await confirmStart(answer({ playing: 1, left_out: [{ reason: 'non ha pagato', names: ['Ada'] }] }), 7)).toBe(true);
    expect(ask).not.toHaveBeenCalled();
  });

  it('dice chi resta fuori e perché, e si ferma se non va bene', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const check = { playing: 2, left_out: [
      { reason: 'non ha pagato', names: ['Ada', 'Bruno'] }, { reason: 'senza lista valida', names: ['Carla'] }] };
    expect(await confirmStart(answer(check), 7)).toBe(false);
    const text = ask.mock.calls[0][0];
    expect(text).toContain('Si parte in 2');
    expect(text).toContain('Non hanno pagato: Ada, Bruno');
    expect(text).toContain('Senza una lista valida: Carla');
    ask.mockReturnValue(true);
    expect(await confirmStart(answer(check), 7)).toBe(true);
  });

  it('prima del giorno in calendario lo chiede sempre, il giorno stesso no', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const ready = answer({ playing: 4, left_out: [] });
    const day = (n) => today(new Date(Date.now() + n * 86400000));
    expect(await confirmStart(ready, 7, day(9))).toBe(false);
    expect(ask.mock.calls[0][0]).toContain('in calendario per');
    ask.mockClear();
    expect(await confirmStart(ready, 7, day(0))).toBe(true);
    expect(await confirmStart(ready, 7, day(-1))).toBe(true);
    expect(ask).not.toHaveBeenCalled();
    // Una domanda sola, anche se qualcuno resta fuori.
    await confirmStart(answer({ playing: 2, left_out: [{ reason: 'non ha pagato', names: ['Ada'] }] }), 7, day(1));
    expect(ask).toHaveBeenCalledTimes(1);
    expect(ask.mock.calls[0][0]).toContain('in calendario per domani');
    expect(ask.mock.calls[0][0]).toContain('Non hanno pagato: Ada');
  });
});
