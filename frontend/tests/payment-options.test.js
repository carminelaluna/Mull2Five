/* Le caselle Stripe e PayPal del torneo: si vedono solo dove si può pagare così. */
import { beforeEach, expect, test, vi } from 'vitest';
import { apiRequest } from '../js/session.js';

vi.mock('../js/session.js', async (original) => ({ ...(await original()), apiRequest: vi.fn() }));
vi.mock('../js/organizer-common.js', () => ({ apiFetch: async () => ({ slug: 'tana', takes_cards: false }) }));

const page = document.documentElement.dataset;

beforeEach(() => {
  vi.resetModules();
  for (const key of ['onlinePayments', 'paypal', 'cards']) delete page[key];
});

async function optionsAre(options) {
  apiRequest.mockResolvedValue(options);
  await import('../js/payment-options.js');
  await Promise.resolve();
}

test('PayPal spento si nasconde da solo, la carta resta', async () => {
  await optionsAre({ online: true, paypal: false });
  expect([page.onlinePayments, page.paypal]).toEqual(['on', 'off']);
});

test('pagamenti online spenti: non si invita a collegare Stripe', async () => {
  await optionsAre({ online: false, paypal: false });
  expect(page.onlinePayments).toBe('off');
});

test('la carta dipende dal conto Stripe del negozio', async () => {
  const { myStore } = await import('../js/organizer-store.js');
  await myStore();
  expect(page.cards).toBe('off');
});
