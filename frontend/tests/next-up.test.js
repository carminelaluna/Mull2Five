/**
 * next-up.test.js — "Il tuo torneo" in home: quale torneo, i passi
 * dell'iscrizione nell'ordine in cui si fanno, e il tavolo quando si gioca.
 */
import { describe, expect, it } from 'vitest';
import { myTable, steps, timeLeft, upcoming } from '../js/next-up.js';

const NOW = new Date('2026-12-18T10:00:00');
const row = (tournament, registration = {}) => ({
  tournament: { status: 'published', start_time: '20:30', ...tournament },
  registration: { dropped: false, ...registration },
});

describe('upcoming', () => {
  it('sceglie il primo in calendario, e prima di tutto quello in corso', () => {
    const later = row({ id: 1, starts_on: '2026-12-30' });
    const sooner = row({ id: 2, starts_on: '2026-12-20' });
    const live = row({ id: 3, starts_on: '2026-12-17', status: 'running' });
    expect(upcoming([later, sooner], NOW)[0].tournament.id).toBe(2);
    expect(upcoming([later, sooner, live], NOW)[0].tournament.id).toBe(3);
  });

  it('lascia fuori ritiri, conclusi e tornei mai avviati con la data passata', () => {
    expect(upcoming([
      row({ id: 1, starts_on: '2026-12-20' }, { dropped: true }),
      row({ id: 2, starts_on: '2026-12-20', status: 'completed' }),
      row({ id: 3, starts_on: '2026-10-09' }),
    ], NOW)).toEqual([]);
  });

  it('un torneo di oggi conta ancora', () => {
    expect(upcoming([row({ id: 1, starts_on: '2026-12-18' })], NOW)[0].tournament.id).toBe(1);
  });
});

describe('myTable', () => {
  const pairing = (extra) => ({
    table_number: 4, player_a: 'Anna', player_a_registration_id: 1, player_b: 'Bruno', player_b_registration_id: 2,
    report_status: '', report_reporter_registration_id: null, result: '', ...extra,
  });
  const rounds = (extra) => [{ number: 1, pairings: [pairing()] }, { number: 2, ends_at: null, pairings: [pairing(extra)] }];

  it("l'ultimo turno, visto dalla mia parte", () => {
    expect(myTable(rounds(), 1)).toMatchObject({ round: 2, table: 4, opponent: 'Bruno', done: false });
    expect(myTable(rounds(), 2).opponent).toBe('Anna');
    expect(myTable(rounds(), 9)).toBeNull();
    expect(myTable([], 1)).toBeNull();
  });

  it('il risultato scritto dall’avversario lo confermo io, non lui', () => {
    const reported = rounds({ report_status: 'pending', report_reporter_registration_id: 2 });
    expect(myTable(reported, 1)).toMatchObject({ toConfirm: true, sent: false });
    expect(myTable(reported, 2)).toMatchObject({ toConfirm: false, sent: true });
  });

  it('un bye non ha avversario, un risultato confermato chiude il tavolo', () => {
    expect(myTable(rounds({ player_b: null, player_b_registration_id: null }), 1).opponent).toBe('');
    expect(myTable(rounds({ result: '2-0' }), 1).done).toBe(true);
  });
});

describe('timeLeft', () => {
  it('minuti e secondi, poi tempo scaduto', () => {
    const end = '2026-12-18T10:38:12';
    expect(timeLeft(end, NOW)).toBe('38:12');
    expect(timeLeft(end, new Date('2026-12-18T10:38:12'))).toBe('tempo scaduto');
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
