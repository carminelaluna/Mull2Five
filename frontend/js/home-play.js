/**
 * home-play.js — La carta "Gioca": "Voglio giocare a Modern questa settimana a Pescara".
 *
 * I tornei dei prossimi tre mesi si chiedono una volta, e le tre parole della
 * frase li filtrano qui: cambiandone una la risposta è immediata. Solo "vicino a
 * me" torna dal server, perché le distanze le calcola lui.
 */
import {
  FORMATS, apiGet, askPosition, esc, eventTile, forgetPosition, publicGet, savedPosition,
} from './catalog.js';
import { matching, firstWindow, latest, sentence, whenText, word, writeSentence } from './home-text.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { tournamentRef } from './tournament-link.js';

const SHOWN = 5;        // una mano: cinque carte
const MIN_ROWS = 3;     // sotto, si propongono altri formati e gli ultimi tornei giocati
const MAX_CITIES = 12;

let tournaments = [];
let played = [];
let joined = new Set();
const choice = { format: '', days: 30, place: '' };

const $ = (s) => document.querySelector(s);

/* La ricerca per distanza lascia fuori i tornei senza un posto sulla mappa (e
   quelli online): l'elenco intero si chiede sempre, le distanze si aggiungono. */
async function fetchTournaments() {
  const at = savedPosition();
  const query = 'status=published&days=90';
  const [all, near] = await Promise.all([
    publicGet(`/tournaments?${query}`),
    at ? apiGet(`/tournaments?${query}&near_lat=${at.lat}&near_lng=${at.lng}`).catch(() => []) : [],
  ]);
  const far = new Map(near.map((t) => [t.id, t.distance_km]));
  tournaments = all.map((t) => ({ ...t, distance_km: far.get(t.id) ?? null }));
  // Con il calendario quasi vuoto la carta si riempie con gli ultimi giocati.
  played = tournaments.length < MIN_ROWS
    ? latest(await apiGet('/tournaments?status=completed').catch(() => []), MIN_ROWS) : [];
}

/** Le città in cui si gioca, le più usate per prime. */
function cities() {
  const count = new Map();
  for (const t of tournaments) {
    const city = (t.city || '').trim();
    if (city && !t.is_online) count.set(city, (count.get(city) || 0) + 1);
  }
  return [...count].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, MAX_CITIES).map(([city]) => city);
}

function drawSentence() {
  const formats = [...new Set([...FORMATS, ...tournaments.map((t) => t.format).filter(Boolean)])];
  writeSentence($('#playSay'), sentence(tr('Voglio giocare a {formato} {quando} {dove}'), {
    formato: word('playFormat', tr('Formato'), [['', tr('qualsiasi formato')], ...formats.map((f) => [f, f])], choice.format),
    quando: word('playDays', tr('Quando'), [
      [0, tr('oggi')], [7, tr('questa settimana')], [30, tr('questo mese')], [90, tr('nei prossimi tre mesi')],
    ], choice.days),
    dove: word('playPlace', tr('Dove'), [
      ['', tr('ovunque')], ['near', tr('vicino a me')], ...cities().map((c) => [c, tr('a {citta}', { citta: c })]),
    ], choice.place),
  }));
}

const hand = (cards) => `<div class="cards">${cards.join('')}</div>`;

/** Un torneo da giocare: la carta di tutto il sito, col pulsante per iscriversi subito. */
function card(t) {
  if (joined.has(t.id)) {
    return eventTile(t, { note: tr('Sei iscritto'), action: `<a class="btn" href="my-registrations.html">${esc(tr('Le mie iscrizioni'))}</a>` });
  }
  return eventTile(t, { action: t.source === 'wizards' ? ''
    : `<a class="btn" href="event.html?id=${encodeURIComponent(tournamentRef(t))}&iscriviti=1">${esc(tr('Iscriviti'))}</a>` });
}

/* Nessun risultato: si dice qual è il primo torneo che c'è, con il pulsante per vederlo. */
function empty() {
  const next = matching(tournaments, {})[0];
  if (!next && played.length) {
    return `<p class="lead">${esc(tr('Per ora non ci sono tornei in calendario. Ecco gli ultimi giocati.'))}</p>${hand(played.map((t) => eventTile(t)))}`;
  }
  if (!next) {
    return `<div class="none"><span>${esc(tr('Per ora non ci sono tornei in calendario.'))}</span>
      <a class="btn quiet" href="events.html?stato=conclusi">${esc(tr('Vedi i tornei conclusi'))}</a></div>`;
  }
  return `<div class="none"><span>${esc(tr('Qui non c’è niente. Il primo torneo in calendario è {nome}, {quando}.',
    { nome: next.name, quando: whenText(next) }))}</span>
    <button class="btn" type="button" data-widen>${esc(tr('Mostramelo'))}</button></div>`;
}

function drawResults() {
  const list = matching(tournaments, choice);
  const others = choice.format && list.length && list.length < MIN_ROWS
    ? matching(tournaments, { ...choice, format: '' }).filter((t) => t.format !== choice.format).slice(0, MIN_ROWS - list.length) : [];
  const fill = tournaments.length ? played.slice(0, Math.max(0, MIN_ROWS - (list.length || 1) - others.length)) : [];
  $('#playFound').innerHTML = (list.length ? hand(list.slice(0, SHOWN).map(card)) : empty())
    + (others.length ? `<p class="also">${esc(tr('Negli stessi giorni, altri formati'))}</p>${hand(others.map(card))}` : '')
    + (fill.length ? `<p class="also">${esc(tr('Gli ultimi giocati'))}</p>${hand(fill.map((t) => eventTile(t)))}` : '');
  $('#playCount').textContent = list.length === 1 ? tr('1 torneo') : tr('{n} tornei', { n: list.length });
  $('#playMore').textContent = list.length > SHOWN ? tr('E altri {n}', { n: list.length - SHOWN }) : '';
  $('#playForget').hidden = choice.place !== 'near';
  const query = new URLSearchParams({ days: Math.max(choice.days, 1) });
  if (choice.format) query.set('formats', choice.format);
  if (choice.place === 'near') query.set('radius_km', 100);
  const over = !tournaments.length && played.length > 0;
  $('#playAll').href = over ? 'events.html?stato=conclusi' : `events.html?${query}`;
  $('#playAll').textContent = over ? tr('Tutti i tornei conclusi') : tr('Tutti i tornei');
}

const draw = () => { drawSentence(); drawResults(); };

async function nearMe() {
  try {
    if (!savedPosition()) await askPosition();
    await fetchTournaments();
  } catch (err) {
    choice.place = '';
    draw();
    $('#playMore').textContent = tr(err.message);
    return;
  }
  draw();
}

/** `registrations` sono quelle di chi è collegato: i suoi tornei si riconoscono. */
export async function loadPlay(registrations) {
  $('#playSay').addEventListener('change', (e) => {
    const { id, value } = e.target;
    if (id === 'playFormat') choice.format = value;
    if (id === 'playDays') choice.days = Number(value);
    if (id === 'playPlace') {
      choice.place = value;
      if (value === 'near') { nearMe(); return; }
    }
    drawResults();
  });
  $('#playFound').addEventListener('click', (e) => {
    if (!e.target.closest('[data-widen]')) return;
    Object.assign(choice, { format: '', place: '', days: firstWindow(tournaments) });
    draw();
    $('#playFound a')?.focus();
  });
  $('#playForget').addEventListener('click', () => {
    forgetPosition();
    tournaments = tournaments.map((t) => ({ ...t, distance_km: null }));
    choice.place = '';
    draw();
  });
  await start(registrations);
}

async function start(registrations) {
  drawSentence();
  try {
    const [mine] = await Promise.all([registrations, fetchTournaments()]);
    joined = new Set(mine.filter(({ registration: r }) => !r.dropped).map(({ tournament: t }) => t.id));
  } catch (err) {
    showFailure($('#playFound'), err, () => start(registrations));
    return;
  }
  // Chi ha già concesso la posizione riparte da "vicino a me", se lì si gioca.
  if (savedPosition() && matching(tournaments, { place: 'near' }).length) choice.place = 'near';
  choice.days = firstWindow(tournaments, choice.place);
  draw();
}
