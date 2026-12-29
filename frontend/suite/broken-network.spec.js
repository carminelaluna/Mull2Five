/**
 * broken-network.spec.js — La rete cade, o il server risponde male. La pagina lo dice e non
 * racconta una bugia ("Nessun torneo"), e quando la rete torna si riparte da lì.
 */
import { test, expect } from '@playwright/test';
import { enter, settled, watch } from './checks.js';
import { LEGAL, NAMES, pages } from './pages.js';

// Queste non chiedono niente al server, o chiedono solo quando si preme.
const STILL = [...LEGAL, '404', 'manutenzione', 'iPhone', 'tester', 'accesso', 'registrazione', 'password dimenticata', 'password nuova', 'conferma email',
  'back-office, un giocatore', 'pagamento di prova',
  // Senza rete mostrano quello che sanno, e non dicono niente di falso.
  'account', 'grazie'];
const SAYS = /non si è caricat|connession|riprov|rete|non è disponibile|impossibile|non riesc|errore|non raggiungibile/i;

// Il timer riempie lo schermo e non ha un <main>.
const text_ = async (page) => page.locator((await page.locator('main').count()) ? 'main' : 'body').innerText();

for (const [how, act] of [
  ['la rete cade', (route) => route.abort('failed')],
  ['il server si rompe', (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"Errore interno"}' })],
  ['arriva una pagina invece dei dati', (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<html>Entra nel Wi-Fi</html>' })],
]) {
  for (const name of NAMES.filter((n) => !STILL.includes(n))) {
    test(`${name}: ${how}`, async ({ page }) => {
      const [, who, url] = pages().find(([n]) => n === name);
      const found = watch(page, { quiet: ['/api/'] });
      await enter(page, who);
      await page.route('**/api/**', act);
      await page.goto(url);
      await settled(page);
      await page.waitForTimeout(800);
      const text = await page.locator('body').innerText();
      const problems = [...found.errors];
      const technical = text.match(/.{0,40}(undefined|\[object|valid JSON|Unexpected token|Failed to fetch|DOCTYPE).{0,60}/)?.[0];
      if (technical) problems.push(`mostra un errore tecnico: «${technical}»`);
      else if (!SAYS.test(text)) problems.push(`non dice che qualcosa non va: «${(await text_(page)).replace(/\s+/g, ' ').slice(0, 160)}»`);
      if (/Caricamento/.test(await text_(page))) problems.push('resta scritto "Caricamento…"');
      expect(problems).toEqual([]);

      // La rete torna: ogni "Riprova" rimette a posto il suo riquadro.
      const retry = page.locator('[data-retry]');
      await page.unroute('**/api/**');
      for (let left = await retry.count(); left > 0; left = await retry.count()) {
        await retry.first().click();
        await expect.poll(() => retry.count()).toBeLessThan(left);
      }
    });
  }
}
