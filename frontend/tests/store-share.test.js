/**
 * store-share.test.js — Il calendario e il riquadro che il negozio copia dal back-office.
 */
import { expect, it, vi } from 'vitest';

vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));

const { sharePanel } = await import('../js/organizer-store.js');

it('il codice del riquadro resta intero anche con un nome pieno di virgolette', () => {
  document.body.innerHTML = sharePanel({ slug: 'bottega', name: 'La "Bottega" <b>' });
  const [calendar, code] = [...document.querySelectorAll('[data-copy]')].map((b) => b.dataset.copy);
  expect(calendar).toBe(`${location.origin}/api/organizations/bottega/calendar.ics`);
  expect([...document.querySelectorAll('pre')].map((p) => p.textContent)).toEqual([calendar, code]);

  document.body.innerHTML = code;   // come lo legge il sito del negozio
  const frame = document.querySelector('iframe');
  expect(document.body.children).toHaveLength(1);
  expect(frame.getAttribute('src')).toBe(`${location.origin}/api/organizations/bottega/widget.html`);
  expect(frame.title).toBe('Tornei di La "Bottega" <b>');
});
