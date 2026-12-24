import { describe, expect, it } from 'vitest';
import { daysTo, today } from '../js/when.js';

describe('today', () => {
  it('è il giorno di chi guarda, anche subito dopo mezzanotte', () => {
    expect(today(new Date(2027, 2, 10, 0, 30))).toBe('2027-03-10');
    expect(today(new Date(2027, 11, 31, 23, 59))).toBe('2027-12-31');
  });
  it('dista zero giorni da sé', () => {
    const night = new Date(2027, 2, 28, 0, 5);   // la notte in cui cambia l'ora
    expect(daysTo(today(night), night)).toBe(0);
    expect(daysTo('2027-03-29', night)).toBe(1);
  });
});
