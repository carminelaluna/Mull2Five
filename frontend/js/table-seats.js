/**
 * table-seats.js — Chi siede a un tavolo, in ordine di posto.
 *
 * Due posti come sempre, tre o quattro in Commander: lì il server manda `seats`,
 * e il risultato è il posto di chi ha vinto invece di un punteggio.
 */

export const isMultiplayer = (p) => Boolean(p.seats?.length);

/** [{ id, name, lost }]: `lost` è chi ha perso a tavolino mentre gli altri giocano. Un bye è solo. */
export function seatsOf(p) {
  if (isMultiplayer(p)) {
    return p.seats.map((s, i) => ({ id: s.registration_id, name: s.name, lost: (p.lost_seats || []).includes(i + 1) }));
  }
  return [{ id: p.player_a_registration_id, name: p.player_a, lost: false },
    { id: p.player_b_registration_id, name: p.player_b, lost: false }].filter((s) => s.id);
}

/** Il risultato scritto, in una parola: "2-1" in due, "w3" se ha vinto il terzo posto, "w0" se è patta. */
export function resultOf(p) {
  if (!p.result) return '';
  return isMultiplayer(p) ? `w${p.winner_seat || 0}` : `${p.match_wins_a}-${p.match_wins_b}`;
}

/** Lo stesso, proposto da un giocatore e non ancora confermato. */
export const reportOf = (p) => (isMultiplayer(p) ? `w${p.report_winner_seat || 0}` : p.report_score || '');

/** Il corpo della richiesta. `draws` sono le partite finite pari dentro il match, e non ne
    tracciamo: un 1-1 è un match pari con due partite giocate, non una patta di gioco. */
export function resultBody(result) {
  if (result.startsWith('w')) return { winner_seat: Number(result.slice(1)) };
  const [a, b] = result.split('-').map(Number);
  return { match_wins_a: a, match_wins_b: b, draws: 0 };
}

/** Il tavolo ha già un esito, anche solo per uno: gli abbinamenti non si toccano più. */
export const isDecided = (p) => Boolean(p.player_b && (p.result || p.lost_seats?.length));
