/**
 * organizer-fields.js — Le domande all'iscrizione, in fondo a Impostazioni.
 *
 * Quello che il torneo chiede in più a chi si iscrive. Si salvano tutte insieme:
 * le domande che restano tengono le risposte già date, quelle tolte le perdono.
 * Per questo, se il caricamento non riesce, qui si vede l'errore e non un elenco
 * vuoto: salvandolo si cancellavano le domande vere (17/12/2026).
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { apiFetch } from './organizer-common.js';

const FIELD_KINDS = [
  { value: 'text', label: 'Testo libero' },
  { value: 'choice', label: 'Scelta tra opzioni' },
  { value: 'checkbox', label: 'Casella da spuntare' },
];

export async function renderFieldsEditor(box, tournamentId) {
  const url = `/tournaments/${tournamentId}/fields`;
  let saved;
  try {
    saved = await apiFetch(url);
  } catch (err) {
    box.innerHTML = `<div class="panel">
      <h3>${esc(tr("Domande all'iscrizione"))}</h3>
      <p class="muted">${esc(tr('Le domande non si sono caricate: {errore}', { errore: err.message }))}</p>
      <button class="secondary" id="fRetry" type="button">${esc(tr('Riprova'))}</button>
    </div>`;
    box.querySelector('#fRetry').addEventListener('click', () => renderFieldsEditor(box, tournamentId));
    return;
  }
  const toDraft = (list) => list.map((f) => ({ id: f.id, label: f.label, kind: f.kind, options: f.options.join('\n'), required: f.required }));
  let draft = toDraft(saved);
  let savedIds = new Set(saved.map((f) => f.id));

  const draw = () => {
    box.innerHTML = `<div class="panel">
      <h3>${esc(tr("Domande all'iscrizione"))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Le vede chi si iscrive, le risposte le trovi nella scheda Giocatori e nel CSV. Una casella obbligatoria va spuntata per iscriversi: serve per "accetto il regolamento".'))}</p>
      ${draft.map((f, i) => `<div class="field-row" data-i="${i}">
        <input data-k="label" value="${esc(f.label)}" maxlength="160" placeholder="${esc(tr('Domanda'))}" />
        <select data-k="kind">${FIELD_KINDS.map((k) => `<option value="${k.value}"${k.value === f.kind ? ' selected' : ''}>${esc(tr(k.label))}</option>`).join('')}</select>
        <label class="bo-check"><input type="checkbox" data-k="required"${f.required ? ' checked' : ''} /> ${esc(tr('Obbligatoria'))}</label>
        <div class="row-actions">
          <button class="mini-button" data-move="-1" type="button" ${i === 0 ? 'disabled' : ''} aria-label="${esc(tr('Su'))}">↑</button>
          <button class="mini-button" data-move="1" type="button" ${i === draft.length - 1 ? 'disabled' : ''} aria-label="${esc(tr('Giù'))}">↓</button>
          <button class="mini-button" data-remove type="button" style="color:var(--danger)">${esc(tr('Togli'))}</button>
        </div>
        ${f.kind === 'choice' ? `<textarea data-k="options" placeholder="${esc(tr('Una scelta per riga'))}">${esc(f.options)}</textarea>` : ''}
      </div>`).join('') || `<p class="muted">${esc(tr("Nessuna domanda: all'iscrizione si chiede solo l'ID dell'editore."))}</p>`}
      <div class="row-actions" style="margin-top:8px">
        <button class="secondary" id="fAdd" type="button">${esc(tr('+ Aggiungi domanda'))}</button>
        <button class="primary" id="fSave" type="button">${esc(tr('Salva le domande'))}</button>
      </div>
    </div>`;

    box.querySelectorAll('.field-row').forEach((row) => {
      const f = draft[+row.dataset.i];
      row.querySelectorAll('[data-k]').forEach((el) => el.addEventListener(el.type === 'checkbox' || el.tagName === 'SELECT' ? 'change' : 'input', () => {
        f[el.dataset.k] = el.type === 'checkbox' ? el.checked : el.value;
        if (el.dataset.k === 'kind') draw();   // le opzioni compaiono solo per le scelte
      }));
      row.querySelectorAll('[data-move]').forEach((b) => b.addEventListener('click', () => {
        const i = +row.dataset.i;
        const j = i + +b.dataset.move;
        [draft[i], draft[j]] = [draft[j], draft[i]];
        draw();
      }));
      row.querySelector('[data-remove]').addEventListener('click', () => { draft.splice(+row.dataset.i, 1); draw(); });
    });
    box.querySelector('#fAdd').addEventListener('click', () => { draft.push({ id: null, label: '', kind: 'text', options: '', required: false }); draw(); });
    box.querySelector('#fSave').addEventListener('click', async () => {
      const body = draft.filter((f) => f.label.trim()).map((f) => ({
        id: f.id, label: f.label.trim(), kind: f.kind, required: f.required,
        options: f.kind === 'choice' ? f.options.split('\n') : [],
      }));
      // Anche una domanda rimasta senza testo è una domanda tolta.
      const removed = [...savedIds].filter((id) => !body.some((f) => f.id === id));
      if (removed.length && !window.confirm(tr('Le risposte alle domande tolte vanno perse. Continuare?'))) return;
      try {
        const result = await apiFetch(`${url}?${removed.map((id) => `removed=${id}`).join('&')}`, { method: 'PUT', body: JSON.stringify(body) });
        draft = toDraft(result);
        savedIds = new Set(result.map((f) => f.id));
        toast(tr('Domande salvate.'));
        draw();
      } catch (err) { toast('Errore: ' + err.message); }
    });
  };
  draw();
}
