/**
 * organizer-place.js — Dove si gioca un torneo: una sede del negozio, un luogo
 * scritto a mano, o online.
 *
 * Gli stessi campi stanno nel modulo di un torneo nuovo, nelle Impostazioni e
 * nell'importazione del calendario: li riempie questo file.
 */
import { toast } from './catalog.js';
import { esc } from './escape.js';
import { gameInfo } from './games.js';
import { t as tr } from './i18n.js';
import { $ } from './organizer-common.js';
import { myLocations } from './organizer-store.js';

/* Torneo online: al posto della sede la piattaforma (dal catalogo dei giochi)
   e il link che vedono solo gli iscritti. */
export async function bindOnline(prefix, gameCode, current) {
  const box = $(`#${prefix}Online`);
  const game = await gameInfo(gameCode);
  if (!box.isConnected) return;   // la schermata, intanto, è cambiata
  $(`#${prefix}Platform`).innerHTML = (game?.online_platforms || []).map((p) =>
    `<option value="${esc(p.code)}"${p.code === current ? ' selected' : ''}>${esc(p.name)}</option>`).join('');
  const sync = () => {
    $(`#${prefix}Place`).style.display = box.checked ? 'none' : 'contents';
    $(`#${prefix}OnlineFields`).style.display = box.checked ? '' : 'none';
  };
  box.addEventListener('change', sync);
  sync();
}

export const onlineBody = (prefix) => $(`#${prefix}Online`).checked
  ? { is_online: true, online_platform: $(`#${prefix}Platform`).value, online_link: $(`#${prefix}Link`).value.trim() }
  : { is_online: false };

export async function fillLocationChoices(selectSel, wrapSel, venueWrapSel, current) {
  let locations = [];
  try { locations = await myLocations(); } catch (err) {
    if (err.status !== 404) toast(tr('Le sedi non si sono caricate: {errore}', { errore: err.message }));
    return;
  }
  const select = $(selectSel);
  if (select) select.dataset.ready = '1';   // prima, "nessuna sede" non è una scelta
  if (!select || !locations.length) return;   // nessuna sede: resta solo il luogo scritto
  select.innerHTML = `<option value="">${esc(tr('Altro luogo (scrivilo sotto)'))}</option>`
    + locations.map((loc) => `<option value="${loc.id}"${loc.id === current ? ' selected' : ''}>${esc(loc.label)}</option>`).join('');
  // Un negozio con una sola sede la propone già scelta per i tornei nuovi.
  if (current === null && locations.length === 1) select.value = String(locations[0].id);
  $(wrapSel).style.display = '';
  const sync = () => {
    const nascosto = select.value ? 'none' : '';
    document.querySelectorAll(venueWrapSel).forEach((el) => { el.style.display = nascosto; });
  };
  select.addEventListener('change', sync);
  sync();
}
