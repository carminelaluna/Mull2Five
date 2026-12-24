/** La pagina aspetta i suoi primi dati, e nient'altro (first-view.js). */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const page = document.documentElement;
const waiting = () => page.classList.contains('waiting');
let pageWaits;

beforeEach(async () => {
  vi.resetModules();
  vi.useFakeTimers();
  page.className = 'waiting';
  ({ pageWaits } = await import('../js/first-view.js'));
});
afterEach(() => vi.useRealTimers());

describe('prima schermata', () => {
  it('si vede quando sono arrivate tutte le richieste', () => {
    const one = pageWaits('/api/tournaments');
    const two = pageWaits('/api/games');
    one();
    vi.advanceTimersByTime(200);
    expect(waiting()).toBe(true);
    two();
    vi.advanceTimersByTime(200);
    expect(waiting()).toBe(false);
  });

  it('aspetta anche la richiesta che nasce da una risposta', () => {
    pageWaits('/api/tournaments/1')();
    vi.advanceTimersByTime(10);
    const next = pageWaits('/api/tournaments/1/my-registration');
    vi.advanceTimersByTime(200);
    expect(waiting()).toBe(true);
    next();
    vi.advanceTimersByTime(200);
    expect(waiting()).toBe(false);
  });

  it('campanella e visite non fanno aspettare nessuno', () => {
    pageWaits('/api/notifications/unread');
    pageWaits('/api/tournaments')();
    vi.advanceTimersByTime(200);
    expect(waiting()).toBe(false);
  });

  it('early.js non importa first-view.js: avrebbe un conto suo, sempre a zero', () => {
    const early = ['early.js', 'page-frame.js', 'first-data.js', 'token.js', 'languages.js', 'auth-tabs.js']
      .map((file) => readFileSync(resolve(process.cwd(), 'js', file), 'utf8')).join('');
    expect(early).not.toMatch(/from '\.\/(first-view|session)\.js'/);
  });
});
