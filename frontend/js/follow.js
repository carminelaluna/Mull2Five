/**
 * follow.js — Seguire un negozio: il pulsante della sua pagina e l'elenco nel profilo.
 * Si segue col proprio account, mai per un profilo gestito: la campanella è di chi legge.
 */
import { esc } from './escape.js';
import { busy } from './form-state.js';
import { t as tr } from './i18n.js';
import { showFailure } from './load-failed.js';
import { apiRequest, getSession, loginUrl } from './session.js';
import { toast } from './catalog.js';

const followed = (opts) => apiRequest('/organizations/following', opts);
const setFollow = (slug, on) => apiRequest(`/organizations/${encodeURIComponent(slug)}/follow`, { method: on ? 'PUT' : 'DELETE' });

/** Il pulsante nella pagina di un negozio. Senza account porta all'accesso, e poi di nuovo qui. */
export async function mountFollow(box, slug) {
  const hint = (on) => (on ? tr('Lo segui: un avviso ti dice quando esce un torneo nuovo.')
    : tr('Ricevi un avviso quando esce un torneo nuovo.'));
  if (!getSession()) {
    box.innerHTML = `<a class="primary" href="${esc(loginUrl())}">${esc(tr('Segui'))}</a><p>${esc(hint(false))}</p>`;
    return;
  }
  const draw = (on, ready = true) => {
    box.innerHTML = `<button class="${on ? 'secondary' : 'primary'}" type="button" ${ready ? '' : 'disabled'}>${esc(on ? tr('Non seguire più') : tr('Segui'))}</button>
      <p role="status">${esc(hint(on))}</p>`;
    box.querySelector('button').addEventListener('click', async (e) => {
      busy(e.currentTarget, true);
      try {
        await setFollow(slug, !on);
        draw(!on);
        box.querySelector('button').focus();
      } catch (err) {
        busy(box.querySelector('button'), false);
        toast(err.message);
      }
    });
  };
  draw(false, false);   // spento finché non si sa se lo segue già
  const load = async () => {
    try {
      draw((await followed()).some((store) => store.slug === slug));
    } catch (err) {
      showFailure(box, err, load);
    }
  };
  await load();
}

/** «Negozi seguiti», nella scheda Account. */
export async function mountFollowed(box) {
  try {
    const stores = await followed({ requireLogin: true });
    box.innerHTML = stores.length ? stores.map((store) => `<div>
        <strong><a href="store.html?s=${encodeURIComponent(store.slug)}">${esc(store.name)}</a></strong>
        ${store.city ? `<p class="muted">${esc(store.city)}</p>` : ''}
      </div>
      <button class="secondary" type="button" data-unfollow="${esc(store.slug)}" aria-label="${esc(tr('Non seguire più {nome}', { nome: store.name }))}">${esc(tr('Non seguire più'))}</button>`).join('')
      : `<p class="muted">${esc(tr('Non segui nessun negozio. Si comincia dalla pagina di un negozio, con «Segui».'))} <a href="stores.html">${esc(tr('Vedi i negozi'))}</a></p>`;
  } catch (err) {
    showFailure(box, err, () => mountFollowed(box));
    return;
  }
  box.querySelectorAll('[data-unfollow]').forEach((btn) => btn.addEventListener('click', async () => {
    busy(btn, true);
    try {
      await setFollow(btn.dataset.unfollow, false);
      await mountFollowed(box);
    } catch (err) {
      busy(btn, false);
      toast(err.message);
    }
  }));
}
