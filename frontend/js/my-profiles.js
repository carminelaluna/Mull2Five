/**
 * my-profiles.js — I profili dei figli nella pagina Iscrizioni.
 */
import { actingAs, actingBanner, bindActingBanner, setActing } from './acting.js';
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { apiFetch } from './my-common.js';

/* ── Profili dei minori ──────────────────────────────────
   Sotto l'età minima non si apre un account: il genitore aggiunge il figlio
   come profilo, lo iscrive e lo paga lui; al tavolo gioca con il suo nome. */
export function showActing() {
  const who = actingAs();
  if (!who) return;
  document.querySelector('h1').textContent = tr('Le iscrizioni di {nome}', { nome: who.name });
  document.querySelector('#actingBar').innerHTML = actingBanner();
  bindActingBanner(document.querySelector('#actingBar'));
}

export async function loadProfiles() {
  const box = document.querySelector('#profilesBox');
  if (!box) return;
  // Un profilo gestito non ne gestisce altri: la sezione è del genitore.
  if (actingAs()) { document.querySelector('#profilesSection').hidden = true; return; }
  let profiles = [];
  let minAge = 14;
  try {
    [profiles, minAge] = await Promise.all([
      apiFetch('/auth/me/profiles'),
      fetch('/api/auth/rules').then((r) => r.json()).then((r) => r.min_account_age).catch(() => 14),
    ]);
  } catch (err) { showFailure(box, err, loadProfiles); return; }
  box.innerHTML = `
    <p class="muted-text" style="margin-top:0">${esc(tr('Sotto i {anni} anni non si apre un account da soli: aggiungi qui i tuoi figli. Li iscrivi e paghi tu, e al tavolo giocano con il loro nome.', { anni: minAge }))}</p>
    ${profiles.map((p) => `
      <div class="profile-row">
        <strong>${esc(p.display_name)}</strong>
        <span class="muted-text">${esc(tr('{n} tornei', { n: p.registrations }))}</span>
        <span class="profile-actions">
          <button class="primary" data-act-as="${p.id}" data-name="${esc(p.display_name)}" type="button">${esc(tr('Gestisci le sue iscrizioni'))}</button>
          <button class="secondary" data-drop-profile="${p.id}" data-name="${esc(p.display_name)}" type="button">${esc(tr('Elimina'))}</button>
        </span>
      </div>`).join('')}
    <p class="muted-text" style="font-size:.85rem">
      ${esc(tr('Per aggiungere un profilo scrivici: nasce un account per un minore, quindi lo creiamo noi.'))}
      <a class="secondary-link" href="tickets.html">${esc(tr('Chiedi un profilo'))}</a>
    </p>`;
  box.querySelectorAll('[data-act-as]').forEach((b) => b.addEventListener('click', () => {
    setActing({ id: b.dataset.actAs, name: b.dataset.name });
    location.reload();
  }));
  box.querySelectorAll('[data-drop-profile]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(tr('Eliminare il profilo di {nome}? Esce dai tornei in calendario e da quello in corso. I risultati già giocati restano, senza il nome. Non si può annullare.', { nome: b.dataset.name }))) return;
    try {
      await apiFetch(`/auth/me/profiles/${b.dataset.dropProfile}`, { method: 'DELETE' });
      loadProfiles();
    } catch (err) { toast(err.message); }
  }));
}
