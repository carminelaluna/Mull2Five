/**
 * organizer-settings.js — La scheda Impostazioni di un torneo, con i codici sconto.
 *
 * Tutto quello che si era deciso alla creazione, modificabile. A torneo avviato
 * alcune voci si bloccano (le decide il backend, LOCKED_AFTER_START): qui si
 * disattivano con il motivo, così non si prova a cambiarle per niente. Le domande
 * all'iscrizione stanno in organizer-fields.js.
 */
import { EVENT_TYPES, RELS, toast } from './catalog.js';
import { cityInput } from './city-input.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { bindFormatPicker, formatOptions, formatPicker, formatValue } from './formats.js';
import { gameLabel, loadGames } from './games.js';
import { t as tr } from './i18n.js';
import {
  $, activeT, apiFetch, capForRoundRobin, fmtDate, loadTournaments, money, registrationOnly, render, panelWaits, startDraw, tabScreen,
  tournaments,
} from './organizer-common.js';
import { renderEntryOptions } from './organizer-entry-options.js';
import { renderFieldsEditor } from './organizer-fields.js';
import { bindOnline, fillLocationChoices, onlineBody } from './organizer-place.js';

const LOCKED_AFTER_START = new Set([
  'game', 'format', 'best_of', 'starts_on', 'start_time', 'capacity', 'entry_fee',
  'pay_at_event', 'pay_stripe', 'pay_paypal', 'structure', 'swiss_rounds', 'top_cut_size',
  'decklist_required', 'check_in_required', 'team_size', 'is_online',
  'table_size', 'points',
]);

/** I tornei della serie dopo questo, non ancora iniziati: le modifiche possono andare anche a loro. */
function followingInSeries(t) {
  if (!t.series_id) return [];
  return tournaments().filter((x) => x.series_id === t.series_id && x.id !== t.id
    && String(x.starts_on) > String(t.starts_on) && ['draft', 'published'].includes(x.status));
}

export async function renderImpostazioni() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'impostazioni'));
  if (!onScreen()) return;
  panelWaits(tr('Caricamento…'));
  // Un torneo di un gioco oggi spento lo tiene: tra le scelte c'è anche il suo.
  const enabled = await loadGames();
  if (!onScreen()) return;
  const games = enabled.some((g) => g.code === (t.game || 'mtg')) ? enabled
    : [...enabled, { code: t.game, name: gameLabel(t.game), formats: [], default_best_of: t.best_of || 3 }];
  const started = !['draft', 'published'].includes(t.status);
  const following = followingInSeries(t);
  const lock = (name) => (started && LOCKED_AFTER_START.has(name)
    ? `disabled title="${esc(tr('Non si cambia a torneo avviato'))}"` : '');
  const checked = (v) => (v ? 'checked' : '');
  // Chi la top cut non l'ha ancora scelta parte da quella automatica.
  const cut = t.top_cut_auto || (!started && t.structure !== 'swiss_topcut') ? 0 : t.top_cut_size;
  const option = (value, label, current) =>
    `<option value="${esc(value)}"${String(value) === String(current) ? ' selected' : ''}>${esc(label)}</option>`;

  $('#panel').innerHTML = `
    <form id="setForm" class="settings-form">
      ${started ? `<p class="muted" style="margin:0 0 12px">${esc(tr('Il torneo è avviato: gioco, formato, date, capienza, quota, pagamenti e struttura non si cambiano più.'))}</p>` : ''}

      <div class="panel">
        <h3>${esc(tr('Generale'))}</h3>
        <div class="bo-grid">
          <label style="grid-column:1/-1">Nome<input id="sName" required value="${esc(t.name)}" /></label>
          <label ${games.length > 1 ? '' : 'style="display:none"'}>${esc(tr('Gioco'))}<select id="sGame" ${lock('game')}>
            ${games.map((g) => option(g.code, g.name, t.game || 'mtg')).join('')}</select></label>
          <label>Formato${formatPicker('sFormat', (games.find((g) => g.code === t.game) || games[0])?.formats || [], t.format)}</label>
          <label>Tipo evento<select id="sType">
            ${EVENT_TYPES.map((x) => option(x.value, x.label, t.event_type)).join('')}</select></label>
          <label>Livello (REL)<select id="sRel">
            ${RELS.map((r) => option(r, r, t.rules_enforcement_level)).join('')}</select></label>
          <label>${esc(games.find((g) => g.code === (t.game || 'mtg'))?.sanction_label || tr('ID evento'))}<input id="sSanction" maxlength="60" value="${esc(t.sanction_id || '')}" /></label>
          <label title="${esc(tr('Quanti dei primi in classifica ricevono un invito (1 in un RCQ)'))}">${esc(tr('Inviti'))}<input id="sInvites" type="number" min="0" max="64" value="${t.invites || 0}" /></label>
          <label style="grid-column:1/-1">${esc(tr('Descrizione'))}<textarea id="sDesc" style="min-height:70px">${esc(t.description || '')}</textarea></label>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Quando e dove'))}</h3>
        <div class="bo-grid">
          <label>Data<input id="sDate" type="date" value="${esc(String(t.starts_on).slice(0, 10))}" ${lock('starts_on')} /></label>
          <label>Orario inizio<input id="sTime" type="time" value="${esc(t.start_time || '')}" ${lock('start_time')} /></label>
          <div id="sPlace" style="display:contents">
            <label style="grid-column:1/-1;display:none" id="sLocationWrap">${esc(tr('Sede'))}<select id="sLocation"></select></label>
            <label id="sVenueWrap">Luogo<input id="sVenue" maxlength="180" value="${esc(t.venue || '')}" /></label>
            <label id="sCityWrap">${esc(tr('Città'))}<input id="sTCity" maxlength="120" value="${esc(t.city || '')}" /></label>
          </div>
        <label class="bo-check" style="grid-column:1/-1"><input id="sOnline" type="checkbox" ${checked(t.is_online)} ${lock('is_online')} /> ${esc(tr('Torneo online (MTG Arena, Magic Online, SpellTable…)'))}</label>
        <div class="bo-pair" id="sOnlineFields" style="display:none">
          <label id="sPlatformWrap">${esc(tr('Piattaforma'))}<select id="sPlatform"></select></label>
          <label id="sLinkWrap">${esc(tr('Link per gli iscritti'))}<input id="sLink" type="url" placeholder="${esc(tr('Discord, SpellTable… https://'))}" value="${esc(t.online_link || '')}" /></label>
        </div>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Iscrizioni e pagamento'))}</h3>
        <div class="bo-grid">
          <label>Capienza<input id="sCap" type="number" min="2" value="${t.capacity}" ${lock('capacity')} /></label>
          <label>Quota €<input id="sFee" type="number" min="0" step="0.01" value="${((t.entry_fee_cents || 0) / 100).toFixed(2)}" ${lock('entry_fee')} /></label>
          <label class="bo-check" style="grid-column:1"><input id="sAtEvent" type="checkbox" ${checked(t.pay_at_event)} ${lock('pay_at_event')} /> Pagamento al banco</label>
          <label class="bo-check pay-online pay-stripe"><input id="sStripe" type="checkbox" ${checked(t.pay_stripe)} ${lock('pay_stripe')} /> Online Stripe</label>
          <label class="bo-check pay-online pay-paypal"><input id="sPaypal" type="checkbox" ${checked(t.pay_paypal)} ${lock('pay_paypal')} /> Online PayPal</label>
          <p class="muted pay-connect">${esc(tr('Per farti pagare con carta, collega Stripe nella sezione Negozio.'))}</p>
          <label class="bo-check"><input id="sEmail" type="checkbox" ${checked(t.email_notifications_enabled)} /> ${esc(tr('Notifiche email ai giocatori'))}</label>
          <label style="grid-column:1/-1">${esc(tr('Policy rimborsi'))}<textarea id="sRefund" style="min-height:60px">${esc(t.refund_policy || '')}</textarea></label>
        </div>
      </div>

      <div class="panel">
        <h3>${esc(tr('Svolgimento'))}</h3>
        <div class="bo-grid">
          <label>${esc(tr('Struttura'))}<select id="sStructure" ${lock('structure')}>
            ${option('swiss', tr('Svizzera'), t.structure)}
            ${option('swiss_topcut', tr('Svizzera + top cut'), t.structure)}
            ${option('single_elimination', tr('Eliminazione diretta'), t.structure)}
            ${option('round_robin', tr('Girone, tutti contro tutti'), t.structure)}
            ${registrationOnly(t) ? option('registration_only', tr('Solo iscrizioni, senza turni'), t.structure) : ''}</select></label>
          <label>${esc(tr('Turni svizzeri (0 = automatico)'))}<input id="sRounds" type="number" min="0" value="${t.swiss_rounds || 0}" ${lock('swiss_rounds')} /></label>
          <label class="span-2">${esc(tr('Top cut'))}<select id="sCut" ${lock('top_cut_size')}>
            ${option(0, tr('Top 4, da 17 giocatori Top 8'), cut)}
            ${[2, 4, 8, 16].map((n) => option(n, `Top ${n}`, cut)).join('')}</select></label>
          ${games.find((g) => g.code === (t.game || 'mtg'))?.tables_of_four || t.table_size === 4 ? `
          <label>${esc(tr('Giocatori per tavolo'))}<select id="sTable" ${lock('table_size')}>
            ${option(2, tr('Due'), t.table_size)}${option(4, tr('Quattro'), t.table_size)}</select></label>
          ${[['sWin', tr('Punti a vittoria'), t.points_win], ['sDraw', tr('Punti a patta'), t.points_draw], ['sLoss', tr('Punti a sconfitta'), t.points_loss]]
    .map(([id, label, value]) => `<label data-four>${esc(label)}<input id="${id}" type="number" min="0" max="20" value="${value}" ${lock('points')} /></label>`).join('')}` : ''}
          <label>${esc(tr('Minuti per turno'))}<input id="sTimer" type="number" min="1" max="120" value="${t.round_timer_minutes || 50}" /></label>
          <label class="bo-check"><input id="sIds" type="checkbox" ${checked(t.allow_intentional_draws !== false)} /> ${esc(tr('Patte intenzionali'))}</label>
          <label class="bo-check"><input id="sDeck" type="checkbox" ${checked(t.decklist_required)} ${lock('decklist_required')} /> Lista obbligatoria</label>
          <label class="bo-check"><input id="sCheckin" type="checkbox" ${checked(t.check_in_required)} ${lock('check_in_required')} /> ${esc(tr('Check-in obbligatorio'))}</label>
          <label class="bo-check"><input id="sSelfCheckin" type="checkbox" ${checked(t.self_check_in_enabled)} /> ${esc(tr('I giocatori fanno il check-in da soli'))}</label>
        </div>
      </div>

      <div class="settings-actions">
        ${following.length ? `<label class="bo-check" style="margin-right:auto"><input id="sSeries" type="checkbox" />
          ${esc(tr('Applica le modifiche anche ai {n} tornei successivi della serie', { n: following.length }))}</label>` : ''}
        <button class="primary" type="submit" id="sSave">${esc(tr('Salva le modifiche'))}</button>
      </div>
    </form>
    <div id="fieldsBox" style="margin-top:16px"></div>
    <div id="ticketsBox" style="margin-top:16px"></div>
    <div id="codesBox" style="margin-top:16px"></div>`;
  renderFieldsEditor($('#fieldsBox'), t.id);
  renderEntryOptions(t);
  renderDiscountCodes(t);

  // Cambiando gioco cambiano i formati proposti. Il formato dei match non si
  // sceglie più (25/11/2026): cambiando gioco lo rimette il backend, quello del gioco.
  const syncFormats = () => {
    const game = games.find((g) => g.code === $('#sGame').value) || games[0];
    if (!game) return;
    $('#sFormat').innerHTML = formatOptions(game.formats, formatValue('sFormat'));
  };
  $('#sGame').addEventListener('change', syncFormats);
  syncFormats();
  bindFormatPicker('sFormat');
  bindTables();
  const syncRobin = () => capForRoundRobin($('#sStructure').value === 'round_robin', $('#sCap'));
  $('#sStructure').addEventListener('change', syncRobin);
  syncRobin();
  cityInput($('#sTCity'));
  fillLocationChoices('#sLocation', '#sLocationWrap', '#sVenueWrap, #sCityWrap', t.location_id ?? undefined);
  bindOnline('s', t.game, t.online_platform);

  $('#setForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    // Si manda tutto: il backend applica solo quello che è davvero cambiato.
    const body = {
      name: $('#sName').value.trim(),
      game: $('#sGame').value,
      format: formatValue('sFormat'),
      event_type: $('#sType').value,
      rules_enforcement_level: $('#sRel').value,
      sanction_id: $('#sSanction').value.trim(),
      invites: Math.max(0, +$('#sInvites').value || 0),
      description: $('#sDesc').value.trim(),
      starts_on: $('#sDate').value,
      start_time: $('#sTime').value || null,
      // 0 toglie la sede; con una sede il luogo scritto si svuota e vale il suo.
      // Senza l'elenco delle sedi non si manda niente: il torneo tiene la sua.
      location_id: $('#sOnline').checked ? 0 : $('#sLocation').dataset.ready ? +$('#sLocation').value || 0 : undefined,
      venue: $('#sLocation').value || $('#sOnline').checked ? '' : $('#sVenue').value.trim(),
      city: $('#sLocation').value || $('#sOnline').checked ? '' : $('#sTCity').value.trim(),
      ...onlineBody('s'),
      capacity: +$('#sCap').value,
      entry_fee_cents: Math.round((+$('#sFee').value || 0) * 100),
      // Formato dei match e squadre non si mandano (25/11/2026): il
      // back-office non li offre più, e quello che un torneo ha già resta com'è.
      pay_at_event: $('#sAtEvent').checked,
      pay_stripe: $('#sStripe').checked,
      pay_paypal: $('#sPaypal').checked,
      email_notifications_enabled: $('#sEmail').checked,
      refund_policy: $('#sRefund').value.trim(),
      structure: $('#sStructure').value,
      swiss_rounds: +$('#sRounds').value || 0,
      top_cut_size: +$('#sCut').value,
      ...tablesBody(),
      round_timer_minutes: +$('#sTimer').value,
      allow_intentional_draws: $('#sIds').checked,
      decklist_required: $('#sDeck').checked,
      check_in_required: $('#sCheckin').checked,
      self_check_in_enabled: $('#sSelfCheckin').checked,
    };
    const save = $('#sSave');
    save.disabled = true;
    try {
      const series = $('#sSeries')?.checked;
      const saved = await apiFetch(`/tournaments/${t.id}${series ? '?series=true' : ''}`, { method: 'PATCH', body: JSON.stringify(body) });
      if (series && saved.series_updated != null) {
        toast(tr('Salvato, anche su {n} tornei della serie.', { n: saved.series_updated })
          + (saved.series_skipped.length ? ' ' + tr('Non cambiati: {elenco}', { elenco: saved.series_skipped.join('; ') }) : ''));
      } else {
        toast(tr('Impostazioni salvate.'));
      }
      await loadTournaments();
      render();
    } catch (err) {
      toast('Errore: ' + err.message);
      save.disabled = false;
    }
  });
}

/* ── Tavoli da quattro ───────────────────────────────────────
   Punti solo lì, e solo le strutture che a quattro si giocano: il server rifiuta le altre. */
function bindTables() {
  const table = $('#sTable');
  if (!table) return;
  const sync = () => {
    const four = table.value === '4';
    document.querySelectorAll('#setForm [data-four]').forEach((label) => { label.hidden = !four; });
    const allow = (select, wrong, instead) => {
      for (const o of select.options) o.disabled = four && wrong.includes(o.value);
      if (select.selectedOptions[0]?.disabled) select.value = instead;
    };
    allow($('#sStructure'), ['single_elimination', 'round_robin'], 'swiss');
    allow($('#sCut'), ['0', '2', '8'], '4');
  };
  table.addEventListener('change', () => {
    if (table.value === '4') [['#sWin', 5], ['#sDraw', 1], ['#sLoss', 0]].forEach(([field, points]) => { $(field).value = points; });
    sync();
  });
  sync();
}

function tablesBody() {
  if (!$('#sTable')) return {};
  if ($('#sTable').value !== '4') return { table_size: 2 };
  return { table_size: 4, points_win: +$('#sWin').value, points_draw: +$('#sDraw').value, points_loss: +$('#sLoss').value };
}

/* ── Codici sconto ───────────────────────────────────────────
   Un codice per torneo, o una percentuale o un importo. Ritirarne uno già usato
   non lo cancella: resta chiuso, perché chi si è iscritto con quello sconto
   paga quello che gli era stato detto. */

async function renderDiscountCodes(t) {
  const box = $('#codesBox');
  if (!box) return;
  if (!t.entry_fee_cents) { box.innerHTML = ''; return; }   // gratis: niente da scontare

  const draw = async () => {
    let codes;
    try { codes = await apiFetch(`/tournaments/${t.id}/discount-codes`); } catch (err) { showFailure(box, err, draw); return; }
    if (!box.isConnected) return;
    const chiuso = (c) => c.max_uses && c.uses >= c.max_uses;
    box.innerHTML = `<div class="panel">
      <h3>${esc(tr('Codici sconto'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi si iscrive lo scrive nel modulo. Un codice già usato non si cancella: si chiude, e chi l\'ha usato tiene il suo prezzo.'))}</p>
      ${codes.length ? `<div class="table-wrap"><table class="split-table">
        <thead><tr><th>${esc(tr('Codice'))}</th><th>${esc(tr('Sconto'))}</th><th>${esc(tr('Usi'))}</th><th></th></tr></thead>
        <tbody>${codes.map((c) => `<tr>
          <td style="overflow-wrap:anywhere"><strong>${esc(c.code)}</strong>${chiuso(c) ? ` <span class="badge">${esc(tr('chiuso'))}</span>` : ''}
            ${c.valid_until ? `<span class="col-sub">${esc(tr('fino al'))} ${fmtDate(c.valid_until)}</span>` : ''}</td>
          <td>${c.percent_off ? `${c.percent_off}%` : money(c.cents_off)}</td>
          <td>${c.uses}${c.max_uses ? ` / ${c.max_uses}` : ''}</td>
          <td><button class="mini-button" data-drop="${c.id}" type="button" style="color:var(--danger)">${esc(tr('Ritira'))}</button></td>
        </tr>`).join('')}</tbody></table></div>`
        : `<p class="muted">${esc(tr('Nessun codice: la quota è quella per tutti.'))}</p>`}
      <div class="bo-grid" style="margin-top:10px">
        <label>${esc(tr('Codice'))}<input id="cCode" maxlength="32" placeholder="AMICI20" /></label>
        <label>${esc(tr('Sconto %'))}<input id="cPercent" type="number" min="0" max="100" placeholder="20" /></label>
        <label>${esc(tr('oppure €'))}<input id="cCents" type="number" min="0" step="0.01" placeholder="5,00" /></label>
        <label>${esc(tr('Quante volte'))}<input id="cMax" type="number" min="0" placeholder="${esc(tr('0 = sempre'))}" /></label>
        <label>${esc(tr('Valido fino al'))}<input id="cUntil" type="date" /></label>
      </div>
      <div class="row-actions" style="margin-top:8px">
        <button class="secondary" id="cAdd" type="button">${esc(tr('+ Aggiungi codice'))}</button>
      </div>`;

    box.querySelectorAll('[data-drop]').forEach((b) => b.addEventListener('click', async () => {
      if (!window.confirm(tr('Ritirare il codice?'))) return;
      try {
        await apiFetch(`/tournaments/${t.id}/discount-codes/${b.dataset.drop}`, { method: 'DELETE' });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

    $('#cAdd').addEventListener('click', async () => {
      const code = $('#cCode').value.trim();
      const percento = +$('#cPercent').value || 0;
      const euro = Math.round((+$('#cCents').value || 0) * 100);
      if (code.length < 3) { toast('Il codice vuole almeno tre caratteri.'); return; }
      if (!!percento === !!euro) { toast('Scegli uno sconto solo: la percentuale o l\'importo.'); return; }
      try {
        await apiFetch(`/tournaments/${t.id}/discount-codes`, {
          method: 'POST',
          body: JSON.stringify({
            code, percent_off: percento, cents_off: euro,
            max_uses: +$('#cMax').value || 0, valid_until: $('#cUntil').value || null,
          }),
        });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); }
    });
  };
  await draw();
}
