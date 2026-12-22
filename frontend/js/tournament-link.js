/**
 * tournament-link.js — Il torneo scritto in un link.
 *
 * Negli indirizzi c'è un codice casuale (`event.html?id=k7m2qx9dfa`), l'API
 * chiama i tornei col numero. I link col numero restano validi: stanno nei QR
 * già stampati, nelle email già partite e nelle notifiche (services/inbox.py).
 */
import { apiRequest } from './session.js';

/** Cosa scrivere in un link: il codice, o il numero se il torneo non ce l'ha. */
export const tournamentRef = (t) => t.public_id || t.tournament_id || t.id;

/** Vero se `ref`, preso da un link, è quel torneo. Senza `ref` non è nessuno. */
export const isTournament = (t, ref) => Boolean(ref) && [t.public_id, String(t.id)].includes(ref);

/** Con un link vecchio mette il codice nella barra: chi lo ricopia copia quello. */
function showRef(params, param, tournament) {
  if (!tournament.public_id || tournament.public_id === params.get(param)) return;
  params.set(param, tournament.public_id);
  history.replaceState(history.state, '', `${location.pathname}?${params}${location.hash}`);
}

/** Il torneo intero indicato nell'indirizzo della pagina, con una richiesta sola. */
export async function tournamentOfPage(param) {
  const params = new URLSearchParams(location.search);
  const tournament = await apiRequest(`/tournaments/by-ref/${encodeURIComponent(params.get(param))}/detail`);
  showRef(params, param, tournament);
  return tournament;
}

/**
 * Il numero del torneo indicato nell'indirizzo della pagina, o null se manca. */
export async function tournamentFromUrl(param) {
  const params = new URLSearchParams(location.search);
  const ref = params.get(param);
  if (!ref) return null;
  const tournament = await apiRequest(`/tournaments/by-ref/${encodeURIComponent(ref)}`);
  showRef(params, param, tournament);
  return tournament.id;
}
