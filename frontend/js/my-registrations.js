import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { renderDeck } from './deck-view.js';
import { decksFor, deckOptions, withRenamed } from './saved-decks.js';
import { bindDeckName, deckNamePicker, deckNameValue, fillDeckNames, focusDeckName, setDeckName } from './deck-name.js';
import { esc } from './escape.js';
import { gameInfo, gameLabel, scoresFor } from './games.js';
import { getLang, t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { capital, whenText } from './when.js';
import { feeNow, fmtMoney, toast, updateAuthNav } from './catalog.js';
import { apiFetch } from './my-common.js';
import { loadHistory } from './my-history.js';
import { loadProfiles, showActing } from './my-profiles.js';
import { setupPushToggle } from './my-push.js';
import { renderProfileTabs } from './profile-tabs.js';
import { whereText } from './home-text.js';
import { checkInRow, upcomingFirst } from './registration-state.js';
import { requireSession } from './session.js';
import { isMultiplayer, reportOf, resultBody, resultOf, seatNumber, seatsOf, winnerText } from './table-seats.js';
import { tablesLeftText } from './tables-left.js';
import { tournamentRef } from './tournament-link.js';


/* ── Auth guard ──────────────────────────────────────── */
const session = requireSession();

/* ── Helpers ─────────────────────────────────────────── */
let _activeFormat = '';   // segmento della lista in modifica
let _activeTournament = { format: '', name: '' };   // per salvare la lista anche tra le mie
let _savedDecks = [];
let _activeTournamentId = null;
let _activePairingId    = null;
let _activeIsA          = true;   // sono il giocatore A del pairing?

/* ── Load registrations ──────────────────────────────── */

async function loadRegistrations() {
  const container = document.querySelector('#registrationsList');
  try {
    /* Iscrizioni e tornei in una richiesta sola (prima ne partiva una per torneo). */
    const rows = await apiFetch('/tournaments/me/registrations');
    const myRegs = upcomingFirst((rows || []).map(({ tournament, registration }) => ({ tournament, reg: registration })));

    if (!myRegs.length) {
      container.innerHTML = `<div class="empty-guide"><p class="empty-guide-title">${esc(tr('Non hai tornei in calendario.'))}</p>
        <div class="empty-guide-actions"><a class="primary" href="events.html">${esc(tr('Cerca un torneo'))}</a></div></div>`;
      return;
    }

    /* Per ogni iscrizione carica pairings e standings */
    const cards = await Promise.all(myRegs.map(({ tournament: t, reg }) =>
      buildCard(t, reg)
    ));
    container.innerHTML = cards.join('');

    /* Event handlers */
    container.querySelectorAll('[data-action="upload-deck"]').forEach(btn => {
      btn.addEventListener('click', () => openDeckDialog(btn.dataset.tournamentId, btn.dataset.regId, btn.dataset.edit === '1', btn.dataset.format || '',
        { format: btn.dataset.tformat || '', name: btn.dataset.tname || '', game: btn.dataset.tgame || '' }));
    });
    container.querySelectorAll('[data-action="view-deck"]').forEach(btn => {
      btn.addEventListener('click', () => showMyDeck(btn.dataset.tournamentId, btn.dataset.name, btn.dataset.format || ''));
    });
    container.querySelectorAll('[data-action="submit-result"]').forEach(btn => {
      btn.addEventListener('click', () => openResultDialog(
        btn.dataset.tournamentId, btn.dataset.pairingId, btn.dataset.opponent, btn.dataset.isA === '1',
        { bestOf: +btn.dataset.bestOf || 3, playoff: btn.dataset.playoff === '1', intentionalDraws: btn.dataset.ids === '1',
          winners: JSON.parse(btn.dataset.winners || 'null') },
      ));
    });
    container.querySelectorAll('[data-action="confirm-result"]').forEach(btn => {
      btn.addEventListener('click', () => confirmResult(btn.dataset.tournamentId, btn.dataset.pairingId));
    });
    container.querySelectorAll('[data-action="reject-result"]').forEach(btn => {
      btn.addEventListener('click', () => rejectResult(btn.dataset.tournamentId, btn.dataset.pairingId));
    });
    container.querySelectorAll('[data-action="judge-call"]').forEach((btn) => btn.addEventListener('click', () => callJudge(btn)));
    container.querySelectorAll('[data-action="edit-publisher-id"]').forEach((btn) => btn.addEventListener('click', async () => {
      const value = prompt(btn.dataset.label, btn.dataset.value);
      if (value === null || value.trim() === btn.dataset.value) return;
      try {
        await apiFetch(`/tournaments/${btn.dataset.tournamentId}/my-publisher-id`, {
          method: 'PUT', body: JSON.stringify({ publisher_id: value.trim() }),
        });
        toast(tr('Aggiornato ✓'));
        loadRegistrations();
      } catch (err) { toast(err.message); }
    }));
    container.querySelectorAll('[data-action="edit-handle"]').forEach((btn) => btn.addEventListener('click', async () => {
      const hint = btn.dataset.hint ? ` (${tr('es. {x}', { x: btn.dataset.hint })})` : '';
      const handle = prompt(`${btn.dataset.label}${hint}`, btn.dataset.handle);
      if (handle === null || handle.trim() === btn.dataset.handle) return;
      try {
        await apiFetch(`/tournaments/${btn.dataset.tournamentId}/my-handle`, {
          method: 'PUT', body: JSON.stringify({ game_handle: handle.trim() }),
        });
        toast(tr('Aggiornato ✓'));
        loadRegistrations();
      } catch (err) { toast(err.message); }
    }));
    container.querySelectorAll('[data-copy]').forEach((btn) => btn.addEventListener('click', () => {
      navigator.clipboard.writeText(btn.dataset.copy).then(() => toast(tr('Copiato: {x}', { x: btn.dataset.copy })));
    }));
    container.querySelectorAll('[data-action="check-in"]').forEach((btn) => btn.addEventListener('click', () => checkIn(btn)));
    container.querySelectorAll('[data-action="self-drop"]').forEach(btn => {
      btn.addEventListener('click', () => selfDrop(btn.dataset.tournamentId, btn.dataset.name));
    });
    container.querySelectorAll('[data-action="self-cancel"]').forEach(btn => {
      btn.addEventListener('click', () => selfCancel(btn.dataset.tournamentId, btn.dataset.name));
    });
    container.querySelectorAll('[data-action="pay"]').forEach(btn => {
      btn.addEventListener('click', () => payNow(btn, btn.dataset.tournamentId, btn.dataset.provider));
    });

    /* Avvia il watcher "nuovo round" sui tornei in corso */
    startRoundWatcher(myRegs.filter(({ tournament: t }) => t.status === 'running')
                            .map(({ tournament: t }) => t.id));

  } catch (err) { showFailure(container, err, loadRegistrations); }
}

async function buildCard(t, reg) {
  /* Torneo online: dove si gioca e con che nome ti trova l'avversario. */
  const platform = t.is_online
    ? ((await gameInfo(t.game))?.online_platforms || []).find((p) => p.code === t.online_platform) : null;
  const onlineRow = t.is_online ? `<div class="reg-row"><span class="reg-label">${esc(tr('Online'))}</span>
      <span class="reg-row-body">${esc(platform?.name || '')} · <span class="handle">${esc(reg.game_handle || '—')}</span>
        ${t.status !== 'completed' ? `<button class="mini-button" data-action="edit-handle" data-tournament-id="${t.id}"
          data-label="${esc(platform?.handle_label || '')}" data-hint="${esc(platform?.handle_hint || '')}"
          data-handle="${esc(reg.game_handle || '')}" type="button">${esc(tr('Cambia'))}</button>` : ''}
        ${reg.online_link ? `<a class="secondary-link" href="${esc(reg.online_link)}" target="_blank" rel="noopener noreferrer">${esc(tr('Apri la stanza ↗'))}</a>` : ''}</span></div>` : '';

  /* Eventi ufficiali: l'ID presso l'editore, che si può aggiungere anche dopo. */
  const official = ['rcq', 'store_championship', 'premier'].includes(t.event_type) || t.invites > 0;
  const idLabel = (await gameInfo(t.game))?.publisher_id_label || 'Wizards Account';
  const publisherRow = official ? `<div class="reg-row"><span class="reg-label">${esc(idLabel)}</span>
      <span class="reg-row-body">${reg.wizards_account
        ? `<span class="handle">${esc(reg.wizards_account)}</span>`
        : `<span class="badge warn">${esc(tr('manca: serve per risultati e inviti'))}</span>`}
        <button class="mini-button" data-action="edit-publisher-id" data-tournament-id="${t.id}"
          data-label="${esc((t.game || 'mtg') === 'mtg' ? tr("L'email del tuo account Wizards") : idLabel)}" data-value="${esc(reg.wizards_account || '')}" type="button">${esc(reg.wizards_account ? tr('Cambia') : tr('Aggiungi'))}</button></span></div>` : '';

  /* Stato pagamento */
  const isPaid = ['paid', 'confirmed'].includes(reg.payment_status);
  const due = reg.amount_due_cents ?? feeNow(t);
  // Niente da pagare (torneo gratuito, o un codice che copre tutto): la riga non c'è.
  const free = due === 0 && !['refund_requested', 'refunded'].includes(reg.payment_status);
  const payBadge = {
    paid:      '<span class="badge ok">Pagato ✓</span>',
    pending:   t.pay_at_event && !t.pay_stripe && !t.pay_paypal
      ? '<span class="badge">Si paga al banco, il giorno del torneo</span>'
      : '<span class="badge warn">In attesa di pagamento</span>',
    confirmed: '<span class="badge ok">Confermato ✓</span>',
    processing: `<span class="badge warn">${esc(tr('Pagamento in corso'))}</span>`,
  }[reg.payment_status] || '<span class="badge warn">Non pagato</span>';

  /* Pulsanti di pagamento: mostrati solo se non ha ancora pagato.
     Online (Stripe/PayPal) solo se l'organizzatore li ha abilitati per il torneo. */
  let payActions = '';
  // Ha scelto di pagare online all'iscrizione e il pagamento non è arrivato:
  // non è iscritto, ha il posto tenuto fino a quest'ora.
  const heldUntil = !isPaid && reg.payment_due_by ? new Date(reg.payment_due_by) : null;
  if (reg.payment_status === 'processing') {
    // Un metodo lento: ha già pagato, e un secondo pagamento non si apre.
    payActions = `<span class="muted">${esc(tr('Il posto è tuo: la conferma del pagamento può richiedere qualche giorno.'))}</span>`;
  } else if (!isPaid && !free) {
    const buttons = [];
    if (heldUntil) buttons.push(`<span class="badge warn">${esc(tr('Non sei ancora iscritto: paga entro le {ora}', {
      ora: heldUntil.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    }))}</span>`);
    if (t.pay_stripe) buttons.push(
      `<button class="primary" data-action="pay" data-tournament-id="${t.id}" data-provider="stripe" type="button">${esc(tr('Paga con Stripe'))}</button>`);
    if (t.pay_paypal) buttons.push(
      `<button class="primary" data-action="pay" data-tournament-id="${t.id}" data-provider="paypal" type="button">${esc(tr('Paga con PayPal'))}</button>`);
    if (t.pay_at_event && !heldUntil && (t.pay_stripe || t.pay_paypal)) buttons.push(
      '<span class="badge">Puoi pagare anche all\'evento</span>');
    if (!t.pay_stripe && !t.pay_paypal && !t.pay_at_event) buttons.push(
      '<span class="badge warn">Nessun metodo di pagamento configurato — contatta l\'organizzatore</span>');
    payActions = buttons.join('');
  }

  /* Decklist — decklist_status: missing | submitted | valid | invalid.
     Caricamento consentito solo prima dell'inizio (le liste si bloccano a torneo
     avviato e, di default, 30 min prima dell'orario di inizio). */
  const hasDeck = reg.decklist_status && reg.decklist_status !== 'missing';
  // decklist_locked arriva dal backend: tiene conto della deadline esplicita, del
  // default (30' prima dell'inizio) e dello stato del torneo.
  const deckOpen = !t.decklist_locked;
  // Un torneo a formato unico ha un solo segmento (""). In un evento misto ne
  // ha uno per porzione, e ognuna vuole la sua lista.
  const segmenti = (t.decklist_formats?.length ? t.decklist_formats : ['']);
  const misto = segmenti.length > 1;
  const inviate = new Set(reg.decklist_formats || (hasDeck ? [''] : []));

  const rigaSegmento = (fmt) => {
    const etichetta = fmt || (misto ? 'Costruito' : '');
    const ok = inviate.has(fmt);
    const parti = [];
    if (etichetta) parti.push(`<strong style="font-size:.82rem">${esc(etichetta)}</strong>`);
    if (ok) {
      parti.push('<span class="badge ok">Inviata ✓</span>');
      parti.push(`<button class="mini-button" data-action="view-deck" data-tournament-id="${t.id}" data-name="${esc(t.name)}" data-format="${esc(fmt)}" type="button">${esc(tr('Vedi'))}</button>`);
    }
    if (deckOpen) {
      parti.push(`<button class="mini-button" data-action="upload-deck" data-tournament-id="${t.id}" data-reg-id="${reg.id}" data-format="${esc(fmt)}" data-tformat="${esc(t.format)}" data-tname="${esc(t.name)}" data-tgame="${esc(t.game || '')}" data-edit="${ok ? '1' : ''}" type="button">${ok ? 'Modifica' : 'Carica'}</button>`);
    } else if (!ok) {
      parti.push(`<span class="badge warn" title="${esc(tr("Per inviare la lista chiedi all'organizzatore di riaprirle."))}">${
        t.status === 'published' && t.decklist_locks_at
          ? esc(tr('Liste chiuse dal {quando}', { quando: fmtDeadline(t.decklist_locks_at) }))
          : esc(tr('Liste chiuse'))}</span>`);
    }
    return `<span class="deck-segment">${parti.join(' ')}</span>`;
  };

  const deckParts = segmenti.map(rigaSegmento);
  if (deckOpen && t.decklist_locks_at) {
    deckParts.push(`<span class="badge">${esc(tr('Modificabile fino al {data}', { data: fmtDeadline(t.decklist_locks_at) }))}</span>`);
  } else if (!deckOpen && inviate.size) {
    deckParts.push('<span class="badge warn">Liste chiuse: non più modificabili</span>');
  }
  const deckBadge = deckParts.join(' ');

  /* Pairings round corrente */
  let pairingsHtml = '';
  if (t.status === 'running') {
    try {
      const rounds = await apiFetch(`/tournaments/${t.id}/my-pairings`);
      const lastRound = Array.isArray(rounds) ? rounds.at(-1) : null;
      if (lastRound) {
        pairingsHtml = renderMyPairing(t, lastRound, reg);
        // Il giro dei 30 secondi confronta con quello che si vede. Il numero resta il primo
        // visto: un turno nuovo suona anche se la pagina l'ha già disegnato.
        _lastRoundSeen[t.id] = { number: _lastRoundSeen[t.id]?.number ?? lastRound.number, status: lastRound.pairings?.[0]?.table_status };
      }
    } catch { /* pezzo in piu: senza, la pagina resta quella che e */ }
  }

  /* La classifica: la propria riga sempre in vista, la tabella intera a
     richiesta. Prima si vedeva solo la propria posizione, e per sapere come
     stavano gli altri bisognava cercare lo schermo in sala. */
  let standingsHtml = '';
  if (t.status === 'running') {
    try {
      const standings = await apiFetch(`/tournaments/${t.id}/standings`);
      const me = standings?.find(s => s.registration_id === reg.id);
      if (me) {
        standingsHtml = `<div class="my-standing">
          ${esc(tr('Classifica'))}: <strong>${me.position ? `${me.position}°` : '—'}</strong>
          · ${esc(tr('{n} punti', { n: me.points ?? 0 }))}
          · ${esc(me.record ?? '')}</div>`;
      }
      if (standings?.length) standingsHtml += fullStandings(standings, reg.id);
    } catch { /* la classifica può essere nascosta: la pagina resta quella che è */ }
  }

  /* Tutti gli abbinamenti del turno, non solo il proprio. */
  let allPairingsHtml = '';
  if (t.status === 'running') {
    try {
      const rounds = await apiFetch(`/tournaments/${t.id}/rounds`);
      const last = Array.isArray(rounds) ? rounds.at(-1) : null;
      if (last?.pairings?.length) {
        const left = tablesLeftText(last.pairings);
        allPairingsHtml = `${left ? `<div class="my-standing">${esc(left)}</div>` : ''}${allPairings(last, reg.id)}`;
      }
    } catch { /* gli abbinamenti possono essere nascosti */ }
  }

  /* Un distintivo solo, che dice come sta messo chi guarda: "Aperto" è lo stato che
     interessa a chi organizza. */
  const [stateText, stateCls] = t.status === 'cancelled' ? ['Annullato', 'bad']
    : reg.dropped ? ['Ritirato', '']
    : reg.waitlisted ? ["In lista d'attesa", 'warn']
    : t.status === 'running' ? ['In corso', 'ok']
    : reg.payment_status === 'processing' ? ['Pagamento in corso', 'warn']
    : heldUntil ? ['Da pagare', 'warn'] : ['✓ Iscritto', 'ok'];

  /* Ritirarsi è di chi sta giocando. Prima dell'inizio c'è solo "Annulla iscrizione",
     che chiede anche il rimborso: con i due pulsanti vicini si premeva quello sbagliato. */
  const canDrop = !reg.dropped && t.status === 'running';
  const dropBtn = canDrop
    ? `<button class="mini-button danger" data-action="self-drop" data-tournament-id="${t.id}" data-name="${esc(t.name)}" type="button">${esc(tr('Ritirati'))}</button>`
    : '';
  // #43 Annulla iscrizione self-service: solo prima dell'inizio (torneo pubblicato).
  const canCancel = !reg.dropped && t.status === 'published';
  const cancelBtn = canCancel
    ? `<button class="mini-button danger" data-action="self-cancel" data-tournament-id="${t.id}" data-name="${esc(t.name)}" type="button">${esc(tr('Annulla iscrizione'))}</button>`
    : '';

  return `<article class="panel reg-card">
    <div class="reg-card-head">
      <div>
        <h2><a class="row-link" href="event.html?id=${tournamentRef(t)}">${esc(t.name)}</a></h2>
        <p class="reg-when"><b>${esc(capital(whenText(t, { long: true })))}</b>
          <span>${esc(t.is_online ? tr('Online · {dove}', { dove: platform?.name || '' }) : whereText(t))}</span></p>
      </div>
      <div class="reg-card-badges">
        <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span>
        <span class="badge">${esc(t.format)}</span>
        <span class="badge ${stateCls}">${esc(tr(stateText))}</span>
      </div>
    </div>
    <!-- Una riga per argomento, con l'etichetta a sinistra: ogni cosa ha il suo posto. -->
    <div class="reg-card-rows">
      <div class="reg-row"><span class="reg-label">${esc(tr('Quota'))}</span>
        <span class="reg-row-body">${free ? esc(tr('Gratis')) : `<b>${fmtMoney(due)}</b> ${payBadge}${payActions}`}
          ${reg.entry_option ? `<span class="badge">${esc(reg.entry_option)}</span>` : ''}
          ${reg.discount_code ? `<span class="badge ok">${esc(reg.discount_code)}</span>` : ''}</span></div>
      <div class="reg-row"><span class="reg-label">${esc(tr('Lista'))}</span>
        <span class="reg-row-body">${deckBadge}</span></div>
      ${checkInRow(t, reg)}
      ${onlineRow}
      ${publisherRow}
      ${reg.pod || reg.fixed_table ? `<div class="reg-row"><span class="reg-label">${esc(tr('Posto'))}</span>
        <span class="reg-row-body">${reg.pod ? `<span class="badge">${esc(tr('Pod {p} · posto {s}', { p: reg.pod, s: reg.pod_seat }))}</span>` : ''}
          ${reg.fixed_table ? `<span class="badge ok">${esc(tr('Tavolo fisso {n}', { n: reg.fixed_table }))}</span>` : ''}</span></div>` : ''}
      ${reg.team_name ? `<div class="reg-row"><span class="reg-label">${esc(tr('Squadra'))}</span>
        <span class="reg-row-body">${esc(reg.team_name)} · ${esc(tr('posto {x}', { x: 'ABC'[reg.team_seat - 1] || reg.team_seat }))}</span></div>` : ''}
    </div>
    ${pairingsHtml}
    ${allPairingsHtml}
    ${standingsHtml}
    <div class="reg-card-actions">
      ${t.status === 'published' ? `<a class="secondary-link" href="/api/tournaments/${t.id}/ical">${esc(tr('Aggiungi al calendario'))}</a>` : ''}
      <span class="reg-actions-right">${dropBtn}${cancelBtn}</span>
    </div>
  </article>`;
}

async function checkIn(btn) {
  btn.disabled = true;
  try {
    await apiFetch(`/tournaments/${btn.dataset.tournamentId}/self-check-in`, { method: 'PATCH' });
    toast(tr('Check-in fatto'));
    await loadRegistrations();
  } catch (err) { toast(err.message); btn.disabled = false; }
}

/** La classifica per intero, chiusa: si apre chi vuole vedere gli altri. */
function fullStandings(standings, myRegId) {
  const righe = standings.map((s) => `<tr${s.registration_id === myRegId ? ' class="mine"' : ''}>
    <td>${s.position ?? '—'}</td>
    <td>${esc(s.name || '')}${s.dropped ? ` <span class="muted">${esc(tr('ritirato'))}</span>` : ''}</td>
    <td>${s.points ?? 0}</td>
    <td>${esc(s.record ?? '')}</td>
  </tr>`).join('');
  return `<details class="reg-extra">
    <summary>${esc(tr('Classifica completa'))}</summary>
    <div class="table-scroll"><table class="bo">
      <thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('Record'))}</th></tr></thead>
      <tbody>${righe}</tbody></table></div>
  </details>`;
}

/** Gli abbinamenti di tutto il turno, col proprio tavolo in evidenza. */
function allPairings(round, myRegId) {
  const four = (round.pairings || []).some(isMultiplayer);
  const righe = (round.pairings || [])
    .slice()
    .sort((a, b) => (a.table_number || 0) - (b.table_number || 0))
    .map((p) => {
      const table = isMultiplayer(p);
      const punteggio = !p.result ? '' : table ? winnerText(p, resultOf(p)) : `${p.match_wins_a} – ${p.match_wins_b}`;
      return `<tr${seatNumber(p, myRegId) ? ' class="mine"' : ''}>
        <td>${p.table_number ?? ''}</td>
        ${table ? `<td colspan="2">${esc(seatsOf(p).map((s) => s.name).join(', '))}</td>` : `<td>${esc(p.player_a || '')}</td>
        <td>${esc(p.player_b || 'BYE')}</td>`}
        <td>${esc(punteggio)}</td>
      </tr>`;
    }).join('');
  return `<details class="reg-extra">
    <summary>${esc(tr('Tutti gli abbinamenti del turno {n}', { n: round.number }))}</summary>
    <div class="table-scroll"><table class="bo">
      <thead><tr><th>${esc(tr('Tavolo'))}</th>${four ? `<th colspan="2">${esc(tr('Giocatori'))}</th>`
    : `<th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Avversario'))}</th>`}<th>${esc(tr('Risultato'))}</th></tr></thead>
      <tbody>${righe}</tbody></table></div>
  </details>`;
}

function renderMyPairing(t, round, reg) {
  const pairings = round.pairings || [];
  // Match robusto per ID registrazione (i nomi possono coincidere/cambiare).
  const mine = pairings.find((p) => seatNumber(p, reg.id));
  if (!mine) return '';

  const isA      = mine.player_a_registration_id === reg.id;
  const myName   = isA ? mine.player_a : mine.player_b;
  const opponent = (isA ? mine.player_b : mine.player_a) || 'BYE';
  // Online l'avversario si cerca col suo nome in gioco: lo si copia e lo si incolla.
  const handleChip = (handle) => (handle ? ` <span class="handle">${esc(handle)}</span>
    <button class="mini-button" data-copy="${esc(handle)}" type="button">${esc(tr('Copia'))}</button>` : '');
  const table = isMultiplayer(mine);
  const seat = seatNumber(mine, reg.id);

  const reporter    = mine.report_reporter_registration_id;   // chi ha refertato
  const status      = mine.report_status;                     // '' | pending | confirmed | conflict
  const confirmed   = !!mine.result;                          // risultato applicato
  const iReported   = reporter === reg.id;
  const oppReported = reporter != null && reporter !== reg.id;
  // report_score è in formato A-B: orientalo dal mio punto di vista.
  const score   = reportOf(mine);
  const myScore = table ? winnerText(mine, resultOf(mine) || score, seat) : isA ? score : invertResult(score);

  let resultCell;
  if (opponent === 'BYE') {
    resultCell = '<span class="badge ok">BYE</span>';
  } else if (confirmed) {
    resultCell = `<span class="badge ok">${esc(myScore ? tr('Risultato confermato: {r}', { r: myScore }) : tr('Risultato confermato'))}</span>`;
  } else if (table && seatsOf(mine)[seat - 1].lost) {
    resultCell = `<span class="muted">${esc(tr('Per te il turno è finito: gli altri continuano.'))}</span>`;
  } else if (status === 'conflict') {
    resultCell = '<span class="badge warn phrase">⚠️ Risultato in conflitto — chiama un Judge</span>';
  } else if (oppReported && status === 'pending') {
    // L'avversario ha refertato per primo: devo confermare o contestare.
    resultCell = `<div class="result-confirm" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
        <span class="badge warn phrase">${esc(table ? tr('{nome} ha inserito: {r}', { nome: mine.report_reporter_name, r: myScore })
    : tr('L\'avversario ha inserito: {r}', { r: myScore || score }))}</span>
        <button class="primary" data-action="confirm-result" data-tournament-id="${t.id}" data-pairing-id="${mine.id}" type="button">${esc(tr('Conferma'))}</button>
        <button class="secondary danger-outline" data-action="reject-result" data-tournament-id="${t.id}" data-pairing-id="${mine.id}" type="button">${esc(tr('Contesta / Chiama Judge'))}</button>
      </div>`;
  } else if (iReported && status === 'pending') {
    resultCell = `<span class="badge warn phrase">${esc(table
        ? tr('Risultato inviato: {r} — in attesa che un altro del tavolo lo confermi', { r: myScore }) : myScore
        ? tr('Risultato inviato: {r} — in attesa di conferma dell\'avversario', { r: myScore })
        : tr('Risultato inviato — in attesa di conferma dell\'avversario'))}</span>`;
  } else {
    resultCell = `<button class="primary" data-action="submit-result"
           data-tournament-id="${t.id}"
           data-pairing-id="${mine.id}"
           data-is-a="${isA ? '1' : ''}"
           data-opponent="${esc(opponent)}"
           data-best-of="${t.best_of || 3}"
           data-playoff="${round.phase && round.phase !== 'swiss' ? '1' : ''}"
           data-ids="${t.allow_intentional_draws === false ? '' : '1'}"
           ${table ? `data-winners="${esc(JSON.stringify(winners(mine, seat)))}"` : ''}
           type="button">${esc(tr('Invia risultato'))}</button>`;
  }

  const names = table ? `<ol class="my-seats">${seatsOf(mine).map((s) => `<li${s.id === reg.id ? ' class="me"' : ''}>${
    esc(s.name)}${s.id === reg.id ? ` <span class="muted">(${esc(tr('tu'))})</span>` : handleChip(s.handle)}${
    s.lost ? ` <span class="badge danger">${esc(tr('Sconfitta'))}</span>` : ''}</li>`).join('')}</ol>`
    : `<span><strong>${esc(myName)}</strong> ${esc(tr('contro'))} <strong>${esc(opponent)}</strong>${
      handleChip(isA ? mine.player_b_handle : mine.player_a_handle)}</span>`;

  return `<div class="my-pairing">
    <span class="eyebrow">${esc(tr('Turno {n} — Tavolo {t}', { n: round.number, t: mine.table_number || '—' }))}</span>
    <div class="pairing-row">
      ${names}
      ${resultCell}
    </div>
    ${t.status === 'running' && opponent !== 'BYE' && !confirmed ? judgeCall(t, mine) : ''}
  </div>`;
}

/** Chi può aver vinto un tavolo da tre o da quattro, e la patta: [valore, frase]. */
const winners = (p, mySeat) => [...seatsOf(p).flatMap((s, i) => (s.lost ? [] : [`w${i + 1}`])), 'w0']
  .map((result) => [result, winnerText(p, result, mySeat)]);

/** Chiamare il judge al tavolo. Lo stato è lo stesso della Regia: finché chi arbitra non lo
    toglie, la chiamata resta. La annulla chi l'ha fatta, non l'avversario. */
function judgeCall(t, mine) {
  const called = mine.table_status === 'attention';
  const button = (method, label) => `<button class="mini-button" data-action="judge-call" data-method="${method}"
      data-tournament-id="${t.id}" data-pairing-id="${mine.id}" type="button">${esc(label)}</button>`;
  return `<div class="reg-row-body">
    ${called ? `<span class="badge warn">${esc(tr('Judge chiamato'))}</span>` : button('POST', tr('Chiama il judge'))}
    ${called && mine.judge_called_by_me ? button('DELETE', tr('Annulla la chiamata')) : ''}
  </div>`;
}

function invertResult(r) {
  const m = {'2-0':'0-2','0-2':'2-0','2-1':'1-2','1-2':'2-1','1-0':'0-1','0-1':'1-0','1-1':'1-1','0-0':'0-0'};
  return m[r] || r;
}

/* ── Decklist upload ─────────────────────────────────── */
function fmtDeadline(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString(getLang(), { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

async function openDeckDialog(tournamentId, regId, isEdit = false, fmt = '', tournament = {}) {
  _activeFormat = fmt;
  _activeTournamentId = tournamentId;
  _activeTournament = { format: fmt || tournament.format || '', name: tournament.name || '', game: tournament.game || 'mtg' };
  document.querySelector('#deckSaveCopy').checked = false;
  fillSavedDecks();
  document.querySelector('#deckDialogTitle').textContent =
    `${isEdit ? 'Modifica lista' : 'Carica lista'}${fmt ? ' — ' + fmt : ''}`;
  document.querySelector('#deckText').value              = '';
  const names = fillDeckNames('deckName', { game: _activeTournament.game, format: _activeTournament.format });
  document.querySelector('#deckError').textContent       = '';
  const file = document.querySelector('#deckFile');
  if (file) file.value = '';
  document.querySelector('#deckDialog').showModal();
  if (!isEdit) return;
  // In modifica si riparte dalla lista gia inviata, non da un foglio bianco.
  try {
    const deck = await apiFetch(`/tournaments/${tournamentId}/decklist?format=${encodeURIComponent(fmt)}`);
    document.querySelector('#deckText').value = deck?.raw_text || '';
    await names;
    setDeckName('deckName', deck?.archetype || '');
  } catch {
    document.querySelector('#deckError').textContent =
      'Non sono riuscito a rileggere la lista attuale: reincollala per intero.';
  }
}

/** Le liste salvate in "Le mie liste": una si sceglie e riempie il modulo. */
async function fillSavedDecks() {
  const select = document.querySelector('#deckSaved');
  select.innerHTML = `<option value="">${esc(tr('Caricamento…'))}</option>`;
  try {
    _savedDecks = await apiFetch('/decks');
  } catch (err) {
    // Resta il modulo: si può incollare la lista, e riaprendo la finestra si riprova.
    _savedDecks = [];
    select.innerHTML = `<option value="">${esc(tr('Non si è caricato: {errore}', { errore: err.message }))}</option>`;
    select.disabled = true;
    return;
  }
  const ordered = decksFor(_savedDecks, { format: _activeTournament.format });
  select.innerHTML = ordered.length
    ? deckOptions(ordered, tr('— Scegli una lista —'))
    : `<option value="">${esc(tr('Nessuna lista salvata'))}</option>`;
  select.disabled = !ordered.length;
}

async function showMyDeck(tournamentId, tournamentName, fmt = '') {
  const dialog = document.querySelector('#deckViewDialog');
  const body   = document.querySelector('#deckViewBody');
  document.querySelector('#deckViewTitle').textContent =
    `${tournamentName || 'La mia lista'}${fmt ? ' — ' + fmt : ''}`;
  body.innerHTML = '<p class="empty">Caricamento lista…</p>';
  if (!dialog.open) dialog.showModal();
  try {
    const deck = await apiFetch(`/tournaments/${tournamentId}/decklist?format=${encodeURIComponent(fmt)}`);
    await renderDeck(body, deck?.raw_text || '', { meta: {
      title: deck?.archetype || tr('La mia lista'), details: [tournamentName, fmt],
    } });
  } catch (err) { showFailure(body, err, () => showMyDeck(tournamentId, tournamentName, fmt)); }
}

async function submitDeck() {
  const raw       = document.querySelector('#deckText').value.trim();
  const archetype = deckNameValue('deckName');
  const errEl     = document.querySelector('#deckError');
  if (!raw) { errEl.textContent = tr('Incolla la tua lista prima di inviare.'); return; }
  if (!archetype) { errEl.textContent = tr('Scegli il nome del mazzo.'); focusDeckName('deckName'); return; }
  const btn = document.querySelector('#submitDeck');
  btn.disabled = true; btn.textContent = 'Invio in corso…';
  try {
    const sent = await apiFetch(`/tournaments/${_activeTournamentId}/decklist`, {
      method: 'POST',
      body: JSON.stringify({ raw_text: raw, archetype, format: _activeFormat }),
    });
    if (document.querySelector('#deckSaveCopy').checked) {
      // Anche tra le mie liste: la ritrova per il prossimo torneo.
      await apiFetch('/decks', {
        method: 'POST',
        body: JSON.stringify({
          name: archetype, format: _activeTournament.format,
          archetype, raw_text: raw,
        }),
      }).catch((err) => toast(tr('Lista inviata, ma non salvata tra le tue: {err}', { err: err.message })));
    }
    document.querySelector('#deckDialog').close();
    toast(...withRenamed(tr('Lista salvata ✓'), sent?.renamed));
    await loadRegistrations();
  } catch (err) {
    errEl.textContent = err.message;
  } finally {
    btn.disabled = false; btn.textContent = 'Invia lista';
  }
}

/* ── Risultato ───────────────────────────────────────── */
/** Un punteggio visto dal giocatore che lo inserisce: "2 – 1 (ho vinto)". */
function myResultLabel(score) {
  const [mine, theirs] = score.split('-').map(Number);
  const punteggio = score.replace('-', ' – ');
  if (mine > theirs) return tr('{punteggio} (ho vinto)', { punteggio });
  if (mine < theirs) return tr('{punteggio} (ho perso)', { punteggio });
  return tr('{punteggio} (patta)', { punteggio });
}

function openResultDialog(tournamentId, pairingId, opponent, isA, format = {}) {
  _activeTournamentId = tournamentId;
  _activePairingId    = pairingId;
  _activeIsA          = !!isA;
  document.querySelector('#resultDescription').hidden = Boolean(format.winners);   // i nomi sono fra le scelte
  document.querySelector('#resultDescription').textContent = `vs ${opponent}`;
  document.querySelector('#resultAsk').textContent = format.winners ? tr('Chi ha vinto?') : tr('Risultato dal mio punto di vista');
  // Solo i punteggi possibili nel formato del match: al meglio di 1 niente 2-1.
  const select = document.querySelector('#resultSelect');
  select.innerHTML = `<option value="">${esc(tr('— Seleziona'))}</option>`
    + (format.winners || scoresFor(format.bestOf, format).map((s) => [s, myResultLabel(s)]))
      .map(([value, label]) => `<option value="${value}">${esc(label)}</option>`).join('');
  select.value = '';
  document.querySelector('#resultError').textContent       = '';
  document.querySelector('#resultDialog').showModal();
}

async function submitResult() {
  const result = document.querySelector('#resultSelect').value;   // "X-Y" dal mio punto di vista, o il posto di chi ha vinto
  const errEl  = document.querySelector('#resultError');
  if (!result) { errEl.textContent = 'Seleziona un risultato.'; return; }
  // Il backend vuole i game vinti dal punto di vista di A e B del pairing.
  const body = resultBody(_activeIsA ? result : invertResult(result));
  const btn = document.querySelector('#submitResult');
  btn.disabled = true; btn.textContent = 'Invio…';
  try {
    await apiFetch(`/tournaments/${_activeTournamentId}/pairings/${_activePairingId}/player-result`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    });
    document.querySelector('#resultDialog').close();
    toast('Risultato inviato. Non potrà essere modificato.');
    await loadRegistrations();
  } catch (err) {
    errEl.textContent = err.message;
  } finally {
    btn.disabled = false; btn.textContent = 'Invia risultato';
  }
}

/* Conferma il risultato inserito dall'avversario. */
async function confirmResult(tournamentId, pairingId) {
  try {
    await apiFetch(`/tournaments/${tournamentId}/pairings/${pairingId}/player-result/confirm`, { method: 'POST' });
    toast('Risultato confermato ✓');
    await loadRegistrations();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

/* Contesta il risultato dell'avversario → conflitto, da risolvere col Judge. */
async function rejectResult(tournamentId, pairingId) {
  const note = window.prompt(`${tr('Contesti il risultato inserito dall\'avversario.')}\n${tr('Descrivi il problema: interviene un Judge.')}`, '');
  if (note === null) return;   // annullato
  try {
    await apiFetch(`/tournaments/${tournamentId}/pairings/${pairingId}/player-result/reject`, {
      method: 'POST',
      body: JSON.stringify({ note: note.trim() }),
    });
    toast('Risultato contestato. Chiama un Judge per la risoluzione.');
    await loadRegistrations();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

async function callJudge(btn) {
  btn.disabled = true;
  try {
    await apiFetch(`/tournaments/${btn.dataset.tournamentId}/pairings/${btn.dataset.pairingId}/judge-call`,
      { method: btn.dataset.method });
    toast(btn.dataset.method === 'POST' ? tr('Judge chiamato') : tr('Chiamata annullata'));
  } catch (err) {
    toast(err.message);
  }
  await loadRegistrations();   // anche dopo un errore: il tavolo può essere finito intanto
}

/* ── Pagamento ───────────────────────────────────────── */
async function payNow(btn, tournamentId, provider) {
  btn.disabled = true;
  const original = btn.textContent;
  btn.textContent = 'Reindirizzamento…';
  try {
    const payment = await apiFetch(`/tournaments/${tournamentId}/checkout`, {
      method: 'POST',
      body: JSON.stringify({ provider }),
    });
    if (payment?.checkout_url) {
      location.href = payment.checkout_url;   // sandbox o vero PSP
    } else {
      toast('Checkout non disponibile. Riprova.');
      btn.disabled = false; btn.textContent = original;
    }
  } catch (err) {
    toast('Errore: ' + err.message);
    btn.disabled = false; btn.textContent = original;
  }
}

/* ── Drop self-service ───────────────────────────────── */
async function selfDrop(tournamentId, name) {
  if (!window.confirm(tr('Ritirarti da «{nome}»? Non parteciperai ai prossimi turni, e non si può annullare.', { nome: name }))) return;
  try {
    await apiFetch(`/tournaments/${tournamentId}/my-registration/drop`, { method: 'POST' });
    toast('Ritiro registrato. Buona giornata!');
    await loadRegistrations();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

/* ── #43 Annulla iscrizione self-service (pre-torneo) ──── */
async function selfCancel(tournamentId, name) {
  const ask = [
    tr('Annullare l\'iscrizione a "{nome}"?', { nome: name }),
    tr('Se avevi pagato online e mancano più di 24 ore all\'inizio, il rimborso parte da solo, tranne quando la quota è andata sul conto PayPal del negozio: lì, come per chi ha pagato al banco, lo decide l\'organizzatore.'),
  ].join('\n');
  if (!window.confirm(ask)) return;
  try {
    const res = await apiFetch(`/tournaments/${tournamentId}/my-registration/cancel`, { method: 'POST' });
    // Il rimborso partito e quello da decidere sono due cose diverse: prima
    // diceva "rimborso avviato" anche quando non partiva niente (24/11/2026).
    toast(res?.refunded ? tr('Iscrizione annullata. Il rimborso è partito: torna sul metodo con cui avevi pagato.')
      : res?.refund_requested ? tr('Iscrizione annullata. Il rimborso lo decide l\'organizzatore: la richiesta è registrata.')
        : tr('Iscrizione annullata'));
    await loadRegistrations();
  } catch (err) {
    toast('Errore: ' + err.message);
  }
}

/* ── Watcher "pairing pronti" ────────────────────────────
   Polla i tornei in corso ogni 30s: quando appare un nuovo round
   suona un beep e mostra una notifica di sistema (se autorizzata). */
const _lastRoundSeen = {};   // tournamentId → ultimo turno visto e stato del tavolo

function startRoundWatcher(tournamentIds) {
  if (!tournamentIds.length || startRoundWatcher._started) return;
  startRoundWatcher._started = true;

  /* Chiedi il permesso notifiche al primo gesto utente (policy browser) */
  if ('Notification' in window && Notification.permission === 'default') {
    document.addEventListener('click', () => Notification.requestPermission(), { once: true });
  }

  setInterval(async () => {
    for (const tid of tournamentIds) {
      try {
        const rounds = await apiFetch(`/tournaments/${tid}/my-pairings`);
        const last = Array.isArray(rounds) ? rounds.at(-1) : null;
        if (!last) continue;
        const prev = _lastRoundSeen[tid];
        _lastRoundSeen[tid] = { number: last.number, status: last.pairings?.[0]?.table_status };
        if (!prev) continue;
        const newRound = last.number > prev.number;
        if (newRound) notifyNewRound(last);
        // Il turno nuovo, o la chiamata al judge fatta dall'avversario o chiusa da chi arbitra.
        if (newRound || _lastRoundSeen[tid].status !== prev.status) await loadRegistrations();
      } catch { /* pezzo in piu: senza, la pagina resta quella che e */ }
    }
  }, 30_000);
}

function notifyNewRound(round) {
  const mine = (round.pairings || [])[0];
  const body = mine?.table_number
    ? tr('Turno {n} — Tavolo {t}. Vai al tuo posto!', { n: round.number, t: mine.table_number })
    : tr('Turno {n}. Vai al tuo posto!', { n: round.number });
  playBeep();
  if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
  if ('Notification' in window && Notification.permission === 'granted') {
    new Notification(tr('Abbinamenti pronti'), { body, icon: '/icons/icon.svg' });
  }
  toast('🔔 ' + body);
}

function playBeep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator(), gain = ctx.createGain();
    osc.connect(gain); gain.connect(ctx.destination);
    osc.frequency.value = 880; gain.gain.value = 0.15;
    osc.start(); osc.stop(ctx.currentTime + 0.4);
  } catch { /* pezzo in piu: senza, la pagina resta quella che e */ }
}

/* ── Init ────────────────────────────────────────────── */
onReady(() => {
  updateAuthNav();
  renderProfileTabs(session.pid, 'registrations');
  showActing();
  // Di ritorno da Stripe o PayPal senza aver pagato: l'iscrizione resta, si riprova da qui.
  if (new URLSearchParams(location.search).get('pagamento') === 'annullato') {
    toast(tr('Pagamento annullato: puoi riprovare quando vuoi da qui.'));
    history.replaceState(null, '', location.pathname);
  }
  loadProfiles();
  loadRegistrations();
  loadHistory(showMyDeck);
  setupPushToggle();
  document.querySelector('#deckNameRow').insertAdjacentHTML('beforeend', deckNamePicker('deckName'));
  bindDeckName('deckName');
  document.querySelector('#submitDeck').addEventListener('click', submitDeck);
  document.querySelector('#deckSaved').addEventListener('change', (e) => {
    const deck = _savedDecks.find((d) => d.id === +e.target.value);
    if (!deck) return;
    document.querySelector('#deckText').value = deck.raw_text;
    setDeckName('deckName', deck.archetype || '');
  });
  document.querySelector('#submitResult').addEventListener('click', submitResult);
  // Carica la lista da file nel textarea
  document.querySelector('#deckFile')?.addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (f) document.querySelector('#deckText').value = await f.text();
  });
});
