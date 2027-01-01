/**
 * store-channels.test.js — I link con il canale: cosa si copia, e cosa si legge dall'indirizzo.
 */
import { expect, it, vi } from 'vitest';

vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));

const { channelsPanel, bindChannelsPanel } = await import('../js/organizer-store.js');
const { arrivedFrom } = await import('../js/store-channels.js');
const $ = (s) => document.querySelector(s);
const pick = (select, value) => { $(select).value = value; $(select).dispatchEvent(new Event('change', { bubbles: true })); };

it('il link da copiare segue la pagina e il canale scelti, e il QR c’è solo per un torneo', () => {
  document.body.innerHTML = channelsPanel({ slug: 'bottega' }, [], [{ id: 7, public_id: 'k7m2qx9dfa', name: 'Modern "del" <b>', starts_on: '2027-02-05' }]);
  bindChannelsPanel();
  expect($('#chCopy').dataset.copy).toBe(`${location.origin}/store.html?s=bottega&da=instagram`);
  expect($('#chQr').hidden).toBe(true);

  pick('#chPage', `${location.origin}/event.html?id=k7m2qx9dfa`);
  pick('#chChannel', 'volantino');
  expect($('#chLink').textContent).toBe(`${location.origin}/event.html?id=k7m2qx9dfa&da=volantino`);
  expect($('#chQr').hidden).toBe(false);
  expect($('#chQr').getAttribute('href')).toBe('qr.html?t=k7m2qx9dfa&da=volantino');
  expect(document.querySelector('b')).toBeNull();
});

it('senza visite lo dice, con le visite le elenca', () => {
  document.body.innerHTML = channelsPanel({ slug: 'bottega' }, [], []);
  expect(document.body.textContent).toContain('Ancora nessuna visita da questi link.');
  document.body.innerHTML = channelsPanel({ slug: 'bottega' }, [{ channel: 'volantino', visits: 12, signups: 3 }], []);
  expect([...document.querySelectorAll('td')].map((td) => td.textContent)).toEqual(['Volantino o locandina', '12', '3']);
});

it('un canale inventato nell’indirizzo non vale', () => {
  expect(arrivedFrom('?id=x&da=instagram')).toBe('instagram');
  expect(arrivedFrom('?id=x&da=insulto')).toBe('');
  expect(arrivedFrom('?id=x')).toBe('');
});
