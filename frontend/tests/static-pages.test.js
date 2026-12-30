/**
 * static-pages.test.js — Le pagine da mandare in giro: l'invito a provare l'app
 * Android e le istruzioni per iPhone; e quella del sito chiuso per lavori. Ogni testo ha la sua traduzione, e i
 * pulsanti portano al posto giusto.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (name) => fs.readFileSync(path.join(ROOT, name), 'utf8');
const parse = (name) => new DOMParser().parseFromString(read(name), 'text/html');

describe.each([['tester.html', 15], ['iphone.html', 15], ['organizers.html', 30], ['maintenance.html', 3]])('%s', (name, atLeast) => {
  it('ha ogni testo nei quattro dizionari', () => {
    const page = parse(name);
    const texts = [page.title];
    const walker = page.createTreeWalker(page.querySelector('main'), 4 /* SHOW_TEXT */);
    while (walker.nextNode()) texts.push(walker.currentNode.nodeValue);
    const phrases = texts.map((text) => text.trim().replace(/\s+/g, ' ')).filter((text) => /\p{L}/u.test(text));
    expect(phrases.length).toBeGreaterThan(atLeast);
    for (const lang of ['en', 'es', 'fr', 'de']) {
      const known = JSON.parse(read(`locales/${lang}.json`));
      expect(phrases.filter((text) => !(text in known)), lang).toEqual([]);
    }
  });

  it('è fra le pagine che Vite compila', () => {
    expect(read('vite.config.js')).toContain(`'${name}'`);
  });
});

it("l'invito porta al gruppo, al test e al Play Store", () => {
  expect([...parse('tester.html').querySelectorAll('.step-action')].map((a) => a.getAttribute('href'))).toEqual([
    'https://groups.google.com/g/mull2five-tester',
    'https://play.google.com/apps/testing/it.mull2five.app',
    'https://play.google.com/store/apps/details?id=it.mull2five.app',
  ]);
});

it('le istruzioni per iPhone non promettono notifiche finché il sito non le può mandare', () => {
  const parts = [...parse('iphone.html').querySelectorAll('[data-needs-push]')];
  expect(parts).toHaveLength(2);
  expect(parts.every((el) => el.hidden)).toBe(true);
});

it('a sito chiuso la pagina non chiede niente al server, e «Riprova» riapre quella che si voleva', () => {
  const page = parse('maintenance.html');
  expect([...page.querySelectorAll('script')].map((el) => el.getAttribute('src'))).toEqual(['js/lang.js']);
  expect([...page.querySelectorAll('a')].map((el) => el.getAttribute('href'))).toEqual(['']);
  for (const lang of ['en', 'es', 'fr', 'de']) {
    expect(JSON.parse(read(`locales/${lang}.json`)), lang).toHaveProperty(['Il sito è in manutenzione: riprova fra poco.']);
  }
});
