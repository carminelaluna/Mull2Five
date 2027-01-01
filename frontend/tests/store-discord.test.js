/**
 * store-discord.test.js — Il pannello del canale Discord dice come stanno le cose.
 */
import { expect, it, vi } from 'vitest';

vi.mock('../js/session.js', async (original) => ({ ...await original(), requireSession: () => ({ role: 'organizer' }) }));

const { discordPanel } = await import('../js/organizer-store.js');
const draw = (discord, my_role = 'owner') => { document.body.innerHTML = discordPanel({ slug: 'bottega', my_role, discord }); };
const has = (selector) => document.querySelector(selector) !== null;

it('collegato si può solo scollegare; da collegare o sparito chiede un indirizzo', () => {
  draw('on');
  expect([has('#discordDisconnect'), has('#discordForm'), has('[role=alert]')]).toEqual([true, false, false]);
  draw('none');
  expect([has('#discordDisconnect'), has('#discordForm'), has('[role=alert]')]).toEqual([false, true, false]);
  draw('gone');
  expect([has('#discordDisconnect'), has('#discordForm'), has('[role=alert]')]).toEqual([false, true, true]);
});

it('a chi non è titolare non si mostra', () => {
  draw('on', 'staff');
  expect(document.body.innerHTML).toBe('');
});
