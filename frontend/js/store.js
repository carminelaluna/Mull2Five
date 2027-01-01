/**
 * store.js — Profilo pubblico di un negozio: anagrafica, calendario e albo d'oro.
 */
import { onReady } from './lang.js';   // prima di tutto: la lingua (vedi lang.js)
import { publicGet, esc, eventTile, updateAuthNav } from './catalog.js';
import { bigName } from './escape.js';
import { mountFollow } from './follow.js';
import { t as tr } from './i18n.js';
import { showMissing, showPageFailure } from './load-failed.js';
import { arrivedFrom, withChannel } from './store-channels.js';

const $ = (s) => document.querySelector(s);

function section(title, items, emptyLabel) {
  return `<section class="rail">
    <div class="rail-head"><h2>${esc(title)}</h2></div>
    ${items.length
      ? `<div class="public-events-grid">${items.map(eventTile).join('')}</div>`
      : `<p class="empty">${esc(emptyLabel)}</p>`}
  </section>`;
}

/* Le sedi del negozio: nome, indirizzo, note per chi arriva e mappa. */
function locationsSection(locations) {
  if (!locations.length) return '';
  const cards = locations.map((loc) => {
    const map = loc.latitude != null && loc.longitude != null
      ? `https://www.openstreetmap.org/?mlat=${loc.latitude}&mlon=${loc.longitude}`
      : null;
    return `<div class="location-card">
      <strong>${esc(loc.name)}</strong>
      ${loc.address || loc.city ? `<span>${esc([loc.address, loc.city].filter(Boolean).join(', '))}</span>` : ''}
      ${loc.notes ? `<span class="muted">${esc(loc.notes)}</span>` : ''}
      ${map ? `<a class="secondary-link" href="${esc(map)}" target="_blank" rel="noopener">Mappa ↗</a>` : ''}
    </div>`;
  }).join('');
  return `<section class="rail">
    <div class="rail-head"><h2>${esc(tr('Dove giochiamo'))}</h2></div>
    <div class="location-list">${cards}</div>
  </section>`;
}

/** Senza logo, l'iniziale del negozio: un riquadro vuoto sembrava un'immagine rotta. */
const blankLogo = (name) => `<div class="profile-logo blank" aria-hidden="true">${esc((name || '?').trim().charAt(0).toUpperCase())}</div>`;

async function load() {
  const slug = new URLSearchParams(location.search).get('s');
  const host = $('#storeProfile');
  if (!slug) { showMissing(host, tr('Negozio non indicato.')); return; }

  let data;
  try {
    data = await publicGet(`/organizations/${encodeURIComponent(slug)}/profile`);
  } catch (err) {
    showPageFailure(host, err, load);
    return;
  }

  const o = data.organization;
  document.title = `${o.name} — Mull2Five`;
  // Link a OpenStreetMap: nessuna chiave API e nessun tracciamento di terze parti.
  const maps = o.latitude != null && o.longitude != null
    ? `https://www.openstreetmap.org/?mlat=${o.latitude}&mlon=${o.longitude}`
    : null;

  host.innerHTML = `
    <div class="profile-head">
      ${o.logo_url
        ? `<img class="profile-logo" src="${esc(o.logo_url)}" alt="${esc(tr('Logo di {nome}', { nome: o.name }))}" />`
        : blankLogo(o.name)}
      <div style="flex:1;min-width:240px">
        <span class="eyebrow">${esc(tr('Negozio'))}${o.is_premium ? ' · Premium' : ''}</span>
        ${bigName(o.name)}
        ${o.description ? `<p style="color:var(--muted);margin:0">${esc(o.description)}</p>` : ''}
        <div class="tile-meta" style="margin-top:8px">
          ${o.city ? `<span>${esc(o.city)}</span>` : ''}
          ${o.address ? `<span>${esc(o.address)}</span>` : ''}
          ${maps ? `<a class="secondary-link" href="${esc(maps)}" target="_blank" rel="noopener">Mappa ↗</a>` : ''}
          ${o.website ? `<a class="secondary-link" href="${esc(o.website)}" target="_blank" rel="noopener">Sito ↗</a>` : ''}
          ${o.source === 'wizards' && o.external_id ? `<a class="secondary-link" href="https://locator.wizards.com/store/${encodeURIComponent(o.external_id)}" target="_blank" rel="noopener">Wizards Store Locator ↗</a>` : ''}
        </div>
        <div class="profile-stats">
          <div class="profile-stat"><strong>${o.upcoming_count}</strong><span>in programma</span></div>
          <div class="profile-stat"><strong>${o.past_count}</strong><span>conclusi</span></div>
        </div>
        ${o.is_default ? '' : '<div class="follow" id="follow"></div>'}
      </div>
    </div>
    ${locationsSection(data.locations || [])}
    ${section('Prossimi eventi', data.upcoming, 'Nessun evento in calendario.')}
    ${section('Eventi conclusi', data.past, 'Nessun evento concluso.')}`;
  // Chi arriva da un link del negozio porta il canale nel torneo che apre: l'iscrizione si conta lì.
  host.querySelectorAll('.tile-title a').forEach((a) => { a.href = withChannel(a.href, arrivedFrom()); });
  if (!o.is_default) mountFollow($('#follow'), o.slug);
  // Un logo che non si carica lascia l'iniziale, come chi non ce l'ha.
  const logo = host.querySelector('img.profile-logo');
  logo?.addEventListener('error', () => {
    logo.insertAdjacentHTML('afterend', blankLogo(o.name));
    logo.remove();
  });
}

onReady(() => { updateAuthNav(); load(); });
