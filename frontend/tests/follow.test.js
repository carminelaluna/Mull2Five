/**
 * follow.test.js — «Segui» nella pagina di un negozio, e «Negozi seguiti» nel profilo.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { mountFollow, mountFollowed } from '../js/follow.js';
import { clearToken, setToken } from '../js/session.js';

let mine;      // i negozi seguiti, sul server finto
let offline;
const box = () => document.querySelector('#box');
const press = async (text) => { box().querySelector('button').click(); await vi.waitFor(() => expect(box().textContent).toContain(text)); };

beforeEach(() => {
  document.body.innerHTML = '<div id="box"></div><div id="toast"></div>';
  mine = [];
  offline = false;
  setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);
  vi.stubGlobal('fetch', vi.fn(async (url, { method = 'GET' } = {}) => {
    if (offline) throw new TypeError('Failed to fetch');
    const slug = String(url).match(/organizations\/(.+)\/follow$/)?.[1];
    if (slug) mine = method === 'PUT' ? [{ slug, name: 'Bottega <b>', city: 'Pisa' }] : [];
    return { ok: true, status: slug ? 204 : 200, headers: new Headers(), json: async () => mine };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); clearToken(); });

it('si segue e si smette, e il pulsante dice come stanno le cose', async () => {
  await mountFollow(box(), 'bottega');
  await press('Non seguire più');
  expect(mine).toHaveLength(1);
  await mountFollow(box(), 'bottega');   // riaprendo la pagina
  expect(box().textContent).toContain('Lo segui');
  await press('Ricevi un avviso');
  expect(mine).toEqual([]);
});

it('senza account porta all\'accesso, senza chiedere niente al server', async () => {
  clearToken();
  await mountFollow(box(), 'bottega');
  expect(box().querySelector('a').getAttribute('href')).toMatch(/^login\.html\?next=/);
  expect(fetch).not.toHaveBeenCalled();
});

it('senza rete non dice che non segui nessuno', async () => {
  offline = true;
  await mountFollow(box(), 'bottega');
  expect(box().querySelector('[data-retry]')).not.toBe(null);
  await mountFollowed(box());
  expect(box().textContent).not.toContain('Non segui nessun negozio');
  offline = false;
  await press('Non segui nessun negozio');   // «Riprova»
});

it('dal profilo si smette di seguire', async () => {
  mine = [{ slug: 'bottega', name: 'Bottega <b>', city: 'Pisa' }];
  await mountFollowed(box());
  expect(box().querySelector('a').textContent).toBe('Bottega <b>');
  await press('Non segui nessun negozio');
});
