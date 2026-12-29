/**
 * opened.spec.js — Su ogni pagina si preme ogni tipo di pulsante, e si misura quello che si apre.
 *
 * pages.spec.js guarda le pagine appena aperte: menu, finestre e avvisi restavano fuori. Qui i
 * pulsanti li trova la pagina da sé, così uno nuovo è provato da subito. Le scritture sono bloccate.
 */
import { test, expect } from '@playwright/test';
import { enter, overflow, settled } from './checks.js';
import { NAMES, pages } from './pages.js';
import { world } from './world.js';
import { misfits, readOnly, SCREENS } from './sizes.js';

const MOST = 70;   // nessuna pagina ne ha tanti: se ci si arriva è un giro che non finisce, e la prova lo dice

/** Segna il primo comando mai premuto del suo tipo, cominciando dalla finestra aperta. Il tipo è
    fatto di classi e attributi, non del testo: di cento righe uguali se ne preme una. */
const nextButton = (page, pressed) => page.evaluate((done) => {
  document.querySelectorAll('[data-press]').forEach((e) => e.removeAttribute('data-press'));
  const kind = (e) => [e.tagName, e.id, [...e.classList].filter((c) => !/active|open|selected|on$/.test(c)).join('.'),
    ...[...e.attributes].filter((a) => a.name.startsWith('data-')).map((a) => (/^(data-(act|tab|section|box|el|view|section))$/.test(a.name) ? `${a.name}=${a.value}` : a.name)),
    e.closest('dialog[open]')?.id || '', e.id || e.attributes.length > 2 ? '' : e.textContent.trim().slice(0, 20)].join('|');
  const top = [...document.querySelectorAll('dialog[open]')].at(-1) || [...document.querySelectorAll('.inbox-panel')].find((e) => e.checkVisibility()) || document.body;
  for (const e of top.querySelectorAll('button:enabled, summary, [role=button], a[href^="#"]')) {
    if (!e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || e.closest('[inert]') || e.matches('.skip-link')) continue;
    const id = kind(e);
    if (done.includes(id)) continue;
    e.dataset.press = '';
    return { id, text: (e.getAttribute('aria-label') || e.textContent).trim().replace(/\s+/g, ' ').slice(0, 40) };
  }
  return null;
}, pressed);

// Finestre che le pagine di pages.js non aprono: chi non è ancora iscritto, chi deve la lista.
const MORE = {
  'torneo aperto, da iscriversi': () => ['empty', `/event.html?id=${world().t.open.public_id}`],
  'torneo che vuole la lista': () => ['player', `/event.html?id=${world().t.lists.public_id}`],
};
const where = (name) => (MORE[name] ? MORE[name]() : pages().find(([n]) => n === name).slice(1));

for (const name of [...NAMES, ...Object.keys(MORE)]) {
  for (const [device, width, height] of [['telefono', 390, 664], ['computer', 1280, 720]]) {
    test(`${name}: quello che si apre sta nello schermo, da ${device}`, async ({ page }) => {
      test.setTimeout(150_000);
      const [who, url] = where(name);
      const problems = new Map();
      const opened = new Set();
      const measure = async (after) => {
        const wide = await overflow(page);
        for (const problem of [...await misfits(page), ...(wide ? [wide] : [])]) if (!problems.has(problem)) problems.set(problem, after);
      };
      page.on('dialog', (dialog) => dialog.accept('Prova').catch(() => {}));
      page.on('popup', (popup) => popup.close().catch(() => {}));
      await page.addInitScript(() => { window.print = () => {}; });
      await enter(page, who);
      await readOnly(page);
      await page.setViewportSize({ width, height });
      const open = async () => { await page.goto(url); await settled(page); };
      await open();
      await measure('appena aperta');

      const here = page.url().split('#')[0];
      const pressed = [];
      for (let button = await nextButton(page, pressed); button; button = await nextButton(page, pressed)) {
        pressed.push(button.id);
        expect(pressed.length, 'troppi pulsanti diversi').toBeLessThan(MOST);
        const stuck = await page.locator('[data-press]').click({ timeout: 2500, noWaitAfter: true }).then(() => '', (err) => err.message);
        if (/intercepts pointer events|outside of the viewport/.test(stuck)) problems.set(`non si lascia premere: ${stuck.match(/<[^>]*>[^\n]*intercepts|outside of the viewport/)[0].slice(0, 120)}`, `«${button.text}»`);
        await page.waitForTimeout(250);
        await page.waitForLoadState('networkidle', { timeout: 2000 }).catch(() => {});
        const away = page.url().split('#')[0] !== here   // portava altrove, o ha chiuso la sessione
          || await measure(`dopo «${button.text}»`).then(() => false, (err) => { if (/context was destroyed/.test(err.message)) return true; throw err; });
        if (away) {
          await page.waitForLoadState('load');
          await page.evaluate(() => sessionStorage.removeItem('suite-in')).catch(() => {});
          await open();
          continue;
        }
        for (const id of await page.evaluate(() => [...document.querySelectorAll('dialog[open], details[open] > .row-menu-list, .inbox-panel:not([hidden]), [popover]:popover-open')].map((e) => e.id || e.className))) opened.add(id);
        // Provato tutto quello che c'è dentro, si chiude: sotto ci sono altri pulsanti.
        for (let tries = 0; tries < 3 && !await nextButton(page, pressed); tries += 1) await page.keyboard.press('Escape');
      }
      test.info().annotations.push({ type: 'aperti', description: `${pressed.length} pulsanti; ${[...opened].join(', ')}` });
      expect([...problems].map(([problem, after]) => `${after}: ${problem}`)).toEqual([]);
    });
  }

  test(`${name}: scritte e pulsanti stanno al loro posto, su ogni schermo e in tedesco`, async ({ page }) => {
    const [who, url] = where(name);
    await enter(page, who, { lang: 'de' });   // le parole più lunghe
    await page.goto(url);
    await settled(page);
    const problems = [];
    for (const [width, height] of SCREENS) {
      await page.setViewportSize({ width, height });
      const wide = await overflow(page);
      problems.push(...[...await misfits(page), ...(wide ? [wide] : [])].map((p) => `${width}×${height} ${p}`));
    }
    expect(problems).toEqual([]);
  });
}
