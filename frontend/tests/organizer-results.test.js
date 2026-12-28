/**
 * organizer-results.test.js — Dentro un torneo i mazzi si vedono da soli.
 *
 * Il meta stava solo dietro un pulsante nella tabella degli incassi, in fondo
 * alla scheda: chi apriva un torneo concluso credeva che mancasse.
 */
import { beforeEach, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
const event = vi.hoisted(() => ({ id: 5, name: 'Serata', status: 'completed', event_type: 'local', can_manage: true }));
vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));
vi.mock('../js/organizer-common.js', async (original) => ({
  ...await original(), apiFetch, activeId: () => 5, activeT: () => event, fetchAllRegs: async () => [],
}));

const META = [{ archetype: 'Dimir Reanimator', players: 2, wins: 3, losses: 1, draws: 0, win_rate: 75 }];
const answers = (meta) => async (path) => {
  if (path === '/tournaments/5/meta-stats') return meta();
  if (path === '/tournaments/5/standings') {
    return [{ registration_id: 1, position: 1, name: 'Anna', points: 9, record: '3/0/0' }];
  }
  return [];
};
const box = () => document.querySelector('#eventMeta');

async function openResults() {
  const { setScreen, tabScreen } = await import('../js/organizer-common.js');
  setScreen(tabScreen(5, 'risultati'));
  const { renderRisultati } = await import('../js/organizer-results.js');
  await renderRisultati();
}

beforeEach(() => {
  vi.resetModules();
  apiFetch.mockReset();
  event.can_manage = true;
  document.body.innerHTML = '<div id="panel"></div>';
});

it('il meta del torneo aperto sta sotto la classifica, senza premere niente', async () => {
  apiFetch.mockImplementation(answers(() => META));
  await openResults();
  await vi.waitFor(() => expect(box()?.textContent).toContain('Dimir Reanimator'));
  const order = [...document.querySelectorAll('#panel h3')].map((h) => h.textContent);
  expect(order).toEqual(['Classifica', 'Statistiche meta', 'Report incassi']);
});

it('se il meta non arriva lo dice e si riprova, e la classifica resta', async () => {
  apiFetch.mockImplementation(answers(() => { throw Object.assign(new Error('Errore interno'), { status: 500 }); }));
  await openResults();
  await vi.waitFor(() => expect(box()?.querySelector('[data-retry]')).toBeTruthy());
  expect(document.querySelector('#panel').textContent).toContain('Anna');
  apiFetch.mockImplementation(answers(() => META));
  box().querySelector('[data-retry]').click();
  await vi.waitFor(() => expect(box().textContent).toContain('Dimir Reanimator'));
});

it('chi non gestisce il torneo non lo chiede: il server glielo negherebbe', async () => {
  event.can_manage = false;
  apiFetch.mockImplementation(answers(() => META));
  await openResults();
  expect(document.querySelector('#panel').textContent).toContain('Anna');
  expect(apiFetch.mock.calls.map(([path]) => path)).not.toContain('/tournaments/5/meta-stats');
});

it('dal pulsante Meta si legge di quale torneo sono i mazzi', async () => {
  apiFetch.mockImplementation(async (path) => (path === '/tournaments/reports/mine'
    ? [{ tournament_id: 8, tournament_name: 'Lega <b>8</b>', registrations: 2, paid_count: 0, revenue_cents: 0, currency: 'EUR' }]
    : path === '/tournaments/8/meta-stats' ? META : []));
  await openResults();
  Element.prototype.scrollIntoView = vi.fn();
  document.querySelector('[data-meta]').click();
  await vi.waitFor(() => expect(document.querySelector('#metaBox h3')?.textContent).toBe('Statistiche meta · Lega <b>8</b>'));
  await vi.waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled());
});
