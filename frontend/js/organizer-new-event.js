/**
 * organizer-new-event.js — Creare un torneo: il modulo di "Nuovo evento", i
 * modelli e la serie che ripete un torneo già fatto.
 *
 * Il calendario da un file sta in organizer-import.js.
 */
import { EVENT_TYPES, RELS, toast } from './catalog.js';
import { cityInput } from './city-input.js';
import { esc } from './escape.js';
import { bindFormatPicker, formatOptions, formatPicker, formatValue, setFormatValue } from './formats.js';
import { loadGames } from './games.js';
import { t as tr } from './i18n.js';
import { $, apiFetch, capForRoundRobin, fmtDate, loadTournaments, openEvent, render, tournaments } from './organizer-common.js';
import { bindOnline, fillLocationChoices, onlineBody } from './organizer-place.js';

/* Dalla home, "Crea questo torneo": il modulo si apre con le scelte già scritte. */
export async function newEventFromHome(params) {
  history.replaceState(null, '', location.pathname);   // ricaricando non si riapre
  openNewEventDialog();
  await loadGames();   // i formati della tendina arrivano da lì
  if (params.get('formato')) { setFormatValue('nFormat', params.get('formato')); syncFour(); }
  if (params.get('giocatori')) $('#nCap').value = params.get('giocatori');
  if (params.get('ora')) $('#nTime').value = params.get('ora');
}

export function openNewEventDialog() {
  const dlg = $('#newEventDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header>
        <div><span class="eyebrow">Evento</span><h2>${esc(tr('Nuovo evento'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button>
      </header>
      <div class="bo-grid">
        <label style="grid-column:1/-1" id="nTemplateWrap" hidden>${esc(tr('Parti da un modello'))}
          <span style="display:flex;gap:8px;align-items:center">
            <select id="nTemplate" style="flex:1"></select>
            <button class="mini-button" id="nTemplateDel" type="button"
                    style="color:var(--danger)">${esc(tr('Elimina modello'))}</button>
          </span>
        </label>
        <label>Nome<input id="nName" required placeholder="RCQ Modern" /></label>
        <label id="nGameWrap">${esc(tr('Gioco'))}<select id="nGame"></select></label>
        <label>Formato${formatPicker('nFormat', ['Modern'], 'Modern')}</label>
        <label class="bo-check" id="nFourWrap" style="grid-column:1/-1" hidden><input id="nFour" type="checkbox" /> ${esc(tr('Tavoli da quattro giocatori'))}</label>
        <label>Tipo evento<select id="nType">
          ${EVENT_TYPES.map(t => `<option value="${t.value}">${esc(t.label)}</option>`).join('')}
        </select></label>
        <label>Livello (REL)<select id="nRel">
          ${RELS.map(r => `<option ${r === 'Competitive' ? 'selected' : ''}>${esc(r)}</option>`).join('')}
        </select></label>
        <div id="nPlace" style="display:contents">
          <label style="grid-column:1/-1;display:none" id="nLocationWrap">${esc(tr('Sede'))}<select id="nLocation"></select></label>
          <label id="nVenueWrap">Luogo<input id="nVenue" maxlength="180" placeholder="${esc(tr('Nome del locale'))}" /></label>
          <label id="nCityWrap">${esc(tr('Città'))}<input id="nCity" maxlength="120" placeholder="Milano" /></label>
        </div>
        <label class="bo-check" style="grid-column:1/-1"><input id="nOnline" type="checkbox"  /> ${esc(tr('Torneo online (MTG Arena, Magic Online, SpellTable…)'))}</label>
        <div class="bo-pair" id="nOnlineFields" style="display:none">
          <label id="nPlatformWrap">${esc(tr('Piattaforma'))}<select id="nPlatform"></select></label>
          <label id="nLinkWrap">${esc(tr('Link per gli iscritti'))}<input id="nLink" type="url" placeholder="${esc(tr('Discord, SpellTable… https://'))}" value="" /></label>
        </div>
        <label>Data<input id="nDate" type="date" required /></label>
        <label>Orario inizio<input id="nTime" type="time" required value="20:00" /></label>
        <label>Capienza<input id="nCap" type="number" min="2" value="64" /></label>
        <label>Quota €<input id="nFee" type="number" min="0" step="0.01" value="25" /></label>
      </div>
      <details class="bo-more">
        <summary>${esc(tr('Opzioni avanzate'))}</summary>
        <div class="bo-grid" style="margin-top:10px">
          <label class="bo-check"><input id="nDeck" type="checkbox" checked /> Lista obbligatoria</label>
          <label class="bo-check"><input id="nAtEvent" type="checkbox" checked /> Pagamento al banco</label>
          <label class="bo-check pay-online pay-stripe"><input id="nStripe" type="checkbox" /> Online Stripe</label>
          <label class="bo-check pay-online pay-paypal"><input id="nPaypal" type="checkbox" /> Online PayPal</label>
          <p class="muted pay-connect">${esc(tr('Per farti pagare con carta, collega Stripe nella sezione Negozio.'))}</p>
          <label class="bo-check"><input id="nPairPub" type="checkbox" checked /> Abbinamenti pubblici</label>
          <label class="bo-check"><input id="nStandPub" type="checkbox" checked /> Classifica pubblica</label>
          <label class="bo-check"><input id="nDeckPub" type="checkbox" checked /> Liste pubbliche a fine torneo</label>
          <label class="bo-check"><input id="nIds" type="checkbox" checked /> ${esc(tr('Patte intenzionali'))}</label>
          <label class="bo-check span-2"><input id="nRobin" type="checkbox" /> ${esc(tr('Girone: tutti contro tutti, da 3 a 8 giocatori'))}</label>
          <label class="span-2">${esc(tr('ID evento (EventLink)'))}<input id="nSanction" maxlength="60" placeholder="${esc(tr('se è un evento ufficiale'))}" /></label>
          <!-- Match in svizzera e formula non si scelgono più: tolti
               dalla creazione il 24/11/2026 e dalle Impostazioni il 25/11.
               Restano nascosti i due valori che il gioco o un modello possono
               portare: il formato dei match e la grandezza delle squadre. -->
          <input id="nBestOf" type="hidden" value="" />
          <input id="nTeam" type="hidden" value="1" />
        </div>
      </details>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="nSubmit" type="button">${esc(tr('Crea evento'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#nSubmit').addEventListener('click', createTournament);
  fillGameChoices();
  fillLocationChoices('#nLocation', '#nLocationWrap', '#nVenueWrap, #nCityWrap', null);
  bindFormatPicker('nFormat');
  for (const field of ['#nFormat', '#nFormatAltro']) $(field).addEventListener('change', () => syncFour());
  for (const box of ['#nFour', '#nRobin']) $(box).addEventListener('change', syncRobin);
  cityInput($('#nCity'));
  bindOnline('n', $('#nGame').value || 'mtg', '');
  // I modelli si legano qui una volta sola: la tendina si ricarica, gli ascolti no.
  $('#nTemplate').addEventListener('change', () => {
    const scelto = _templates.find((m) => String(m.id) === $('#nTemplate').value);
    if (scelto) applyTemplate(scelto.payload || {});
  });
  $('#nTemplateDel').addEventListener('click', deleteTemplate);
  fillTemplateChoices();
}

/* ── Modelli di torneo ───────────────────────────────────────
   "Duplica" copia il venerdì scorso; un modello serve a settembre, quando il
   torneo di giugno non si trova più nell'elenco. */

let _templates = [];

async function fillTemplateChoices() {
  try {
    _templates = await apiFetch('/tournaments/templates');
  } catch { _templates = []; }
  const wrap = $('#nTemplateWrap');
  if (!wrap) return;
  wrap.hidden = !_templates.length;   // senza modelli, una tendina vuota è solo rumore
  $('#nTemplate').innerHTML = `<option value="">${esc(tr('— nessuno —'))}</option>`
    + _templates.map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join('');
}

/** Riempie il modulo con le impostazioni del modello. La data resta vuota: è
    l'unica cosa che un modello non può sapere. */
async function applyTemplate(p) {
  const testo = (sel, val) => { if (val != null && val !== '') $(sel).value = val; };
  const segno = (sel, val) => { if (val != null) $(sel).checked = !!val; };
  testo('#nName', p.name);
  if (p.game) {
    $('#nGame').value = p.game;
    $('#nGame').dispatchEvent(new Event('change'));   // il gioco rifà i formati
  }
  setFormatValue('nFormat', p.format);
  syncFour(p.table_size === 4);
  $('#nRobin').checked = p.structure === 'round_robin';
  testo('#nType', p.event_type);
  testo('#nRel', p.rules_enforcement_level);
  testo('#nTime', p.start_time);
  testo('#nCap', p.capacity);
  $('#nFee').value = ((p.entry_fee_cents || 0) / 100).toFixed(2);
  testo('#nLocation', p.location_id);
  testo('#nVenue', p.venue);
  testo('#nCity', p.city);
  segno('#nOnline', p.is_online);
  // bindOnline riempie le piattaforme del gioco e sceglie quella del modello,
  // poi mostra o nasconde la sede: va dopo la casella, non prima.
  await bindOnline('n', p.game || $('#nGame').value || 'mtg', p.online_platform || '');
  testo('#nLink', p.online_link);
  segno('#nDeck', p.decklist_required);
  segno('#nAtEvent', p.pay_at_event);
  segno('#nStripe', p.pay_stripe);
  segno('#nPaypal', p.pay_paypal);
  segno('#nPairPub', p.pairings_public);
  segno('#nStandPub', p.standings_public);
  segno('#nDeckPub', p.decklists_public);
  testo('#nSanction', p.sanction_id);
  testo('#nBestOf', p.best_of);
  segno('#nIds', p.allow_intentional_draws);
  testo('#nTeam', p.team_size);
  syncRobin();
}

/** Quello che il modello scelto porta e il modulo non mostra: struttura, turni, check-in,
    minuti per turno, rimborsi… Il resto lo decide il modulo, che passa sopra. */
function keptFromTemplate(tableSize, type) {
  const chosen = _templates.find((m) => String(m.id) === $('#nTemplate').value)?.payload;
  if (!chosen) return {};
  const kept = { ...chosen };
  // Fino a 16 giocatori Top 4, da 17 Top 8: il torneo nuovo può averne un altro numero.
  if ([4, 8].includes(kept.top_cut_size)) kept.top_cut_size = 0;
  if (kept.structure === 'round_robin') delete kept.structure;   // quello lo dice la casella
  const drop = (...keys) => keys.forEach((key) => delete kept[key]);
  if (kept.event_type !== type) drop('invites');
  // A quattro per tavolo cambiano i punti e le strutture permesse.
  if ((kept.table_size || 2) !== tableSize) {
    drop('structure', 'swiss_rounds', 'top_cut_size', 'points_win', 'points_draw', 'points_loss');
  }
  return kept;
}

export async function saveAsTemplate(id) {
  const nome = window.prompt(tr('Nome del modello (per ritrovarlo fra mesi)'));
  if (!nome || nome.trim().length < 2) return;
  try {
    await apiFetch('/tournaments/templates', {
      method: 'POST',
      body: JSON.stringify({ name: nome.trim(), from_tournament_id: +id }),
    });
    toast('Modello salvato.');
  } catch (err) { toast('Errore: ' + err.message); }
}

async function deleteTemplate() {
  const id = $('#nTemplate').value;
  if (!id) { toast('Scegli prima un modello.'); return; }
  if (!window.confirm(tr('Eliminare il modello?'))) return;
  try {
    await apiFetch(`/tournaments/templates/${id}`, { method: 'DELETE' });
    toast('Modello eliminato.');
    await fillTemplateChoices();
  } catch (err) { toast('Errore: ' + err.message); }
}

/* Scegliere il gioco cambia l'elenco dei formati proposti e il formato dei match
   di partenza: One Piece si gioca al meglio di 1, gli altri di 3. */
async function fillGameChoices() {
  const games = await loadGames();
  const select = $('#nGame');
  if (!select || !games.length) return;
  select.innerHTML = games.map((g) => `<option value="${esc(g.code)}">${esc(g.name)}</option>`).join('');
  // Con un gioco solo acceso non c'è niente da scegliere.
  $('#nGameWrap').style.display = games.length > 1 ? '' : 'none';
  const apply = () => {
    const game = games.find((g) => g.code === select.value) || games[0];
    $('#nFormat').innerHTML = formatOptions(game.formats, formatValue('nFormat'));
    $('#nBestOf').value = String(game.default_best_of);
    $('#nFourWrap').dataset.on = game.tables_of_four ? '1' : '';
    syncFour();
  };
  select.addEventListener('change', apply);
  apply();
}

/* I tavoli da quattro si propongono per Commander, già scelti: quello a due si chiama
   Duel Commander. Un modello dice lui com'era (`four`). */
function syncFour(four = null) {
  const commander = $('#nFourWrap').dataset.on === '1' && /commander|cedh/i.test(formatValue('nFormat'))
    && !/duel/i.test(formatValue('nFormat'));
  $('#nFourWrap').hidden = !commander;
  $('#nFour').checked = commander && four !== false;
  syncRobin();
}

/* A quattro per tavolo il girone non c'è. */
function syncRobin() {
  $('#nRobin').disabled = $('#nFour').checked;
  if ($('#nFour').checked) $('#nRobin').checked = false;
  capForRoundRobin($('#nRobin').checked, $('#nCap'));
}

async function createTournament(e) {
  e.preventDefault();
  const tableSize = $('#nFour').checked ? 4 : 2;
  const kept = keptFromTemplate(tableSize, $('#nType').value);
  const body = {
    ...kept,
    name: $('#nName').value.trim(),
    format: formatValue('nFormat') || 'Modern',
    game: $('#nGame').value || 'mtg',
    best_of: +$('#nBestOf').value || null,
    allow_intentional_draws: $('#nIds').checked,
    team_size: +$('#nTeam').value || 1,
    table_size: tableSize,
    structure: $('#nRobin').checked ? 'round_robin' : kept.structure || 'swiss',
    starts_on: $('#nDate').value,
    start_time: $('#nTime').value || null,
    capacity: +$('#nCap').value || 8,
    entry_fee_cents: Math.round((+$('#nFee').value || 0) * 100),
    currency: 'EUR',
    status: 'published',
    event_type: $('#nType').value,
    rules_enforcement_level: $('#nRel').value,
    // Con una sede scelta il luogo viene da lì: niente testo che lo copra.
    location_id: $('#nOnline').checked ? null : +$('#nLocation').value || null,
    venue: $('#nLocation').value || $('#nOnline').checked ? '' : $('#nVenue').value.trim(),
    city: $('#nLocation').value || $('#nOnline').checked ? '' : $('#nCity').value.trim(),
    ...onlineBody('n'),
    decklist_required: $('#nDeck').checked,
    pay_at_event: $('#nAtEvent').checked,
    pay_stripe: $('#nStripe').checked,
    pay_paypal: $('#nPaypal').checked,
    pairings_public: $('#nPairPub').checked,
    standings_public: $('#nStandPub').checked,
    decklists_public: $('#nDeckPub').checked,
    sanction_id: $('#nSanction').value.trim(),
  };
  if (!body.name || !body.starts_on) { toast('Nome e data obbligatori.'); return; }
  if (!body.start_time) { toast('Inserisci l\'orario di inizio.'); return; }
  // C2: almeno un metodo di pagamento dev'essere selezionato
  if (!body.pay_at_event && !body.pay_stripe && !body.pay_paypal) {
    toast('Seleziona almeno un metodo di pagamento.'); return;
  }
  try {
    const t = await apiFetch('/tournaments', { method: 'POST', body: JSON.stringify(body) });
    $('#newEventDialog').close();
    toast('Evento creato.');
    await loadTournaments();
    openEvent(t.id);   // si entra subito dentro: il passo dopo e iscrivere gente
  } catch (err) { toast('Errore: ' + err.message); }
}

/* ── SERIE ──────────────────────────────────────────────
   Ripetere un torneo crea un torneo per data, con le stesse impostazioni.
   Prima di confermare si vedono le date: niente sorprese a fine mese. */
const FREQUENCIES = [
  { value: 'weekly', label: 'Ogni settimana' },
  { value: 'biweekly', label: 'Ogni due settimane' },
  { value: 'monthly', label: 'Ogni mese, stesso giorno della settimana' },
];

export function openRepeatDialog(id) {
  const src = tournaments().find((x) => String(x.id) === String(id));
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Serie'))}</span><h2>${esc(tr('Ripeti {nome}', { nome: src?.name || '' }))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('Quanto spesso'))}<select id="rpFreq">
          ${FREQUENCIES.map((f) => `<option value="${f.value}">${esc(tr(f.label))}</option>`).join('')}</select></label>
        <label>${esc(tr('Quante volte'))}<input id="rpCount" type="number" min="1" max="52" value="4" /></label>
        <label>${esc(tr('Oppure fino al'))}<input id="rpUntil" type="date" /></label>
      </div>
      <div id="rpPreview" class="muted" style="margin-top:10px;font-size:.88rem"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="rpSubmit" type="button">${esc(tr('Crea i tornei'))}</button>
      </menu>
    </form>`;
  dlg.showModal();

  // Una data di fine vince sul numero: sono due modi di dire la stessa cosa.
  const body = () => ({
    frequency: $('#rpFreq').value,
    ...($('#rpUntil').value ? { until: $('#rpUntil').value } : { count: +$('#rpCount').value || 1 }),
  });
  let ask = 0;
  const preview = async () => {
    const mine = ++ask;
    try {
      const plan = await apiFetch(`/tournaments/${id}/repeat/preview`, { method: 'POST', body: JSON.stringify(body()) });
      if (mine !== ask) return;
      $('#rpPreview').innerHTML = plan.dates.length
        ? `${esc(tr('Nuovi tornei ({n}):', { n: plan.dates.length }))} ${plan.dates.map((d) => esc(fmtDate(d))).join(', ')}`
          + (plan.already_there.length ? `<br>${esc(tr('Già in serie, saltati: {date}', { date: plan.already_there.map((d) => fmtDate(d)).join(', ') }))}` : '')
        : esc(tr('Nessuna data nuova con queste scelte.'));
      $('#rpSubmit').disabled = !plan.dates.length;
    } catch (err) {
      if (mine === ask) $('#rpPreview').textContent = err.message;
    }
  };
  ['#rpFreq', '#rpCount', '#rpUntil'].forEach((sel) => $(sel).addEventListener('input', preview));
  preview();

  $('#rpSubmit').addEventListener('click', async () => {
    try {
      const created = await apiFetch(`/tournaments/${id}/repeat`, { method: 'POST', body: JSON.stringify(body()) });
      dlg.close();
      toast(tr('Creati {n} tornei della serie.', { n: created.length }));
      await loadTournaments();
      render();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}
