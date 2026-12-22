import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'jsdom',
    globals: true,
    // Il primo test di un file ne carica tutti i moduli: col PC carico i 5 secondi di serie non bastano.
    testTimeout: 20000,
    setupFiles: ['./tests/setup.js'],
    include:  ['tests/**/*.test.js'],   // solo unit tests, esclude e2e/
    exclude:  ['e2e/**', 'node_modules/**'],
    coverage: {
      provider: 'v8',
      include: ['js/**/*.js'],
    },
  },
});
