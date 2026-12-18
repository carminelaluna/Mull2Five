/**
 * next-up.js — "Il tuo prossimo torneo", in cima alla home di chi è collegato.
 *
 * Il primo feedback dei tester (18/12/2026) era che il sito è macchinoso: per
 * sapere se mancava il pagamento o la lista bisognava aprire il profilo e poi
 * "Iscrizioni". Qui c'è il torneo più vicino (o quello in corso) con quanto
 * manca all'inizio e i passi, in ordine: iscrizione, quota, lista, check-in.
 * Ogni passo da fare porta dove si fa, in "Le mie iscrizioni".
 */
import { apiGet, esc, feeNow, fmtDate, fmtMoney, placeLabel } from './catalog.js';
import { t as tr } from './i18n.js';
import { getSession } from './session.js';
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
  const day = today(now);
  const open = rows.filter(({ tournament: t, registration: r }) => OPEN.includes(t.status) && !r.dropped
    && (t.status === 'running' || String(t.starts_on).slice(0, 10) >= day));
  open.sort((a, b) => (b.tournament.status === 'running') - (a.tournament.status === 'running')
    || startsAt(a.tournament) - startsAt(b.tournament));
  return open[0] || null;
}

/** Quanto manca, in breve: "2 g 5 h", "3 h 20 min", "Si comincia". */
export function countdown(t, now = new Date()) {
  const minutes = Math.floor((startsAt(t) - now) / 60000);
  if (minutes <= 0) return tr('Si comincia');
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  if (days) return tr('{g} g {h} h', { g: days, h: hours });
  return tr('{h} h {m} min', { h: hours, m: minutes % 60 });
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
    else out.push({ state: 'todo', text: t.self_check_in_enabled ? tr('Check-in: lo fai da Le mie iscrizioni') : tr('Check-in al banco, quando arrivi') });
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

export function renderNextUp(host, row) {
  const { tournament: t, registration: r } = row;
  const live = t.status === 'running';
  const when = `${fmtDate(t.starts_on)}${t.start_time ? ` · ${esc(t.start_time)}` : ''}`;
  const where = placeLabel(t) || t.organization_name || '';
  host.innerHTML = `
    <div class="next-up-head">
      <div>
        <span class="eyebrow">${esc(live ? tr('Il tuo torneo è in corso') : tr('Il tuo prossimo torneo'))}</span>
        <h2>${esc(t.name)}</h2>
        <p class="muted">${when}${where ? ` · ${esc(where)}` : ''}</p>
      </div>
      ${live
        ? `<span class="next-up-live"><span class="live-dot" aria-hidden="true"></span>${esc(tr('In corso'))}</span>`
        : `<div class="next-up-count"><strong data-countdown>${esc(countdown(t))}</strong><span>${esc(tr("all'inizio"))}</span></div>`}
    </div>
    ${live ? '' : `<ol class="next-up-steps">${steps(t, r).map((step, i) => renderStep(step, i + 1)).join('')}</ol>`}
    <div class="next-up-actions">
      ${live
        ? `<a class="primary" href="my-registrations.html">${esc(tr('Turno, tavolo e risultato'))}</a>`
        : `<a class="primary" href="event.html?id=${encodeURIComponent(tournamentRef(t))}">${esc(tr('Apri il torneo'))}</a>`}
      <a class="secondary-link" href="my-registrations.html">${esc(tr('Tutte le mie iscrizioni'))}</a>
    </div>`;
  host.hidden = false;
  tick(host, t);
}

/* Il conto alla rovescia va avanti da solo, e la cifra che cambia sale al suo
   posto (app.css, .ticked). */
let _timer = null;
function tick(host, t) {
  clearInterval(_timer);
  const el = host.querySelector('[data-countdown]');
  if (!el) return;
  _timer = setInterval(() => {
    const text = countdown(t);
    if (text === el.textContent) return;
    el.textContent = text;
    el.classList.remove('ticked');
    void el.offsetWidth;   // riparte l'animazione
    el.classList.add('ticked');
  }, 20000);
}

/** In home: la scheda c'è solo per chi è collegato e ha un torneo davanti. */
export async function loadNextUp(host) {
  if (!host || !getSession()) return;
  try {
    const row = pickNext(await apiGet('/tournaments/me/registrations'));
    if (row) renderNextUp(host, row);
  } catch { /* senza la scheda la home resta com'era */ }
}
