/**
 * place-label.test.js — Dove si gioca, scritto una volta sola.
 *
 * La sede scelta dal negozio porta già la città in fondo: sulle schede dei
 * tornei usciva "Corso Fenice 8, Torino, Torino".
 */
import { describe, it, expect } from 'vitest';
import { placeLabel } from '../js/catalog.js';

describe('placeLabel', () => {
  it('non ripete la città che il luogo dice già', () => {
    expect(placeLabel({ venue: 'Sede Fenice, Corso Fenice 8, Torino', city: 'Torino' }))
      .toBe('Sede Fenice, Corso Fenice 8, Torino');
    expect(placeLabel({ venue: 'Sala, Via Roma 1, torino', city: 'Torino' })).toBe('Sala, Via Roma 1, torino');
    expect(placeLabel({ venue: 'Torino', city: 'Torino' })).toBe('Torino');
  });

  it('aggiunge la città quando il luogo non la dice', () => {
    expect(placeLabel({ venue: 'Il Covo del Drago', city: 'Milano' })).toBe('Il Covo del Drago, Milano');
    // "Sala Torino" è il nome della sala, non la città in fondo.
    expect(placeLabel({ venue: 'Sala Torino', city: 'Torino' })).toBe('Sala Torino, Torino');
  });

  it('con un solo pezzo usa quello', () => {
    expect(placeLabel({ venue: '', city: 'Pavia' })).toBe('Pavia');
    expect(placeLabel({ venue: 'Sala', city: '' })).toBe('Sala');
    expect(placeLabel({})).toBe('');
  });
});
