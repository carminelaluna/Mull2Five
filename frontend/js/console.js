/**
 * console.js — Regia del torneo, montabile ovunque.
 *
 * Stessa console in due posti: dentro la pagina dell'evento in back-office
 * (l'organizzatore non deve cambiare scheda per far scorrere un round) e come
 * pagina a sé su control.html, che resta indispensabile in sala — su un secondo
 * schermo e per i judge, che nel back-office non entrano.
 *
 * Tutto lo stato vive nella chiusura di `mountConsole`: due montaggi non si
 * pestano i piedi e `destroy()` ferma i timer, altrimenti il ciclo di refresh
 * continuerebbe a riscrivere un pannello che non esiste più.
 */
import { toast } from './catalog.js';
import { byeRow, resultChoices, tableCard } from './console-tables.js';
import { esc } from './escape.js';
import { scoresFor } from './games.js';
import { t as tr } from './i18n.js';
import { openPairingBoard, playedPairs } from './pairing-board.js';
import { apiRequest, decodeToken, getToken } from './session.js';
import { confirmStart } from './start-check.js';
import { isDecided, reportOf, resultBody, resultOf, seatsOf } from './table-seats.js';
import { matchesLeftText, tablesLeft } from './tables-left.js';
import { tournamentRef } from './tournament-link.js';


/** Il tempo di un round, come lo si legge a colpo d'occhio in sala.

    Minuti e secondi, col segno meno quando si è sforato: di quanto si è oltre il
    tempo a un judge serve saperlo. Passata l'ora si mostrano le ore, altrimenti
    un round lasciato aperto per la notte diventa un numero illeggibile — visto
    in Regia il 04/10/2026: `-18008:27`, cioè dodici giorni e mezzo. */
export function fmt(sec) {
  const oltre = sec < 0;
  const s = Math.abs(Math.floor(sec));
  const ore = Math.floor(s / 3600);
  const minuti = ore ? String(Math.floor(s / 60) % 60).padStart(2, '0')
                     : String(Math.floor(s / 60)).padStart(2, '0');
  const secondi = String(s % 60).padStart(2, '0');
  return `${oltre ? '-' : ''}${ore ? `${ore}:` : ''}${minuti}:${secondi}`;
}

/** Chi si è seduto a un tavolo, bye compresi. */
const everSeated = (rounds) => new Set(rounds.flatMap((r) => r.pairings).flatMap(seatsOf).map((s) => s.id));

const atFour = (tournament) => (tournament?.table_size || 2) > 2;

const isRoundRobin = (tournament) => tournament?.structure === 'round_robin';

/** I turni di svizzera previsti: quelli scelti, o quanti ne bastano per chi ha giocato.
    Nel girone uno per avversario, e in dispari uno in più perché a turno si riposa.
    A quattro sono meno: gli stessi numeri di `default_rounds` (services/multiplayer.py). */
export function plannedSwissRounds(tournament, rounds) {
  const players = everSeated(rounds).size;
  if (isRoundRobin(tournament)) return players % 2 ? players : players - 1;
  if (tournament?.swiss_rounds) return tournament.swiss_rounds;
  if (atFour(tournament)) return 3 + [16, 34, 128, 208, 304, 540, 960].filter((most) => players > most).length;
  return Math.ceil(Math.log2(Math.max(2, players)));
}

/** Il nome di un turno del tabellone dal numero dei suoi tavoli. A quattro, quattro tavoli
    portano dritti alla finale: sono le semifinali. */
const bracketStep = (tournament, matches) => (atFour(tournament) && matches === 4 ? 2 : matches);

/** Gli incontri del prossimo turno di tabellone, bye compresi: 2 sono le
    semifinali. `null` se si gioca ancora la svizzera, 0 se la finale c'è già. */
export function nextBracketMatches(tournament, rounds, standings) {
  const last = rounds.at(-1);
  const four = atFour(tournament);
  if (last && (last.phase || 'swiss') !== 'swiss') return Math.floor(last.pairings.length / (four ? 4 : 2));
  if (!last || tournament?.structure !== 'swiss_topcut') return null;
  const bracketSize = (players) => 2 ** Math.ceil(Math.log2(Math.max(2, players)));
  if (rounds.length < plannedSwissRounds(tournament, rounds)) return null;
  const dropped = new Set(standings.filter((s) => s.dropped).map((s) => s.registration_id));
  const playing = [...everSeated(rounds)].filter((id) => !dropped.has(id)).length;
  if (four) return tournament.top_cut_size >= 16 && playing >= 12 ? 4 : 1;
  // Automatica: gli stessi numeri di `top_cut_for` (services/bracket.py), su chi ha giocato.
  const auto = everSeated(rounds).size <= 16 ? 4 : 8;
  return bracketSize(Math.min(tournament.top_cut_auto ? auto : tournament.top_cut_size, playing)) / 2;
}

/** Il turno abbinato prima di una correzione di cui avvisare, se c'è.

    In svizzera solo l'ultimo: quello generato dopo tiene già conto di tutto.
    Nel tabellone anche uno passato: chi doveva uscire sta ancora giocando. */
export function roundToWarnAbout(rounds) {
  const last = rounds.at(-1);
  return rounds.findLast((r) => r.outdated && (r === last || (r.phase || 'swiss') !== 'swiss')) || null;
}

const SHELL = `
  <div class="ctl-screens" data-el="screens"></div>

  <div class="ctl-timer">
    <span class="ctl-clock idle" data-el="clock">--:--</span>
    <label>min <input data-el="minutes" type="number" min="1" max="180" value="50" style="width:64px" /></label>
    <button class="primary"   data-el="restart"  type="button">${esc(tr('▶ Avvia / Reset'))}</button>
    <button class="secondary" data-el="stop"     type="button">⏹ Stop</button>
    <button class="secondary" data-el="extend5"  type="button">+5 min</button>
    <button class="secondary" data-el="extend10" type="button">+10 min</button>
  </div>

  <div class="badge warn" data-el="offline" role="status" style="display:none;margin-bottom:12px"></div>

  <div class="badge warn" data-el="closedBanner" style="display:none;margin-bottom:12px;white-space:normal;border-radius:14px">
    Torneo chiuso: risultati e classifica restano consultabili, ma non si generano altri turni.
  </div>

  <div class="ctl-tabs" data-el="tabs"></div>
  <section class="ctl-board" data-el="board">
    <div class="ctl-board-text">
      <h2 data-el="roundTitle"></h2>
      <p data-el="roundLabel" role="status">${esc(tr('Caricamento…'))}</p>
    </div>
    <div class="ctl-board-actions">
      <button class="primary" data-el="start" type="button" style="display:none">${esc(tr('▶ Avvia torneo'))}</button>
      <button class="secondary" data-el="startHand" type="button" style="display:none" title="${esc(tr('Il primo turno lo scrivi tu dalla Regia, per esempio copiandolo da EventLink'))}">${esc(tr('▶ Avvia a mano'))}</button>
      <button class="primary" data-el="genRound" type="button" style="display:none">${esc(tr('Genera il turno successivo'))}</button>
      <button class="secondary" data-el="handRound" type="button" style="display:none">${esc(tr('Turno successivo a mano'))}</button>
      <button class="secondary" data-el="closeTournament" type="button" style="display:none">${esc(tr('Chiudi torneo'))}</button>
      <button class="secondary" data-el="reopen" type="button" style="display:none">${esc(tr('↩ Riapri torneo'))}</button>
    </div>
    <div class="ctl-progress" aria-hidden="true"><span data-el="progress"></span></div>
  </section>

  <div data-el="outdated" role="status"></div>
  <div data-el="tables"></div>

  <details class="panel" data-el="standingsBox" style="margin-top:12px">
    <summary>${esc(tr('Classifica'))}</summary>
    <div data-el="standings"><p class="empty">Caricamento…</p></div>
  </details>

  <details class="panel" data-el="bracketBox" style="margin-top:12px;display:none" open>
    <summary>${esc(tr('Tabellone'))}</summary>
    <div data-el="bracket"><p class="empty">Caricamento…</p></div>
  </details>`;

/**
 * Disegna la console dentro `host` e la tiene viva.
 * @returns {{destroy: () => void, tournamentId: string}}
 */
export function mountConsole(host, tournamentId, { screenLinks = true, onStatusChange = null } = {}) {
  const tid = String(tournamentId);

  let rounds = [];
  let activeRoundId = null;
  let judgeView = false;
  let judgeDone = new Set();   // i tavoli già finiti quando si è aperta la vista judge
  let tournament = null;
  let myRole = 'none';
  let deckChecks = [];
  let standings = [];
  let bracket = [];
  let penaltiesFor = null;   // il tavolo di cui è aperto il pannello del judge
  let alive = true;
  // Dal token: serve per sapere quale tavolo e il mio.
  const myUserId = +(decodeToken(getToken())?.sub) || null;
  const editing = new Set();   // pairing in correzione
  const leftAsIs = new Set();  // turni da rifare di cui si è scelto di non vedere più l'avviso

  host.innerHTML = `<div class="ctl-console arriving">${SHELL}</div>`;
  const el = (name) => host.querySelector(`[data-el="${name}"]`);

  const apiFetch = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });

  async function call(fn, okMsg) {
    try { await fn(); toast(okMsg); await refresh(); }
    catch (e) { toast('Errore: ' + e.message); }
  }

  const isClosed = () => ['completed', 'cancelled'].includes(tournament?.status);
  /* Chi fa scorrere i round: organizzatore e capojudge. Il judge arbitra i tavoli. */
  const canRunRounds = () => ['organizer', 'head_judge'].includes(myRole);
  /* A squadre si abbinano le squadre, non i singoli: lo fa solo il sito. */
  const inTeams = () => (tournament?.team_size || 1) > 1;
  /* A squadre li fa il sito, e in un girone sono decisi dall'inizio. */
  const canPairByHand = () => !inTeams() && !isRoundRobin(tournament);
  /* Il referto di un judge lo conferma chi tiene il tabellone, non chi l'ha scritto. */
  const canConfirm = () => ['organizer', 'head_judge', 'scorekeeper'].includes(myRole);
  /* Un risultato già scritto lo corregge solo chi organizza: gli altri lo chiedono a lui. */
  const canCorrect = () => myRole === 'organizer';
  /* Warning e game loss li dà chi arbitra: a un giocatore la bandierina non compare. */
  const canJudge = () => ['organizer', 'head_judge', 'scorekeeper', 'judge'].includes(myRole);
  const activeRound = () => rounds.find((r) => String(r.id) === String(activeRoundId));
  const onLastRound = () => String(rounds.at(-1)?.id) === String(activeRoundId);

  /* ── Dati ──────────────────────────────────────────────── */

  /* Un pezzo di Regia dal server. Se la rete cade resta quello di prima: svuotarsi
     con il turno in corso faceva sparire tavoli e pulsanti. Un rifiuto (403, 404)
     invece è una risposta: quel pezzo per questa persona non c'è. */
  let lost = false;
  async function load(path, previous, empty) {
    try { return (await apiFetch(`/tournaments/${tid}${path}`)) ?? empty; }
    catch (e) {
      if (e.status >= 400 && e.status < 500 && e.status !== 429) return empty;
      lost = true;
      return previous;
    }
  }

  let lastGood = null;
  function renderOffline() {
    if (!lost) lastGood = new Date();
    el('offline').style.display = lost ? 'block' : 'none';
    if (!lost) return;
    el('offline').textContent = lastGood
      ? tr('Connessione persa: questi sono i dati delle {ora}. Riprovo da solo.',
        { ora: lastGood.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) })
      : tr('Connessione persa. Riprovo da solo.');
  }

  /* Chi ha il menu del risultato aperto lo sta usando: ridisegnare i tavoli glielo
     chiudeva ogni quattro secondi. Dopo mezzo minuto si ridisegna comunque. Con la
     tendina nel tema del sito, da aperta il fuoco sta sulla voce, non sul menu. */
  const HOLD_MS = 30_000;
  let pickingSince = 0;
  host.addEventListener('focusin', (e) => { if (e.target.closest?.('select[data-action="result"]')) pickingSince = Date.now(); });
  const isPicking = () => document.activeElement?.closest?.('select[data-action="result"]')
    && host.contains(document.activeElement) && Date.now() - pickingSince < HOLD_MS;

  /* Fra il dito che scende e quello che si alza i tavoli non si toccano: ridisegnati
     lì in mezzo, il tocco si perdeva. Si recupera appena il dito è su. */
  let pressing = false;
  let drawLater = false;
  const onPress = () => { pressing = true; };
  const onRelease = () => {
    if (!pressing) return;
    setTimeout(() => {   // un tocco senza clic: un trascinamento, o il dito uscito dal pulsante
      pressing = false;
      if (drawLater) render();
    }, 50);
  };
  const onClick = () => { pressing = false; };   // il tocco è finito: chi ascolta il clic disegna subito
  host.addEventListener('pointerdown', onPress);
  host.addEventListener('click', onClick, true);
  for (const type of ['pointerup', 'pointercancel']) document.addEventListener(type, onRelease);

  /* Un risultato in viaggio vale più di un elenco dei turni chiesto prima di mandarlo:
     quello vecchio farebbe tornare aperto un tavolo appena segnato. */
  let sending = 0;
  let sent = 0;

  async function refresh({ polling = false } = {}) {
    if (!alive) return;
    const following = onLastRound();   // chi guarda l'ultimo turno passa al nuovo, chiunque l'abbia fatto
    lost = false;
    const sentBefore = sent;
    // Insieme: una dopo l'altra la Regia ci metteva quasi un secondo ad aprirsi. La classifica
    // serve in sala quanto gli abbinamenti: chi chiede "a che punto sono" la trova qui.
    const [fresh, now, role, checks, table, tree] = await Promise.all([
      load('/rounds', rounds, []), load('', tournament, null), load('/my-role', { role: myRole }, null),
      load('/deck-checks', deckChecks, []), load('/standings', standings, []), load('/bracket', bracket, []),
    ]);
    if (!alive) return;   // il pannello può essere stato smontato durante le fetch
    if (!sending && sent === sentBefore) rounds = [...fresh].sort((a, b) => a.number - b.number);
    tournament = now;
    myRole = role?.role || 'none';
    deckChecks = checks;
    standings = table;
    bracket = tree;
    host.firstElementChild?.classList.remove('arriving');
    renderOffline();
    if (polling && isPicking()) return;
    if (following || !rounds.some((r) => String(r.id) === String(activeRoundId))) activeRoundId = rounds.at(-1)?.id ?? null;
    render();
    renderScreens();
  }

  /* ── Comandi che dipendono dallo stato del torneo ──────── */

  function renderLifecycle() {
    const closed = isClosed();
    el('closedBanner').style.display = closed ? 'block' : 'none';
    el('closedBanner').textContent = tournament?.status === 'cancelled'
      ? tr('Torneo annullato: non si può più avviare.')
      : tr('Torneo chiuso: risultati e classifica restano consultabili, ma non si generano altri turni.');
    // Il turno dopo si abbina sui risultati di questo: finché ne manca uno il server rifiuta.
    const last = tablesLeft(rounds.at(-1)?.pairings);
    for (const name of ['genRound', 'handRound']) {
      el(name).disabled = closed || last.left > 0;
      el(name).title = last.left > 0 ? tr('Prima servono i risultati di tutti i tavoli.') : '';
    }
    // Il cronometro è dei turni: prima dell'inizio il suo "Avvia" sembrava l'avvio del torneo.
    const notStarted = tournament?.status === 'published';
    // E vale per l'ultimo turno: da uno vecchio "Stop" fermerebbe quello in corso.
    const pastRound = rounds.length > 0 && !onLastRound();
    for (const name of ['restart', 'stop', 'extend5', 'extend10']) {
      el(name).disabled = closed || notStarted || pastRound;
      el(name).title = pastRound && !closed ? tr('Il timer è quello dell\'ultimo turno: apri la sua scheda.') : '';
    }
    // Chiudere il torneo spetta all'organizzatore, non ai judge.
    el('closeTournament').style.display = (myRole === 'organizer' && !closed) ? '' : 'none';
    el('reopen').style.display = (myRole === 'organizer' && tournament?.status === 'completed') ? '' : 'none';
    // Prima dell'inizio non ci sono turni da generare: al loro posto c'è l'avvio,
    // che spetta all'organizzatore.
    const canStart = notStarted && myRole === 'organizer';
    el('start').style.display = canStart ? '' : 'none';
    el('startHand').style.display = canStart && canPairByHand() ? '' : 'none';
    const matches = nextBracketMatches(tournament, rounds, standings);
    const roundsDone = rounds.length > 0 && rounds.length >= plannedSwissRounds(tournament, rounds);
    // Dopo la finale, o quando tutti hanno incontrato tutti, non c'è altro da generare.
    const canGenerate = canRunRounds() && !notStarted && matches !== 0 && !(isRoundRobin(tournament) && roundsDone);
    el('genRound').style.display = canGenerate ? '' : 'none';
    el('genRound').textContent = {
      1: tr('Genera finale'), 2: tr('Genera semifinali'), 4: tr('Genera quarti'), 8: tr('Genera ottavi'),
    }[bracketStep(tournament, matches)] || tr('Genera il turno successivo');
    el('handRound').style.display = canGenerate && canPairByHand() ? '' : 'none';
    // Finiti i turni previsti il passo giusto è chiudere: il colore va lì.
    const finished = last.total > 0 && !last.left && (matches === 0
      || (['swiss', 'round_robin'].includes(tournament?.structure) && roundsDone));
    el('genRound').className = finished ? 'secondary' : 'primary';
    el('closeTournament').className = finished ? 'primary' : 'secondary';
  }

  function renderScreens() {
    if (!screenLinks) { el('screens').innerHTML = ''; return; }
    const ref = tournament ? tournamentRef(tournament) : tid;
    el('screens').innerHTML = `
      <a class="secondary-link" href="timer.html?t=${ref}" target="_blank" rel="noopener">Timer a schermo</a> ·
      <a class="secondary-link" href="display.html?t=${ref}" target="_blank" rel="noopener">Schermo abbinamenti</a>
      <small style="color:var(--muted);margin-left:8px">${location.origin}/display.html?t=${ref}</small>`;
  }

  /* ── Round ─────────────────────────────────────────────── */

  async function genRound(force = false) {
    try {
      const rnd = await apiFetch(`/tournaments/${tid}/rounds${force ? '?force=true' : ''}`, { method: 'POST' });
      if (rnd?.id) activeRoundId = rnd.id;   // si passa subito al round nuovo
      toast('Turno generato.');
      await refresh();
    } catch (e) {
      // Oltre i turni svizzeri previsti il backend chiede conferma: 409 EXTRA_SWISS_ROUND.
      if (!force && String(e.message).includes('EXTRA_SWISS_ROUND')) {
        const msg = e.message.replace(/^EXTRA_SWISS_ROUND:\s*/, '');
        if (window.confirm(`${msg}\n\n${tr('Creare comunque un turno in più?')}`)) return genRound(true);
        return;
      }
      toast('Errore: ' + e.message);
    }
  }

  async function startTournament(byHand) {
    try {
      if (!await confirmStart(apiFetch, tid, tournament?.starts_on)) return;
      await apiFetch(`/tournaments/${tid}/start${byHand ? '?by_hand=true' : ''}`, { method: 'POST' });
      toast(byHand
        ? tr('Torneo avviato: ora scrivi gli abbinamenti del primo turno.')
        : tr('Torneo avviato.'));
      await refresh();
      onStatusChange?.();
    } catch (e) { toast('Errore: ' + e.message); }
  }

  async function closeTournament() {
    const pending = rounds.at(-1)?.pairings?.filter((p) => p.player_b && !p.result).length || 0;
    const warning = pending
      ? `\n\n${pending === 1
        ? tr("Attenzione: 1 tavolo dell'ultimo turno non ha ancora un risultato.")
        : tr("Attenzione: {n} tavoli dell'ultimo turno non hanno ancora un risultato.", { n: pending })}`
      : '';
    if (!window.confirm(`${tr('Chiudere «{nome}»?', { nome: tournament?.name || '' })}${warning}\n\n${
      tr('La classifica resta consultabile, ma non potrai generare altri turni.')}`)) return;
    try {
      await apiFetch(`/tournaments/${tid}/close`, { method: 'POST' });
      toast('Torneo chiuso.');
      await refresh();
      onStatusChange?.();
    } catch (e) { toast('Errore: ' + e.message); }
  }

  async function reopenTournament() {
    if (!window.confirm(tr('Riaprire il torneo? Torna in corso con i turni e i risultati di adesso, e le liste dei mazzi tornano private finché non lo richiudi.'))) return;
    try {
      await apiFetch(`/tournaments/${tid}/reopen`, { method: 'POST' });
      toast(tr('Torneo riaperto.'));
      await refresh();
      onStatusChange?.();
    } catch (e) { toast('Errore: ' + e.message); }
  }

  /* ── Tavoli ────────────────────────────────────────────── */

  /* Gli abbinamenti si riscrivono solo sull'ultimo turno e prima che un tavolo
     abbia un risultato, anche solo proposto: il backend rifiuta il resto, ma
     inutile offrire un pulsante che non può funzionare. */
  function canEditPairings(round) {
    return canRunRounds() && canPairByHand()
      && String(round.id) === String(rounds.at(-1)?.id)
      && !round.pairings.some((p) => isDecided(p) || p.report_status === 'pending');
  }

  /* Si rifà solo l'ultimo turno, e prima che un tavolo abbia un risultato.
     Quelli solo segnati dai giocatori non fermano: la conferma dice che si perdono. */
  function canRedo(round) {
    return canRunRounds() && !isClosed()
      && String(round.id) === String(rounds.at(-1)?.id)
      && !round.pairings.some(isDecided);
  }

  function redoLabel(round) {
    const matches = (round.phase || 'swiss') === 'swiss' ? 0 : bracketStep(tournament, round.pairings.length);
    return {
      1: tr('Rifai la finale'), 2: tr('Rifai le semifinali'), 4: tr('Rifai i quarti'), 8: tr('Rifai gli ottavi'),
    }[matches] || tr('Rifai il turno {n}', { n: round.number });
  }

  async function redoRound(round) {
    const reported = round.pairings.filter((p) => p.report_status === 'pending').length;
    const lines = [`${redoLabel(round)}?`,
      tr('Gli abbinamenti, anche quelli scritti a mano, si rifanno con i risultati e gli iscritti di adesso. Il timer torna fermo, e chi cambia tavolo o avversario riceve l\'avviso.')];
    if (reported) lines.push(tr('Risultati segnati dai giocatori e non ancora confermati: {n}. Si perdono.', { n: reported }));
    if ((round.phase || 'swiss') !== 'swiss') lines.push(tr('Chi esce dal tabellone non riceve nessun avviso: diglielo tu.'));
    if (!window.confirm(lines.join('\n\n'))) return;
    const seats = (r) => r.pairings
      .map((p) => `${p.table_number}:${seatsOf(p).map((s) => s.id).sort()}`).sort().join();
    try {
      const redone = await apiFetch(`/tournaments/${tid}/rounds/regenerate`,
        { method: 'POST', body: JSON.stringify({ round_id: round.id }) });
      activeRoundId = redone.id;
      toast(seats(redone) === seats(round)
        ? tr('Turno rifatto: gli abbinamenti sono gli stessi di prima.')
        : tr('Turno rifatto: gli abbinamenti sono cambiati.'));
    } catch (e) { toast('Errore: ' + e.message); }
    await refresh();
  }

  /* Un risultato corretto non tocca il turno già abbinato, e nessuno se ne
     accorgeva: il 14/12/2026 le semifinali sono rimaste col giocatore sbagliato. */
  function warnedRound() {
    const round = isClosed() ? null : roundToWarnAbout(rounds);
    return round && !leftAsIs.has(round.id) ? round : null;
  }

  let outdatedShown = '';
  function renderOutdated() {
    const box = el('outdated');
    const round = warnedRound();
    let html = '';
    if (round) {
      const open = round === rounds.at(-1) && !round.pairings.some(isDecided);
      let advice;
      if (!open && (round.phase || 'swiss') === 'swiss') {
        advice = tr('Il turno ha già dei risultati e non si può più rifare. Vai avanti così: la classifica è già corretta e il prossimo turno ne tiene conto.');
      } else if (!open) {
        advice = tr('Il turno ha già dei risultati e non si può più rifare: nel tabellone va avanti chi è già stato abbinato. Se la correzione era sbagliata, rimetti il risultato di prima con "Modifica".');
      } else if (canRedo(round)) {
        advice = tr('Gli incontri possono essere sbagliati: rifai il turno prima che si giochi.');
      } else {
        advice = tr('Gli incontri possono essere sbagliati: prima di giocare, l\'organizzatore o il capojudge deve rifare il turno.');
      }
      html = `<div class="bo-warning ctl-outdated">
        <span class="bo-warning-icon" aria-hidden="true">⚠</span>
        <span class="bo-warning-text"><strong>${esc(tr('{turno}: un risultato è stato corretto dopo gli abbinamenti.', { turno: roundName(round) }))}</strong>
          ${esc(advice)}</span>
        <span class="ctl-outdated-actions">
          ${canRedo(round) ? `<button class="primary" data-action="redo" type="button">${esc(redoLabel(round))}</button>` : ''}
          <button class="mini-button" data-action="leave" type="button">${esc(open ? tr('Lascia così') : tr('Ho capito'))}</button>
        </span>
      </div>`;
    }
    // Solo quando cambia: il giro dei 4 secondi farebbe rileggere l'avviso ai lettori di schermo.
    const key = `${round?.id}|${html}`;
    if (key === outdatedShown) return;
    outdatedShown = key;
    box.innerHTML = html;
    box.querySelector('[data-action="redo"]')?.addEventListener('click', () => redoRound(round));
    box.querySelector('[data-action="leave"]')?.addEventListener('click', () => { leftAsIs.add(round.id); render(); });
  }

  /* Il turno si scrive a mano per copiarlo da EventLink: quello in corso, se
     `round` c'è, altrimenti il prossimo, che nessuno vede finché non si salva. */
  async function openHandPairings(round = null) {
    let data;
    try {
      data = await apiFetch(`/tournaments/${tid}/rounds/board${round ? `?round_id=${round.id}` : ''}`);
    } catch (e) { toast('Errore: ' + e.message); return; }
    if (!alive) return;

    async function save(pairings, force = false) {
      const body = JSON.stringify({ number: data.number, pairings });
      try {
        const saved = round
          ? await apiFetch(`/tournaments/${tid}/rounds/${round.id}/pairings`, { method: 'PUT', body })
          : await apiFetch(`/tournaments/${tid}/rounds/by-hand${force ? '?force=true' : ''}`, { method: 'POST', body });
        activeRoundId = saved.id;
      } catch (e) {
        // Oltre i turni svizzeri previsti il backend chiede conferma, come per "Genera".
        if (round || force || !String(e.message).includes('EXTRA_SWISS_ROUND')) throw e;
        const msg = e.message.replace(/^EXTRA_SWISS_ROUND:\s*/, '');
        return window.confirm(`${msg}\n\n${tr('Creare comunque un turno in più?')}`) ? save(pairings, true) : false;
      }
      toast(tr('Abbinamenti salvati.'));
      await refresh();
      return true;
    }

    openPairingBoard(host, {
      title: tr('Turno {n}', { n: data.number }),
      data,
      size: tournament?.table_size,
      played: playedPairs(rounds, data.number),
      onSave: (pairings) => save(pairings),
    });
  }

  /* Il tabellone del taglio finale: una colonna per turno, dai quarti alla
     finale. Compare solo quando c'è, e resta aperto: in sala è quello che
     tutti guardano. */
  function renderBracket() {
    const box = el('bracketBox');
    if (!box) return;
    if (!bracket.length) { box.style.display = 'none'; return; }
    box.style.display = '';

    const perTurno = new Map();
    for (const m of bracket) {
      if (!perTurno.has(m.round_number)) perTurno.set(m.round_number, []);
      perTurno.get(m.round_number).push(m);
    }
    const colonne = [...perTurno.entries()].sort((a, b) => a[0] - b[0]).map(([numero, partite]) => {
      const titolo = { 1: tr('Finale'), 2: tr('Semifinali'), 4: tr('Quarti'), 8: tr('Ottavi') }[bracketStep(tournament, partite.length)]
        || tr('Turno {n}', { n: numero });
      // Già in ordine di tabellone: il numero del tavolo (uno fisso, un bye) non c'entra.
      const righe = partite.map((m) => {
        const vinto = (nome) => (m.winner && m.winner === nome ? ' won' : '');
        if (m.players?.length) {
          return `<div class="br-match">${m.players.map((nome) => `<div class="br-side${vinto(nome)}">${esc(nome)}</div>`).join('')}</div>`;
        }
        return `<div class="br-match">
          <div class="br-side${vinto(m.player_a)}">${esc(m.player_a || '—')}<span>${m.match_wins_a}</span></div>
          <div class="br-side${vinto(m.player_b)}">${esc(m.player_b || 'BYE')}<span>${m.match_wins_b}</span></div>
        </div>`;
      }).join('');
      return `<div class="br-col"><h4>${esc(titolo)}</h4>${righe}</div>`;
    }).join('');
    el('bracket').innerHTML = `<div class="br-grid">${colonne}</div>`;
  }

  /* Nel taglio finale "Round 5" non dice niente: quello che serve sapere è a
     che punto del tabellone si è, e lo dicono i tavoli ancora in gioco. */
  function roundName(round) {
    const fase = round.phase || 'swiss';
    if (fase === 'swiss') return tr('Turno {n}', { n: round.number });
    // Anche i bye: con 5 giocatori si gioca un match solo, ma sono i quarti.
    const partite = (round.pairings || []).length;
    return { 1: tr('Finale'), 2: tr('Semifinali'), 4: tr('Quarti'), 8: tr('Ottavi') }[bracketStep(tournament, partite)]
      || tr('Top {n}', { n: partite * 2 });
  }

  /* Com'è messo un tavolo, e cosa può farci chi guarda. Il disegno è in console-tables.js. */
  function tableView(round, p, points) {
    const final = resultOf(p);
    const proposed = !final && p.report_status === 'pending';
    const isEditing = Boolean(final) && editing.has(String(p.id));
    const state = isEditing ? 'editing' : final ? 'done' : proposed ? 'proposed' : 'open';
    // A torneo chiuso un risultato lo scrive solo chi organizza.
    const canWrite = isEditing || (state === 'open' && (!isClosed() || canCorrect()));
    // I punteggi possibili dipendono dal formato del torneo; nei playoff al meglio di 3.
    const scores = scoresFor(tournament?.best_of, {
      playoff: (round.phase || 'swiss') !== 'swiss',
      intentionalDraws: tournament?.allow_intentional_draws !== false,
    });
    if (final && !scores.includes(final)) scores.push(final);   // uno già salvato si vede comunque
    // Se il risultato c'è, il tavolo è chiuso qualunque cosa dica table_status.
    const status = final ? 'done' : p.report_status === 'conflict' ? 'disputed' : (p.table_status || 'playing');
    return {
      state,
      status,
      statusLabel: { called: tr('chiamato'), attention: tr('serve judge'), disputed: tr('contestato') }[status] || '',
      score: final || (proposed ? reportOf(p) : ''),
      choices: canWrite ? resultChoices(scores) : null,
      points,
      endsAt: round.ends_at,
      mine: String(p.assigned_judge_id || '') === String(myUserId),
      canConfirm: canConfirm(),
      canCorrect: canCorrect(),
      canJudge: canJudge(),
      canWithdraw: !isClosed(),
      toolsOpen: canJudge() && (judgeView || String(p.id) === String(penaltiesFor)),
      // Il segno di spunta dice che quella lista è già stata controllata: senza,
      // due judge rifanno lo stesso deck check e si perde tempo di turno.
      checked: (rid) => deckChecks.some((c) => String(c.registration_id) === String(rid)),
    };
  }

  /* Un referto per volta, e in fretta.

     Prima ogni risultato rileggeva sei endpoint e ridisegnava tutto: con
     quaranta tavoli da riportare sembrava che la pagina si ricaricasse a ogni
     clic. La rotta restituisce già il turno aggiornato, quindi si sostituisce
     quello e si ridisegna; classifica e tabellone si aggiornano dopo, senza
     far aspettare chi sta inserendo. */
  async function submitResult(pairingId, score, isCorrection) {
    if (!score) return;
    editing.delete(String(pairingId));
    pickingSince = 0;   // la scelta è fatta: la tendina si può ridisegnare
    sending += 1;
    // Subito spenti: un secondo tocco mentre il primo viaggia sarebbe un altro risultato.
    const card = el('tables').querySelector(`[data-table="${pairingId}"]`);
    card?.classList.add('sending');
    // Un pulsante spento perde il fuoco: chi usa la tastiera resta sulla scheda.
    if (card?.contains(document.activeElement)) card.focus({ preventScroll: true });
    card?.querySelectorAll('button, select').forEach((control) => { control.disabled = true; });
    tablesShown = null;
    let travelling = true;
    const landed = () => { if (travelling) { travelling = false; sending -= 1; sent += 1; } };
    const path = isCorrection ? `/pairings/${pairingId}/correct` : `/pairings/${pairingId}/result`;
    try {
      const aggiornato = await apiFetch(`/tournaments/${tid}${path}`, {
        method: 'PATCH', body: JSON.stringify(resultBody(score)),
      });
      // Solo questo tavolo: due risultati insieme possono rispondere in ordine inverso,
      // e il turno intero del primo cancellerebbe il secondo.
      const same = (p) => String(p.id) === String(pairingId);
      const saved = aggiornato.pairings.find(same);
      rounds = rounds.map((r) => (String(r.id) === String(aggiornato.id)
        ? { ...r, pairings: r.pairings.map((p) => (same(p) && saved ? saved : p)) } : r));
      landed();
      render();
      // In finale una patta non esiste: il server l'ha già data al meglio classificato.
      const seeded = score === 'w0' && saved?.winner_seat && seatsOf(saved)[saved.winner_seat - 1];
      toast(seeded ? tr('Patta in finale: vince {nome}, il meglio classificato.', { nome: seeded.name })
        : isCorrection ? tr('Risultato corretto.') : tr('Risultato registrato.'));
      if (!isCorrection) { refreshDerived(); return; }
      leftAsIs.clear();   // una correzione nuova merita un avviso nuovo
      await refresh();    // può aver toccato il turno dopo: lo dice il server
    } catch (e) {
      landed();
      toast('Errore: ' + e.message);
      await refresh();   // non si sa più com'è messo il tavolo: si rilegge
    }
  }

  /* Classifica e tabellone cambiano a ogni risultato, ma non servono subito:
     si aggiornano per conto loro e la schermata si ridisegna quando arrivano. */
  let derivedPending = null;
  function refreshDerived() {
    if (!alive) return;
    clearTimeout(derivedPending);
    derivedPending = setTimeout(async () => {
      const [s, b] = await Promise.all([
        apiFetch(`/tournaments/${tid}/standings`).catch(() => null),
        apiFetch(`/tournaments/${tid}/bracket`).catch(() => null),
      ]);
      if (s) standings = s;
      if (b) bracket = b;
      render();
    }, 600);
  }

  /* In cima ai tavoli: che turno è, quanti ne mancano e cosa si fa dopo. */
  function renderBoard(round) {
    const { left, total } = tablesLeft(round?.pairings);
    const planned = plannedSwissRounds(tournament, rounds);
    // A squadre i turni previsti si contano sulle squadre, che qui non si vedono.
    const counted = round && (round.phase || 'swiss') === 'swiss' && ['swiss', 'swiss_topcut', 'round_robin'].includes(tournament?.structure)
      && (tournament.swiss_rounds || !inTeams()) && round.number <= planned;
    el('roundTitle').textContent = !round ? '' : counted ? tr('Turno {n} di {tot}', { n: round.number, tot: planned }) : roundName(round);
    // Di un torneo chiuso il conto non serve: non si gioca più niente.
    const counting = total > 0 && !isClosed();
    let label = counting ? matchesLeftText(left, total) : '';
    // Senza nemmeno un caricamento riuscito non si sa: lo dice già "Connessione persa".
    if (!round && lastGood) {
      label = tournament?.status === 'running'
        ? tr('Nessun turno: generalo, o scrivi a mano gli abbinamenti.')
        : tr('Il torneo non è ancora iniziato.');
    }
    // Solo quando cambia: riscriverlo ogni quattro secondi lo farebbe rileggere ad alta voce.
    if (el('roundLabel').textContent !== label) el('roundLabel').textContent = label;
    el('board').classList.toggle('complete', counting && !left);
    el('progress').parentElement.style.display = counting ? '' : 'none';
    el('progress').style.width = total ? `${((total - left) / total) * 100}%` : '0';
  }

  /* I tavoli si riscrivono solo se è cambiato qualcosa, e chi usa la tastiera
     ritrova il fuoco dov'era, o sulla scheda se quel pulsante non c'è più. */
  let tablesShown = null;
  function drawTables(html) {
    const box = el('tables');
    if (html === tablesShown) return false;
    const focused = box.contains(document.activeElement) ? document.activeElement : null;
    const table = focused?.closest('[data-table]')?.dataset.table;
    const same = focused && ['action', 'pid', 'rid', 'kind', 'score', 'min']
      .filter((key) => focused.dataset[key] !== undefined).map((key) => `[data-${key}="${focused.dataset[key]}"]`).join('');
    box.innerHTML = html;
    tablesShown = html;
    if (table) (((same && box.querySelector(same)) || box.querySelector(`[data-table="${table}"]`)))?.focus({ preventScroll: true });
    return true;
  }

  const finishedTables = () => new Set(rounds.flatMap((r) => r.pairings.filter((p) => p.result).map((p) => String(p.id))));

  /* I pulsanti sopra i tavoli dell'ultimo turno. Al primo risultato si spengono e restano
     dove sono: togliendoli, tutte le schede salivano mentre si toccava il tavolo dopo. */
  function pairingTools(round) {
    if (judgeView || isClosed() || !canRunRounds() || String(round.id) !== String(rounds.at(-1)?.id)) return '';
    const button = (action, usable, label, title) => `<button class="mini-button" data-action="${action}" type="button"
      title="${esc(usable ? title : tr('Si può solo finché nessun tavolo ha un risultato'))}"${usable ? '' : ' disabled'}>${esc(label)}</button>`;
    return [
      canPairByHand() && button('hand-edit', canEditPairings(round), tr('Cambia gli abbinamenti'), ''),
      round !== warnedRound() && button('redo', canRedo(round), `↻ ${redoLabel(round)}`,
        tr('Rifà gli abbinamenti di questo turno con i risultati e gli iscritti di adesso')),
    ].filter(Boolean).join('');
  }

  function render() {
    if (!alive) return;   // la risposta è arrivata dopo che si è cambiata scheda
    drawLater = pressing;
    if (pressing) return;
    const round = activeRound();
    const tabs = el('tabs');
    tabs.innerHTML = rounds.map((r) =>
      `<button class="ctl-tab${String(r.id) === String(activeRoundId) ? ' active' : ''}" data-round="${r.id}" type="button">${esc(roundName(r))}</button>`
    ).join('') + `<button class="ctl-tab judge${judgeView ? ' active' : ''}" data-el="judgeToggle" type="button">Judge</button>`;

    tabs.querySelectorAll('[data-round]').forEach((b) =>
      b.addEventListener('click', () => { activeRoundId = b.dataset.round; judgeDone = finishedTables(); render(); }));
    el('judgeToggle').addEventListener('click', () => { judgeView = !judgeView; judgeDone = finishedTables(); render(); });

    const box = el('standings');
    if (box) {
      box.innerHTML = standings.length
        ? `<div class="table-scroll ctl-standings"><table class="bo">
             <thead><tr><th>#</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Punti'))}</th><th>${esc(tr('Record'))}</th></tr></thead>
             <tbody>${standings.map((s) => `<tr>
               <td>${s.position ?? '—'}</td><td>${esc(s.name || '')}${s.dropped ? ` <span class="muted">${esc(tr('ritirato'))}</span>` : ''}</td>
               <td>${s.points ?? 0}</td><td>${esc(s.record || '')}</td></tr>`).join('')}</tbody>
           </table></div>`
        : `<p class="empty">${esc(tr('Ancora nessun risultato.'))}</p>`;
    }

    renderBracket();
    renderOutdated();

    renderBoard(round);
    renderLifecycle();

    const tables = el('tables');
    if (!round) { drawTables(''); return; }

    // I punti di adesso: su un turno vecchio, o nel tabellone, direbbero un'altra cosa.
    // Al primo turno sono tutti a zero.
    const points = round.number > 1 && onLastRound() && (round.phase || 'swiss') === 'swiss'
      ? new Map(standings.map((s) => [s.registration_id, s.points ?? 0])) : null;
    const pairings = round.pairings
      // Il judge non vede i tavoli già finiti; quelli che finiscono adesso restano al loro posto.
      .filter((p) => p.player_b && !(judgeView && p.result && judgeDone.has(String(p.id))))
      .sort((a, b) => a.table_number - b.table_number);

    const tools = pairingTools(round);
    const drawn = drawTables([
      tools && `<div class="ctl-pairing-tools">${tools}</div>`,
      pairings.length && `<div class="ctl-grid">${pairings.map((p) => tableCard(p, tableView(round, p, points))).join('')}</div>`,
      judgeView && !pairings.length && `<p class="empty">${esc(tr('Tutti i tavoli hanno un risultato.'))}</p>`,
      !judgeView && byeRow(round.pairings.filter((p) => !p.player_b)),
    ].filter(Boolean).join(''));
    tick();   // il tempo subito: i tavoli nascono senza, e lampeggiavano a ogni giro
    if (!drawn) return;

    tables.querySelectorAll('[data-action="toggle-penalties"]').forEach((btn) =>
      btn.addEventListener('click', () => {
        penaltiesFor = String(penaltiesFor) === btn.dataset.pid ? null : btn.dataset.pid;
        render();
      }));
    tables.querySelectorAll('[data-action="confirm-report"]').forEach((btn) =>
      btn.addEventListener('click', () => call(
        () => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/confirm-report`, { method: 'POST' }),
        tr('Referto confermato.'))));
    tables.querySelector('[data-action="hand-edit"]')?.addEventListener('click', () => openHandPairings(activeRound()));
    tables.querySelector('[data-action="redo"]')?.addEventListener('click', () => redoRound(activeRound()));

    // Correggere un risultato già bloccato passa da /correct (registro); scriverlo, da /result.
    const send = (pid, score) => {
      const now = activeRound()?.pairings.find((p) => String(p.id) === pid);
      if (editing.has(pid) && now && score === resultOf(now)) { editing.delete(pid); render(); return; }
      submitResult(pid, score, editing.has(pid));
    };
    tables.querySelectorAll('[data-action="score"]').forEach((btn) =>
      btn.addEventListener('click', () => send(btn.dataset.pid, btn.dataset.score)));
    tables.querySelectorAll('[data-action="result"]').forEach((sel) =>
      sel.addEventListener('change', () => send(sel.dataset.pid, sel.value)));
    tables.querySelectorAll('[data-action="cancel-edit"]').forEach((btn) =>
      btn.addEventListener('click', () => { editing.delete(btn.dataset.pid); render(); }));
    tables.querySelectorAll('[data-action="edit"]').forEach((btn) =>
      btn.addEventListener('click', () => { editing.add(btn.dataset.pid); render(); }));
    tables.querySelectorAll('[data-action="extend-table"]').forEach((btn) =>
      btn.addEventListener('click', () => call(
        () => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/extend`,
          { method: 'PATCH', body: JSON.stringify({ minutes: +btn.dataset.min }) }),
        `+${btn.dataset.min} minuti al tavolo.`)));
    tables.querySelectorAll('[data-action="assign"]').forEach((btn) =>
      btn.addEventListener('click', () => call(
        () => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/assign`,
          { method: 'PATCH', body: JSON.stringify({ user_id: myUserId }) }), 'Tavolo preso.')));
    tables.querySelectorAll('[data-action="unassign"]').forEach((btn) =>
      btn.addEventListener('click', () => call(
        () => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/assign`,
          { method: 'PATCH', body: JSON.stringify({ user_id: null }) }), 'Tavolo liberato.')));
    tables.querySelectorAll('[data-action="cycle-status"]').forEach((btn) =>
      btn.addEventListener('click', () => call(
        () => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/status`,
          { method: 'PATCH', body: JSON.stringify({ status: btn.dataset.next }) }), 'Stato aggiornato.')));
    tables.querySelectorAll('[data-action="deck-check"]').forEach((btn) =>
      btn.addEventListener('click', () => openDeckCheck(+btn.dataset.rid, btn.dataset.name)));
    tables.querySelectorAll('[data-action="no-show"]').forEach((btn) =>
      btn.addEventListener('click', () => {
        const name = btn.dataset.name;
        if (!confirm(tr('{nome} non si è presentato: sconfitta a tavolino?', { nome: name }))) return;
        const drop = confirm(tr('Ritirare {nome} dal torneo? Se resta, al prossimo turno viene abbinato di nuovo.', { nome: name }));
        call(() => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/tardiness`, {
          method: 'POST',
          body: JSON.stringify({ registration_id: +btn.dataset.rid, penalty: 'match_loss', drop }),
        }), drop ? tr('Sconfitta a tavolino, giocatore ritirato.') : tr('Sconfitta a tavolino assegnata.'));
      }));
    tables.querySelectorAll('[data-action="withdraw-loss"]').forEach((btn) =>
      btn.addEventListener('click', () => {
        if (!confirm(tr('Togliere la sconfitta a tavolino a {nome}? Torna in partita. Se risulta ritirato, si reintegra dai Giocatori.', { nome: btn.dataset.name }))) return;
        call(() => apiFetch(`/tournaments/${tid}/pairings/${btn.dataset.pid}/lost-seats/${btn.dataset.rid}`, { method: 'DELETE' }),
          tr('Sconfitta tolta.'));
      }));
    tables.querySelectorAll('[data-action="penalty"]').forEach((btn) =>
      btn.addEventListener('click', () => {
        const label = btn.dataset.kind === 'game_loss' ? 'Game Loss' : 'Warning';
        call(() => apiFetch(`/tournaments/${tid}/penalties`, {
          method: 'POST',
          body: JSON.stringify({
            registration_id: +btn.dataset.rid,
            round_id: activeRound()?.id || null,
            kind: btn.dataset.kind,
          }),
        }), `${label} assegnato.`);
      }));
  }

  /* ── Deck check ────────────────────────────────────────── */

  const DC_RESULTS = [
    { value: 'ok',        label: 'Regolare' },
    { value: 'minor',     label: 'Discrepanza lieve' },
    { value: 'major',     label: 'Errore grave' },
    { value: 'not_found', label: 'Lista assente' },
  ];

  /* La dialog la crea il modulo: la console si monta in due pagine diverse e
     non puo contare sul markup di nessuna delle due. */
  function openDeckCheck(registrationId, playerName) {
    let dlg = host.querySelector('.dc-dialog');
    if (!dlg) {
      dlg = document.createElement('dialog');
      dlg.className = 'dc-dialog bo-dialog';
      host.appendChild(dlg);
    }
    const storico = deckChecks
      .filter((c) => String(c.registration_id) === String(registrationId))
      .map((c) => `<li>${esc(DC_RESULTS.find((r) => r.value === c.result)?.label || c.result)}
        ${c.round_number ? `· turno ${c.round_number}` : ''}
        ${c.note ? `· ${esc(c.note)}` : ''}
        <small style="color:var(--muted)">— ${esc(c.judge_name)}</small></li>`).join('');

    dlg.innerHTML = `
      <form method="dialog" class="modal">
        <header>
          <div><span class="eyebrow">Deck check</span><h2>${esc(playerName)}</h2></div>
          <button class="icon-button" value="cancel" formnovalidate>&times;</button>
        </header>
        <label>Esito<select data-el="dcResult">
          ${DC_RESULTS.map((r) => `<option value="${r.value}">${esc(r.label)}</option>`).join('')}
        </select></label>
        <label>Nota<input data-el="dcNote" maxlength="500" placeholder="Carta mancante, lista illeggibile…" /></label>
        ${storico ? `<h3 style="margin:16px 0 6px;font-size:.9rem">${esc(tr('Controlli precedenti'))}</h3>
          <ul style="margin:0;padding-left:18px;font-size:.85rem;line-height:1.7">${storico}</ul>` : ''}
        <menu>
          <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
          <button class="primary" data-el="dcSave" type="button">${esc(tr('Registra'))}</button>
        </menu>
      </form>`;
    dlg.showModal();
    dlg.querySelector('[data-el="dcSave"]').addEventListener('click', async () => {
      try {
        await apiFetch(`/tournaments/${tid}/deck-checks`, {
          method: 'POST',
          body: JSON.stringify({
            registration_id: registrationId,
            result: dlg.querySelector('[data-el="dcResult"]').value,
            note: dlg.querySelector('[data-el="dcNote"]').value.trim(),
          }),
        });
        dlg.close();
        toast('Deck check registrato.');
        await refresh();
      } catch (e) { toast('Errore: ' + e.message); }
    });
  }

  /* ── Countdown ─────────────────────────────────────────── */

  function tick() {
    const round = activeRound();
    const clock = el('clock');
    if (round?.ends_at) {
      const rem = (new Date(round.ends_at) - Date.now()) / 1000;
      clock.textContent = fmt(rem);
      clock.className = 'ctl-clock ' + (rem <= 0 ? 'over' : rem <= 60 ? 'warning last-minute' : rem <= 300 ? 'warning' : '');
    } else {
      clock.textContent = '--:--';
      clock.className = 'ctl-clock idle';
    }
    host.querySelectorAll('.tbl-clock[data-ends]').forEach((span) => {
      const end = new Date(span.dataset.ends).getTime() + (+span.dataset.extra) * 1000;
      const rem = (end - Date.now()) / 1000;
      span.textContent = fmt(rem);
      span.classList.toggle('over', rem <= 0);
    });
  }

  /* ── Avvio ─────────────────────────────────────────────── */

  const extend = (min) => apiFetch(`/tournaments/${tid}/timer/extend`,
    { method: 'POST', body: JSON.stringify({ minutes: min }) });

  el('restart').addEventListener('click', () => call(
    () => apiFetch(`/tournaments/${tid}/timer/restart`,
      { method: 'POST', body: JSON.stringify({ minutes: +el('minutes').value || 50 }) }), 'Timer avviato.'));
  el('stop').addEventListener('click', () => call(
    () => apiFetch(`/tournaments/${tid}/timer/stop`, { method: 'POST' }), 'Timer fermato.'));
  el('extend5').addEventListener('click', () => call(() => extend(5), '+5 minuti al turno.'));
  el('extend10').addEventListener('click', () => call(() => extend(10), '+10 minuti al turno.'));
  el('start').addEventListener('click', () => startTournament(false));
  el('startHand').addEventListener('click', () => startTournament(true));
  el('genRound').addEventListener('click', () => genRound());
  el('handRound').addEventListener('click', () => openHandPairings());
  el('closeTournament').addEventListener('click', closeTournament);
  el('reopen').addEventListener('click', reopenTournament);

  refresh();
  const poll = setInterval(() => refresh({ polling: true }), 4000);   // riallinea con chi lavora da altri dispositivi
  const beat = setInterval(tick, 250);       // countdown fluido, senza chiamate

  return {
    tournamentId: tid,
    destroy() {
      alive = false;
      clearTimeout(derivedPending);
      host.removeEventListener('pointerdown', onPress);
      host.removeEventListener('click', onClick, true);
      for (const type of ['pointerup', 'pointercancel']) document.removeEventListener(type, onRelease);
      host.querySelector('.dc-dialog')?.close();
      host.querySelector('.hand-dialog')?.close();
      clearInterval(poll);
      clearInterval(beat);
      host.innerHTML = '';
    },
  };
}
