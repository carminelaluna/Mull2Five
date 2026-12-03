/**
 * deck-name.js — Il nome del mazzo, obbligatorio quando si carica una lista.
 *
 * Una tendina con i mazzi del formato (`GET /api/decks/names`) e, in cima, "Altro"
 * per scriverlo a mano: così lo stesso mazzo si chiama sempre allo stesso modo, e
 * il metagame conta bene. Se l'elenco non c'è (formato di casa, niente rete) resta
 * solo il campo da scrivere.
 */
import { esc } from './escape.js';
import { ALTRO } from './formats.js';
import { t as tr } from './i18n.js';
import { apiRequest } from './session.js';

const MAX = 120;
const el = (id) => document.querySelector(`#${id}`);

export function deckNamePicker(id) {
  return `<select id="${id}" translate="no" style="display:none"></select>
    <input id="${id}Altro" maxlength="${MAX}" placeholder="${esc(tr('Scrivi il nome del mazzo'))}" />`;
}

/** Riempie la tendina. `current` è il nome già dato: se non è in elenco, si scrive a mano. */
export async function fillDeckNames(id, { game = 'mtg', format = '', current = '' } = {}) {
  const box = el(id);
  if (!box) return;
  const wanted = `${game}|${format}`;
  box.dataset.wanted = wanted;
  setDeckName(id, current);
  let names = [];
  try {
    const query = new URLSearchParams({ game: game || 'mtg', format: format || '' });
    names = (await apiRequest(`/decks/names?${query}`))?.names || [];
  } catch { /* resta il campo da scrivere */ }
  // Nel frattempo si è chiuso il modulo o cambiato formato: vince l'ultima richiesta.
  if (el(id) !== box || box.dataset.wanted !== wanted) return;
  const typed = deckNameValue(id) || current;   // si può scrivere mentre l'elenco arriva
  box.innerHTML = names.length
    ? `<option value="">${esc(tr('— Scegli il mazzo —'))}</option>
       <option value="${ALTRO}">${esc(tr('Altro: lo scrivo io'))}</option>
       ${names.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join('')}`
    : '';
  setDeckName(id, typed);
}

export function setDeckName(id, value = '') {
  const box = el(id);
  const other = el(`${id}Altro`);
  const wanted = value.trim().toLowerCase();
  const known = [...box.options].find((o) => o.value && o.value !== ALTRO && o.value.toLowerCase() === wanted);
  const empty = !box.options.length;
  box.style.display = empty ? 'none' : '';
  if (known) box.value = known.value;
  else if (!empty) box.value = wanted ? ALTRO : '';
  other.value = known ? '' : value;
  other.style.display = empty || box.value === ALTRO ? '' : 'none';
  other.style.marginTop = empty ? '' : '6px';
}

/** `onChange` riceve il nome a ogni cambio. */
export function bindDeckName(id, onChange = () => {}) {
  const box = el(id);
  const other = el(`${id}Altro`);
  box.addEventListener('change', () => {
    other.style.display = box.value === ALTRO ? '' : 'none';
    if (box.value === ALTRO) other.focus();
    onChange(deckNameValue(id));
  });
  other.addEventListener('input', () => onChange(deckNameValue(id)));
}

export function deckNameValue(id) {
  const box = el(id);
  return !box.options.length || box.value === ALTRO ? el(`${id}Altro`).value.trim() : box.value;
}

/** Porta il cursore dove manca il nome. */
export function focusDeckName(id) {
  const box = el(id);
  (box.options.length && box.value !== ALTRO ? box : el(`${id}Altro`)).focus();
}
