/**
 * pages.spec.js — Ogni pagina del sito, aperta da chi deve aprirla.
 */
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { audit, enter, overflow, settled, watch } from './checks.js';
import { NAMES, pages } from './pages.js';

// Un "no" del server che per quella pagina è la risposta giusta.
const EXPECTED = {
  'torneo che non esiste': ['/api/tournaments/'],
  'password nuova': ['/api/auth/'], 'conferma email': ['/api/auth/'],
  'torneo aperto': ['/my-registration'], 'torneo pieno': ['/my-registration'],
  'pagamento di prova': ['/api/payments/'],
  'back-office, admin': ['/api/organizations/mine'],            // un admin può non avere un negozio
  // Scryfall nelle prove è spento.
  metagame: ['/api/cards/lookup'], 'le mie liste': ['/api/cards/lookup'], 'una lista': ['/api/cards/lookup'],
};
const page_ = (name) => pages().find(([n]) => n === name);

test('nessuna pagina è rimasta fuori dalle prove', () => {
  const listed = pages().map(([name, , url]) => [name, url.slice(1).split(/[?#]/)[0]]);
  expect(listed.map(([name]) => name)).toEqual(NAMES);
  const files = fs.readdirSync('.').filter((file) => file.endsWith('.html'));
  expect(files.filter((file) => !listed.some(([, url]) => url === file))).toEqual([]);
});

for (const name of NAMES) {
  test(`${name}: si apre senza errori, a ogni larghezza`, async ({ page }) => {
    const [, who, url] = page_(name);
    const found = watch(page, { quiet: EXPECTED[name] });
    await enter(page, who);
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(url);
    await settled(page);

    const problems = [];
    expect((await page.locator('main, body').first().innerText()).trim().length, 'la pagina è vuota').toBeGreaterThan(20);
    for (const width of [1440, 1024, 860, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const wide = await overflow(page);
      if (wide) problems.push(`a ${width}px ${wide}`);
    }
    problems.push(...found.errors, ...found.answers);
    if (found.outside.length) problems.push(`contatta altri siti: ${[...new Set(found.outside)].join(', ')}`);
    expect(problems).toEqual([]);
  });

  for (const [device, width] of [['telefono', 390], ['computer', 1280]]) {
    test(`${name}: si legge e si usa, da ${device}`, async ({ page }) => {
      const [, who, url] = page_(name);
      await enter(page, who);
      await page.setViewportSize({ width, height: 900 });
      await page.goto(url);
      await settled(page);
      const problems = await audit(page);
      // Il timer è un orologio su uno schermo grande: non ha né titoli né parti fra cui muoversi.
      expect(name === 'timer' ? problems.filter((p) => !/^(titoli|main)/.test(p)) : problems).toEqual([]);
    });
  }
}
