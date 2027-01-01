/**
 * organizer-desk.test.js — Al banco si iscrive una persona, o un gruppo scelto dai tag.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('../js/organizer-common.js', () => ({
  apiFetch, loadTournaments: vi.fn(), $: (selector) => document.querySelector(selector),
}));

import { openDeskDialog } from '../js/organizer-desk.js';

const TAGS = [{ id: 1, name: 'Habitué', color: '#fff', player_count: 2 }, { id: 2, name: 'Nuovi', color: '#fff', player_count: 1 }];
const person = (id, name, blocked = '') => ({ id, display_name: name, is_guest: false, tags: [TAGS[0]], blocked });
const PEOPLE = [person(7, 'Ada'), person(8, 'Bruno', 'already'), person(9, 'Carla')];
const $ = (selector) => document.querySelector(selector);
const tick = (selector) => { $(selector).click(); };
const settle = () => new Promise((resolve) => { setTimeout(resolve); });

async function open({ tags = async () => TAGS, people = async () => PEOPLE, tickets = async () => [], fee = 500 } = {}) {
  const posts = [];
  apiFetch.mockImplementation(async (path, options) => {
    if (path === '/tags') return tags();
    if (path.endsWith('/entry-options')) return tickets();
    if (!options) return people(path);
    posts.push([path, JSON.parse(options.body)]);
    return { added: 1, waitlisted: 1, skipped: 0 };
  });
  const onDone = vi.fn();
  openDeskDialog({ id: 3, entry_fee_cents: fee }, onDone);
  await settle();
  return { posts, onDone };
}

beforeEach(() => {
  apiFetch.mockReset();
  document.body.innerHTML = '<dialog id="boDialog"></dialog><div id="toast"></div>';
  const dialog = $('#boDialog');
  dialog.showModal = vi.fn();
  dialog.close = vi.fn();
});

describe('iscrivere al banco', () => {
  const DINNER = [{ id: 4, name: 'Torneo e cena', price_cents: 3000, sold_out: false },
    { id: 5, name: 'Tappetino', price_cents: 2000, sold_out: true }];

  it('coi biglietti si sceglie quale, e un esaurito no', async () => {
    const { posts } = await open({ tickets: async () => DINNER });
    expect($('#wTicketWrap').hidden).toBe(false);
    expect([...$('#wTicket').options].map((o) => [o.text.split(' — ')[1], o.disabled]))
      .toEqual([['Solo il torneo', false], ['Torneo e cena', false], ['Tappetino', true]]);
    $('#wName').value = 'Ada';
    $('#wTicket').value = '4';
    tick('#wSubmit');
    await settle();
    expect(posts[0][1]).toMatchObject({ display_name: 'Ada', entry_option_id: 4 });
  });

  it('senza biglietti il modulo è quello di sempre, e se non arrivano lo dice', async () => {
    const { posts } = await open();
    expect($('#wTicketWrap').hidden).toBe(true);
    $('#wName').value = 'Ada';
    tick('#wSubmit');
    await settle();
    expect(posts[0][1].entry_option_id).toBe(null);
    await open({ tickets: async () => { throw new Error('rete assente'); } });
    expect($('#toast').textContent).toContain('Biglietti non caricati: rete assente');
  });

  it('coi tag si spunta chi c\'è, e chi è già dentro no', async () => {
    const { posts, onDone } = await open();
    tick('[data-mode="tags"]');
    expect($('#wSubmit').disabled).toBe(true);
    tick('[data-tags] input[value="1"]');
    tick('[data-tags] input[value="2"]');
    await settle();
    expect(apiFetch.mock.lastCall[0]).toBe('/tournaments/3/desk-players?tag_ids=1&tag_ids=2');
    expect($('[data-player="8"]').disabled).toBe(true);
    expect($('.desk-people').textContent).toContain('Già iscritto');

    tick('[data-all]');
    expect($('#wSubmit').textContent).toBe('Iscrivi 2');
    tick('[data-player="7"]');
    expect($('#wSubmit').textContent).toBe('Iscrivi 1');
    expect($('[data-all]').indeterminate).toBe(true);
    tick('[data-player="7"]');
    tick('#wSubmit');
    await settle();
    // "Pagati" si sceglie: di partenza è spento.
    expect(posts).toEqual([['/tournaments/3/desk-players', { tag_ids: [1, 2], user_ids: [7, 9], mark_paid: false }]]);
    expect(onDone).toHaveBeenCalled();
  });

  it('cambiando tag resta spuntato chi c\'è ancora', async () => {
    await open({ people: async (path) => (path.endsWith('tag_ids=1&tag_ids=2') ? PEOPLE : [PEOPLE[2]]) });
    tick('[data-mode="tags"]');
    tick('[data-tags] input[value="1"]');
    tick('[data-tags] input[value="2"]');
    await settle();
    tick('[data-all]');
    tick('[data-tags] input[value="1"]');
    await settle();
    expect($('#wSubmit').textContent).toBe('Iscrivi 1');
  });

  it('se il gruppo non si carica si riprova', async () => {
    let ko = true;
    await open({ people: async () => { if (ko) throw new Error('Errore interno'); return PEOPLE; } });
    tick('[data-mode="tags"]');
    tick('[data-tags] input[value="1"]');
    await settle();
    ko = false;
    tick('[data-retry]');
    await settle();
    expect(document.querySelectorAll('[data-player]')).toHaveLength(3);
  });

  it('chi era spuntato lo resta anche dopo un guasto', async () => {
    let ko = false;
    await open({ people: async () => { if (ko) throw new Error('Errore interno'); return PEOPLE; } });
    tick('[data-mode="tags"]');
    tick('[data-tags] input[value="1"]');
    await settle();
    tick('[data-player="9"]');
    ko = true;
    tick('[data-tags] input[value="2"]');
    await settle();
    expect($('#wSubmit').disabled).toBe(true);
    tick('[data-retry]');   // un secondo guasto di fila
    await settle();
    ko = false;
    tick('[data-retry]');
    await settle();
    expect($('[data-player="9"]').checked).toBe(true);
    expect($('#wSubmit').textContent).toBe('Iscrivi 1');
  });

  it('senza tag, o senza negozio, resta il modulo di sempre', async () => {
    for (const tags of [async () => [], async () => { throw Object.assign(new Error('no'), { status: 403 }); }]) {
      const { posts } = await open({ tags });
      expect($('#wMode').hidden).toBe(true);
      $('#wName').value = 'Dino';
      tick('#wSubmit');
      await settle();
      expect(posts).toEqual([['/tournaments/3/walk-in', { email: null, display_name: 'Dino', wizards_account: '', mark_paid: true, entry_option_id: null }]]);
    }
  });
});
