/**
 * mosaic.js — La forma delle tessere del mosaico nel Metagame (decklists.js).
 *
 * Ogni archetipo è una tessera, più grande quanto più si gioca: qui si decide
 * quante colonne e righe prende, su una griglia di 12 colonne, e dove porta.
 */

/** La forma di ogni tessera su una griglia di 12 colonne: la prima grande, la
 *  seconda alta, due piccole accanto, poi file di quattro; l'ultima fila si
 *  allarga per non lasciare buchi. [colonne, righe] */
export function mosaicLayout(count) {
  if (count <= 0) return [];
  if (count === 1) return [[12, 2]];
  if (count === 2) return [[8, 2], [4, 2]];
  if (count === 3) return [[6, 2], [3, 2], [3, 2]];
  const spans = [[6, 2], [3, 2], [3, 1], [3, 1]];
  let rest = count - 4;
  while (rest > 0) {
    const row = Math.min(4, rest);
    for (let i = 0; i < row; i += 1) spans.push([12 / row, 1]);
    rest -= row;
  }
  return spans;
}

/** Al posto del nome di un mazzo: le liste di tutti gli archetipi insieme. */
export const ALL_DECKS = 'tutti';

/** Tutte le liste di un mazzo, con il formato e il periodo del metagame da cui
 *  si parte: così sono tante quante ne dice la tessera. Un mazzo vuoto sono le
 *  liste senza archetipo. */
export function deckListsHref({ deck, format, days }) {
  return `decklists.html?${new URLSearchParams({ deck, format, days })}`;
}
