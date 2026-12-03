/**
 * deck-name.test.js — Il nome del mazzo: si sceglie dall'elenco o si scrive.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { bindDeckName, deckNamePicker, deckNameValue, fillDeckNames, setDeckName } from '../js/deck-name.js';

function names(list) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ names: list }), {
    status: 200, headers: { 'Content-Type': 'application/json' },
  })));
}

const select = () => document.querySelector('#d');
const other = () => document.querySelector('#dAltro');

describe('il nome del mazzo', () => {
  beforeEach(() => {
    document.body.innerHTML = `<label>Nome${deckNamePicker('d')}</label>`;
    bindDeckName('d');
  });
  afterEach(() => vi.unstubAllGlobals());

  it('parte senza nome, con i mazzi del formato in tendina', async () => {
    names(['Burn', 'Tron']);
    await fillDeckNames('d', { format: 'Modern' });
    expect([...select().options].map((o) => o.value)).toEqual(['', '__altro', 'Burn', 'Tron']);
    expect(other().style.display).toBe('none');
    expect(deckNameValue('d')).toBe('');
  });

  it('riconosce un nome in elenco anche se scritto con altre maiuscole', async () => {
    names(['Burn', 'Tron']);
    await fillDeckNames('d', { format: 'Modern', current: 'burn' });
    expect(deckNameValue('d')).toBe('Burn');
  });

  it('un nome fuori elenco resta, scritto a mano', async () => {
    names(['Burn']);
    await fillDeckNames('d', { format: 'Modern', current: 'Mazzo mio' });
    expect(select().value).toBe('__altro');
    expect(other().style.display).toBe('');
    expect(deckNameValue('d')).toBe('Mazzo mio');
  });

  it('senza elenco resta il campo da scrivere', async () => {
    names([]);
    await fillDeckNames('d', { format: 'Formato di casa' });
    expect(select().style.display).toBe('none');
    other().value = ' Commander ';
    expect(deckNameValue('d')).toBe('Commander');
  });

  it('scegliendo "Altro" compare il campo, e vuoto non vale come nome', async () => {
    names(['Burn']);
    await fillDeckNames('d', { format: 'Modern' });
    select().value = '__altro';
    select().dispatchEvent(new Event('change'));
    expect(other().style.display).toBe('');
    expect(deckNameValue('d')).toBe('');
    setDeckName('d', 'Burn');
    expect(deckNameValue('d')).toBe('Burn');
    expect(other().style.display).toBe('none');
  });
});
