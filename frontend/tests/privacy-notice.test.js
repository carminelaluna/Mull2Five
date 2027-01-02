/**
 * privacy-notice.test.js — L'avviso in basso: una volta sola, e di nuovo quando l'informativa cambia.
 */
import { beforeEach, expect, it } from 'vitest';
import { privacyNotice } from '../js/privacy-notice.js';

const KEY = 'mull2five-privacy-notice-v1';
const shown = () => document.querySelector('.privacy-notice');
const NEXT = { version: '2.2', from: '2027-02-01' };

beforeEach(() => { localStorage.clear(); document.body.innerHTML = ''; });

it('a chi arriva la prima volta, finché non lo chiude', () => {
  privacyNotice({ version: '1', from: '' });
  expect(shown().textContent).toContain('archiviazione tecnica');
  shown().querySelector('button').click();
  expect(shown()).toBeNull();
  privacyNotice({ version: '1', from: '' });
  expect(shown()).toBeNull();
});

it('chi lo aveva chiuso legge che l’informativa cambia, e da quando', () => {
  localStorage.setItem(KEY, '1');
  privacyNotice(NEXT);
  expect(shown().textContent).toContain('01/02/2027');
  expect(shown().querySelector('a').getAttribute('href')).toBe('/privacy.html');
  shown().querySelector('button').click();
  privacyNotice(NEXT);
  expect(shown()).toBeNull();
});
