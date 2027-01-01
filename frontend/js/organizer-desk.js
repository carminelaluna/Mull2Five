/**
 * organizer-desk.js — "Iscrivi al banco": una persona scrivendone il nome, o un
 * gruppo di clienti scelto dai tag del negozio.
 */
import { toast } from './catalog.js';
import { entryChoices } from './entry-options.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { $, apiFetch, loadTournaments } from './organizer-common.js';

/** Perché uno non si può spuntare. */
const whyNot = (blocked) => ({
  already: tr('Già iscritto'),
  withdrawn: tr("Aveva annullato: premi «Reintegra» nell'elenco"),
  suspended: tr("Sospeso dagli eventi del negozio"),
  judge: tr('Arbitra questo torneo'),
}[blocked] || '');

const tagBadge = (tag) => `<span class="player-tag" translate="no" style="color:${esc(tag.color)}">${esc(tag.name)}</span>`;

export function openDeskDialog(t, onDone) {
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <form method="dialog" class="modal">
      <header><div><span class="eyebrow">Iscrizione</span><h2>${esc(tr('Iscrivi al banco'))}</h2></div>
        <button class="icon-button" value="cancel" formnovalidate>&times;</button></header>
      <div class="row-actions" id="wMode" hidden>
        <button class="chip" data-mode="one" type="button" aria-pressed="true">${esc(tr('Un giocatore'))}</button>
        <button class="chip" data-mode="tags" type="button" aria-pressed="false">${esc(tr('Un gruppo, dai tag'))}</button>
      </div>
      <div class="bo-grid" id="wOne">
        <label>Email <small class="muted">${esc(tr('(vuota: ospite senza account)'))}</small><input id="wEmail" type="email" placeholder="player@email.com" /></label>
        <label>Nome<input id="wName" required placeholder="Mario Rossi" /></label>
        <label>Wizards<input id="wWiz" placeholder="##########" /></label>
        <label id="wTicketWrap" hidden>${esc(tr('Biglietto'))}<select id="wTicket"></select></label>
        <label class="bo-check"><input id="wPaid" type="checkbox" checked /> Pagato (contanti)</label>
      </div>
      <div class="desk-group" id="wGroup" hidden></div>
      <menu>
        <button class="secondary" value="cancel" formnovalidate>${esc(tr('Annulla'))}</button>
        <button class="primary" id="wSubmit" type="button">${esc(tr('Iscrivi'))}</button>
      </menu>
    </form>`;
  dlg.showModal();

  const submit = $('#wSubmit');
  const done = async (message) => {
    dlg.close();
    toast(message);
    await loadTournaments();   // aggiorna il conteggio sulla briciola
    onDone();
  };

  const addOne = async () => {
    const body = {
      email: $('#wEmail').value.trim() || null,
      display_name: $('#wName').value.trim(),
      wizards_account: $('#wWiz').value.trim(),
      mark_paid: $('#wPaid').checked,
      entry_option_id: +$('#wTicket').value || null,
    };
    if (!body.display_name) { toast(tr('Il nome è obbligatorio.')); return; }
    await apiFetch(`/tournaments/${t.id}/walk-in`, { method: 'POST', body: JSON.stringify(body) });
    await done(tr('Iscritto.'));
  };

  let group = null;   // c'è solo se il negozio ha dei tag
  let mode = 'one';
  const drawSubmit = () => {
    const n = mode === 'tags' ? group.chosen().length : 0;
    submit.disabled = mode === 'tags' && !n;
    submit.textContent = n ? tr('Iscrivi {n}', { n }) : tr('Iscrivi');
  };

  submit.addEventListener('click', async () => {
    submit.disabled = true;   // un doppio tocco non iscrive due volte
    try {
      if (mode === 'one') await addOne(); else await done(await group.enrol());
    } catch (err) { toast('Errore: ' + err.message); }
    if (dlg.contains(submit)) drawSubmit();
  });

  $('#wMode').addEventListener('click', (e) => {
    const button = e.target.closest('[data-mode]');
    if (!button) return;
    mode = button.dataset.mode;
    $('#wMode').querySelectorAll('[data-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
    $('#wOne').hidden = mode !== 'one';
    $('#wGroup').hidden = mode !== 'tags';
    drawSubmit();
  });

  // Senza il menu chi ha chiesto la cena entrerebbe con la quota base: lo si dice.
  if (t.entry_fee_cents > 0) {
    apiFetch(`/tournaments/${t.id}/entry-options`).then((options) => {
      if (!dlg.contains(submit) || !options.length) return;
      $('#wTicket').innerHTML = entryChoices(t, options);
      $('#wTicketWrap').hidden = false;
    }).catch((err) => toast(tr('Biglietti non caricati: {motivo}', { motivo: err.message })));
  }

  // I tag sono del negozio: senza (403), o se non arrivano, resta il modulo di sempre.
  apiFetch('/tags').then((tags) => {
    if (!dlg.contains(submit) || !tags?.length) return;
    group = tagGroup($('#wGroup'), t, tags, drawSubmit);
    $('#wMode').hidden = false;
  }).catch((err) => {
    if (err.status !== 403) toast(tr('Tag non caricati: {motivo}', { motivo: err.message }));
  });
}

/** I tag, i clienti che li portano e chi è spuntato. */
function tagGroup(box, t, tags, onChange) {
  box.innerHTML = `
    <fieldset class="tag-picker">
      <legend>${esc(tr('Chi porta almeno uno di questi tag'))}</legend>
      <div class="tag-picker-list" data-tags>${tags.map((tag) => `
        <label class="bo-check"><input type="checkbox" value="${tag.id}" /> ${tagBadge(tag)}
          <small class="muted">${tag.player_count}</small></label>`).join('')}</div>
    </fieldset>
    <div data-people aria-live="polite"></div>
    ${t.entry_fee_cents > 0 ? `<label class="bo-check"><input type="checkbox" data-paid /> ${esc(tr('Segna tutti come pagati al banco'))}</label>` : ''}`;
  const list = box.querySelector('[data-people]');
  const picked = () => [...box.querySelectorAll('[data-tags] input:checked')].map((i) => Number(i.value));
  const chosen = () => [...list.querySelectorAll('[data-player]:checked')].map((i) => Number(i.dataset.player));
  let asked = 0;
  let kept = new Set();   // chi era spuntato: fuori da load(), perché resti anche dopo un guasto

  const draw = (people) => {
    const free = people.filter((p) => !p.blocked);
    const rows = people.map((p) => {
      const note = whyNot(p.blocked) || (p.is_guest ? tr('ospite') : '');
      return `<label class="bo-check desk-person"><input type="checkbox" data-player="${p.id}"
          ${p.blocked ? 'disabled' : ''} ${!p.blocked && kept.has(p.id) ? 'checked' : ''} />
        <span><strong translate="no">${esc(p.display_name)}</strong> ${p.tags.map(tagBadge).join(' ')}
          ${note ? `<small class="muted">${esc(note)}</small>` : ''}</span></label>`;
    }).join('');
    list.innerHTML = !people.length ? `<p class="muted">${esc(tr('Nessun giocatore porta questi tag.'))}</p>` : `
      ${free.length > 1 ? `<label class="bo-check"><input type="checkbox" data-all /> ${esc(tr('Seleziona tutti ({n})', { n: free.length }))}</label>` : ''}
      <div class="desk-people">${rows}</div>`;
    sync();
  };

  function sync() {
    const all = list.querySelector('[data-all]');
    const n = chosen().length;
    if (all) {
      const free = list.querySelectorAll('[data-player]:enabled').length;
      all.checked = n === free;
      all.indeterminate = n > 0 && n < free;
    }
    onChange();
  }

  // Cambiando i tag chi era spuntato lo resta, se c'è ancora.
  async function load() {
    const turn = ++asked;
    if (!list.querySelector('[data-retry]')) kept = new Set(chosen());
    const ids = picked();
    if (!ids.length) { list.innerHTML = ''; onChange(); return; }
    try {
      const people = await apiFetch(`/tournaments/${t.id}/desk-players?${ids.map((id) => `tag_ids=${id}`).join('&')}`);
      if (turn === asked) draw(people);
    } catch (err) {
      if (turn !== asked) return;
      showFailure(list, err, load);
      onChange();
    }
  }

  box.querySelector('[data-tags]').addEventListener('change', load);
  list.addEventListener('change', (e) => {
    if (e.target.matches('[data-all]')) {
      list.querySelectorAll('[data-player]:enabled').forEach((i) => { i.checked = e.target.checked; });
    }
    sync();
  });

  return {
    chosen,
    /** Iscrive gli spuntati e dice com'è andata. */
    async enrol() {
      const result = await apiFetch(`/tournaments/${t.id}/desk-players`, {
        method: 'POST',
        body: JSON.stringify({
          tag_ids: picked(), user_ids: chosen(), mark_paid: Boolean(box.querySelector('[data-paid]')?.checked),
        }),
      });
      return [
        result.added === 1 ? tr('Iscritto 1 giocatore.') : tr('Iscritti {n} giocatori.', { n: result.added }),
        result.waitlisted ? tr("In lista d'attesa: {n}.", { n: result.waitlisted }) : '',
        result.skipped ? tr('Saltati: {n}.', { n: result.skipped }) : '',
      ].filter(Boolean).join(' ');
    },
  };
}
