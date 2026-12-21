/**
 * next-up.js — La carta "Il tuo torneo" della home, per chi è collegato.
 *
 * Il primo feedback dei tester (18/12/2026) era che il sito è macchinoso: per
 * sapere se mancava il pagamento o la lista bisognava aprire il profilo e poi
 * "Iscrizioni". Qui c'è il torneo più vicino con i passi, in ordine: iscrizione,
 * quota, lista, check-in, e ogni passo da fare porta dove si fa. Durante il
 * torneo la carta dice il tavolo, l'avversario e quanto manca alla fine del turno.
 */
import { apiGet, esc, feeNow, fmtMoney } from './catalog.js';
import { dayText, daysTo, sentence, strong, whenText, whereText } from './home-text.js';
import { t as tr } from './i18n.js';
import { tournamentRef } from './tournament-link.js';

const OPEN = ['published', 'running'];

/** Quando comincia, nell'ora locale: senza orario conta l'inizio della giornata. */
function startsAt(t) {
  return new Date(`${String(t.starts_on).slice(0, 10)}T${t.start_time || '00:00'}`);
}

/** Oggi, come lo scrive il server: "2026-12-18". */
function today(now = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** Il torneo da mostrare: quello in corso, altrimenti il primo in calendario.
    Uno in calendario con la data passata non è "il prossimo": è un torneo mai
    avviato, che fra tre giorni finisce fra i conclusi (never_started.py). */
export function pickNext(rows, now = new Date()) {
  return upcoming(rows, now)[0] || null;
}

function upcoming(rows, now = new Date()) {
  const day = today(now);
  const open = rows.filter(({ tournament: t, registration: r }) => OPEN.includes(t.status) && !r.dropped
    && (t.status === 'running' || String(t.starts_on).slice(0, 10) >= day));
  open.sort((a, b) => (b.tournament.status === 'running') - (a.tournament.status === 'running')
    || startsAt(a.tournament) - startsAt(b.tournament));
  return open;
}

/** I passi dell'iscrizione: fatto, da fare (con dove si fa) o solo un avviso. */
export function steps(t, r) {
  const out = [];
  out.push(r.waitlisted
    ? { state: 'todo', text: tr("In lista d'attesa: ti avvisiamo se si libera un posto") }
    : { state: 'done', text: tr('Iscritto') });

  const due = r.amount_due_cents ?? feeNow(t);
  const paid = ['paid', 'confirmed'].includes(r.payment_status);
  if (paid) out.push({ state: 'done', text: tr('Quota pagata') });
  else if (due > 0 && !r.waitlisted) {
    const online = t.pay_stripe || t.pay_paypal;
    out.push({
      state: 'todo',
      text: online ? tr('Quota: {cifra} da pagare', { cifra: fmtMoney(due) })
        : tr('Quota: {cifra}, si paga al banco', { cifra: fmtMoney(due) }),
      action: online ? { href: 'my-registrations.html', label: tr('Paga') } : null,
    });
  }

  if (t.decklist_required) {
    if (r.decklist_status && r.decklist_status !== 'missing') out.push({ state: 'done', text: tr('Lista inviata') });
    else if (!t.decklist_locked) {
      out.push({ state: 'todo', text: tr('Lista da mandare'), action: { href: 'my-registrations.html', label: tr('Mandala') } });
    } else out.push({ state: 'warn', text: tr('Liste chiuse') });
  }

  if (t.check_in_required) {
    if (r.checked_in) out.push({ state: 'done', text: tr('Check-in fatto') });
    else if (t.self_check_in_enabled) {
      out.push({ state: 'todo', text: tr('Check-in da fare'), action: { href: 'my-registrations.html', label: tr('Fai il check-in') } });
    } else out.push({ state: 'todo', text: tr('Check-in al banco, quando arrivi') });
  }
  return out;
}

const CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';

function renderStep(step, number) {
  const mark = step.state === 'done'
    ? `<span class="step-mark done">${CHECK}</span>`
    : `<span class="step-mark ${step.state}">${number}</span>`;
  const action = step.action
    ? `<a class="secondary step-action" href="${esc(step.action.href)}">${esc(step.action.label)}</a>` : '';
  return `<li class="step ${step.state}" style="--i:${number}">${mark}<span class="step-text">${esc(step.text)}</span>${action}</li>`;
}

/* ── La carta ─────────────────────────────────────────────── */

const $ = (s) => document.querySelector(s);
const REFRESH = 30000;      // il turno nuovo, senza ricaricare la pagina

function show({ say, body, note = '', action, fact, factText }) {
  $('#mineSay').innerHTML = say;
  $('#mineBody').innerHTML = body;
  $('#mineNote').textContent = note;
  $('#mineAction').textContent = action.label;
  $('#mineAction').href = action.href;
  $('#mineFact').textContent = fact;
  $('#mineFactText').textContent = factText;
}

/** Il proprio tavolo nell'ultimo turno: numero, avversario, e a che punto è il risultato. */
export function myTable(rounds, registrationId) {
  const round = rounds.at(-1);
  const pairing = round?.pairings.find((p) =>
    p.player_a_registration_id === registrationId || p.player_b_registration_id === registrationId);
  if (!pairing) return null;
  const first = pairing.player_a_registration_id === registrationId;
  const reporter = pairing.report_reporter_registration_id;
  return {
    round: round.number,
    table: pairing.table_number,
    opponent: (first ? pairing.player_b : pairing.player_a) || '',
    endsAt: round.ends_at,
    done: !!pairing.result,
    // L'avversario ha già scritto il risultato: tocca a me confermarlo.
    toConfirm: pairing.report_status === 'pending' && reporter != null && reporter !== registrationId,
    sent: pairing.report_status === 'pending' && reporter === registrationId,
  };
}

/** "38:12", o "tempo scaduto" quando il turno è finito. */
export function timeLeft(endsAt, now = Date.now()) {
  const seconds = Math.floor((new Date(endsAt) - now) / 1000);
  if (!(seconds > 0)) return tr('tempo scaduto');
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function showLive(t, mine) {
  const goOn = { label: tr('Turno, tavolo e risultato'), href: 'my-registrations.html' };
  if (!mine || mine.done || !mine.opponent) {
    show({
      say: !mine ? sentence(tr('Il tuo torneo è {stato}'), { stato: strong(tr('già iniziato')) })
        : mine.done ? sentence(tr('Hai finito il {turno}'), { turno: strong(tr('turno {n}', { n: mine.round })) })
          : sentence(tr('Nel turno {n} {riposi}'), { n: esc(mine.round), riposi: strong(tr('riposi')) }),
      body: `<p class="lead">${esc(mine && !mine.done
        ? tr('Siete dispari: per te vale come una vittoria.') : tr('Quando esce il prossimo tavolo lo trovi qui.'))}</p>`,
      note: t.name, action: goOn, fact: mine ? mine.round : '…', factText: tr('turno in corso'),
    });
    return;
  }
  show({
    say: sentence(tr('Sei al tavolo {tavolo} contro {nome}'), { tavolo: strong(mine.table), nome: strong(mine.opponent) }),
    body: `<div class="seat"><div class="seat-table">${esc(mine.table)}</div><dl>
        ${mine.endsAt ? `<div><dt>${esc(tr('Mancano'))}</dt><dd data-ends="${esc(mine.endsAt)}">${esc(timeLeft(mine.endsAt))}</dd></div>` : ''}
        <div><dt>${esc(tr('Turno'))}</dt><dd>${esc(mine.round)}</dd></div>
        <div><dt>${esc(tr('Risultato'))}</dt><dd>${esc(mine.toConfirm ? tr('da confermare') : mine.sent ? tr('inviato') : tr('da segnare'))}</dd></div>
      </dl></div>`,
    note: t.name,
    action: { ...goOn, label: mine.toConfirm ? tr('Conferma il risultato') : mine.sent ? goOn.label : tr('Segna il risultato') },
    fact: mine.table, factText: tr('il tuo tavolo'),
  });
}

function showNext(rows) {
  const { tournament: t, registration: r } = rows[0];
  const days = daysTo(t.starts_on);
  const where = whereText(t);
  const later = rows.slice(1, 3).map(({ tournament: o }) => `<li><a href="event.html?id=${encodeURIComponent(tournamentRef(o))}">
      <span>${esc(dayText(o.starts_on))}</span>${esc(o.name)}</a></li>`).join('');
  show({
    say: sentence(tr('Il tuo prossimo torneo è {quando}'), { quando: strong(whenText(t, { long: true })) }),
    body: `<p class="mine-name"><b>${esc(t.name)}</b>${where ? `<span>${esc(where)}</span>` : ''}</p>
      <ol class="next-up-steps">${steps(t, r).map((step, i) => renderStep(step, i + 1)).join('')}</ol>
      ${later ? `<p class="also">${esc(tr('Poi'))}</p><ul class="mine-later">${later}</ul>` : ''}`,
    action: { label: tr('Apri il torneo'), href: `event.html?id=${encodeURIComponent(tournamentRef(t))}` },
    fact: days > 0 ? days : tr('oggi'),
    factText: days > 1 ? tr('giorni al torneo') : days === 1 ? tr('giorno al torneo') : tr('si gioca'),
  });
}

function showNothing() {
  show({
    say: sentence(tr('Non sei iscritto a {cosa}'), { cosa: strong(tr('nessun torneo')) }),
    body: `<p class="lead">${esc(tr('Quando ti iscrivi, qui trovi il giorno, cosa manca e il tuo tavolo.'))}</p>`,
    action: { label: tr('Tutte le mie iscrizioni'), href: 'my-registrations.html' },
    fact: 0, factText: tr('iscrizioni'),
  });
}

async function followLive(row) {
  const { tournament: t, registration: r } = row;
  try {
    showLive(t, myTable(await apiGet(`/tournaments/${t.id}/my-pairings`), r.id));
  } catch { showLive(t, null); }
}

/** Riempie la carta. Vero se c'è un torneo in corso o in calendario. */
export async function loadMine(registrations) {
  const rows = upcoming(registrations);
  if (!rows.length) { showNothing(); return false; }
  if (rows[0].tournament.status !== 'running') { showNext(rows); return true; }
  await followLive(rows[0]);
  setInterval(() => { if (!document.hidden) followLive(rows[0]); }, REFRESH);
  setInterval(() => document.querySelectorAll('[data-ends]').forEach((el) => {
    el.textContent = timeLeft(el.dataset.ends);
  }), 1000);
  return true;
}
