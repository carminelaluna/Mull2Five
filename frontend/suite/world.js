/**
 * world.js — Un negozio intero, fatto una volta sola prima delle prove.
 *
 * Tornei in ogni stato (bozza, aperto, pieno, in corso, concluso, con tabellone, a squadre),
 * un circuito, una manifestazione, tag, segnalazioni, liste. I nomi sono in inglese apposta:
 * nella prova delle lingue l'italiano che resta sullo schermo è del sito, non dei dati.
 * Le prove che scrivono si fanno il loro torneo (`tournament`), questo si guarda e basta.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const FILE = path.join(os.tmpdir(), 'm2f-collaudo-world.json');
const API = 'http://127.0.0.1:8010/api';
export const PASSWORD = 'password123';
export const DECK = '4 Lightning Bolt\n4 Lava Spike\n4 Rift Bolt\n48 Mountain';
export const day = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);
export const unique = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`;
export const world = () => JSON.parse(fs.readFileSync(FILE, 'utf8'));

export async function api(method, url, token, data) {
  const answer = await fetch(API + url, {
    method, body: data === undefined ? undefined : JSON.stringify(data),
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
  });
  const text = await answer.text();
  if (!answer.ok) throw new Error(`${method} ${url} → ${answer.status} ${text.slice(0, 300)}`);
  return text ? JSON.parse(text) : null;
}

export async function account(name, role = 'player') {
  const email = `${name.toLowerCase().replace(/\W+/g, '-')}-${unique()}@example.com`;
  const { access_token: token } = await api('POST', '/auth/register', null, {
    email, display_name: name, password: PASSWORD, role, age_confirmed: true, terms_accepted: true,
  });
  // Come una persona vera: apre l'email e conferma l'indirizzo.
  await api('POST', '/auth/confirm-email', null, { token: await linkToken(email, 'confirm-email') });
  return { name, email, token };
}

/** Il codice nel link dell'ultima email arrivata a `to` che porta a quella pagina. */
export async function linkToken(to, page) {
  const mails = await api('GET', `/suite/mail?to=${encodeURIComponent(to)}`);
  const links = mails.map((mail) => mail.text.match(new RegExp(`${page}\\.html\\?token=([^\\s&]+)`))?.[1]).filter(Boolean);
  if (!links.length) throw new Error(`nessuna email con ${page} a ${to}: ${JSON.stringify(mails).slice(0, 300)}`);
  return decodeURIComponent(links.at(-1));
}

export async function organizer(name, store) {
  const user = await account(name, 'organizer');
  const { slug } = await api('POST', '/organizations/mine', user.token, { name: store, city: 'Milano' });
  return { ...user, slug };
}

export const tournament = (owner, name, fields = {}) => api('POST', '/tournaments', owner.token, {
  name, format: 'Modern', starts_on: day(3), start_time: '20:00', capacity: 16, entry_fee_cents: 500, currency: 'EUR',
  status: 'published', pay_at_event: true, decklist_required: false, pairings_public: true, standings_public: true,
  decklists_public: true, city: 'Milano', ...fields,
});

export async function walkIns(owner, id, names, deck) {
  for (const [i, name] of names.entries()) {
    const reg = await api('POST', `/tournaments/${id}/walk-in`, owner.token, { display_name: name, email: `${unique()}@example.com`, mark_paid: true });
    const rid = reg.id || reg.registration.id;
    if (deck) await api('POST', `/tournaments/${id}/registrations/${rid}/decklist`, owner.token, { raw_text: DECK, archetype: ['Burn', 'Tron', 'Jund'][i % 3] });
  }
}

export async function playRound(owner, id, round) {
  for (const p of round.pairings) {
    if (p.player_b_registration_id) await api('PATCH', `/tournaments/${id}/pairings/${p.id}/result`, owner.token, { match_wins_a: 2, match_wins_b: p.table_number % 2 });
  }
}

/** Tutti i turni fino in fondo, poi si chiude. */
async function playAll(owner, id, rounds) {
  let round = await api('POST', `/tournaments/${id}/start`, owner.token);
  for (let n = 1; ; n += 1) {
    await playRound(owner, id, round);
    if (n === rounds) break;
    round = await api('POST', `/tournaments/${id}/rounds`, owner.token);
  }
  await api('POST', `/tournaments/${id}/close`, owner.token);
}

const NAMES = ['Alexandria Montgomery-Featherstonehaugh', 'Ben Fox', 'Cleo Hart', 'Dan Wu', 'Eve Stone', 'Finn Marsh', 'Gus Holt', 'Hana Reed'];

const evil = (what) => `${what}"'><img src=x onerror="window.__hacked='${what}'"><b class=evil>`;
/** Un negozio in cui ogni testo libero prova a eseguire uno script. */
async function hostileShop() {
  const org = await organizer(evil('orga'), evil('shop'));
  const player = await account(evil('player'));
  const fields = { description: evil('descr'), venue: evil('venue'), refund_policy: evil('refund'), entry_fee_cents: 0 };
  const running = await tournament(org, evil('running'), { ...fields, starts_on: new Date().toISOString().slice(0, 10) });
  const open = await tournament(org, evil('open'), fields);
  for (const t of [running, open]) {
    const reg = await api('POST', `/tournaments/${t.id}/registrations`, player.token, {});
    await api('POST', `/tournaments/${t.id}/registrations/${reg.id}/decklist`, org.token, { raw_text: DECK, archetype: evil('arch') });
    await api('POST', `/tournaments/${t.id}/walk-in`, org.token, { display_name: evil('guest'), mark_paid: true });
    await api('POST', `/tournaments/${t.id}/announcements`, org.token, { title: evil('ann'), body: evil('body'), send_email: false });
  }
  const round = await api('POST', `/tournaments/${running.id}/start`, org.token);
  await api('POST', `/tournaments/${running.id}/penalties`, org.token, { registration_id: round.pairings[0].player_a_registration_id, kind: 'warning', note: evil('note') });
  const closed = await tournament(org, evil('closed'), { ...fields, starts_on: new Date().toISOString().slice(0, 10) });
  const reg = await api('POST', `/tournaments/${closed.id}/registrations`, player.token, {});
  await api('POST', `/tournaments/${closed.id}/registrations/${reg.id}/decklist`, org.token, { raw_text: `${DECK}\n1 ${evil('card')}`, archetype: evil('arch') });
  await api('POST', `/tournaments/${closed.id}/walk-in`, org.token, { display_name: evil('guest'), mark_paid: true });
  await playRound(org, closed.id, await api('POST', `/tournaments/${closed.id}/start`, org.token));
  await api('POST', `/tournaments/${closed.id}/close`, org.token);
  const series = await api('POST', '/seasons', org.token, { name: evil('series'), description: evil('sdescr') });
  await api('POST', `/seasons/${series.id}/tournaments`, org.token, { tournament_ids: [closed.id, open.id] });
  const event = await api('POST', '/events', org.token, { name: evil('event'), description: evil('edescr'), venue: evil('evenue'), starts_on: new Date().toISOString().slice(0, 10) });
  await api('POST', `/events/${event.id}/tournaments/${open.id}`, org.token);
  const me = await api('GET', '/auth/me', player.token);
  const tag = await api('POST', '/tags', org.token, { name: evil('tag').slice(0, 60), description: evil('tdescr') });
  await api('POST', `/tags/${tag.id}/players`, org.token, { user_ids: [me.id] });
  await api('POST', `/organizations/${org.slug}/suspensions`, org.token, { user_id: me.id, reason: evil('reason') });
  await api('POST', `/organizations/${org.slug}/locations`, org.token, { name: evil('place'), address: evil('address'), notes: evil('notes') });
  await api('PATCH', `/organizations/${org.slug}`, org.token, { description: evil('about'), address: evil('street') });
  await api('POST', '/decks', player.token, { name: evil('deck'), raw_text: `${DECK}\n1 ${evil('card')}`, archetype: evil('arch') });
  await api('POST', '/tickets', player.token, { scope: 'organizer', tournament_id: running.id, subject: evil('subject'), body: evil('ticket') });
  return { org, player, running, open, closed, series, event, pid: me.public_id };
}

export default async function build() {
  const [org, player, rival, judge, empty, admin] = await Promise.all([
    organizer('Olive Owner', 'Black Lotus Games'), account('Paul Player'), account('Rita Rival'), account('Judy Judge'),
    organizer('Nora New', 'Brand New Shop'), account('Ada Admin'),
  ]);
  await api('POST', `/suite/admin?email=${encodeURIComponent(admin.email)}`);
  admin.token = (await api('POST', '/auth/login', null, { email: admin.email, password: PASSWORD })).access_token;

  const make = (name, fields) => tournament(org, name, fields);
  const join = async (who, t, paid = true) => {
    const reg = await api('POST', `/tournaments/${t.id}/registrations`, who.token, {});
    if (paid) await api('POST', `/tournaments/${t.id}/registrations/${reg.id}/mark-paid`, org.token);
    return reg;
  };
  const t = {};
  t.closed = await make('Friday Night Modern', { starts_on: day(0) });
  await join(player, t.closed); await join(rival, t.closed);
  await walkIns(org, t.closed.id, NAMES.slice(0, 6), true);
  await playAll(org, t.closed.id, 3);

  t.cut = await make('Spring Championship', { starts_on: day(0), structure: 'swiss_topcut', top_cut_size: 4, swiss_rounds: 2 });
  await join(player, t.cut);
  await walkIns(org, t.cut.id, NAMES.slice(0, 7), true);
  await playAll(org, t.cut.id, 4);

  t.running = await make('Saturday Showdown', { starts_on: day(0) });
  await join(player, t.running); await join(rival, t.running);
  await walkIns(org, t.running.id, NAMES.slice(0, 5));
  const round = await api('POST', `/tournaments/${t.running.id}/start`, org.token);
  await api('POST', `/tournaments/${t.running.id}/penalties`, org.token, { registration_id: round.pairings[0].player_a_registration_id, kind: 'warning', note: 'Slow play' });

  t.open = await make('Sunday Open', { capacity: 32, description: 'Bring a printed list.' });
  await join(player, t.open, false);
  await walkIns(org, t.open.id, NAMES.slice(0, 3));
  await api('POST', `/tournaments/${t.open.id}/discount-codes`, org.token, { code: 'SPRING', percent_off: 20 });
  await api('POST', `/tournaments/${t.open.id}/announcements`, org.token, { title: 'Doors open at seven', body: 'See you there.', send_email: false });
  await api('POST', `/tournaments/${t.open.id}/staff`, org.token, { email: judge.email, role: 'judge' });

  t.full = await make('Tiny Pod', { capacity: 2 });
  await walkIns(org, t.full.id, NAMES.slice(1, 3));
  await join(rival, t.full, false);
  t.draft = await make('Secret Plans', { status: 'draft' });
  t.lists = await make('Deck Check Cup', { decklist_required: true, entry_fee_cents: 0 });
  await join(player, t.lists, false);
  t.free = await make('Learn to Play', { entry_fee_cents: 0, starts_on: day(1) });
  t.teams = await make('Two Headed Teams', { team_size: 2, entry_fee_cents: 0 });
  await api('POST', `/tournaments/${t.teams.id}/teams`, org.token, { name: 'Night Owls' });

  const series = await api('POST', '/seasons', org.token, { name: 'Winter League', description: 'Four stops.' });
  await api('POST', `/seasons/${series.id}/tournaments`, org.token, { tournament_ids: [t.closed.id, t.cut.id, t.open.id] });
  const event = await api('POST', '/events', org.token, { name: 'Grand Weekend', starts_on: day(3), ends_on: day(4), city: 'Milano' });
  await api('POST', `/events/${event.id}/tournaments/${t.open.id}`, org.token);
  const tag = await api('POST', '/tags', org.token, { name: 'Regulars', color: '#c6ff3d' });
  const me = await api('GET', '/auth/me', player.token);
  await api('POST', `/tags/${tag.id}/players`, org.token, { user_ids: [me.id] });
  await api('POST', `/organizations/${org.slug}/suspensions`, org.token, { email: rival.email, reason: 'Repeated no-shows' });
  await api('POST', `/organizations/${org.slug}/locations`, org.token, { name: 'Main Hall', city: 'Milano', address: '1 Long Boulevard' });
  const deck = await api('POST', '/decks', player.token, { name: 'My Burn', format: 'Modern', archetype: 'Burn', raw_text: DECK });
  const ticket = await api('POST', '/tickets', player.token, { scope: 'organizer', tournament_id: t.running.id, subject: 'Lost playmat', body: 'Blue, near table four.' });

  fs.writeFileSync(FILE, JSON.stringify({ hostile: await hostileShop(), org, player, rival, judge, empty, admin, t, series, event, deck, ticket, playerId: me.public_id }));
}
