/**
 * organizer-import.js — I due import da un foglio di calcolo: gli iscritti di un
 * torneo e il calendario del negozio.
 */
import { toast } from './catalog.js';
import { cityInput } from './city-input.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { $, apiFetch, fmtDate, loadTournaments, money, render } from './organizer-common.js';
import { fillLocationChoices } from './organizer-place.js';

/* Excel in italiano salva i CSV in Windows-1252, non in UTF-8: se il file non
   è UTF-8 valido lo si rilegge così, altrimenti le lettere accentate si rompono. */
async function readTextFile(file) {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

/* ── Import da file ─────────────────────────────────────
   Preiscrizioni raccolte altrove, un torneo spostato da un'altra piattaforma.
   Prima l'anteprima riga per riga, poi l'import: niente sorprese. */
const IMPORT_OUTCOMES = {
  added: { label: 'Iscritto', cls: 'ok' },
  waitlisted: { label: "Lista d'attesa", cls: 'warn' },
  already: { label: 'Già iscritto', cls: '' },
  error: { label: 'Errore', cls: 'danger' },
};

export function openImportDialog(t, onDone) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Iscrizioni'))}</span><h2>${esc(tr('Importa da file'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Un CSV da un foglio di calcolo, con virgole o punti e virgola: serve almeno la colonna dell'email; nome, ID editore e pagato si riconoscono dall'intestazione. Chi non ha un account lo riceve, come al banco. Le email del torneo gli arrivano solo dopo che lo ha aperto, con «Password dimenticata» e la stessa email."))}</p>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('File'))}<input id="imFile" type="file" accept=".csv,.txt,text/csv,text/plain" /></label>
        <label style="grid-column:1/-1">${esc(tr('Oppure incolla qui'))}<textarea id="imText" style="min-height:110px" placeholder="email;nome;id editore&#10;mario@example.com;Mario Rossi;1234567890"></textarea></label>
        <label class="bo-check" style="grid-column:1/-1"><input id="imPaid" type="checkbox" /> ${esc(tr('Segna tutti come pagati al banco'))}</label>
      </div>
      <div id="imPreview" style="margin-top:12px"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="secondary" id="imCheck" type="button">${esc(tr('Anteprima'))}</button>
        <button class="primary" id="imGo" type="button" disabled>${esc(tr('Importa'))}</button>
      </menu>
    </form>`;
  dlg.showModal();

  /* L'anteprima si fa da sola appena c'è una lista: prima "Importa" restava
     spento finché non la si chiedeva a mano, e non si capiva perché. */
  let attesa = null;
  const anteprima = () => {
    clearTimeout(attesa);
    $('#imGo').disabled = true;
    if ($('#imText').value.trim()) attesa = setTimeout(() => $('#imCheck').click(), 400);
  };
  $('#imFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (file) $('#imText').value = await readTextFile(file);
    anteprima();
  });
  $('#imText').addEventListener('input', anteprima);

  const send = (dryRun) => apiFetch(`/tournaments/${t.id}/import`, {
    method: 'POST',
    body: JSON.stringify({ csv_text: $('#imText').value, mark_paid: $('#imPaid').checked, dry_run: dryRun }),
  });

  $('#imCheck').addEventListener('click', async () => {
    if (!$('#imText').value.trim()) { toast(tr('Scegli un file o incolla la lista.')); return; }
    try {
      const plan = await send(true);
      const rows = plan.rows.map((r) => {
        const o = IMPORT_OUTCOMES[r.outcome];
        return `<tr><td>${r.line}</td><td>${esc(r.name)}<br><small class="muted">${esc(r.email)}</small></td>
          <td><span class="pill ${o.cls}">${esc(tr(o.label))}</span>${r.detail ? `<br><small class="muted">${esc(r.detail)}</small>` : ''}</td></tr>`;
      }).join('');
      $('#imPreview').innerHTML = `
        <p style="margin:0 0 8px">${esc(tr("{n} da iscrivere, {w} in lista d'attesa, {s} saltati.", { n: plan.added, w: plan.waitlisted, s: plan.skipped }))}</p>
        <div style="max-height:280px;overflow:auto"><table class="bo">
          <thead><tr><th>${esc(tr('Riga'))}</th><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Esito'))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div>`;
      const total = plan.added + plan.waitlisted;
      $('#imGo').disabled = !total;
      $('#imGo').textContent = total ? tr('Importa {n}', { n: total }) : tr('Importa');
    } catch (err) { $('#imPreview').innerHTML = `<p class="field-error">${esc(err.message)}</p>`; }
  });

  $('#imGo').addEventListener('click', async () => {
    $('#imGo').disabled = true;
    try {
      const done = await send(false);
      dlg.close();
      toast(tr("Importati {n} giocatori ({w} in lista d'attesa).", { n: done.added + done.waitlisted, w: done.waitlisted }));
      await loadTournaments();   // il conteggio degli iscritti sulla scheda
      onDone();
    } catch (err) {
      toast('Errore: ' + err.message);
      $('#imGo').disabled = false;
    }
  });
}

/* ── Calendario da file ─────────────────────────────────
   EventLink non esporta il calendario: il negozio lo tiene su un foglio di
   calcolo e lo carica qui, un torneo per riga. Anteprima prima di creare;
   ricaricare lo stesso file non crea doppioni. */
const SCHEDULE_OUTCOMES = {
  new: { label: 'Da creare', cls: 'ok' },
  already: { label: 'Già in calendario', cls: '' },
  error: { label: 'Errore', cls: 'danger' },
};

/* Il modello da scaricare, con due righe d'esempio nelle prossime settimane:
   caricato così com'è, l'anteprima le accetta. */
function scheduleTemplate() {
  const day = (d) => `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`;
  const friday = new Date();
  friday.setDate(friday.getDate() + (((5 - friday.getDay() + 7) % 7) || 7));
  const saturday = new Date(friday);
  saturday.setDate(friday.getDate() + 1);
  return [
    'nome;data;ora;formato;quota;posti;tipo;descrizione',
    `Friday Night Magic;${day(friday)};20:30;Standard;5;24;FNM;Premi in buste`,
    `Draft del sabato;${day(saturday)};16:00;Draft;18;16;;3 buste a testa`,
  ].join('\r\n');
}

export function openScheduleImportDialog() {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Eventi'))}</span><h2>${esc(tr('Importa calendario'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Un torneo per riga, da un foglio di calcolo (CSV): servono almeno nome e data; ora, formato, quota, posti, tipo e descrizione si riconoscono dall'intestazione. EventLink non esporta il calendario: puoi ricopiarlo nel modello."))}
        <a class="secondary-link" id="scTemplate" href="#" download="calendario-mull2five.csv">${esc(tr('Scarica il modello'))}</a></p>
      <div class="bo-grid">
        <label style="grid-column:1/-1">${esc(tr('File'))}<input id="scFile" type="file" accept=".csv,.txt,text/csv,text/plain" /></label>
        <label style="grid-column:1/-1">${esc(tr('Oppure incolla qui'))}<textarea id="scText" style="min-height:110px" placeholder="nome;data;ora;formato;quota;posti&#10;Friday Night Magic;02/10/2026;20:30;Standard;5;24"></textarea></label>
        <label style="grid-column:1/-1;display:none" id="scLocationWrap">${esc(tr('Sede'))}<select id="scLocation"></select></label>
        <label id="scVenueWrap">${esc(tr('Luogo'))}<input id="scVenue" maxlength="180" /></label>
        <label id="scCityWrap">${esc(tr('Città'))}<input id="scCity" maxlength="120" placeholder="Milano" /></label>
        <label>${esc(tr('Posti se non indicati'))}<input id="scCap" type="number" min="2" max="4096" value="32" /></label>
        <div style="grid-column:1/-1;display:flex;flex-wrap:wrap;gap:8px 20px">
          <label class="bo-check"><input id="scPublish" type="checkbox" checked /> ${esc(tr('Pubblica subito'))}</label>
          <label class="bo-check"><input id="scDeck" type="checkbox" /> ${esc(tr('Lista obbligatoria'))}</label>
        </div>
      </div>
      <div id="scPreview" style="margin-top:12px"></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="secondary" id="scCheck" type="button">${esc(tr('Anteprima'))}</button>
        <button class="primary" id="scGo" type="button" disabled>${esc(tr('Crea'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  fillLocationChoices('#scLocation', '#scLocationWrap', '#scVenueWrap, #scCityWrap', null);
  cityInput($('#scCity'));

  const template = $('#scTemplate');
  // Il BOM fa aprire a Excel il file in UTF-8, con le lettere accentate giuste.
  template.href = URL.createObjectURL(new Blob(['\ufeff' + scheduleTemplate()], { type: 'text/csv;charset=utf-8' }));
  dlg.addEventListener('close', () => URL.revokeObjectURL(template.href), { once: true });

  // Cambiato qualcosa, l'anteprima non vale più: si rifà prima di creare.
  const stale = () => { $('#scGo').disabled = true; };
  $('#scFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (file) $('#scText').value = await readTextFile(file);
    stale();
  });
  ['#scText', '#scLocation', '#scVenue', '#scCity', '#scCap', '#scPublish', '#scDeck'].forEach((sel) => {
    $(sel).addEventListener('input', stale);
    $(sel).addEventListener('change', stale);
  });

  const send = (dryRun) => apiFetch('/tournaments/import-schedule', {
    method: 'POST',
    body: JSON.stringify({
      csv_text: $('#scText').value,
      location_id: Number($('#scLocation').value) || null,
      city: $('#scCity').value.trim(),
      venue: $('#scVenue').value.trim(),
      capacity: Number($('#scCap').value) || 32,
      publish: $('#scPublish').checked,
      decklist_required: $('#scDeck').checked,
      dry_run: dryRun,
    }),
  });

  $('#scCheck').addEventListener('click', async () => {
    if (!$('#scText').value.trim()) { toast(tr('Scegli un file o incolla il calendario.')); return; }
    try {
      const plan = await send(true);
      const rows = plan.rows.map((r) => {
        const o = SCHEDULE_OUTCOMES[r.outcome];
        const when = [r.starts_on ? fmtDate(r.starts_on) : '', r.start_time || '', r.format,
          r.outcome === 'error' ? '' : money(r.entry_fee_cents)].filter(Boolean).join(' · ');
        return `<tr><td>${r.line}</td><td>${esc(r.name || '—')}<br><small class="muted">${esc(when)}</small></td>
          <td><span class="pill ${o.cls}" style="white-space:nowrap">${esc(tr(o.label))}</span>${r.detail ? `<br><small class="muted">${esc(r.detail)}</small>` : ''}</td></tr>`;
      }).join('');
      $('#scPreview').innerHTML = `
        <p style="margin:0 0 8px">${esc(tr(plan.new === 1 ? '1 torneo da creare, {s} saltati.' : '{n} tornei da creare, {s} saltati.', { n: plan.new, s: plan.skipped }))}</p>
        <div style="max-height:280px;overflow:auto"><table class="bo">
          <thead><tr><th>${esc(tr('Riga'))}</th><th>${esc(tr('Evento'))}</th><th>${esc(tr('Esito'))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div>`;
      $('#scGo').disabled = !plan.new;
      $('#scGo').textContent = !plan.new ? tr('Crea') : plan.new === 1 ? tr('Crea 1 torneo') : tr('Crea {n} tornei', { n: plan.new });
    } catch (err) { $('#scPreview').innerHTML = `<p class="field-error">${esc(err.message)}</p>`; }
  });

  $('#scGo').addEventListener('click', async () => {
    $('#scGo').disabled = true;
    try {
      const done = await send(false);
      dlg.close();
      toast(done.new === 1 ? tr('Creato 1 torneo.') : tr('Creati {n} tornei.', { n: done.new }));
      await loadTournaments();
      render();
    } catch (err) {
      toast('Errore: ' + err.message);
      $('#scGo').disabled = false;
    }
  });
}
