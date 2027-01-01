/**
 * entry-options.js — Il menu dei biglietti di un torneo: la quota, poi quelli in
 * vendita. Lo usano il modulo d'iscrizione, il banco e chi cambia biglietto a un iscritto.
 */
import { feeNow, fmtMoney } from './catalog.js';
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

/** `chosen`: quello che l'iscritto ha già, che per lui non è mai esaurito. */
export function entryChoices(t, options, chosen = null) {
  // Il prezzo davanti: da telefono la fine di un nome lungo si taglia.
  const voice = (value, name, cents, soldOut = false) => `<option value="${value}"${soldOut ? ' disabled' : ''}${
    value && value === chosen ? ' selected' : ''}>${esc(soldOut ? tr('esaurito') : fmtMoney(cents))} — ${esc(name)}</option>`;
  return voice('', tr('Solo il torneo'), feeNow(t))
    + options.map((o) => voice(o.id, o.name, o.price_cents, o.sold_out && o.id !== chosen)).join('');
}
