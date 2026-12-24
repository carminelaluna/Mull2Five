/**
 * monkey.spec.js — Clic a caso, per trovare quello a cui nessuno ha pensato.
 *
 * Il caso ha un seme: la stessa sequenza a ogni giro, così un guasto si ripete. Alla fine non
 * deve esserci stato nessun errore di script, e nessuna risposta 500.
 */
import { test, expect } from '@playwright/test';
import { enter, settled, watch } from './checks.js';
import { account, api, day, organizer, tournament, unique, walkIns } from './world.js';

const dice = (seed) => () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
const TEXTS = ['', 'a', '0', '-5', '99999999', 'è’“ 🃏', '  spazi  ', '<b>x</b>', '2030-02-30', 'x'.repeat(300)];

async function shake(page, seed, clicks) {
  const next = dice(seed);
  for (let i = 0; i < clicks; i += 1) {
    const things = page.locator('button:visible:enabled, summary:visible, select:visible, input:visible:enabled, textarea:visible, [role=tab]:visible, main a[href]:visible');
    const count = await things.count();
    if (!count) { await page.goBack().catch(() => {}); continue; }
    const thing = things.nth(Math.floor(next() * count));
    const kind = await thing.evaluate((e) => (/^(INPUT|TEXTAREA)$/.test(e.tagName) && !/checkbox|radio|color|file|date|time|number/.test(e.type) ? 'text' : e.type === 'number' ? 'number' : e.tagName), null, { timeout: 800 }).catch(() => null);
    if (kind === 'text') await thing.fill(TEXTS[Math.floor(next() * TEXTS.length)], { timeout: 800 }).catch(() => {});
    else if (kind === 'number') await thing.fill(['', '0', '-5', '99999999'][Math.floor(next() * 4)], { timeout: 800 }).catch(() => {});
    else if (kind === 'SELECT') { const n = await thing.locator('option').count(); await thing.selectOption({ index: Math.floor(next() * n) }, { timeout: 800 }).catch(() => {}); }
    else if (kind) await thing.click({ timeout: 800, noWaitAfter: true }).catch(() => {});
    if (!page.url().startsWith('http://localhost')) await page.goBack().catch(() => {});
  }
  await settled(page);
}

for (const seed of [1, 2, 3, 4]) {
  for (const who of ['un organizzatore', 'un giocatore', 'chi visita']) {
    test(`${who} preme a caso, giro ${seed}`, async ({ page }) => {
      test.setTimeout(100_000);
      const found = watch(page);
      page.on('dialog', (dialog) => (seed % 2 ? dialog.accept('x') : dialog.dismiss()).catch(() => {}));
      page.on('popup', (popup) => popup.close().catch(() => {}));
      const org = await organizer('Monkey Owner', `Monkey ${unique()}`);
      const t = await tournament(org, 'Monkey Cup', { starts_on: day(0), entry_fee_cents: 0 });
      await walkIns(org, t.id, ['M One', 'M Two', 'M Three', 'M Four']);
      const user = await account('Monkey Player');
      await api('POST', `/tournaments/${t.id}/registrations`, user.token, {});
      if (seed > 2) await api('POST', `/tournaments/${t.id}/start`, org.token);
      await enter(page, { 'un organizzatore': org, 'un giocatore': user, 'chi visita': null }[who]);
      const starts = { 'un organizzatore': [`/organizer.html?t=${t.public_id}`, '/organizer.html'], 'un giocatore': ['/my-registrations.html', '/decks.html'], 'chi visita': ['/index.html', '/decklists.html'] }[who];
      await page.setViewportSize(seed % 2 ? { width: 390, height: 844 } : { width: 1280, height: 900 });
      for (const start of starts) { await page.goto(start); await settled(page); await shake(page, seed * 7919, 45); }
      expect([...found.errors, ...found.answers.filter((a) => a.startsWith('5') && !a.includes('/cards/'))]).toEqual([]);
    });
  }
}
