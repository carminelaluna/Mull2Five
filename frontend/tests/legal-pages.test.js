/**
 * legal-pages.test.js — I testi legali nelle cinque lingue. Stanno tutti nella pagina, uno per lingua,
 * e si vede quello della lingua scelta: chi cambia l'italiano cambia anche gli altri quattro.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { autoTranslate, ready } from '../js/i18n.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (name) => fs.readFileSync(path.join(ROOT, name), 'utf8');
const LANGS = ['it', 'en', 'es', 'fr', 'de'];

/* Una riga per ogni elemento, con quello che non cambia da una lingua all'altra: collegamenti, dati da
   riempire e numeri (date, articoli di legge, durate), in qualunque ordine li metta la frase. */
const outline = (article) => [...article.querySelectorAll('*')].map((el) => {
  const fixed = [...el.attributes].filter((a) => !['class', 'rel', 'target'].includes(a.name)).map((a) => `${a.name}=${a.value}`);
  return [el.tagName, ...fixed, ...(el.textContent.match(/\d+/g) || []).sort()].join(' ');
});

describe.each(['privacy.html', 'termini.html', 'cookie.html', 'elimina-account.html'])('%s', (name) => {
  const page = new DOMParser().parseFromString(read(name), 'text/html');
  const articles = [...page.querySelectorAll('article.legal')];

  it('ha il testo in tutte le lingue', () => {
    expect(articles.map((a) => a.lang)).toEqual(LANGS);
  });

  it.each(LANGS.slice(1))('%s: stessi punti, collegamenti e numeri dell\'italiano', (lang) => {
    expect(outline(articles.find((a) => a.lang === lang))).toEqual(outline(articles[0]));
  });

  it('ha titolo e nota nei quattro dizionari', () => {
    const note = page.querySelector('.legal-lang-note');
    expect(note.hidden).toBe(true);
    for (const lang of LANGS.slice(1)) {
      const known = JSON.parse(read(`locales/${lang}.json`));
      expect(known, lang).toHaveProperty([page.title]);
      expect(known, lang).toHaveProperty([note.textContent]);
    }
  });
});

it('il dizionario non tocca un testo che dice già la sua lingua', async () => {
  await ready('en');
  document.body.innerHTML = '<p>Elimina</p><article lang="it"><strong>Elimina</strong></article>';
  autoTranslate(document.body);
  expect(document.querySelector('p').textContent).toBe('Delete');
  expect(document.querySelector('strong').textContent).toBe('Elimina');
  await ready('it');
});
