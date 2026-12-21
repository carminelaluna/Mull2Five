/**
 * when.js — Le date dette come le direbbe una persona: "domani", "ven 25 dic".
 *
 * Un posto solo per tutte le pagine: prima la home diceva "domani" e la pagina
 * del torneo "22/12/2026", e chi legge doveva fare il conto da sé.
 */
import { getLang, t as tr } from './i18n.js';

const dayOf = (iso) => new Date(`${String(iso).slice(0, 10)}T00:00`);

/** Quanti giorni mancano a una data, contati sul calendario e non sulle ore. */
export function daysTo(iso, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((dayOf(iso) - today) / 86400000);
}

/** "oggi", "domani", poi il giorno: breve per gli elenchi, per esteso nelle frasi.
    Il giorno della settimana serve a chi deve venire; di un torneo passato, o lontano
    quasi un anno, serve l'anno. */
export function dayText(iso, { long = false, now = new Date() } = {}) {
  if (!iso) return '—';
  const days = daysTo(iso, now);
  if (days === 0) return tr('oggi');
  if (days === 1) return tr('domani');
  const style = { day: 'numeric', month: long ? 'long' : 'short' };
  if (days < 0 || days > 300) style.year = 'numeric';
  else style.weekday = long ? 'long' : 'short';
  return dayOf(iso).toLocaleDateString(getLang(), style);
}

/** Giorno e ora: "domani alle 20:30". Senza orario resta il giorno. */
export function whenText(t, options) {
  const day = dayText(t.starts_on, options);
  return t.start_time ? tr('{giorno} alle {ora}', { giorno: day, ora: String(t.start_time).slice(0, 5) }) : day;
}

/** La prima lettera maiuscola, per una data che apre una riga. */
export const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
