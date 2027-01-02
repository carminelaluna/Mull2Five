/**
 * organizer-entry-options.js — I biglietti di un torneo, nelle Impostazioni: «Torneo e
 * cena, 30 €» al posto della quota. Il prezzo non si cambia: chi l'ha preso lo tiene.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { $, apiFetch, isClosed, money } from './organizer-common.js';

export async function renderEntryOptions(t) {
  const box = $('#ticketsBox');
  if (!box) return;
  if (!t.entry_fee_cents) { box.innerHTML = ''; return; }   // gratis: il server non ne fa creare
  const draw = async () => {
    let options;
    try { options = await apiFetch(`/tournaments/${t.id}/entry-options/sold`); } catch (err) { showFailure(box, err, draw); return; }
    if (!box.isConnected) return;
    const closed = isClosed(t);
    box.innerHTML = `<div class="panel">
      <h3>${esc(tr('Biglietti'))}</h3>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr('Chi si iscrive sceglie fra la quota e questi. Un biglietto già preso non si cancella: si chiude, e chi ce l\'ha lo tiene. I codici sconto valgono solo sulla quota.'))}
        ${esc(tr('Un biglietto comprende il torneo e quello che si consuma quel giorno: gli oggetti, per esempio un tappetino, si vendono al banco.'))}</p>
      ${options.length ? `<table class="bo slim">
        <thead><tr><th>${esc(tr('Biglietto'))}</th><th>${esc(tr('Prezzo'))}</th><th>${esc(tr('Presi'))}</th><th></th></tr></thead>
        <tbody>${options.map((o) => `<tr>
          <td class="full"><strong>${esc(o.name)}</strong>${o.closed ? ` <span class="badge">${esc(tr('chiuso'))}</span>`
            : o.sold_out ? ` <span class="badge">${esc(tr('esaurito'))}</span>` : ''}</td>
          <td>${money(o.price_cents)}</td>
          <td data-label="${esc(tr('Presi'))}">${o.taken}${o.places ? ` / ${o.places}` : ''}</td>
          <td class="act">${o.closed || closed ? '' : `<button class="mini-button" data-drop="${o.id}" type="button" style="color:var(--danger)">${esc(tr('Togli'))}</button>`}</td>
        </tr>`).join('')}</tbody></table>`
        : `<p class="muted">${esc(tr('Nessun biglietto: tutti pagano la quota.'))}</p>`}
      ${closed ? '' : `<div class="bo-grid" style="margin-top:10px">
        <label>${esc(tr('Nome del biglietto'))}<input id="oName" maxlength="80" placeholder="${esc(tr('Torneo e cena'))}" /></label>
        <label>${esc(tr('Prezzo €, quota compresa'))}<input id="oPrice" type="number" min="0" step="0.01" placeholder="30,00" /></label>
        <label>${esc(tr('Quanti ce ne sono'))}<input id="oPlaces" type="number" min="0" placeholder="${esc(tr('0 = senza limite'))}" /></label>
      </div>
      <div class="row-actions" style="margin-top:8px">
        <button class="secondary" id="oAdd" type="button">${esc(tr('+ Aggiungi biglietto'))}</button>
      </div>`}</div>`;

    box.querySelectorAll('[data-drop]').forEach((b) => b.addEventListener('click', async () => {
      if (!window.confirm(tr('Togliere il biglietto dalla vendita?'))) return;
      try {
        await apiFetch(`/tournaments/${t.id}/entry-options/${b.dataset.drop}`, { method: 'DELETE' });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); }
    }));
    $('#oAdd')?.addEventListener('click', async (e) => {
      const name = $('#oName').value.trim();
      const price = Math.round((+$('#oPrice').value || 0) * 100);
      if (!name || !price) { toast(tr('Scrivi il nome e il prezzo del biglietto.')); return; }
      e.target.disabled = true;   // un doppio tocco non ne crea due
      try {
        await apiFetch(`/tournaments/${t.id}/entry-options`, {
          method: 'POST', body: JSON.stringify({ name, price_cents: price, places: +$('#oPlaces').value || 0 }),
        });
        await draw();
      } catch (err) { toast('Errore: ' + err.message); e.target.disabled = false; }
    });
  };
  await draw();
}
