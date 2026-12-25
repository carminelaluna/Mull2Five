/**
 * app.js — La home: una mano di carte, ognuna una frase con le parole da cambiare.
 *
 * Chi non è entrato ne ha due, "Gioca" e "Metagame": solo quello che serve per
 * partecipare e per sapere cosa si gioca. Chi è entrato ha anche il suo torneo e
 * i circuiti in cui è in classifica; "Organizza" compare solo a chi organizza.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { FORMATS, apiGet, esc, getSession, publicGet, updateAuthNav } from './catalog.js';
import { cardFromHash, mountHand } from './hand.js';
import { loadPlay } from './home-play.js';
import { roundPlan, sentence, strong, word, writeSentence } from './home-text.js';
import { getLang, t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { deckListsHref } from './mosaic.js';
import { loadMine } from './next-up.js';
import { PUSH_KEY } from './session.js';

const $ = (s) => document.querySelector(s);

/* ── Metagame ──────────────────────────────────────────────── */

/* Si guarda l'ultimo mese; con pochi tornei il mese può essere vuoto, e allora
   tre mesi o un anno. */
const META_WINDOWS = [30, 90, 365];
const percent = (n) => `${n.toLocaleString(getLang(), { maximumFractionDigits: 1 })}%`;

async function loadMeta() {
  try { await fetchMeta(); } catch (err) { metaFailed(err); }
}

async function fetchMeta() {
  let days = 0;
  let formats = [];
  for (const window of META_WINDOWS) {
    formats = (await publicGet(`/decklists/meta?days=${window}`)).formats || [];
    if (formats.length) { days = window; break; }
  }
  if (!formats.length) { noMeta(); return; }

  const names = formats.map((f) => f.format);
  const show = async (format) => {
    const meta = await apiGet(`/decklists/meta?days=${days}&format=${encodeURIComponent(format)}`);
    // Nel frattempo si è scelto un altro formato: questa risposta non serve più.
    if ($('#metaFormat') && $('#metaFormat').value !== format) return;
    const top = meta.archetypes.filter((a) => a.archetype !== 'Non indicato').slice(0, 5);
    if (!top.length) { noMeta(); return; }
    drawMeta(format, names, top, days, meta.total_lists);
  };
  // `onchange`: riprovando non se ne aggiunge un secondo.
  $('#metaSay').onchange = (e) => { show(e.target.value).catch(metaFailed); };
  await show(names[0]);
}

function drawMeta(format, names, top, days, lists) {
  const focused = Boolean(document.activeElement?.closest?.('#metaFormat'));
  writeSentence($('#metaSay'), sentence(tr('In {formato} il mazzo da battere è {mazzo}'), {
    formato: word('metaFormat', tr('Formato'), names.map((n) => [n, n]), format),
    mazzo: strong(top[0].archetype),
  }));
  if (focused) $('#metaFormat').focus();
  const widest = Math.max(...top.map((a) => a.share));
  $('#metaBars').innerHTML = top.map((a, i) => `<li class="${i ? '' : 'hi'}">
      <a href="${esc(deckListsHref({ deck: a.archetype, format, days }))}">${esc(a.archetype)}</a>
      <i style="--w:${Math.max(3, Math.round(100 * a.share / widest))}%"></i><span>${percent(a.share)}</span></li>`).join('');
  $('#metaNote').textContent = tr('Da {liste} liste degli ultimi {n} giorni', { liste: lists, n: days });
  $('#metaAll').href = `decklists.html?format=${encodeURIComponent(format)}`;
}

/* Un guasto non è "non ci sono ancora liste": si dice, e si riprova. */
function metaFailed(err) {
  $('#metaSay').textContent = tr('Il mazzo da battere');
  $('#metaNote').textContent = '';
  showFailure($('#metaBars'), err, loadMeta);
}

function noMeta() {
  $('#metaSay').textContent = tr('Il metagame arriva con le prime liste');
  $('#metaBars').innerHTML = '';
  $('#metaNote').textContent = '';
}

/* ── Circuiti: solo quelli in cui si è già in classifica ───── */

async function loadCircuits() {
  const circuits = await apiGet('/seasons/me/standings');
  if (!circuits.length) return false;
  const show = (slug) => {
    const c = circuits.find((one) => one.slug === slug) || circuits[0];
    const gap = c.leaderboard[0].points - c.points;
    const first = c.position === 1;
    writeSentence($('#circuitSay'), sentence(
      first || !gap ? tr('Nel circuito {circuito} sei {posto}') : tr('Nel circuito {circuito} sei {posto}, a {punti} dal primo'), {
        circuito: circuits.length > 1
          ? word('circuitPick', tr('Circuito'), circuits.map((one) => [one.slug, one.name]), c.slug) : strong(c.name),
        posto: strong(first ? tr('in testa') : tr('{n}º', { n: c.position })),
        punti: esc(gap === 1 ? tr('1 punto') : tr('{n} punti', { n: gap })),
      }));
    const top = Math.max(c.leaderboard[0].points, 1);
    $('#circuitTable').innerHTML = c.leaderboard.map((row) => {
      const me = row.position === c.position;
      return `<li class="${me ? 'hi' : ''}"><span>${row.position}</span><span>${esc(me ? tr('Tu') : row.player_name)}</span>
        <i style="--w:${Math.max(3, Math.round(100 * row.points / top))}%"></i><span>${row.points}</span></li>`;
    }).join('');
    $('#circuitAll').href = `series.html?c=${encodeURIComponent(c.slug)}`;
      };
  $('#circuitSay').addEventListener('change', (e) => { show(e.target.value); $('#circuitPick').focus(); });
  show(circuits[0].slug);
  return true;
}

/* ── Organizza ─────────────────────────────────────────────── */

const HOURS = ['10:00', '14:00', '15:30', '18:00', '20:00', '20:30', '21:00'];

function mountOrganize() {
  const draft = { format: 'Modern', players: 16, start: '20:30' };
  const draw = () => {
    const { times, end } = roundPlan(draft.players, draft.start);
    const same = (list) => list.map((v) => [v, v]);
    writeSentence($('#runSay'), sentence(tr('Un torneo {formato} da {giocatori} giocatori che comincia alle {ora} finisce verso le {fine}'), {
      formato: word('runFormat', tr('Formato'), same(FORMATS), draft.format),
      giocatori: word('runPlayers', tr('Giocatori'), same([8, 16, 32, 64, 128]), draft.players),
      ora: word('runStart', tr('Orario inizio'), same(HOURS), draft.start),
      fine: strong(end),
    }));
    $('#runRounds').innerHTML = [...times.map((time, i) => [time, tr('Turno {n}', { n: i + 1 })]), [end, tr('Fine')]]
      .map(([time, label]) => `<li><b>${time}</b><span>${esc(label)}</span></li>`).join('');
    $('#runNote').textContent = tr('{n} tavoli, turni da 50 minuti.', { n: draft.players / 2 });
    // Il back-office apre "Nuovo evento" con queste scelte già scritte (organizer.js).
    $('#runCreate').href = `organizer.html?${new URLSearchParams({
      nuovo: 1, formato: draft.format, giocatori: draft.players, ora: draft.start })}`;
  };
  $('#runSay').addEventListener('change', (e) => {
    const { id, value } = e.target;
    if (id === 'runFormat') draft.format = value;
    if (id === 'runPlayers') draft.players = Number(value);
    if (id === 'runStart') draft.start = value;
    draw();
    document.getElementById(id).focus();
  });
  draw();
}

/* ── Gli avvisi: la notifica che arriva davvero, con un torneo d'esempio ── */

function mountNotices() {
  const notices = [
    [tr('esce il tuo tavolo'), tr('Turno 2: tavolo 4'), tr('Giochi contro Marta. Avete 50 minuti.')],
    [tr('il torneo è domani'), tr('Domani si gioca'), tr('Modern del venerdì, alle 20:30.')],
    [tr('si libera un posto'), tr('Si è liberato un posto'), tr('Eri in lista d’attesa: ora sei dentro.')],
    [tr('cambia l’orario'), tr('Nuovo orario'), tr('Modern del venerdì comincia alle 21:00.')],
    [tr('l’avversario segna il risultato'), tr('Marta ha segnato 2 a 1 per te'), tr('È giusto? Confermalo.')],
  ];
  const draw = (at) => {
    $('#pushTitle').textContent = notices[at][1];
    $('#pushText').textContent = notices[at][2];
  };
  writeSentence($('#noticeSay'), sentence(tr('Ti avvisiamo sul telefono quando {momento}'), {
    momento: word('noticeWhen', tr('Quando'), notices.map(([when], i) => [i, when]), 0),
  }));
  $('#noticeWhen').addEventListener('change', (e) => draw(Number(e.target.value)));
  draw(0);
}

const hasPush = () => { try { return Boolean(localStorage.getItem(PUSH_KEY)); } catch { return false; } };

/* ── La pagina ─────────────────────────────────────────────── */

onReady(async () => {
  updateAuthNav();
  const session = getSession();
  const organizes = session?.role === 'organizer' || session?.role === 'admin';
  $('#torneo').hidden = !session;
  $('#organizza').hidden = !organizes;
  $('#account').hidden = !!session;
  $('#avvisi').hidden = !!session && hasPush();   // chi le ha accese qui lo sa già
  $('#homeTitle').innerHTML = sentence(tr('Trova dove giocare a {gioco}'), { gioco: strong('Magic') });
  mountNotices();

  const hand = mountHand($('#hand'));
  const wanted = cardFromHash(location.hash);
  const registrations = session ? apiGet('/tournaments/me/registrations').catch(() => []) : Promise.resolve([]);
  if (organizes) mountOrganize();
  loadPlay(registrations);
  loadMeta();

  if (wanted) hand.show(wanted);

  if (!session) return;
  // La posizione nei circuiti arriva dopo: la parte si aggiunge sotto.
  loadCircuits().then((any) => {
    $('#circuiti').hidden = !any;
    if (wanted === 'circuiti') hand.show(wanted);
  }).catch(() => {});
  if (!await loadMine(await registrations)) hand.first('gioca');
});
