/**
 * organizer-failure.test.js — I riquadri del back-office quando il server non risponde.
 */
import { beforeEach, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('../js/organizer-common.js', async (original) => ({ ...await original(), apiFetch, session: { role: 'admin' } }));
vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'admin' }) }));

const $ = (selector) => document.querySelector(selector);
const failure = (status = 500) => Object.assign(new Error('Errore interno'), { status });

beforeEach(() => { vi.resetModules(); apiFetch.mockReset(); document.body.innerHTML = '<div id="panel"></div>'; });

it('i riquadri dell\'admin si riprovano uno per uno', async () => {
  apiFetch.mockRejectedValue(failure());
  const { adminPanels, bindAdminPanels } = await import('../js/organizer-admin.js');
  $('#panel').innerHTML = adminPanels();
  bindAdminPanels();
  const boxes = ['#locatorState', '#anBody', '#oaList'];
  await vi.waitFor(() => boxes.forEach((box) => expect($(`${box} [data-retry]`)).not.toBe(null)));
  apiFetch.mockImplementation(async (path) => {
    if (path.includes('analytics')) return { days: [], pages: [], referrers: [], devices: [], total_visitors: 0, total_entries: 0, total_views: 0 };
    return path.includes('locator') ? { enabled: false } : [];
  });
  for (const box of boxes) $(`${box} [data-retry]`).click();
  await vi.waitFor(() => boxes.forEach((box) => expect($(box).textContent).not.toContain('Errore interno')));
});
