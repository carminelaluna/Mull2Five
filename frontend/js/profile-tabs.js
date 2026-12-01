/**
 * profile-tabs.js — Le schede del proprio profilo.
 *
 * Statistiche, iscrizioni, liste e account sono pagine diverse, ma per chi le
 * usa sono un posto solo: il profilo. In alto c'è solo "Profilo"; dentro, queste
 * schede portano dall'una all'altra. La scheda è la pagina, quindi l'indirizzo
 * di ognuna resta un link da salvare.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

/** Le schede, nell'ordine in cui si vedono; `pid` è l'ID pubblico del profilo. */
export function profileTabs(pid) {
  return [
    { key: 'stats', label: tr('Statistiche'), href: `player.html?p=${encodeURIComponent(pid || '')}` },
    { key: 'registrations', label: tr('Iscrizioni'), href: 'my-registrations.html' },
    { key: 'decks', label: tr('Liste'), href: 'decks.html' },
    { key: 'account', label: tr('Account'), href: 'account.html' },
  ];
}

/** Il markup delle schede, con `active` evidenziata. */
export function profileTabsHtml(pid, active) {
  const links = profileTabs(pid).map((tab) => `
    <a class="tab${tab.key === active ? ' active' : ''}" href="${esc(tab.href)}"${tab.key === active ? ' aria-current="page"' : ''}>${esc(tab.label)}</a>`).join('');
  return `<nav class="tabs profile-tabs" aria-label="${esc(tr('Il mio profilo'))}">${links}</nav>`;
}

/** Mette le schede in `#profileTabs`, se la pagina lo ha. */
export function renderProfileTabs(pid, active) {
  const slot = document.querySelector('#profileTabs');
  if (slot) slot.innerHTML = profileTabsHtml(pid, active);
}
