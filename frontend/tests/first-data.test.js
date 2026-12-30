/**
 * I primi dati chiesti da early.js: l'indirizzo dev'essere quello che chiede poi la pagina, con
 * publicGet, sennò il browser scarica due volte e la pagina torna lenta senza che niente si rompa.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { firstData } from '../js/first-data.js';

const read = (path) => readFileSync(resolve(process.cwd(), path), 'utf8');
const at = (address) => { const { pathname, search } = new URL(address, 'https://sito.test'); return { pathname, search }; };

describe('primi dati', () => {
  it.each([
    ['/store.html?s=negozio-x', '/organizations/negozio-x/profile', 'store.js', '`/organizations/${encodeURIComponent(slug)}/profile`'],
    ['/series.html?c=lega', '/seasons/by-slug/lega', 'series.js', '`/seasons/by-slug/${encodeURIComponent(slug)}`'],
    ['/event-page.html?e=fiera%20uno', '/events/by-slug/fiera%20uno', 'event-page.js', '`/events/by-slug/${encodeURIComponent(slug)}`'],
  ])('%s chiede lo stesso indirizzo della pagina', (page, address, file, inScript) => {
    expect(firstData(at(page))).toEqual([`/api${address}`]);
    expect(read(`js/${file}`)).toContain(`publicGet(${inScript})`);
  });

  it('senza parametro, o su una pagina che non li ha, non chiede niente', () => {
    for (const page of ['/store.html', '/series.html?c=', '/event.html?id=abc', '/login.html', '/']) expect(firstData(at(page))).toEqual([]);
  });

  it('Eventi: solo la ricerca di partenza, i filtri ne fanno un altra', () => {
    const [address, manifestations] = firstData(at('/events.html'));
    const [path, query] = address.split('?');
    expect(path).toBe('/api/tournaments');
    expect(new URLSearchParams({ status: 'published,running', days: '14' }).toString()).toBe(query);
    expect(manifestations).toBe('/api/events/public?upcoming=true&limit=4');
    expect(read('js/events.js')).toContain('publicGet(`/events/public?${q}`)');
    expect(firstData(at('/events.html?formats=modern'))).toEqual([]);
    expect(read('js/events.js')).toContain("publicGet('/tournaments?' + q.toString())");
  });
});

describe('pagine preparate prima del clic', () => {
  const rules = JSON.parse(read('public/speculation-rules.json'));
  const [{ where }] = rules.prerender;

  it('si preparano solo pagine che si guardano, mai quelle che fanno qualcosa', () => {
    const [{ href_matches: pages }, { not }] = where.and;
    expect(pages.join(' ')).not.toMatch(/login|organizer|control|logout|registrations|\/\*/);
    expect(not.href_matches).toEqual(['/event.html\\?*iscriviti=*', '/event.html\\?*pagamento=*']);
  });

  it('la visita si conta quando la pagina si apre davvero', () => {
    const site = read('js/site.js');
    expect(site.match(/whenOpened\(\(\) => \{[^}]*countVisit\(\);[^}]*refreshSession\(\);[^}]*\}\)/)).not.toBeNull();
    expect(site.match(/^ {2}countVisit\(\);/m)).toBeNull();
  });
});
