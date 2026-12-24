/**
 * organizer-announcements.js — La scheda Annunci di un torneo.
 *
 * Un annuncio senza tag va a tutti gli iscritti. Scegliendo dei tag va a chi ne
 * porta almeno uno: il conteggio si aggiorna prima di scrivere, perche mandare a
 * un sottoinsieme senza sapere quanto e grande e un errore facile da fare.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { showFailure } from './load-failed.js';
import { t as tr } from './i18n.js';
import { $, activeT, apiFetch, panelWaits, startDraw, tabScreen } from './organizer-common.js';

export async function renderAnnunci() {
  const t = activeT();
  if (!t) { $('#panel').innerHTML = '<p class="empty">Apri un evento dalla lista.</p>'; return; }
  const onScreen = startDraw(tabScreen(t.id, 'annunci'));
  if (!onScreen()) return;
  panelWaits(tr('Caricamento annunci…'));

  let list = [];
  let tags = [];
  // Se i tag non arrivano si puo ancora mandare a tutti, che e il caso normale:
  // l'errore non blocca il modulo, ma va detto, non confuso con "non ci sono tag".
  // Un 403 invece e proprio "non ci sono tag": sono del negozio, e un negozio non c'e.
  let erroreTag = null;
  try {
    [list, tags] = await Promise.all([
      apiFetch(`/tournaments/${t.id}/announcements`).then(r => r || []),
      apiFetch('/tags').then(r => r || []).catch((err) => {
        if (err.status !== 403) erroreTag = err;
        return [];
      }),
    ]);
  } catch (err) {
    if (onScreen()) showFailure($('#panel'), err, renderAnnunci);
    return;
  }
  if (!onScreen()) return;

  const inviati = list.map(a => `
    <div class="ann-row">
      <div>
        <strong>${esc(a.title)}</strong>
        ${a.targeted
          ? `<span class="pill warn" title="Annuncio mirato">${esc(a.audience || 'mirato')}</span>`
          : '<span class="pill">tutti</span>'}
        <br><small class="muted">${esc(a.body)}</small>
      </div>
      <small class="muted">${new Date(a.created_at).toLocaleString('it-IT')}</small>
    </div>`).join('') || '<p class="muted">Nessun annuncio.</p>';

  const picker = tags.length
    ? `<fieldset class="tag-picker" style="grid-column:1/-1">
         <legend>${esc(tr('Destinatari'))}</legend>
         <label class="bo-check"><input type="checkbox" id="aAll" checked /> Tutti gli iscritti</label>
         <div id="aTags" class="tag-picker-list">
           ${tags.map(tag => `
             <label class="bo-check"><input type="checkbox" class="a-tag" value="${tag.id}" disabled />
               <span class="player-tag" style="color:${esc(tag.color)}">${esc(tag.name)}</span>
               <small class="muted">${tag.player_count}</small></label>`).join('')}
         </div>
         <p class="muted" id="aCount" style="margin:6px 0 0;font-size:.82rem">&nbsp;</p>
       </fieldset>`
    : erroreTag
      ? `<p class="muted" style="grid-column:1/-1;font-size:.85rem;color:var(--danger)">
           ${esc(tr('Tag non caricati ({motivo}): per ora l\'annuncio va a tutti gli iscritti. Ricarica la scheda per sceglierne i destinatari.', { motivo: erroreTag.message }))}</p>`
      : `<p class="muted" style="grid-column:1/-1;font-size:.85rem">
           L'annuncio va a tutti gli iscritti. Per mandarlo a un sottoinsieme, crea dei
           tag in <strong>Community</strong> e assegnali ai giocatori.</p>`;

  $('#panel').innerHTML = `
    <div class="panel" style="margin-bottom:16px">
      <h3>${esc(tr('Nuovo annuncio'))}</h3>
      <form id="annForm" class="bo-grid">
        <label style="grid-column:1/-1">Titolo<input id="aTitle" required placeholder="Pausa 10 minuti" /></label>
        <label style="grid-column:1/-1">Messaggio<textarea id="aBody" required
          placeholder="Verificate i tavoli, si riprende alle 15:00"></textarea></label>
        ${picker}
        <div class="a-email">
          <label class="bo-check"><input id="aEmail" type="checkbox" /> Invia anche via email</label>
          <small id="aEmailNote" class="muted"></small>
        </div>
        <button class="primary" type="submit" id="aSend">${esc(tr('Invia annuncio'))}</button>
      </form>
    </div>
    <div class="panel"><h3>${esc(tr('Annunci inviati'))}</h3>${inviati}</div>`;

  const boxes = () => [...$('#panel').querySelectorAll('.a-tag')];
  const picked = () => boxes().filter(c => c.checked).map(c => Number(c.value));
  const toEveryone = () => !$('#aAll') || $('#aAll').checked;

  /* Il conteggio arriva dal backend invece di essere stimato qui: e la stessa
     query che decidera i destinatari, quindi non puo divergere da cio che parte. */
  /* L'email parte solo se il server ha un SMTP e il torneo ha le notifiche
     accese. Prima la casella c'era sempre e, senza una delle due, non mandava
     niente senza dirlo. */
  function applicaEmail({ email_status: stato, emails, recipients }) {
    const casella = $('#aEmail');
    const nota = $('#aEmailNote');
    casella.disabled = stato !== 'ok';
    if (casella.disabled) casella.checked = false;
    if (stato === 'no_smtp') {
      nota.textContent = 'Il server non ha un servizio email: l’annuncio arriva in pagina e come notifica, non per email.';
    } else if (stato === 'tournament_off') {
      nota.innerHTML = `${esc(tr('Le email sono spente per questo torneo.'))}
        <button class="mini-button" id="aEmailOn" type="button">${esc(tr('Accendi le email del torneo'))}</button>`;
      $('#aEmailOn').addEventListener('click', async () => {
        try {
          await apiFetch(`/tournaments/${t.id}/controls`, {
            method: 'PATCH', body: JSON.stringify({ email_notifications_enabled: true }),
          });
          // Vale per tutto il torneo, non solo per gli annunci: va detto.
          toast('Email accese: partiranno anche conferme d’iscrizione e abbinamenti.');
          aggiornaConteggio();
        } catch (err) { toast('Errore: ' + err.message); }
      });
    } else if (stato === 'daily_limit') {
      nota.textContent = tr('Hai raggiunto il limite di annunci per email di oggi: questo arriva in pagina e come notifica.');
    } else {
      // Chi non ha confermato la sua email, o non è mai entrato: per email non gli si scrive.
      nota.textContent = emails < recipients
        ? tr("L'email arriva a {n} su {tot}: gli altri non hanno ancora confermato la loro email.", { n: emails, tot: recipients }) : '';
    }
  }

  async function aggiornaConteggio() {
    const box = $('#aCount');   // assente se il negozio non ha tag
    const tagIds = toEveryone() ? [] : picked();
    if (!toEveryone() && !tagIds.length) {
      if (box) box.textContent = 'Nessun tag selezionato: scegline almeno uno, o torna a "Tutti gli iscritti".';
      return;
    }
    if (box) box.textContent = 'Conteggio…';
    try {
      const qs = tagIds.map(id => `tag_ids=${id}`).join('&');
      const r = await apiFetch(`/tournaments/${t.id}/announcements/audience${qs ? '?' + qs : ''}`);
      if (!onScreen()) return;
      applicaEmail(r);
      if (box) {
        box.textContent = r.recipients === r.total
          ? tr('Lo leggono tutti gli iscritti: {tot}.', { tot: r.total })
          : `${tr('Lo leggono {n} iscritti su {tot}.', { n: r.recipients, tot: r.total })}${r.label ? ` (${r.label})` : ''}`;
      }
    } catch (err) {
      if (!onScreen()) return;
      const msg = tr('Conteggio non riuscito: {msg}', { msg: err.message });
      if (box) box.textContent = msg; else $('#aEmailNote').textContent = msg;
    }
  }

  $('#aAll')?.addEventListener('change', () => {
    boxes().forEach(c => { c.disabled = toEveryone(); if (toEveryone()) c.checked = false; });
    aggiornaConteggio();
  });
  boxes().forEach(c => c.addEventListener('change', aggiornaConteggio));
  aggiornaConteggio();

  $('#annForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const tagIds = toEveryone() ? [] : picked();
    if (!toEveryone() && !tagIds.length) { toast('Scegli almeno un tag, o manda a tutti.'); return; }
    const invia = $('#aSend');
    invia.disabled = true;
    try {
      await apiFetch(`/tournaments/${t.id}/announcements`, { method: 'POST', body: JSON.stringify({
        title: $('#aTitle').value.trim(),
        body: $('#aBody').value.trim(),
        send_email: $('#aEmail').checked,
        tag_ids: tagIds,
      })});
      toast('Annuncio inviato.');
      renderAnnunci();
    } catch (err) { toast('Errore: ' + err.message); invia.disabled = false; }
  });
}
