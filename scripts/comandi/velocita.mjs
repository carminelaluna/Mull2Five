// velocita.mjs — I tempi delle pagine su una rete da telefono. Lo lancia "m2f velocita".
//
// Ogni settimana lo lancia anche GitHub (.github/workflows/velocita.yml), con VELOCITA_STORIA:
// allora le misure si accumulano in quel file, e una pagina molto più lenta va su Telegram.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

import { message, sendTelegram, slower } from './velocita-avviso.mjs';

const root = join(import.meta.dirname, '../..');
const { chromium } = createRequire(join(root, 'frontend/package.json'))('@playwright/test');
const [base, where] = process.argv.slice(2);
const ROUNDS = 3;
const middle = (values) => values.sort((a, b) => a - b)[values.length >> 1];
const historyFile = process.env.VELOCITA_STORIA;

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

async function measureMore(path) {
  const rounds = [];
  for (let i = 0; i < ROUNDS; i += 1) rounds.push(await measure(path));
  return [0, 1, 2].map((i) => middle(rounds.map((r) => r[i])));
}

console.log(`${where}, telefono con rete lenta, il valore di mezzo di ${ROUNDS} misure${saved[where] ? `; fra parentesi il ${saved[where].day}` : ''}\n`);
console.log('pagina      si vede            completa           salti (0 = ferma)');
for (const [name, path] of Object.entries(pages)) {
  const [seen, filled, shift] = now[name] = await measureMore(path);
  const cell = (value, i, show) => `${show(value)}${before[name] ? ` (${show(before[name][i])})` : ''}`.padEnd(19);
  const seconds = (ms) => `${(ms / 1000).toFixed(1)} s`;
  console.log(name.padEnd(12) + cell(seen, 0, seconds) + cell(filled, 1, seconds) + cell(shift, 2, (v) => v.toFixed(2)));
}
if (historyFile) await weekly();
await browser.close();
if (!historyFile) {
  mkdirSync(join(root, 'reports'), { recursive: true });
  saved[where] = { day: new Date().toLocaleDateString('it-IT'), pages: now };
  writeFileSync(store, JSON.stringify(saved, null, 1));
}

async function weekly() {
  const history = existsSync(historyFile) ? JSON.parse(readFileSync(historyFile, 'utf8')) : [];
  // Una pagina lenta si rimisura prima di dirlo: può essere stato un momento storto. Vale la migliore.
  for (const { name } of slower(now, history)) {
    const again = await measureMore(pages[name]);
    console.log(`${name}, rimisurata: completa in ${(again[1] / 1000).toFixed(1)} s, salti ${again[2].toFixed(2)}`);
    now[name] = now[name].map((value, i) => Math.min(value, again[i]));
  }
  const found = slower(now, history);
  const { commit = '' } = await fetch(`${base}/health`).then((r) => r.json()).catch(() => ({}));
  const text = message(found, { trial: process.env.VELOCITA_PROVA === 'true', commit });
  writeFileSync(historyFile, JSON.stringify([...history, { day: new Date().toISOString().slice(0, 10), commit, pages: now }].slice(-26), null, 1));
  console.log(`\nSettimane già misurate: ${history.length}. ${text || 'Niente da segnalare.'}`);
  const token = (process.env.TELEGRAM_BOT_TOKEN || '').trim();
  const chat = (process.env.TELEGRAM_CHAT_ID || '').trim();
  if (!text) return;
  if (token && chat) await sendTelegram(text, { token, chat });
  else console.log('::warning::Mancano TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID: niente avviso.');
}
