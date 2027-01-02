/**
 * position.test.js — La posizione di chi cerca esce dal browser arrotondata a circa un chilometro: lo dice la privacy.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { askPosition, savedPosition } from '../js/catalog.js';

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it('quella appena chiesta è arrotondata, e così resta salvata', async () => {
  vi.stubGlobal('navigator', { geolocation: { getCurrentPosition: (ok) => ok({ coords: { latitude: 41.902782, longitude: 12.496366 } }) } });
  expect(await askPosition()).toEqual({ lat: 41.9, lng: 12.5 });
  expect(localStorage.getItem('mull2five-geo-v1')).toBe('{"lat":41.9,"lng":12.5}');
});

it('una precisa salvata prima si arrotonda e si riscrive', () => {
  localStorage.setItem('mull2five-geo-v1', '{"lat":41.9028,"lng":12.4964}');
  expect(savedPosition()).toEqual({ lat: 41.9, lng: 12.5 });
  expect(localStorage.getItem('mull2five-geo-v1')).toBe('{"lat":41.9,"lng":12.5}');
});
