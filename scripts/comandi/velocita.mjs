// velocita.mjs — I tempi delle pagine su una rete da telefono. Lo lancia "m2f velocita".
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const root = join(import.meta.dirname, '../..');
const { chromium } = createRequire(join(root, 'frontend/package.json'))('@playwright/test');
const [base, where] = process.argv.slice(2);
const ROUNDS = 3;
const middle = (values) => values.sort((a, b) => a - b)[values.length >> 1];

const pages = { Home: '', Eventi: 'events.html', Metagame: 'decklists.html', Negozi: 'stores.html' };
const some = await fetch(`${base}/api/tournaments?status=completed&limit=1`).then((r) => r.json()).catch(() => []);
const last = (Array.isArray(some) ? some : some.items || [])[0];
if (last) pages.Torneo = `event.html?id=${last.public_id || last.id}`;

const store = join(root, 'reports/velocita.json');
const saved = existsSync(store) ? JSON.parse(readFileSync(store, 'utf8')) : {};
const before = saved[where]?.pages || {};
const now = {};
const browser = await chromium.launch();

async function measure(path) {
  // Con Do Not Track il sito non conta la visita.
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'it-IT', extraHTTPHeaders: { DNT: '1' } });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: 200_000, uploadThroughput: 100_000 });
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 3 });
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'doNotTrack', { value: '1' });
    localStorage.setItem('mull2five-privacy-notice-v1', '1');
    window.m2f = { shift: 0, filled: 0 };
    new PerformanceObserver((list) => { for (const e of list.getEntries()) window.m2f.shift += e.value; }).observe({ type: 'layout-shift', buffered: true });
    addEventListener('DOMContentLoaded', () => new MutationObserver((changes) => {
      if (changes.some((c) => c.addedNodes.length && c.target.closest?.('main'))) window.m2f.filled = performance.now();
    }).observe(document.body, { childList: true, subtree: true }));
  });
  await page.goto(`${base}/${path}`, { waitUntil: 'load' });
  await page.waitForTimeout(2300);
  const result = await page.evaluate(() => [performance.getEntriesByName('first-contentful-paint')[0]?.startTime || 0, window.m2f.filled, window.m2f.shift]);
  await context.close();
  return result;
}

console.log(`${where}, telefono con rete lenta, il valore di mezzo di ${ROUNDS} misure${saved[where] ? `; fra parentesi il ${saved[where].day}` : ''}\n`);
console.log('pagina      si vede            completa           salti (0 = ferma)');
for (const [name, path] of Object.entries(pages)) {
  const rounds = [];
  for (let i = 0; i < ROUNDS; i += 1) rounds.push(await measure(path));
  const [seen, filled, shift] = [0, 1, 2].map((i) => middle(rounds.map((r) => r[i])));
  now[name] = [seen, filled, shift];
  const cell = (value, i, show) => `${show(value)}${before[name] ? ` (${show(before[name][i])})` : ''}`.padEnd(19);
  const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;
  console.log(name.padEnd(12) + cell(seen, 0, seconds) + cell(filled, 1, seconds) + cell(shift, 2, (v) => v.toFixed(2)));
}
await browser.close();
mkdirSync(join(root, 'reports'), { recursive: true });
saved[where] = { day: new Date().toLocaleDateString('it-IT'), pages: now };
writeFileSync(store, JSON.stringify(saved, null, 1));
