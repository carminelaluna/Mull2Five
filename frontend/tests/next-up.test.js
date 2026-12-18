/**
 * next-up.test.js — "Il tuo prossimo torneo" in home: quale torneo, quanto
 * manca, e i passi dell'iscrizione nell'ordine in cui si fanno.
 */
import { describe, expect, it } from 'vitest';
import { countdown, pickNext, steps } from '../js/next-up.js';

const NOW = new Date('2026-12-18T10:00:00');
const row = (tournament, registration = {}) => ({
  tournament: { status: 'published', start_time: '20:30', ...tournament },
  registration: { dropped: false, ...registration },
});

describe('pickNext', () => {
  it('sceglie il primo in calendario, e prima di tutto quello in corso', () => {
    const later = row({ id: 1, starts_on: '2026-12-30' });
    const sooner = row({ id: 2, starts_on: '2026-12-20' });
    const live = row({ id: 3, starts_on: '2026-12-17', status: 'running' });
    expect(pickNext([later, sooner], NOW).tournament.id).toBe(2);
    expect(pickNext([later, sooner, live], NOW).tournament.id).toBe(3);
  });

  it('lascia fuori ritiri, conclusi e tornei mai avviati con la data passata', () => {
    expect(pickNext([
      row({ id: 1, starts_on: '2026-12-20' }, { dropped: true }),
      row({ id: 2, starts_on: '2026-12-20', status: 'completed' }),
      row({ id: 3, starts_on: '2026-10-09' }),
    ], NOW)).toBeNull();
  });

  it('un torneo di oggi conta ancora', () => {
    expect(pickNext([row({ id: 1, starts_on: '2026-12-18' })], NOW).tournament.id).toBe(1);
  });
});

describe('countdown', () => {
  it('giorni e ore, poi ore e minuti, poi "Si comincia"', () => {
    expect(countdown({ starts_on: '2026-12-20', start_time: '15:00' }, NOW)).toBe('2 g 5 h');
    expect(countdown({ starts_on: '2026-12-18', start_time: '13:20' }, NOW)).toBe('3 h 20 min');
    expect(countdown({ starts_on: '2026-12-18', start_time: '09:00' }, NOW)).toBe('Si comincia');
  });
});

describe('steps', () => {
  const t = { decklist_required: true, check_in_required: true, pay_stripe: true };

  it('quello che manca porta dove si fa', () => {
    const out = steps(t, { amount_due_cents: 1000, payment_status: 'pending', decklist_status: 'missing' });
    expect(out.map((s) => s.state)).toEqual(['done', 'todo', 'todo', 'todo']);
    expect(out[1].action.href).toBe('my-registrations.html');
    expect(out[2].action.label).toBe('Mandala');
  });

  it('pagato, lista inviata e check-in fatto sono tutti spuntati', () => {
    const out = steps(t, { amount_due_cents: 0, payment_status: 'paid', decklist_status: 'submitted', checked_in: true });
    expect(out.every((s) => s.state === 'done')).toBe(true);
  });

  it('chi paga al banco non ha un pulsante, e le liste chiuse sono solo un avviso', () => {
    const out = steps({ ...t, pay_stripe: false, decklist_locked: true },
      { amount_due_cents: 500, payment_status: 'pending', decklist_status: 'missing' });
    expect(out[1].action).toBeNull();
    expect(out[2].state).toBe('warn');
  });

  it("in lista d'attesa non si chiede di pagare", () => {
    const out = steps({ pay_stripe: true }, { waitlisted: true, amount_due_cents: 1000 });
    expect(out).toHaveLength(1);
    expect(out[0].state).toBe('todo');
  });
});
