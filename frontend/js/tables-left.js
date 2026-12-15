/**
 * tables-left.js — Quante partite mancano alla fine del turno.
 *
 * Lo chiedono tutti in sala, chi gioca e chi aspetta di generare il turno dopo.
 * Lo usano la Regia, gli schermi in sala e la pagina del giocatore; l'app fa lo
 * stesso conto (ManageModels.kt, tablesLeft).
 */
import { t as tr } from './i18n.js';

/** Un bye non si gioca. Un risultato proposto e non confermato è ancora una partita aperta. */
export function tablesLeft(pairings) {
  const tables = (pairings || []).filter((p) => p.player_b);
  return { left: tables.filter((p) => !p.result).length, total: tables.length };
}

/** "Partite ancora in gioco: 3 su 8"; vuoto se non c'è niente da giocare. */
export function matchesLeftText(left, total) {
  if (!total) return '';
  return left
    ? tr('Partite ancora in gioco: {n} su {tot}', { n: left, tot: total })
    : tr('Tutte le partite sono finite');
}

/** Lo stesso, contando i tavoli. Agli schermi in sala il conto lo dà il server: i nomi possono essere privati. */
export function tablesLeftText(pairings) {
  const { left, total } = tablesLeft(pairings);
  return matchesLeftText(left, total);
}
