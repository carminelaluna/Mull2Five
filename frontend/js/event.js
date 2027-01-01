import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { entryChoices } from './entry-options.js';
import { bigName, esc } from './escape.js';
import { bestOfLabel, gameInfo, gameLabel } from './games.js';
import { t as tr } from './i18n.js';
import { capital, whenText } from './when.js';
import { actingAs, actingBanner, bindActingBanner, setActing } from './acting.js';
import { feeNow, fmtMoney, toast, typeLabel, updateAuthNav, placeLabel } from './catalog.js';
import { busy } from './form-state.js';
import { orWhenMissing, showFailure, showMissing, showPageFailure } from './load-failed.js';
import { decksFor, deckOptions, deckSegments, withRenamed } from './saved-decks.js';
import { showResults } from './results.js';
import { apiRequest, getSession } from './session.js';
import { stickyCta } from './site.js';
import { arrivedFrom, withChannel } from './store-channels.js';
import { tournamentFromUrl, tournamentOfPage, tournamentRef } from './tournament-link.js';

const params = new URLSearchParams(location.search);
// Di ritorno da Stripe o PayPal senza aver pagato: non è iscritto.
const PAYMENT_CANCELLED = params.get('pagamento') === 'annullato';
/* Dal QR dell'organizzatore (qr.html): si arriva con la finestra d'iscrizione aperta. */
const OPEN_REGISTRATION = params.get('iscriviti') === '1';

/* Via dall'indirizzo quello che è già servito: restano il torneo e il canale da cui si arriva. */
const cleanAddress = () => history.replaceState(null, '',
  withChannel(`event.html?id=${encodeURIComponent(new URLSearchParams(location.search).get('id'))}`, arrivedFrom()));

/* Chi gestisce il profilo di un figlio lo iscrive per lui (X-Act-As). */
const apiFetch = (path, opts = {}) => apiRequest(path, { acting: true, ...opts });

/* I modi di pagare che il torneo accetta su questo sito: Stripe e PayPal solo
   se i pagamenti online sono accesi (in produzione si paga al banco). */
const methodLabel = (method) => ({
  at_event: tr('Al banco, il giorno del torneo'),
  stripe: tr('Carta di credito (Stripe)'),
  paypal: 'PayPal',
}[method]);
function paymentMethods(t, online) {
  return [
    t.pay_at_event && 'at_event',
    online && t.pay_stripe && 'stripe',
    online && t.pay_paypal && 'paypal',
  ].filter(Boolean);
}

/* Il modo scelto, o "" se non c'era niente da scegliere (torneo gratuito). */
const chosenMethod = () => (document.querySelector('#regPaymentWrap').style.display === 'none'
  ? '' : document.querySelector('#regPayment').value);

/* Il pulsante dice cosa succede: iscritto subito, o prima si paga. */
function syncPaymentChoice() {
  const method = chosenMethod();
  const online = method === 'stripe' || method === 'paypal';
  document.querySelector('#confirmRegister').textContent = online ? tr('Iscriviti e paga') : tr('Iscriviti');
  document.querySelector('#regPaymentNote').textContent = online
    ? tr('Sei iscritto quando il pagamento è completato. Il posto resta tuo per 30 minuti.')
    : method === 'at_event' ? tr('Sei iscritto subito: la quota la paghi al banco il giorno del torneo.') : '';
}


/* Il QR dell'iscrizione (lo disegna il server, come quello del foglio qr.html):
   si fa inquadrare a chi è accanto, o si apre il foglio da stampare. */
function openQr(t) {
  const link = `${location.origin}/event.html?id=${tournamentRef(t)}&iscriviti=1`;
  document.querySelector('#qrDialogTitle').textContent = t.name;
  document.querySelector('#qrDialogImage').src = `/api/tournaments/${t.id}/registration-qr.svg`;
  document.querySelector('#qrDialogSheet').href = `qr.html?t=${tournamentRef(t)}`;
  document.querySelector('#qrDialogCopy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(link);
      toast(tr('Link copiato'));
    } catch {
      toast(link, 8000);   // senza permesso sugli appunti: il link si legge e si copia a mano
    }
  };
  document.querySelector('#qrDialog').showModal();
}

/** Una voce dei dettagli; `value` è HTML già pronto. */
const fact = (label, value) => `<div><dt>${esc(label)}</dt> <dd>${value}</dd></div>`;

async function loadEvent() {
  if (!params.get('id')) { showMissing(document.querySelector('#eventDetail'), tr('Torneo non trovato')); return; }
  try {
    const session = getSession();
    if (PAYMENT_CANCELLED && session) {
      // Prima di leggere l'iscrizione: il posto tenuto per lui si libera subito.
      const cancelled = await tournamentFromUrl('id');
      await apiFetch(`/tournaments/${cancelled}/my-registration/abandon-payment`, { method: 'POST' }).catch(() => null);
      cleanAddress();
      toast(tr('Pagamento annullato: non sei iscritto. Puoi riprovare quando vuoi.'), 6000);
    }
    const t = await tournamentOfPage('id');
    // La lista completa iscritti è riservata all'organizzatore: per il giocatore
    // usiamo il conteggio pubblico (registered_players) e la sua iscrizione.
    const [myReg, game] = await Promise.all([
      session ? apiFetch(`/tournaments/${t.id}/my-registration`).catch(orWhenMissing(null)) : null,
      gameInfo(t.game),
    ]);
    const spots  = Math.max(t.capacity - (t.registered_players || 0), 0);
    // Chi ha annullato prima dell'inizio può iscriversi di nuovo.
    const isReg  = !!myReg && !(myReg.dropped && t.status === 'published');
    // Solo i tornei ancora aperti: uno concluso o annullato non accetta
    // iscrizioni nemmeno se la data è più avanti (il server risponde 404).
    const aperto = ['published', 'running'].includes(t.status)
      && (t.status !== 'running' || t.late_registration_enabled);
    const canReg = session && !isReg && t.registration_mode === 'open' && aperto;
    // Pieno: ci si mette in fila, e il posto arriva da solo se qualcuno rinuncia.
    const full = spots === 0;
    const platform = t.is_online ? (game?.online_platforms || []).find((p) => p.code === t.online_platform) : null;
    // Tornei vetrina dal Wizards Event Locator: ci si iscrive presso il negozio.
    const imported = t.source === 'wizards';
    // Chi organizza, come persona e come negozio: è a lui che il giocatore si rivolge.
    const storeLink = t.organization_name
      ? (t.organization_slug
        ? `<a class="secondary-link" href="store.html?s=${esc(t.organization_slug)}">${esc(t.organization_name)}</a>`
        : esc(t.organization_name))
      : '';
    // Il negozio di solito porta il nome di chi organizza: due volte lo stesso nome non dice niente.
    const person = !imported && t.organizer_name && t.organizer_name !== t.organization_name
      ? `<strong>${esc(t.organizer_name)}</strong>` : '';
    const by = [person, storeLink].filter(Boolean).join(' · ');
    const organizerLine = by ? `<p class="muted-text event-by">${esc(tr('Organizzato da'))} ${by}</p>` : '';
    const where = t.is_online ? tr('Online · {dove}', { dove: platform?.name || '' }) : placeLabel(t);
    const map = !t.is_online && t.latitude != null && t.longitude != null
      ? `<a class="secondary-link" href="https://www.openstreetmap.org/?mlat=${t.latitude}&mlon=${t.longitude}" target="_blank" rel="noopener">${esc(tr('Mappa ↗'))}</a>` : '';

    document.title = `${t.name} — Mull2Five`;
    document.querySelector('#eventDetail').innerHTML = `${actingBanner()}
      <div class="event-detail-header plate">
        <div class="event-main">
          <p class="event-type">${esc(t.format)} — ${esc(tr(typeLabel(t.event_type)))}
            <span class="game-badge game-${esc(t.game || 'mtg')}">${esc(gameLabel(t.game))}</span></p>
          ${bigName(t.name)}
          <p class="event-when">${esc(capital(whenText(t, { long: true })))}${where ? `<span>${esc(where)} ${map}</span>` : ''}</p>
          ${organizerLine}
          ${t.event_slug ? `<p class="muted-text event-by event-part-of">${tr('Fa parte di {nome}', {
            nome: `<a class="secondary-link" href="event-page.html?e=${encodeURIComponent(t.event_slug)}">${esc(t.event_name)}</a>` })}</p>` : ''}
          ${imported ? `<p class="muted-text locator-note">${esc(tr('Dal Wizards Event Locator: iscrizione e pagamento si fanno presso il negozio.'))}</p>` : ''}
        </div>
        <p class="event-cost">${feeNow(t) ? fmtMoney(feeNow(t)) : esc(tr('Gratis'))}</p>
        <div class="event-actions">
          ${imported
            ? `<a class="primary" id="eventCta" href="${esc(t.external_url)}" target="_blank" rel="noopener">${esc(tr('Iscriviti presso il negozio ↗'))}</a>`
            // Concluso: conta com'è finito, anche per chi c'era. Sta qui sotto.
            : t.status === 'completed'
            ? `<span class="badge event-state">${esc(tr('Torneo concluso'))}</span>`
            : isReg && myReg.dropped
            // Ritirato a torneo in corso: non gioca più i prossimi turni.
            ? `<span class="badge">${esc(tr('Ritirato'))}</span>`
            : isReg && myReg.payment_due_by && myReg.payment_status !== 'paid'
            // Ha scelto di pagare online e il pagamento non è ancora arrivato:
            // non è iscritto, ha solo il posto tenuto.
            ? `<span class="badge warn">${esc(tr('Pagamento in corso'))}</span>
               <a class="secondary-link" href="my-registrations.html">${esc(myReg.payment_status === 'processing'
                 ? tr('Le mie iscrizioni') : tr('Completa il pagamento'))}</a>`
            : isReg
            ? `<span class="badge event-state ${myReg.waitlisted ? 'warn' : 'ok'}">${myReg.waitlisted
                ? esc(tr("Sei in lista d'attesa")) : esc(tr('✓ Iscritto'))}</span>${deckButton(t, myReg)}
               <a class="secondary" href="my-registrations.html">${esc(tr('Le mie iscrizioni'))}</a>`
            : canReg
              ? `<button class="primary" id="registerBtn" type="button">${full
                ? esc(tr("Entra in lista d'attesa")) : `${esc(tr('Iscriviti'))}${feeNow(t) ? ` — ${fmtMoney(feeNow(t))}` : ''}`}</button>
                ${full ? `<span class="badge warn event-state">${esc(tr('Torneo pieno'))}</span>` : ''}`
              : !session && aperto
                ? `<a class="primary" id="eventCta" href="login.html?next=${encodeURIComponent(location.pathname + location.search)}">Accedi per iscriverti</a>`
                : `<span class="badge warn">${t.status === 'cancelled' ? 'Annullato' : 'Iscrizioni chiuse'}</span>`}
          ${!imported && aperto
            ? `<button class="secondary" id="qrOpen" type="button">${esc(tr('QR iscrizione'))}</button>` : ''}
        </div>
        ${/* Gli iscritti, non i posti liberi: "0 / 64" su un torneo pieno sembra vuoto. */
          imported || !t.capacity ? '' : `<p class="event-seats"><b>${t.registered_players || 0}/${t.capacity}</b> ${esc(tr('{n} iscritti', { n: '' }).trim())}</p>`}
      </div>

      ${t.status === 'completed' && !imported
        ? `<section id="eventResults" class="event-results"><p class="empty">${esc(tr('Caricamento…'))}</p></section>` : ''}

      <div class="event-info-grid">
        <div class="panel event-facts">
          <h2>${esc(tr('Dettagli'))}</h2>
          <dl>
            <div class="game-detail"><dt>${esc(tr('Gioco'))}</dt> <dd>${esc(game?.name || gameLabel(t.game))}</dd></div>
            ${t.structure === 'registration_only'
              ? fact(tr('Formula'), esc(tr('Solo iscrizioni, senza turni')))
              : fact(tr('Partite'), esc(bestOfLabel(t.best_of)))}
            ${t.structure === 'round_robin' ? fact(tr('Formula'), esc(tr('Girone, tutti contro tutti'))) : ''}
            ${(t.team_size || 1) > 1 ? fact(tr('Formula'), esc(tr('Squadre da {n}', { n: t.team_size }))) : ''}
            ${fact(tr('Livello (REL)'), esc(t.rules_enforcement_level || 'Regular'))}
            ${t.swiss_rounds > 0 && t.structure?.startsWith('swiss') ? fact(tr('Turni svizzeri'), t.swiss_rounds) : ''}
            ${t.round_timer_minutes && !imported && t.structure !== 'registration_only' ? fact(tr('Minuti per turno'), t.round_timer_minutes) : ''}
            ${t.decklist_required && !imported ? fact(tr('Lista'), esc(tr('Obbligatoria'))) : ''}
            ${imported && t.capacity ? fact(tr('Posti'), t.capacity) : ''}
          </dl>
        </div>
        ${t.description ? `<div class="panel"><h2>${esc(tr('Descrizione'))}</h2><p class="event-text">${esc(t.description)}</p></div>` : ''}
        ${t.refund_policy ? `<div class="panel"><h2>${esc(tr('Rimborsi'))}</h2><p class="event-text">${esc(t.refund_policy)}</p></div>` : ''}
      </div>`;

    const results = document.querySelector('#eventResults');
    if (results) showResults(results, t.id);

    // Sul telefono la CTA resta a portata di pollice anche scorrendo la pagina.
    stickyCta(document.querySelector('#registerBtn, #eventCta'));
    document.querySelector('#registerBtn')?.addEventListener('click', async () => {
      document.querySelector('#registerTitle').textContent = t.name;
      // Si vede a chi ci si iscrive prima di confermare, non solo dopo.
      document.querySelector('#registerOrganizer').textContent = t.organizer_name
        ? tr('Organizzato da {nome}', { nome: t.organizer_name + (t.organization_name ? ` · ${t.organization_name}` : '') })
        : '';
      // L'identificativo richiesto è quello dell'editore del gioco.
      document.querySelector('#regIdLabel').textContent = game?.publisher_id_label || 'Wizards Account';
      document.querySelector('#regIdHint').hidden = (t.game || 'mtg') !== 'mtg';   // EventLink riconosce solo l'email
      // Negli eventi ufficiali l'ID serve: risultati e inviti arrivano lì. Si ripropone l'ultimo usato.
      const official = ['rcq', 'store_championship', 'premier'].includes(t.event_type) || t.invites > 0;
      document.querySelector('#regIdNote').textContent = official ? tr('(serve per risultati e inviti)') : tr('(opzionale)');
      const knownIds = await apiFetch('/auth/me/publisher-ids').catch(() => ({}));
      if (!document.querySelector('#regWizards').value) document.querySelector('#regWizards').value = knownIds[t.game || 'mtg'] || '';
      // Online serve il nome in gioco: si ripropone l'ultimo usato su quella piattaforma.
      document.querySelector('#regHandleWrap').style.display = t.is_online ? '' : 'none';
      if (t.is_online && platform) {
        document.querySelector('#regHandleLabel').textContent = platform.handle_label;
        document.querySelector('#regHandle').placeholder = platform.handle_hint || '';
        const handles = await apiFetch('/auth/me/handles').catch(() => ({}));
        document.querySelector('#regHandle').value = handles[platform.code] || '';
      }
      // Quello che cambia l'iscrizione deve esserci tutto: senza le domande
      // dell'organizzatore, i profili dei figli o i modi di pagare ci si iscriveva
      // lo stesso, nel modo sbagliato.
      let profiles, fields, online, tickets;
      try {
        [profiles, fields, { online }, tickets] = await Promise.all([
          // I profili dei figli: si sceglie chi si iscrive (X-Act-As vuota: l'account).
          apiFetch('/auth/me/profiles', { headers: { 'X-Act-As': '' } }),
          apiFetch(`/tournaments/${t.id}/fields`),
          apiFetch('/payments/options'),
          feeNow(t) ? apiFetch(`/tournaments/${t.id}/entry-options`) : [],
        ]);
      } catch (err) {
        toast(tr('Il modulo non si è caricato: {errore}', { errore: err.message }), 6000);
        return;
      }
      const acting = actingAs();
      document.querySelector('#regWhoWrap').style.display = profiles.length ? '' : 'none';
      document.querySelector('#regWho').innerHTML = `<option value="">${esc(tr('Me stesso'))}</option>`
        + profiles.map((p) => `<option value="${p.id}"${acting?.id === p.id ? ' selected' : ''}>${esc(p.display_name)}</option>`).join('');
      // Le domande in più che l'organizzatore ha messo al torneo.
      document.querySelector('#regFields').innerHTML = fields.map(fieldInput).join('');
      await fillRegDecks(t);
      document.querySelector('#regTicketWrap').style.display = tickets.length ? '' : 'none';
      document.querySelector('#regTicket').innerHTML = tickets.length ? entryChoices(t, tickets) : '';
      // Su un torneo gratuito un campo "codice sconto" è solo una domanda in più.
      document.querySelector('#regDiscountWrap').style.display = feeNow(t) ? '' : 'none';
      // Come si paga: solo i modi che il torneo accetta. Gratis, niente da scegliere.
      // In lista d'attesa non si paga: lo si farà se il posto arriva.
      const methods = feeNow(t) && !full ? paymentMethods(t, online) : [];
      document.querySelector('#regPaymentWrap').style.display = methods.length ? '' : 'none';
      document.querySelector('#regPayment').innerHTML = methods
        .map((m) => `<option value="${m}">${esc(methodLabel(m))}</option>`).join('');
      const noWay = feeNow(t) > 0 && !full && !methods.length;
      document.querySelector('#regError').textContent = noWay
        ? tr('Questo torneo non ha un modo per pagare la quota: contatta l\'organizzatore') : '';
      document.querySelector('#confirmRegister').disabled = noWay;
      syncPaymentChoice();
      if (full) document.querySelector('#confirmRegister').textContent = tr("Entra in lista d'attesa");
      document.querySelector('#registerDialog').showModal();
    });
    document.querySelector('#qrOpen')?.addEventListener('click', () => openQr(t));
    // Chi iscrive il figlio sceglie fra le liste del figlio.
    document.querySelector('#regWho')?.addEventListener('change', () => fillRegDecks(t));
    document.querySelector('#deckSendOpen')?.addEventListener('click', () => openDeckSend(t, myReg));
    document.querySelector('#deckSendSubmit')?.addEventListener('click', () => submitDeckSend(t, myReg));
    document.querySelector('#regPayment')?.addEventListener('change', syncPaymentChoice);
    document.querySelector('#confirmRegister')?.addEventListener('click', () => doRegister(t));
    bindActingBanner(document.querySelector('#eventDetail'));

    // Senza accesso il parametro resta: torna qui dal login, e la finestra si apre allora.
    if (OPEN_REGISTRATION && session) {
      cleanAddress();
      document.querySelector('#registerBtn')?.click();
    }

  } catch (err) {
    showPageFailure(document.querySelector('#eventDetail'), err, loadEvent);
  }
}

function fieldInput(f) {
  const optional = f.required ? '' : ` <span class="muted-text">(${esc(tr('opzionale'))})</span>`;
  if (f.kind === 'checkbox') {
    return `<label class="reg-check"><input type="checkbox" data-field="${f.id}" /> ${esc(f.label)}${optional}</label>`;
  }
  if (f.kind === 'choice') {
    return `<label><span>${esc(f.label)}${optional}</span><select data-field="${f.id}">
      <option value="">—</option>${f.options.map((o) => `<option>${esc(o)}</option>`).join('')}</select></label>`;
  }
  return `<label><span>${esc(f.label)}${optional}</span><input data-field="${f.id}" maxlength="1000" /></label>`;
}

function collectAnswers() {
  const answers = {};
  document.querySelectorAll('#regFields [data-field]').forEach((el) => {
    answers[el.dataset.field] = el.type === 'checkbox' ? el.checked : el.value.trim();
  });
  return answers;
}

async function doRegister(t) {
  const btn = document.querySelector('#confirmRegister');
  const method = chosenMethod();
  busy(btn, true, method === 'stripe' || method === 'paypal' ? tr('Reindirizzamento al pagamento…') : tr('Iscrizione in corso…'));
  try {
    const who = document.querySelector('#regWho')?.value || '';
    const reg = await apiFetch(`/tournaments/${t.id}/registrations`, {
      method: 'POST',
      headers: { 'X-Act-As': who },
      body: JSON.stringify({
        player_display_name: getSession()?.email || '',
        wizards_account:     document.querySelector('#regWizards').value.trim(),
        game_handle:         document.querySelector('#regHandle').value.trim(),
        discount_code:       document.querySelector('#regDiscount').value.trim(),
        entry_option_id:     +document.querySelector('#regTicket').value || null,
        payment_method:      chosenMethod() || null,
        answers:             collectAnswers(),
        channel:             arrivedFrom(),
      }),
    });
    // La lista scelta nel modulo parte subito, prima di andare a pagare. Se non
    // parte l'iscrizione resta, e la pagina di ringraziamento ricorda di caricarla.
    await sendPicked(document.querySelector('#regDecks'), t, { 'X-Act-As': who }).catch(() => null);
    // Si prosegue come chi è stato iscritto: il ritorno dal pagamento è suo.
    setActing(who ? { id: who, name: document.querySelector('#regWho').selectedOptions[0].textContent } : null);
    // Ha scelto di pagare online: si paga adesso, e l'iscrizione vale solo dopo.
    if (reg?.checkout_url) {
      location.href = reg.checkout_url;
      return;
    }
    document.querySelector('#registerDialog').close();
    // La pagina di ringraziamento dice cosa resta da fare: pagare al banco,
    // caricare la lista.
    location.href = `grazie.html?t=${tournamentRef(t)}`;
  } catch (err) {
    document.querySelector('#regError').textContent = err.message;
    busy(btn, false);
  }
}

/* ── Una lista di "Le mie liste" ─────────────────────────
   Si manda iscrivendosi, nel modulo, o dopo da iscritto: il testo della lista
   salvata va a POST /decklist, come se lo si incollasse in "Le mie iscrizioni". */
let _decks = [];

/** Un menu per ogni lista che il torneo vuole: di solito una, in un evento misto una per porzione. */
function deckPickers(t, first, sent = new Set()) {
  const segments = deckSegments(t);
  return segments.map((seg) => {
    const label = segments.length > 1 ? tr('Lista {formato}', { formato: seg || t.format }) : tr('La tua lista');
    const decks = decksFor(_decks, { format: seg || t.format });
    const empty = sent.has(seg) ? tr('Lascia quella già inviata') : first;
    return `<label>${esc(label)}<select data-segment="${esc(seg)}">${deckOptions(decks, empty)}</select></label>`;
  }).join('');
}

/** Manda le liste scelte nei menu. Dice se una non rispetta le regole del formato. */
async function sendPicked(box, t, headers = {}) {
  let invalid = false;
  const renamed = [];
  for (const select of box.querySelectorAll('select[data-segment]')) {
    const deck = _decks.find((d) => String(d.id) === select.value);
    if (!deck) continue;
    const out = await apiFetch(`/tournaments/${t.id}/decklist`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ raw_text: deck.raw_text, archetype: deck.archetype || deck.name, format: select.dataset.segment }),
    });
    invalid ||= out?.status === 'invalid';
    renamed.push(...(out?.renamed || []));
  }
  return { invalid, renamed };
}

/** Nel modulo d'iscrizione, se il torneo vuole la lista e chi si iscrive ne ha di salvate. */
async function fillRegDecks(t) {
  const box = document.querySelector('#regDecks');
  const who = document.querySelector('#regWho')?.value || '';
  try {
    _decks = t.decklist_required && !t.decklist_locked
      ? decksFor(await apiFetch('/decks', { headers: { 'X-Act-As': who } }), { game: t.game })
      : [];
  } catch {
    _decks = [];
    box.style.display = '';
    box.innerHTML = `<p class="muted-text" style="margin:0">${esc(tr('Le tue liste non si sono caricate: puoi iscriverti lo stesso e mandarla dopo.'))}</p>`;
    return;
  }
  box.style.display = _decks.length ? '' : 'none';
  box.innerHTML = _decks.length
    ? deckPickers(t, tr('Nessuna, la carico dopo'))
      + `<p class="muted-text" style="margin:0">${esc(tr('La puoi cambiare fino alla chiusura delle liste.'))}</p>`
    : '';
}

const deckButtonLabel = (t, reg) => (deckSegments(t).every((seg) => (reg.decklist_formats || []).includes(seg))
  ? tr('Cambia la lista') : tr('Invia la lista'));

/** Da iscritto, accanto a "✓ Iscritto". A liste chiuse dice che lo sono: senza,
    il pulsante spariva e non si capiva perché. */
function deckButton(t, reg) {
  if (!t.decklist_required || reg.dropped) return '';
  if (t.decklist_locked) {
    if (t.status !== 'published') return '';
    const quando = t.decklist_locks_at
      ? new Date(t.decklist_locks_at).toLocaleString('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
      : '';
    return `<span class="badge warn">${esc(tr('Liste chiuse dal {quando}', { quando }))}</span>
      <p class="muted-text" style="margin:0;text-align:left">${esc(tr("Per inviare la lista chiedi all'organizzatore di riaprirle."))}</p>`;
  }
  return `<button class="secondary" id="deckSendOpen" type="button">${esc(deckButtonLabel(t, reg))}</button>`;
}

async function openDeckSend(t, reg) {
  const box = document.querySelector('#deckSendPickers');
  const submit = document.querySelector('#deckSendSubmit');
  document.querySelector('#deckSendError').textContent = '';
  box.innerHTML = `<p class="muted-text" style="margin:0">${esc(tr('Caricamento…'))}</p>`;
  submit.disabled = true;
  submit.style.display = '';
  if (!document.querySelector('#deckSendDialog').open) document.querySelector('#deckSendDialog').showModal();
  try {
    _decks = decksFor(await apiFetch('/decks'), { game: t.game });
  } catch (err) { showFailure(box, err, () => openDeckSend(t, reg)); return; }
  box.innerHTML = _decks.length
    ? deckPickers(t, tr('— Scegli una lista —'), new Set(reg.decklist_formats || []))
    : `<p class="muted-text" style="margin:0">${esc(tr('Non hai ancora liste salvate.'))}
         <a href="decks.html">${esc(tr('Creane una in Le mie liste'))}</a></p>`;
  submit.disabled = !_decks.length;
  // Spento e acceso hanno lo stesso aspetto: senza liste da mandare non c'è.
  submit.style.display = _decks.length ? '' : 'none';
}

async function submitDeckSend(t, reg) {
  const box = document.querySelector('#deckSendPickers');
  const errEl = document.querySelector('#deckSendError');
  const picked = [...box.querySelectorAll('select[data-segment]')].filter((s) => s.value);
  if (!picked.length) { errEl.textContent = tr('Scegli una lista.'); return; }
  const btn = document.querySelector('#deckSendSubmit');
  busy(btn, true);
  try {
    const { invalid, renamed } = await sendPicked(box, t);
    reg.decklist_formats = [...new Set([...(reg.decklist_formats || []), ...picked.map((s) => s.dataset.segment)])];
    document.querySelector('#deckSendDialog').close();
    document.querySelector('#deckSendOpen').textContent = deckButtonLabel(t, reg);
    toast(...withRenamed(invalid
      ? tr('Lista inviata, ma non rispetta le regole del formato: controllala in Le mie iscrizioni.')
      : tr('Lista inviata ✓'), renamed, invalid ? 7000 : 3200));
  } catch (err) {
    errEl.textContent = err.message;
  } finally {
    busy(btn, false);
  }
}

onReady(() => { updateAuthNav(); loadEvent(); });
