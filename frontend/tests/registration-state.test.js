/**
 * registration-state.test.js — "Le mie iscrizioni": in alto i tornei da giocare, dal
 * più vicino, e il check-in quando si può fare da soli.
 */
import { describe, expect, it } from 'vitest';
import { seatsText } from '../js/catalog.js';
import { checkInRow, upcomingFirst } from '../js/registration-state.js';
import { dayText } from '../js/when.js';

const NOW = new Date('2026-12-21T12:00:00');
const row = (name, starts_on, status = 'published', reg = {}) => ({ tournament: { name, starts_on, status, start_time: '20:30' }, reg });
const names = (rows) => upcomingFirst(rows, NOW).map((r) => r.tournament.name);

describe('upcomingFirst', () => {
  it('prima quello in corso, poi dal più vicino; i conclusi stanno nello storico', () => {
    expect(names([
      row('fra un mese', '2027-01-16'), row('domani', '2026-12-22'),
      row('finito', '2026-12-18', 'completed'), row('adesso', '2026-12-21', 'running'),
    ])).toEqual(['adesso', 'domani', 'fra un mese']);
  });

  it('un annullato resta fino al suo giorno, chi si è ritirato va in fondo', () => {
    expect(names([
      row('ritirato', '2026-12-22', 'published', { dropped: true }), row('annullato', '2026-12-23', 'cancelled'),
      row('annullato e passato', '2026-12-20', 'cancelled'), row('sabato', '2026-12-26'),
    ])).toEqual(['annullato', 'sabato', 'ritirato']);
  });
});

describe('checkInRow', () => {
  const t = { id: 7, status: 'published', check_in_required: true };

  it('il pulsante c’è solo se l’organizzatore lascia farlo da soli', () => {
    expect(checkInRow({ ...t, self_check_in_enabled: true }, {})).toContain('data-action="check-in"');
    expect(checkInRow(t, {})).toContain('Si fa al banco');
    expect(checkInRow({ ...t, self_check_in_enabled: true }, { checked_in: true })).toContain('Fatto');
  });

  it('non riguarda chi aspetta un posto, chi si è ritirato o un torneo senza check-in', () => {
    expect(checkInRow(t, { waitlisted: true })).toBe('');
    expect(checkInRow(t, { dropped: true })).toBe('');
    expect(checkInRow({ id: 7, status: 'published' }, {})).toBe('');
  });
});

describe('le stesse parole ovunque', () => {
  it('posti: liberi, lista d’attesa, o lo stato del torneo', () => {
    const t = { status: 'published', capacity: 8, registered_players: 7 };
    expect(seatsText(t)).toBe('1 posto libero');
    expect(seatsText({ ...t, registered_players: 8 })).toBe("Lista d'attesa");
    expect(seatsText({ ...t, status: 'running' })).toBe('In corso');
  });

  it('un torneo passato ha l’anno, uno vicino il giorno della settimana', () => {
    expect(dayText('2026-12-18', { now: NOW })).toBe('18 dic 2026');
    expect(dayText('2026-12-25', { now: NOW })).toBe('ven 25 dic');
    expect(dayText(null)).toBe('—');
  });
});
