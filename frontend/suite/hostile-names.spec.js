/**
 * hostile-names.spec.js — Un nome può contenere qualunque cosa: resta un nome, non diventa codice.
 * Il negozio in cui ogni testo libero prova a eseguire uno script, aperto da tutte le parti.
 */
import { test, expect } from '@playwright/test';
import { enter, settled } from './checks.js';
import { world } from './world.js';

const id = (t) => t.public_id;
const VISITS = {
  'chi visita': (s) => [null, ['/index.html', '/events.html', `/event.html?id=${id(s.open)}`, `/event.html?id=${id(s.running)}`, `/event.html?id=${id(s.closed)}`,
    '/stores.html', `/store.html?s=${s.org.slug}`, `/api/organizations/${s.org.slug}/widget.html`, '/circuits.html', `/series.html?c=${s.series.slug}`, `/event-page.html?e=${s.event.slug}`,
    '/decklists.html', `/coverage.html?t=${id(s.closed)}`, `/player.html?p=${s.pid}`, `/display.html?t=${id(s.running)}`, `/timer.html?t=${id(s.running)}`, `/qr.html?t=${id(s.open)}`]],
  'il giocatore': (s) => [s.player, ['/index.html', '/my-registrations.html', '/decks.html', '/history.html', '/tickets.html', '/account.html', `/event.html?id=${id(s.open)}`, `/grazie.html?t=${id(s.open)}`]],
  "l'organizzatore": (s) => [s.org, ['/organizer.html', '/organizer.html?sezione=manifestazioni', '/organizer.html?sezione=circuiti', '/organizer.html?sezione=community',
    '/organizer.html?sezione=negozio', `/organizer.html?t=${id(s.open)}`, `/organizer.html?t=${id(s.running)}`, `/control.html?t=${id(s.running)}`, '/tickets.html']],
};

for (const [who, plan] of Object.entries(VISITS)) {
  test(`${who} apre tutto e non parte nessuno script`, async ({ page }) => {
    test.setTimeout(120_000);
    const [user, urls] = plan(world().hostile);
    await enter(page, user);
    const wrong = [];
    for (const url of urls) {
      await page.goto(url);
      await settled(page);
      // Le schede del torneo si aprono una per una.
      const tabs = await page.locator('#boEventTabs [data-tab]').count();
      for (let i = 0; i < Math.max(tabs, 1); i += 1) {
        if (tabs) { await page.locator('#boEventTabs [data-tab]').nth(i).click(); await settled(page); }
        const hit = await page.evaluate(() => window.__hacked || (document.querySelector('b.evil,img[src="x"]') && 'un pezzo di HTML è entrato nella pagina'));
        if (hit) wrong.push(`${url} scheda ${i}: ${hit}`);
      }
    }
    expect(wrong).toEqual([]);
  });
}
