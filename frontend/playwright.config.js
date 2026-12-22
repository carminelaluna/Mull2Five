import { defineConfig, devices } from '@playwright/test';

// La porta del dev server è configurabile (default 5173). Utile quando 5173
// è già occupata da un altro processo: E2E_PORT=5180 npm run e2e
const PORT = process.env.E2E_PORT || '5173';
const BASE_URL = `http://localhost:${PORT}`;

// Su Windows il venv sta dentro WSL: uvicorn va avviato lì anche se node gira su
// Windows. Su Linux (la CI di GitHub) Python e le dipendenze sono già installati,
// e il comando wsl non esiste.
const BACKEND_ENV = 'DATABASE_URL=sqlite:///./e2e_test.db SECRET_KEY=e2e-test-secret-key-32-chars-long!';
const BACKEND = process.platform === 'win32'
  ? 'wsl -e bash -c "cd .. && rm -f e2e_test.db && source .venv/bin/activate && '
    + BACKEND_ENV + ' uvicorn backend.app.main:app --host 127.0.0.1 --port 8000"'
  : 'cd .. && rm -f e2e_test.db && '
    + BACKEND_ENV + ' python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  // Una prova alla volta: il database è un file SQLite solo per tutte.
  workers: 1,
  retries: 1,
  reporter: 'html',

  use: {
    baseURL: BASE_URL,
    // Il sito sceglie la lingua da quella del browser: i test cercano i testi
    // italiani, quindi il browser dei test parla italiano anche nella CI.
    locale: 'it-IT',
    headless: true,
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },

  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],

  /* Avvia backend (API) e Vite prima dei test.
     Il backend usa un DB SQLite dedicato e ricreato a ogni run. */
  webServer: [
    {
      command: BACKEND,
      url:     'http://127.0.0.1:8000/health',
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --port ${PORT} --strictPort`,
      url:     BASE_URL,
      reuseExistingServer: true,
      timeout: 30_000,
    },
  ],
});
