/**
 * languages.spec.js — Ogni pagina nelle altre quattro lingue: niente italiano rimasto, e i testi
 * più lunghi (il tedesco) stanno nello schermo di un telefono piccolo.
 */
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { enter, overflow, settled } from './checks.js';
import { LEGAL, NAMES, pages } from './pages.js';

/* Le frasi italiane che in quella lingua si dicono in un altro modo: se una si vede, non è tradotta. */
function italian(lang) {
  const dictionary = Object.entries(JSON.parse(fs.readFileSync(`locales/${lang}.json`, 'utf8')));
  const different = dictionary.filter(([it, there]) => it !== there && it.length > 3);
  return {
    whole: different.filter(([it]) => !it.includes('{')).map(([it]) => it),
    // Con un segnaposto dentro: si cercano i pezzi fissi lunghi almeno 12 lettere.
    pieces: different.filter(([it]) => it.includes('{')).flatMap(([it, there]) => it.split(/\{\w+\}/).map((s) => s.trim()).filter((s) => s.length >= 12 && !there.includes(s))),
  };
}
// Parole che un testo italiano ha quasi sempre, e che in queste lingue non esistono.
const WORDS = {
  en: /\b(della|degli|delle|nella|sono|nessuna?|torne[oi]|iscritt[oi]|giocator[ei]|negozi[o]?|quando|questo|perché|più|è)\b/i,
  de: /\b(della|degli|delle|nella|sono|nessuna?|torne[oi]|iscritt[oi]|giocator[ei]|negozi[o]?|quando|questo|perché|più|è)\b/i,
  fr: /\b(della|degli|delle|nella|sono|nessuna?|torne[oi]|iscritt[oi]|giocator[ei]|negozi[o]?|questo|perché|più)\b/i,
  es: /\b(della|degli|delle|nella|sono|nessuna?|tornei|iscritt[oi]|giocator[ei]|negozi[o]?|questo|perché|più)\b/i,
};

for (const lang of ['en', 'es', 'fr', 'de']) {
  for (const name of NAMES.filter((n) => !LEGAL.includes(n))) {
    test(`${name}, in ${lang}: tutto tradotto e dentro lo schermo`, async ({ page }) => {
      const [, who, url] = pages().find(([n]) => n === name);
      await enter(page, who, { lang });
      await page.setViewportSize({ width: 360, height: 800 });
      await page.goto(url);
      await settled(page);
      const { whole, pieces } = italian(lang);
      const left = await page.evaluate(([phrases, parts, words]) => {
        const known = new Set(phrases);
        const italianWords = new RegExp(words, 'i');
        const texts = [document.title];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = walker.nextNode(); n; n = walker.nextNode()) if (!n.parentElement.closest('script,style,noscript,template,.lang-select') && n.parentElement.checkVisibility()) texts.push(n.textContent);
        for (const e of document.querySelectorAll('[placeholder],[aria-label],[title],[alt]')) if (e.checkVisibility()) texts.push(...['placeholder', 'aria-label', 'title', 'alt'].map((a) => e.getAttribute(a) || ''));
        return [...new Set(texts.map((s) => s.trim()).filter((s) => known.has(s) || parts.some((p) => s.includes(p)) || italianWords.test(s)))].map((s) => s.slice(0, 90));
      }, [whole, pieces, WORDS[lang].source]);
      expect(left, 'italiano rimasto').toEqual([]);
      expect(await page.evaluate(() => document.documentElement.lang)).toBe(lang);
      expect(await overflow(page)).toBeNull();
    });
  }
}

test('le domande di conferma del browser sono tradotte', async ({ page }) => {
  const asked = [];
  page.on('dialog', async (dialog) => { asked.push(dialog.message()); await dialog.dismiss(); });
  await enter(page, 'player', { lang: 'en' });
  await page.goto('/my-registrations.html');
  await settled(page);
  for (const button of await page.locator('[data-cancel],[data-drop],[data-act="cancel"],[data-act="drop"],button:has-text("Withdraw"),button:has-text("Cancel registration"),button:has-text("Drop")').all()) await button.click().catch(() => {});
  await page.goto('/account.html');
  await settled(page);
  await page.click('#logoutAll');
  await page.click('#deleteAccount').catch(() => {});
  expect(asked.length).toBeGreaterThan(1);
  expect(asked.filter((text) => WORDS.en.test(text) || /Ritirarti|Uscire|Eliminare|Annullare/.test(text))).toEqual([]);
});
