/**
 * organizer-community.js — La sezione Community: i tag e le sospensioni.
 *
 * I tag sono etichette sui giocatori del negozio, assegnabili in blocco partendo
 * dagli iscritti di un torneo. Le sospensioni tengono un giocatore fuori dagli
 * eventi del negozio: si aprono da qui o dalla riga di un iscritto.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { $, apiFetch, fetchAllRegs, fmtDate, panelWaits, startDraw, tournaments } from './organizer-common.js';
import { myStore } from './organizer-store.js';

let _tagEventId = null;      // da quale evento pescare i giocatori in Community

export async function renderTag() {
  const onScreen = startDraw('community');
  if (!onScreen()) return;
  panelWaits(tr('Caricamento tag…'));
  try { await myStore(); } catch (err) {
    if (!onScreen()) return;
    if (err.status === 404) return renderTagNoStore();
    showFailure($('#panel'), err, renderTag);
    return;
  }

  // Community e una sezione di primo livello: non eredita nessun evento attivo.
  // Da quale evento pescare i giocatori si sceglie qui, in chiaro.
  if (!_tagEventId) _tagEventId = tournaments()[0] ? String(tournaments()[0].id) : null;
  const t = tournaments().find(x => String(x.id) === String(_tagEventId));
  let tags;
  let regs;
  try {
    [tags, regs] = await Promise.all([apiFetch('/tags'), t ? fetchAllRegs(t.id) : []]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderTag);
    return;
  }
  if (!onScreen()) return;

  const tagRows = tags.map(tag => `
    <tr>
      <td><span class="player-tag" style="color:${esc(tag.color)}">${esc(tag.name)}</span></td>
      <td class="muted ${tag.description ? 'full' : 'blank'}">${esc(tag.description || '—')}</td>
      <td data-label="${esc(tr('Giocatori'))}">${tag.player_count}</td>
      <td class="row-actions">
        <button class="mini-button danger-outline" data-drop-tag="${tag.id}" type="button">${esc(tr('Elimina'))}</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="4" class="muted">Nessun tag: creane uno qui sotto.</td></tr>';

  const regRows = regs.map(r => `
    <tr>
      <td><label class="bo-check">
        <input type="checkbox" data-player="${r.player_id}" /> ${esc(r.player?.display_name || r.player_email)}
      </label></td>
      <td>${(r.tags || []).map(x => `<span class="player-tag" style="color:${esc(x.color)}">${esc(x.name)}</span>`).join('') || '<span class="muted">—</span>'}</td>
    </tr>`).join('') || '<tr><td colspan="2" class="muted">Nessun iscritto nel torneo attivo.</td></tr>';

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Tag del negozio'))}</h3>
      <table class="bo people"><thead><tr><th>Tag</th><th>${esc(tr('Descrizione'))}</th><th>${esc(tr('Giocatori'))}</th><th></th></tr></thead>
        <tbody>${tagRows}</tbody></table>
      <form id="newTag" class="bo-grid" style="margin-top:12px">
        <label class="span-2">Nome<input id="tgName" required maxlength="60" placeholder="Habitué" /></label>
        <label>Colore<input id="tgColor" type="color" value="#c6ff3d" /></label>
        <label style="grid-column:1/-1">Descrizione<input id="tgDesc" maxlength="240" placeholder="A cosa serve questo tag" /></label>
        <button class="primary" type="submit" style="grid-column:1/-1">${esc(tr('Crea tag'))}</button>
      </form>
    </div>

    <div class="panel">
      <h3>${esc(tr('Assegna agli iscritti'))}</h3>
      <div class="toolbar" style="margin-bottom:10px">
        <label>Giocatori di
          <select id="tgEvent">${tournaments().map(x =>
            `<option value="${x.id}" ${String(x.id) === String(_tagEventId) ? 'selected' : ''}>${esc(x.name)}</option>`).join('')
            || '<option value="">— nessun evento —</option>'}</select>
        </label>
        <label>Tag <select id="tgPick" ${tags.length ? '' : 'disabled'}>${tags.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')
          || `<option value="">${esc(tr('— nessun tag —'))}</option>`}</select></label>
        <button class="primary" id="tgAssign" type="button" ${tags.length ? '' : 'disabled'}>${esc(tr('Assegna ai selezionati'))}</button>
      </div>
      <table class="bo"><thead><tr>
        <th><label class="bo-check"><input type="checkbox" id="tgAll" title="Seleziona tutti" /> Giocatore</label></th><th>Tag</th>
      </tr></thead><tbody>${regRows}</tbody></table>
    </div>
    <div id="suspBox"></div>`;
  renderSuspensions();

  $('#newTag').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/tags', { method: 'POST', body: JSON.stringify({
        name: $('#tgName').value.trim(), color: $('#tgColor').value,
        description: $('#tgDesc').value.trim(),
      })});
      toast('Tag creato.');
      renderTag();
    } catch (err) { toast('Errore: ' + err.message); }
  });

  $('#panel').querySelectorAll('[data-drop-tag]').forEach(btn =>
    btn.addEventListener('click', async () => {
      if (!window.confirm(tr('Eliminare il tag? Sparisce da tutti i giocatori.'))) return;
      try {
        await apiFetch(`/tags/${btn.dataset.dropTag}`, { method: 'DELETE' });
        toast('Tag eliminato.');
        renderTag();
      } catch (err) { toast('Errore: ' + err.message); }
    }));

  $('#tgEvent')?.addEventListener('change', (e) => { _tagEventId = e.target.value; renderTag(); });

  $('#tgAll')?.addEventListener('change', (e) => {
    $('#panel').querySelectorAll('[data-player]').forEach(b => { b.checked = e.target.checked; });
  });

  $('#tgAssign')?.addEventListener('click', async () => {
    const ids = [...$('#panel').querySelectorAll('[data-player]:checked')].map(b => +b.dataset.player);
    if (!ids.length) { toast('Seleziona almeno un giocatore.'); return; }
    try {
      await apiFetch(`/tags/${$('#tgPick').value}/players`, {
        method: 'POST', body: JSON.stringify({ user_ids: ids }),
      });
      toast(ids.length === 1 ? tr('Tag assegnato a un giocatore.') : tr('Tag assegnato a {n} giocatori.', { n: ids.length }));
      renderTag();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}

/** I tag sono clienti del negozio e li vede solo il suo staff: senza negozio
    non ce ne sono, e quelli creati prima vengono con chi lo apre. */
function renderTagNoStore() {
  $('#panel').innerHTML = `
    <div class="panel">
      <h3>${esc(tr('Tag del negozio'))}</h3>
      <p class="muted" style="margin-top:0">${esc(tr('I tag etichettano i clienti di un negozio e li vede solo il suo staff: per usarli apri il tuo negozio. I tag che hai creato finora vengono con te.'))}</p>
      <button class="primary" id="tgOpenStore" type="button">${esc(tr('Apri il negozio'))}</button>
    </div>
    <div id="suspBox"></div>`;
  $('#tgOpenStore').addEventListener('click', () =>
    document.querySelector('.bo-nav-item[data-section="negozio"]')?.click());
  renderSuspensions();
}

/* ── SOSPENSIONI ─────────────────────────────────────────
   Un giocatore tenuto fuori dagli eventi del negozio, con il motivo e fino a
   quando. Lo storico resta: anche le revocate servono a decidere la prossima. */
async function renderSuspensions() {
  const box = $('#suspBox');
  if (!box) return;
  let store;
  try { store = await myStore(); } catch {
    box.innerHTML = `<div class="panel" style="margin-top:16px"><h3>${esc(tr('Sospensioni'))}</h3>
      <p class="muted" style="margin:0">${esc(tr('Le sospensioni valgono per gli eventi di un negozio: apri il tuo dalla sezione Negozio.'))}</p></div>`;
    return;
  }
  const base = `/organizations/${encodeURIComponent(store.slug)}/suspensions`;
  let list;
  try { list = await apiFetch(base); } catch (err) { showFailure(box, err, renderSuspensions); return; }
  if (!box.isConnected) return;
  const state = (s) => {
    if (s.active) return `<span class="pill warn">${esc(tr('In corso'))}</span>`;
    if (s.lifted_at) return `<span class="muted">${esc(tr('Revocata il {data}', { data: fmtDate(s.lifted_at) }))}</span>`;
    return `<span class="muted">${esc(tr('Finita'))}</span>`;
  };
  const rows = list.map((s) => `<tr>
      <td>${esc(s.display_name)}<br><small class="muted">${esc(s.email)}</small></td>
      <td class="full">${esc(s.reason)}</td>
      <td class="full">${esc(fmtDate(s.created_at))} → ${s.ends_on ? esc(fmtDate(s.ends_on)) : esc(tr('finché non la revochi'))}
        ${s.created_by_name ? `<br><small class="muted">${esc(tr('da {nome}', { nome: s.created_by_name }))}</small>` : ''}</td>
      <td>${state(s)}</td>
      <td class="row-actions">${s.active ? `<button class="mini-button" data-lift="${s.id}" type="button">${esc(tr('Revoca'))}</button>` : ''}</td>
    </tr>`).join('')
    || `<tr><td colspan="5" class="muted">${esc(tr('Nessuna sospensione.'))}</td></tr>`;
  box.innerHTML = `<div class="panel" style="margin-top:16px">
    <div class="bo-head" style="margin-bottom:8px">
      <h3 style="margin:0">${esc(tr('Sospensioni'))}</h3>
      <button class="secondary" id="suspNew" type="button">${esc(tr('Sospendi un giocatore'))}</button>
    </div>
    <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi è sospeso non si iscrive agli eventi del negozio. Il motivo lo vede solo lo staff; il giocatore sa fino a quando.'))}</p>
    <table class="bo people"><thead><tr><th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Motivo'))}</th><th>${esc(tr('Periodo'))}</th><th></th><th></th></tr></thead>
      <tbody>${rows}</tbody></table>
  </div>`;
  $('#suspNew').addEventListener('click', () => openSuspendDialog(store.slug, null, renderSuspensions));
  box.querySelectorAll('[data-lift]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Revocare la sospensione? Potrà di nuovo iscriversi agli eventi del negozio.'))) return;
    try {
      await apiFetch(`${base}/${b.dataset.lift}/lift`, { method: 'POST' });
      toast(tr('Sospensione revocata.'));
      renderSuspensions();
    } catch (err) { toast('Errore: ' + err.message); }
  }));
}

/** Sospende un giocatore: dalla riga degli iscritti (si sa già chi) o dalla
    Community (si scrive l'email). */
export function openSuspendDialog(slug, who, onDone) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">${esc(tr('Sospensione'))}</span>
        <h2>${who ? esc(tr('Sospendi {nome}', { nome: who.name })) : esc(tr('Sospendi un giocatore'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="bo-grid">
        ${who ? '' : `<label style="grid-column:1/-1">Email<input id="spEmail" type="email" required placeholder="${esc(tr('email del suo account'))}" /></label>`}
        <label style="grid-column:1/-1">${esc(tr('Motivo'))}<textarea id="spReason" required minlength="3" maxlength="500" style="min-height:70px" placeholder="${esc(tr('Lo vede solo lo staff del negozio'))}"></textarea></label>
        <label>${esc(tr('Fino al (compreso)'))}<input id="spUntil" type="date" /></label>
        <p class="muted" style="grid-column:1/-1;margin:0;font-size:.82rem">${esc(tr('Senza data vale finché non la revochi. Le iscrizioni che ha già restano: le trovi segnalate negli avvisi dei tornei.'))}</p>
      </div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="spSubmit" type="button">${esc(tr('Sospendi'))}</button>
      </menu>
    </form>`;
  dlg.showModal();
  $('#spSubmit').addEventListener('click', async () => {
    const body = {
      reason: $('#spReason').value.trim(),
      ends_on: $('#spUntil').value || null,
      ...(who ? { user_id: who.user_id } : { email: $('#spEmail').value.trim() }),
    };
    if (body.reason.length < 3) { toast(tr('Scrivi il motivo.')); return; }
    if (!who && !body.email) { toast(tr("Scrivi l'email del giocatore.")); return; }
    try {
      await apiFetch(`/organizations/${encodeURIComponent(slug)}/suspensions`, { method: 'POST', body: JSON.stringify(body) });
      dlg.close();
      toast(tr('Giocatore sospeso.'));
      onDone?.();
    } catch (err) { toast('Errore: ' + err.message); }
  });
}
