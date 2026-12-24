/**
 * languages.js — Quali lingue ci sono, quale è scelta, e il suo selettore. Senza dizionari:
 * serve anche a early.js, prima che la pagina si disegni. Le traduzioni sono in i18n.js.
 */
export const LANGUAGES = [
  { code: 'it', label: 'Italiano' },
  { code: 'en', label: 'English' },
  { code: 'es', label: 'Español' },
  { code: 'fr', label: 'Français' },
  { code: 'de', label: 'Deutsch' },
];
export const CODES = LANGUAGES.map((l) => l.code);
const STORE_KEY = 'mull2five-lang';

function readStored() {
  try { return localStorage.getItem(STORE_KEY); } catch { return null; }
}

/** La lingua salvata, altrimenti quella del browser se la supportiamo, altrimenti l'italiano. */
export function detectLanguage() {
  const stored = readStored();
  if (CODES.includes(stored)) return stored;
  const browser = (globalThis.navigator?.language || '').slice(0, 2).toLowerCase();
  return CODES.includes(browser) ? browser : 'it';
}

/** Cambia lingua e ricarica la pagina: ogni testo viene ridisegnato da capo. */
export function setLang(lang) {
  if (!CODES.includes(lang)) return;
  try { localStorage.setItem(STORE_KEY, lang); } catch { /* storage bloccato: vale per questa pagina */ }
  globalThis.location?.reload();
}

/** Il selettore, con `current` già scelta. */
export function buildLanguageSelect(current, label) {
  const select = document.createElement('select');
  select.className = 'lang-select';
  select.setAttribute('aria-label', label);
  for (const { code, label: name } of LANGUAGES) {
    const option = document.createElement('option');
    option.value = code;
    option.textContent = name;
    option.selected = code === current;
    select.append(option);
  }
  select.addEventListener('change', () => setLang(select.value));
  return select;
}
