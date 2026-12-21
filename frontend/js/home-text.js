/**
 * home-text.js — Le frasi della home: "Voglio giocare a Modern questa settimana".
 *
 * Ogni carta della home è una frase con dentro le parole da cambiare. Qui ci sono
 * i pezzi che non toccano la pagina: comporre la frase, dire una data come la
 * direbbe una persona, scegliere i tornei, contare i turni.
 */
import { placeLabel } from './catalog.js';
import { esc } from './escape.js';
import { getLang, t as tr } from './i18n.js';

/** Una frase con i segnaposto {nome} riempiti di HTML già pronto (una tendina, un
    <b>). Il resto è testo, e la frase si traduce intera: l'ordine delle parole
    cambia da una lingua all'altra. */
export function sentence(text, slots) {
  return String(text).split(/(\{\w+\})/).map((piece) => {
    const name = /^\{(\w+)\}$/.exec(piece)?.[1];
    return name && name in slots ? slots[name] : esc(piece);
  }).join('');
}

/** La parola in evidenza, quella che non si cambia. */
export const strong = (text) => `<b>${esc(text)}</b>`;

/** La parola che si cambia: una tendina vera. `options` sono coppie [valore, testo]. */
export function word(id, label, options, current) {
  return `<select id="${id}" aria-label="${esc(label)}">${options.map(([value, text]) =>
    `<option value="${esc(value)}"${String(value) === String(current) ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select>`;
}

const dayOf = (iso) => new Date(`${String(iso).slice(0, 10)}T00:00`);

/** Quanti giorni mancano a una data, contati sul calendario e non sulle ore. */
export function daysTo(iso, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((dayOf(iso) - today) / 86400000);
}

/** "oggi", "domani", poi il giorno: breve per gli elenchi, per esteso nelle frasi. */
export function dayText(iso, { long = false, now = new Date() } = {}) {
  const days = daysTo(iso, now);
  if (days === 0) return tr('oggi');
  if (days === 1) return tr('domani');
  const style = long ? { weekday: 'long', day: 'numeric', month: 'long' } : { weekday: 'short', day: 'numeric', month: 'short' };
  return dayOf(iso).toLocaleDateString(getLang(), style);
}

/** Giorno e ora: "domani alle 20:30". Senza orario resta il giorno. */
export function whenText(t, options) {
  const day = dayText(t.starts_on, options);
  return t.start_time ? tr('{giorno} alle {ora}', { giorno: day, ora: String(t.start_time).slice(0, 5) }) : day;
}

/** "Negozio, via, città", senza ripetere il negozio quando il luogo è il negozio stesso. */
export function whereText(t) {
  if (t.is_online) return tr('Online');
  const shop = (t.organization_name || '').trim();
  const place = placeLabel(t);
  if (!shop || place.startsWith(shop)) return place || shop;
  return [shop, place].filter(Boolean).join(', ');
}

/** "vicino a me" arriva fin qui: chi gioca questi chilometri li fa. */
export const NEAR_KM = 100;

/** I tornei che rispondono alla frase, dal più vicino nel tempo. `place` è '' per
    ovunque, 'near' per vicino a me, altrimenti una città. */
export function matching(tournaments, { format = '', days = 90, place = '' }, now = new Date()) {
  return tournaments.filter((t) => (!format || t.format === format)
      && daysTo(t.starts_on, now) >= 0 && daysTo(t.starts_on, now) <= days
      && (!place || (place === 'near' ? t.distance_km != null && t.distance_km <= NEAR_KM : (t.city || '').trim() === place)))
    .sort((a, b) => String(a.starts_on).localeCompare(String(b.starts_on))
      || String(a.start_time || '').localeCompare(String(b.start_time || '')));
}

/** Il periodo con cui si apre la frase: il più corto in cui si gioca qualcosa. */
export function firstWindow(tournaments, place = '', now = new Date()) {
  return [7, 30, 90].find((days) => matching(tournaments, { days, place }, now).length) || 30;
}

/** Turni e orari di un torneo: 50 minuti di gioco e 10 per cambiare tavolo. */
export function roundPlan(players, start) {
  const rounds = Math.ceil(Math.log2(players));
  const [h, m] = start.split(':').map(Number);
  const clock = (i) => `${String((h + i) % 24).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  return { rounds, times: Array.from({ length: rounds }, (_, i) => clock(i)), end: clock(rounds) };
}
