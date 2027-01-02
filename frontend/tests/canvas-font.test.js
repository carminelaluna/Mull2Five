/**
 * canvas-font.test.js — Le immagini da condividere hanno il font del sito, e lo aspettano:
 * un canvas non si ridisegna quando il font arriva dopo.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { deckCanvas, parseDeck } from '../js/deck-view.js';

afterEach(() => { vi.restoreAllMocks(); delete document.fonts; });

/** Un pennello finto: segna il font di ogni scritta. */
function fakePen() {
  const written = [];
  const pen = new Proxy({ font: '' }, {
    get: (target, key) => {
      if (key in target) return target[key];
      if (key === 'measureText') return (text) => ({ width: String(text).length });
      if (key === 'createLinearGradient') return () => ({ addColorStop() {} });
      if (key === 'fillText') return () => written.push(target.font);
      return () => {};
    },
  });
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(pen);
  return written;
}

const view = () => ({ ...parseDeck('4 Lightning Bolt\n\n2 Pyroblast'), info: new Map(), meta: { title: 'Prova', by: 'Anna' } });

describe('il font delle immagini da condividere', () => {
  it('la grafica del mazzo aspetta Archivo prima di scrivere', async () => {
    const written = fakePen();
    let arrive;
    document.fonts = { load: vi.fn(() => new Promise((done) => { arrive = done; })) };
    const drawing = deckCanvas(view());
    await new Promise((done) => { setTimeout(done, 20); });
    expect(written).toEqual([]);
    arrive([]);
    await drawing;
    expect(written.length).toBeGreaterThan(5);
    expect(written.every((font) => font.includes('Archivo'))).toBe(true);
  });

  it('senza rete per il font l\'immagine si fa lo stesso', async () => {
    const written = fakePen();
    document.fonts = { load: () => Promise.reject(new Error('rete')) };
    await deckCanvas(view());
    expect(written.length).toBeGreaterThan(5);
  });

  it('nessuna pagina sceglie da sé il font di un canvas', () => {
    const alone = readdirSync('js').filter((file) => /\.font = (?!.*\$\{CANVAS_FONT\})/.test(readFileSync(`js/${file}`, 'utf8')));
    expect(alone).toEqual([]);
  });
});
