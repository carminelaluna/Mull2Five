/**
 * hand.js — L'ordine delle parti della home: in cima quella che serve a chi guarda.
 *
 * Sono tutte aperte, una sotto l'altra, ognuna sul suo colore. Chi ha un torneo trova
 * per primo il suo; chi non ne ha, dove giocare. Un indirizzo può chiederne una.
 */
export function mountHand(hand) {
  return {
    /** Mette in cima la parte `id`, quando i dati dicono che è quella giusta. */
    first(id) {
      const part = document.getElementById(id);
      if (part && hand.firstElementChild !== part) hand.prepend(part);
    },
    /** Porta alla parte chiesta dall'indirizzo, se c'è. */
    show(id) { document.getElementById(id)?.scrollIntoView(); },
  };
}

/** La parte chiesta dall'indirizzo: index.html#carta-metagame. */
export const cardFromHash = (hash) => /^#carta-([a-z]+)$/.exec(hash || '')?.[1] || '';
