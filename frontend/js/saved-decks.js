/**
 * saved-decks.js — Le liste di "Le mie liste" offerte a un torneo.
 *
 * Si sceglie una lista già fatta in tre posti: la pagina del torneo (nel
 * modulo d'iscrizione e da iscritto), la finestra "Carica lista" di "Le mie
 * iscrizioni" e "Invia a un torneo" in "Le mie liste". Qui c'è solo quali
 * offrire e in che ordine; la si manda con POST /tournaments/{id}/decklist.
 *
 * Più `withRenamed`, per ogni pagina che manda o salva una lista: dice quali
 * carte il server ha riportato al nome inglese.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';

/** Solo le liste del gioco del torneo, prima quelle del suo formato: sono quelle che servono.
    Una lista salvata vuota non si offre: il torneo la rifiuterebbe. */
export function decksFor(decks, { game = '', format = '' } = {}) {
  const wanted = format.toLowerCase();
  const sameFormat = (d) => (d.format || '').toLowerCase() === wanted;
  const ofGame = decks.filter((d) => (d.raw_text || '').trim() && (!game || !d.game || d.game === game));
  return [...ofGame.filter(sameFormat), ...ofGame.filter((d) => !sameFormat(d))];
}

/** "Burn · Modern (60/15)": nome, formato e carte, per riconoscerla nel menu. */
export const deckLabel = (d) => `${d.name} · ${d.format || '—'} (${d.main_count}/${d.side_count})`;

/** Le voci di un menu: la prima, vuota, non manda niente. */
export function deckOptions(decks, first) {
  return `<option value="">${esc(first)}</option>`
    + decks.map((d) => `<option value="${d.id}">${esc(deckLabel(d))}</option>`).join('');
}

const RENAMED_SHOWN = 3;

/** Il messaggio e la sua durata, da passare a `toast`. La lista è del giocatore:
    se il server ha cambiato il nome a una carta lo si dice, con il tempo di leggerlo. */
export function withRenamed(message, renamed, ms = 3200) {
  if (!renamed?.length) return [message, ms];
  // Una sola in più si scrive: "altre 1" occupa quanto il suo nome.
  const limit = renamed.length === RENAMED_SHOWN + 1 ? renamed.length : RENAMED_SHOWN;
  const shown = renamed.slice(0, limit).map((card) => `${card.typed} → ${card.name}`);
  const others = renamed.length - shown.length;
  if (others) shown.push(tr('altre {n}', { n: others }));
  return [`${message} ${tr('Nomi corretti: {elenco}.', { elenco: shown.join(', ') })}`, Math.max(ms, 9000)];
}

/** Le liste che il torneo vuole: una sola, o una per porzione in un evento misto. */
export const deckSegments = (t) => (t.decklist_formats?.length ? t.decklist_formats : ['']);
