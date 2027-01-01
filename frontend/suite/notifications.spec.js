/**
 * notifications.spec.js — Le notifiche della campanella e gli avvisi in fondo allo schermo.
 */
import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import { audit, enter, settled } from './checks.js';
import { misfits, SCREENS } from './sizes.js';
import { api, world } from './world.js';

/** I tipi come li elenca il server: uno nuovo è provato da subito. */
const KINDS = [...fs.readFileSync('../backend/app/services/inbox.py', 'utf8').match(/^KINDS = \(([\s\S]*?)^\)/m)[1].matchAll(/^\s*"([a-z_]+)"/gm)].map((m) => m[1]);
const DETAILS = { waitlist_in: ['', '24'], paid: ['1250.00 EUR'], reminder: ['', '20:30'], pairings: ['12'], result_to_confirm: ['12'], store_tournament: ['', '12'], cancelled: ['', 'refunded', 'requested'], not_started: ['', 'closed'] };
const LONG = 'Campionato Regionale Invernale di Magic: The Gathering, Qualificazione';
const all = KINDS.flatMap((kind) => (DETAILS[kind] || ['']).map((detail) => ({ kind, detail })))
  .map((n, i) => ({ id: i + 1, ...n, title: i % 3 ? 'Sunday Open' : LONG, context: i % 2 ? 'Black Lotus Games' : '', url: '/tickets.html', read: i % 4 === 0,
    created_at: new Date(Date.now() - i * 5 * 3_600_000).toISOString(),
    body: n.kind === 'announcement' || n.kind === 'changed' ? 'Supercalifragilistichespiralidoso'.repeat(3) : '', for_name: i % 5 ? '' : 'Alexandria Montgomery-Featherstonehaugh' }));

/** La campanella con queste notifiche; quelle vere dell'account non si toccano. */
async function bell(page, items, { unread = items.length, status = 200 } = {}) {
  await page.route(/\/api\/notifications(\/|\?|$)/, (route) => {
    const url = new URL(route.request().url());
    if (status !== 200) return route.fulfill({ status, json: { detail: 'Errore interno' } });
    if (/unread$|read$/.test(url.pathname)) return route.fulfill({ json: { unread } });
    const [from, size] = [+url.searchParams.get('offset'), +url.searchParams.get('limit')];
    return route.fulfill({ json: { items: items.slice(from, from + size), unread } });
  });
}
const ring = async (page) => {
  await page.locator('.inbox-bell').click();
  await expect(page.locator('.inbox-panel [data-list] > *').first()).toBeVisible();
};

for (const lang of ['it', 'en', 'es', 'fr', 'de']) {
  test(`ogni notifica si legge tutta, su ogni schermo: ${lang}`, async ({ page }) => {
    await enter(page, 'player', { lang });
    await bell(page, all);
    await page.goto('/circuits.html');
    await settled(page);
    const problems = [];
    for (const [width, height] of SCREENS) {
      await page.setViewportSize({ width, height });
      await ring(page);
      const panel = page.locator('.inbox-panel');
      const seen = await panel.locator('.inbox-item').count();
      if (all.length > seen) { await panel.locator('[data-more]').click(); await expect(panel.locator('.inbox-item')).toHaveCount(all.length); }
      problems.push(...(await misfits(page)).map((p) => `${width}×${height} ${p}`));
      // Ogni riga: la frase e l'ora non si toccano, niente esce dal riquadro, e la si può portare in vista.
      problems.push(...await panel.evaluate((box, at) => [...box.querySelectorAll('.inbox-item')].flatMap((row) => {
        row.scrollIntoView({ block: 'center', behavior: 'instant' });
        const [p, r, words, time] = [box, row, row.querySelector('strong'), row.querySelector('time')].map((e) => e.getBoundingClientRect());
        const what = `${at} «${row.querySelector('strong').textContent}»`;
        return [
          !words.width && `${what}: senza frase`,
          (r.bottom < p.top || r.top > p.bottom || r.top > innerHeight) && `${what}: non si raggiunge`,
          words.right > time.left + 1 && `${what}: la frase finisce sull'ora`,
          [...row.querySelectorAll('*')].some((e) => e.getBoundingClientRect().right > p.right + 1 || e.scrollWidth > e.clientWidth + 1 && e.clientWidth && getComputedStyle(e).display !== 'inline') && `${what}: esce di lato`,
        ].filter(Boolean);
      }), `${width}×${height}`));
      await page.keyboard.press('Escape');
      await expect(panel).toBeHidden();
    }
    expect(problems).toEqual([]);
  });
}

test('la campanella piena, vuota e in errore si legge', async ({ page }) => {
  for (const [items, options] of [[all, {}], [[], {}], [all, { status: 500 }]]) {
    await page.unrouteAll();
    await enter(page, 'player');
    await bell(page, items, options);
    for (const [width, height] of [[390, 664], [1280, 720]]) {
      await page.setViewportSize({ width, height });
      await page.goto('/circuits.html');
      await settled(page);
      await ring(page);
      expect([...await misfits(page), ...await audit(page)], `${items.length} notifiche, ${options.status || 200}, a ${width}`).toEqual([]);
    }
  }
});

test('il numero sulla campanella sta sopra di lei, anche a tre cifre', async ({ page }) => {
  await enter(page, 'player');
  for (const unread of [1, 12, 250]) {
    await page.unrouteAll();
    await bell(page, all, { unread });
    for (const [width, height] of SCREENS) {
      await page.setViewportSize({ width, height });
      await page.goto('/circuits.html');
      const count = page.locator('.inbox-count');
      await expect(count).toHaveText(unread > 99 ? '99+' : String(unread));
      const [c, b] = [await count.boundingBox(), await page.locator('.inbox-bell').boundingBox()];
      const at = `${unread} a ${width}×${height}`;
      expect(c.x >= 0 && c.x + c.width <= width && c.y >= 0, at).toBe(true);
      expect(c.x < b.x + b.width && c.x + c.width > b.x && c.y < b.y + b.height && c.y + c.height > b.y, at).toBe(true);
      expect(await count.evaluate((e) => e.scrollWidth - e.clientWidth), at).toBeLessThanOrEqual(1);
    }
  }
});

test('ogni notifica vera porta a una pagina che esiste', async ({ page }) => {
  for (const who of ['player', 'org']) {
    const { items } = await api('GET', '/notifications?limit=50&offset=0', world()[who].token);
    expect(items.length, who).toBeGreaterThan(0);
    await enter(page, who);
    for (const url of [...new Set(items.map((n) => n.url).filter(Boolean))]) {
      const answer = await page.goto(url);
      await settled(page);
      expect(answer.status(), url).toBe(200);
      await expect(page.locator('main'), url).not.toContainText(/non esiste|non trovat/i);
    }
  }
});

test('un avviso si legge tutto e non copre il menu, anche lungo e sopra una finestra', async ({ page }) => {
  await enter(page, 'player');
  await page.goto('/tickets.html');
  await settled(page);
  const problems = [];
  for (const [width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    for (const text of ['Salvato ✓', `Errore: ${LONG} non si può modificare perché qualcun altro lo ha appena chiuso. Ricarica la pagina.`]) {
      for (const over of [false, true]) {
        const found = await page.evaluate(async ([message, dialog]) => {
          const toast = document.querySelector('#toast');
          const box = document.createElement('dialog');
          if (dialog) { document.body.append(box); box.innerHTML = '<p>Finestra</p>'; box.showModal(); }
          // La stessa strada di catalog.js: popover, così sta sopra anche a una finestra.
          toast.popover = 'manual';
          if (toast.matches(':popover-open')) toast.hidePopover();
          toast.showPopover(); toast.textContent = message; toast.classList.add('show');
          await new Promise((done) => { setTimeout(done, 350); });
          const t = toast.getBoundingClientRect();
          const bar = document.querySelector('.bottom-bar');
          const b = bar?.checkVisibility() ? bar.getBoundingClientRect() : null;
          const bad = [
            (t.left < 0 || t.right > innerWidth || t.top < 0 || t.bottom > innerHeight) && 'esce dallo schermo',
            (toast.scrollWidth > toast.clientWidth + 1 || toast.scrollHeight > toast.clientHeight + 1) && 'tagliato',
            b && t.bottom > b.top + 1 && t.top < b.bottom && 'copre la barra in basso',
          ].filter(Boolean);
          toast.classList.remove('show'); toast.hidePopover(); box.remove();
          return bad;
        }, [text, over]);
        problems.push(...found.map((p) => `${width}×${height} «${text.slice(0, 20)}»${over ? ' sopra una finestra' : ''}: ${p}`));
      }
    }
  }
  expect(problems).toEqual([]);
});
