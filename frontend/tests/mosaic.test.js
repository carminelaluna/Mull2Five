/**
 * mosaic.test.js — La forma delle tessere del Metagame.
 *
 * Ogni fila della griglia deve sommare 12 colonne: una tessera in più o in meno
 * e il mosaico lascia un buco o va a capo storto, e si vede solo guardando.
 */
import { describe, expect, it } from 'vitest';
import { mosaicLayout } from '../js/mosaic.js';

/** Le colonne occupate in ogni riga della griglia, mettendo le tessere in fila. */
function filledRows(spans) {
  const rows = [];
  for (const [cols, height] of spans) {
    // La prima riga con posto: le tessere alte occupano anche quella sotto.
    let row = rows.findIndex((used) => used + cols <= 12);
    if (row === -1) row = rows.length;
    for (let r = row; r < row + height; r += 1) rows[r] = (rows[r] || 0) + cols;
  }
  return rows;
}

describe('il mosaico', () => {
  it('riempie ogni fila senza buchi, da una a dieci tessere', () => {
    for (let count = 1; count <= 10; count += 1) {
      const spans = mosaicLayout(count);
      expect(spans).toHaveLength(count);
      expect(filledRows(spans).every((used) => used === 12)).toBe(true);
    }
  });

  it('dà alla prima tessera il posto più grande', () => {
    const [lead, ...rest] = mosaicLayout(10);
    expect(lead).toEqual([6, 2]);
    expect(rest.every(([cols, rows]) => cols * rows <= 6)).toBe(true);
    expect(mosaicLayout(0)).toEqual([]);
  });
});
