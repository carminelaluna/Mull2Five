/**
 * privacy-notice.js — L'avviso sulla privacy in basso, una volta sola: il sito usa solo archiviazione
 * tecnica, quindi è un avviso e non una richiesta di consenso (cookie.html).
 *
 * Quando l'informativa cambia si scrivono qui la versione e da quando vale, prima che valga: chi
 * aveva già chiuso l'avviso ne vede un altro, che lo dice.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

const KEY = 'mull2five-privacy-notice-v1';
const POLICY = { version: '1', from: '' };

/* L'altezza dell'avviso sposta in su la CTA fissa, che altrimenti ci finisce sotto. */
const setHeight = (px) => document.documentElement.style.setProperty('--notice-h', `${px}px`);

export function privacyNotice({ version, from } = POLICY) {
  let seen;
  try { seen = localStorage.getItem(KEY); } catch { return; }
  if (seen === version) return;
  const changed = seen && from;
  const text = changed
    ? tr("Cambia l'informativa sulla privacy: la versione nuova vale dal {data}.", { data: from.split('-').reverse().join('/') })
    : tr('Usiamo solo archiviazione tecnica (accesso e preferenze) e statistiche anonime senza cookie. Nessuna profilazione.');
  const bar = document.createElement('div');
  bar.className = 'privacy-notice';
  bar.setAttribute('role', 'region');
  bar.setAttribute('aria-label', tr('Privacy'));
  bar.innerHTML = `<p>${esc(text)}
      <a href="${changed ? '/privacy.html' : '/cookie.html'}">${esc(tr('Dettagli'))}</a></p>
    <button class="primary" type="button">${esc(tr('Ho capito'))}</button>`;
  bar.querySelector('button').addEventListener('click', () => {
    try { localStorage.setItem(KEY, version); } catch { /* resta per questa pagina */ }
    bar.remove();
    setHeight(0);
  });
  document.body.append(bar);
  setHeight(bar.offsetHeight + 16);
}
