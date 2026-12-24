/**
 * Le prove di tutto il sito (cartella suite/): si lanciano con ".\m2f collaudo".
 *
 * Diverse da quelle di e2e/, che stanno anche in CI: qui si apre il sito compilato, su porte e
 * database suoi, con un negozio intero già pronto (suite/world.js). Guida: docs/collaudo.md.
 */
import { defineConfig, devices } from '@playwright/test';
import os from 'node:os';
import path from 'node:path';

const WEB = 5181;
const API = 8010;
const OUT = process.env.SUITE_OUT || path.join(os.tmpdir(), 'm2f', 'collaudo');
const python = process.platform === 'win32'
  ? `wsl -e bash -c "cd .. && exec ./.venv/bin/python tests/browser_server.py ${API}"`
  : `cd .. && python tests/browser_server.py ${API}`;

export default defineConfig({
  testDir: './suite',
  testMatch: '*.spec.js',
  outputDir: path.join(OUT, 'browser'),
  globalSetup: './suite/world.js',
  fullyParallel: true,
  workers: +(process.env.SUITE_WORKERS || 4),
  // Nessun secondo tentativo: una prova che passa solo la seconda volta è una notizia.
  retries: 1,   // chi passa solo la seconda volta finisce nel report a parte
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [['line'], ['json', { outputFile: path.join(OUT, 'browser.json') }]],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://localhost:${WEB}`,
    locale: 'it-IT',
    timezoneId: 'Europe/Rome',
    screenshot: 'only-on-failure',
    contextOptions: { reducedMotion: 'reduce' },
    serviceWorkers: 'block',
  },
  webServer: [
    { command: python, url: `http://127.0.0.1:${API}/health`, reuseExistingServer: false, timeout: 90_000 },
    { command: `npx vite build --logLevel error --emptyOutDir --outDir "${path.join(OUT, 'dist')}" && node suite/serve.mjs "${path.join(OUT, 'dist')}" ${WEB} ${API}`,
      url: `http://127.0.0.1:${WEB}/index.html`, reuseExistingServer: false, timeout: 90_000 },
  ],
});
