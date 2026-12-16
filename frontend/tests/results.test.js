/**
 * results.test.js — La classifica nella pagina del torneo: chi ha una lista ha
 * il pulsante per aprirla, e quando le liste non ci sono la pagina dice perché.
 */
import { describe, expect, it } from 'vitest';
import { decksNote, standingsRows } from '../js/results.js';

const results = (changes = {}) => ({
  decklists_public: true,
  standings: [
    { position: 1, registration_id: 7, name: 'Anna <b>', archetype: 'Burn', points: 9, record: '3/0/0', decklist: '60 Mountain' },
    { position: 2, registration_id: 8, name: 'Bruno', archetype: '', points: 6, record: '2/1/0', decklist: null },
  ],
  ...changes,
});
const draw = (data) => {
  const table = document.createElement('table');
  table.innerHTML = `<tbody>${standingsRows(data)}</tbody>`;
  return [...table.querySelectorAll('tr')];
};

describe('la classifica di un torneo concluso', () => {
  it('dà "Vedi lista" solo a chi ha una lista', () => {
    const [anna, bruno] = draw(results());
    expect(anna.dataset.deck).toBe('7');
    expect(anna.querySelector('button').textContent).toBe('Vedi lista');
    expect(anna.querySelector('strong').textContent).toBe('Anna <b>');
    expect(bruno.dataset.deck).toBeUndefined();
    expect(bruno.querySelector('button')).toBeNull();
  });

  it('con le liste private non ne offre nessuna', () => {
    expect(draw(results({ decklists_public: false })).some((row) => row.querySelector('button'))).toBe(false);
  });

  it('dice perché le liste non ci sono', () => {
    expect(decksNote(results())).toContain('Premi un giocatore');
    expect(decksNote(results({ decklists_public: false }))).toContain('non ha reso pubbliche');
    expect(decksNote(results({ standings: [results().standings[1]] }))).toContain('Nessun giocatore');
  });
});
