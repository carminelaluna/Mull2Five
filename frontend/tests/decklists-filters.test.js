/** Metagame: con due filtri in fretta vale l'ultimo, anche se la sua risposta arriva per prima. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const settle = () => new Promise((r) => { setTimeout(r, 0); });
const $ = (selector) => document.querySelector(selector);
const pick = (key, value) => {
  const input = $(`input[data-facet="${key}"][value="${value}"]`);
  input.checked = true;
  input.dispatchEvent(new Event('change'));
};
const deck = (format) => ({ decklist_id: 1, position: 1, player_name: 'Ada', archetype: 'Burn', main_count: 60, side_count: 15,
  tournament_name: `Torneo ${format}`, format, starts_on: '2026-12-01', players: 8, record: '3/0/0', points: 9 });

/** La pagina vera col suo piccolo server: le risposte di `slow` restano ferme finché non si chiama release(). */
async function openPage(slow) {
  const html = readFileSync(resolve(process.cwd(), 'decklists.html'), 'utf8');
  document.body.innerHTML = html.match(/<body[^>]*>([\s\S]*)<\/body>/)[1].replace(/<script[\s\S]*?<\/script>/g, '');
  // I filtri stanno nell'indirizzo, e quello finto di setup.js non cambia mai: qui segue pushState.
  const at = { pathname: '/decklists.html', search: '', hash: '', href: 'http://localhost/decklists.html' };
  vi.stubGlobal('location', at);
  vi.spyOn(history, 'pushState').mockImplementation((_state, _title, url) => { at.search = new URL(url, at.href).search; });
  let release;
  const held = new Promise((r) => { release = r; });
  vi.stubGlobal('fetch', vi.fn(async (address) => {
    const url = new URL(String(address), location.href);
    const format = url.searchParams.get('format');
    const answer = (body) => ({ ok: true, status: 200, json: async () => body });
    if (url.pathname.endsWith('/games')) return answer([{ code: 'mtg', formats: ['Standard', 'Modern', 'Pioneer'], limited_formats: [] }]);
    if (url.pathname.endsWith('/meta') && !format) return answer({ formats: [{ format: 'Standard' }] });
    if (format === slow) await held;
    if (url.pathname.endsWith('/meta')) {
      return answer({ total_lists: 1, stages: [], top_cards: [], archetypes: [{ archetype: `Mazzo ${format}`, lists: 1, top8: 1, wins: 1, share: 100, spark: [] }] });
    }
    if (url.pathname.endsWith('/matchups')) return answer({ matches: 0, archetypes: [], cells: [] });
    return answer({ total: 1, per_page: 25, items: [deck(format)] });
  }));
  vi.resetModules();
  await import('../js/decklists.js');
  await vi.waitFor(() => expect($('#resultsBody [data-deck]')).toBeTruthy());
  return async () => { release(); await settle(); await settle(); };
}

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe('filtri del Metagame', () => {
  it('la risposta in ritardo del primo filtro non copre il secondo', async () => {
    const release = await openPage('Modern');
    pick('format', 'Modern');
    pick('format', 'Pioneer');
    await vi.waitFor(() => expect($('#resultsBody').textContent).toContain('Torneo Pioneer'));
    await release();
    expect($('#resultsBody').textContent).toContain('Torneo Pioneer');
    expect($('#filterSummary').textContent).toContain('Pioneer');
    expect($('#metaPanel').textContent).toContain('Mazzo Pioneer');
    expect($('#resultsBody').hasAttribute('aria-busy')).toBe(false);
  });

  it('la prima risposta non dice che è finita mentre si aspetta la seconda', async () => {
    const release = await openPage('Pioneer');
    pick('format', 'Modern');
    pick('format', 'Pioneer');
    await settle();
    expect($('#resultsBody').textContent).toContain('Torneo Standard');   // restano le righe di prima
    expect($('#resultsBody').getAttribute('aria-busy')).toBe('true');
    await release();
    expect($('#resultsBody').textContent).toContain('Torneo Pioneer');
  });

  it('una lista sola è vincitrice, al singolare', async () => {
    await openPage();
    pick('top', '1');
    await vi.waitFor(() => expect($('#filterSummary').textContent).toMatch(/vincitrice|winner(?!s)/));
  });
});
