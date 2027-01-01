/**
 * organizer-eventlink.js — Il file degli iscritti da caricare su EventLink.
 *
 * EventLink legge solo la prima colonna di un CSV: l'email dell'account Wizards o un
 * nome, senza doppioni. Lo carica una persona con la loro funzione: uno script che entra
 * in EventLink è vietato da Wizards (docs/storia.md).
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { $, apiFetch, downloadText } from './organizer-common.js';

// In quel campo c'è anche chi ha scritto un numero o il nome di Arena: su EventLink non valgono.
const EMAIL = /^[^\s@,;"=+-][^\s@,;"]*@[^\s@,;"]+\.[^\s@,;"]+$/;

/* Virgole, virgolette e segni da formula si tolgono: il formato provato su EventLink è il
   nome nudo, e un'altra colonna non la leggerebbe. */
const plainName = (r) => (r.player?.display_name || '').replace(/[\s,;"]+/g, ' ').replace(/^[\s=+\-@]+/, '').trim()
  || tr('Giocatore');

/* Chi ha un posto, una riga a testa. `email` è vuota per chi va col nome. */
export function eventLinkRows(players) {
  const used = new Set();
  return players.filter((r) => !r.waitlisted && !r.dropped).map((reg) => {
    const account = (reg.wizards_account || '').trim();
    const email = EMAIL.test(account) && !used.has(account.toLowerCase()) ? account : '';
    const name = plainName(reg);
    let line = email || name;
    for (let n = 2; used.has(line.toLowerCase()); n += 1) line = `${name} (${n})`;
    used.add(line.toLowerCase());
    return { reg, email, line };
  });
}

export function openEventLinkDialog(t, players, filename) {
  // Chi è senza email sta in cima, e ci resta anche dopo averla scritta: una riga che si sposta confonde.
  const people = eventLinkRows(players).sort((a, b) => !!a.email - !!b.email);
  const dlg = $('#boDialog');
  dlg.innerHTML = `
    <div class="modal">
      <header><div><span class="eyebrow">${esc(tr('Iscrizioni'))}</span><h2>${esc(tr('File per EventLink'))}</h2></div>
        <form method="dialog"><button class="icon-button" aria-label="${esc(tr('Chiudi'))}">&times;</button></form></header>
      <p class="muted" style="margin-top:0;font-size:.85rem">${esc(tr("Un elenco degli iscritti da caricare su EventLink mentre crei l'evento (Invite List Import). Scaricalo a iscrizioni chiuse. Chi non ha scritto l'email del suo account Wizards entra col nome, come ospite."))}</p>
      <p id="elCount" role="status" style="margin:0 0 8px"></p>
      <div style="max-height:320px;overflow:auto"><table class="bo slim"><thead><tr>
        <th>${esc(tr('Giocatore'))}</th><th>${esc(tr('Email Wizards'))}</th></tr></thead>
        <tbody>${people.map(({ reg }) => `<tr data-el="${reg.id}">
          <td class="full"><strong>${esc(reg.player?.display_name || '')}</strong></td>
          <td data-label="${esc(tr('Email Wizards'))}"><form style="display:flex;gap:8px;align-items:center">
            <input maxlength="80" value="${esc(reg.wizards_account || '')}" placeholder="${esc(tr('manca'))}" autocomplete="off" style="flex:1;min-width:min(260px, 50vw)"
              aria-label="${esc(tr('Email Wizards di {nome}', { nome: reg.player?.display_name || '' }))}" />
            <button class="mini-button" type="submit">${esc(tr('Salva'))}</button></form></td></tr>`).join('')
          || `<tr><td colspan="2" class="muted">${esc(tr('Ancora nessun iscritto.'))}</td></tr>`}</tbody></table></div>
      <menu><button class="primary" id="elGo" type="button"${people.length ? '' : ' disabled'}>${esc(tr('Scarica il file'))}</button></menu>
    </div>`;

  const count = () => {
    const rows = eventLinkRows(players);
    const withEmail = rows.filter((r) => r.email).length;
    $('#elCount').textContent = tr("Con l'email Wizards: {n}. Solo col nome: {m}.", { n: withEmail, m: rows.length - withEmail });
  };
  count();

  people.forEach(({ reg }) => {
    const form = dlg.querySelector(`[data-el="${reg.id}"] form`);
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const value = form.querySelector('input').value.trim();
      const button = form.querySelector('button');
      button.disabled = true;
      try {
        await apiFetch(`/tournaments/${t.id}/registrations/${reg.id}/publisher-id`, {
          method: 'PUT', body: JSON.stringify({ publisher_id: value }),
        });
        reg.wizards_account = value;
        if (dlg.contains(form)) count();
        toast(tr('Aggiornato ✓'));
      } catch (err) { toast('Errore: ' + err.message); }
      button.disabled = false;
    });
  });
  $('#elGo').addEventListener('click', () => {
    downloadText(filename, `${eventLinkRows(players).map((r) => r.line).join('\r\n')}\r\n`);
  });
  dlg.showModal();
}
