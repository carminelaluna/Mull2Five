/**
 * translations.test.js — Nessuna frase senza traduzione.
 *
 * Le chiavi del dizionario sono i testi italiani: se qualcuno cambia una frase
 * e dimentica i dizionari, nelle altre lingue ricompare l'italiano senza che
 * nessuno se ne accorga. Qui si legge il codice, si raccolgono le frasi passate
 * a t()/tr() e si controlla che ci siano in tutte le lingue.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseAst } from 'vite';
import { describe, expect, it } from 'vitest';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const LANGUAGES = ['en', 'es', 'fr', 'de'];
// t('…') e tr('…'), anche con apostrofi escapati; i testi costruiti a pezzi non si vedono.
const CALL = /(?<![\w$.])(?:t|tr)\(\s*(['"])((?:\\.|(?!\1).)+?)\1/g;

function phrases() {
  const found = new Map();
  for (const name of fs.readdirSync(path.join(ROOT, 'js'))) {
    if (!name.endsWith('.js')) continue;
    const source = fs.readFileSync(path.join(ROOT, 'js', name), 'utf8');
    for (const match of source.matchAll(CALL)) {
      const text = match[2].replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\\\/g, '\\');
      if (!found.has(text)) found.set(text, name);
    }
  }
  return found;
}

/** Le chiamate t('…', { … }): la frase, i segnaposto che ha e i valori che riceve. */
function callsWithValues() {
  const calls = [];
  const visit = (node, file) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) { node.forEach((child) => visit(child, file)); return; }
    const [text, values] = node.type === 'CallExpression' ? node.arguments : [];
    if (['t', 'tr'].includes(node.callee?.name) && typeof text?.value === 'string'
        && values?.type === 'ObjectExpression' && values.properties.every((p) => p.type === 'Property')) {
      calls.push({ file, text: text.value,
        slots: [...new Set([...text.value.matchAll(/\{(\w+)\}/g)].map((m) => m[1]))].sort(),
        values: values.properties.map((p) => p.key.name ?? p.key.value).sort() });
    }
    Object.values(node).forEach((child) => visit(child, file));
  };
  for (const file of fs.readdirSync(path.join(ROOT, 'js')).filter((name) => name.endsWith('.js'))) {
    visit(parseAst(fs.readFileSync(path.join(ROOT, 'js', file), 'utf8')), file);
  }
  return calls;
}

/* Nomi ed esempi: restano così in ogni lingua. */
const SAME = new Set(['Mull2Five', 'mull2five.it', 'Judge', 'Decklist', 'Deck check', 'Community', 'Meta', 'Magic', 'Wizards',
  'Wizards Account', 'Wizards Store Locator ↗', 'Stripe', 'Online Stripe', 'Online PayPal', 'Checkout', 'Logo (URL)', 'Bracket Top 8',
  'Milano', 'RCQ Modern', 'min', '⏹ Stop', '+5 min', '+10 min', 'Slow play, deck error…', 'https://…', 'blob vuoto', 'index.html']);
const SHOWS = /^(toast|placeholder|Error|prompt|confirm|alert|fillText)$/;
const plain = (text) => text.replace(/\s+/g, ' ').trim();

/** Le frasi che finiscono sullo schermo senza passare da t(). Intere le traduce i18n.js mentre la pagina
 *  si disegna, se stanno nei dizionari; quelle con un valore in mezzo no, e vogliono t() col segnaposto. */
function shownWithoutT() {
  const whole = []; const pieces = [];
  const word = (text) => /[a-zà-ù]{3}/.test(text) && !/[;=]|@|&#10;/.test(text);
  for (const file of fs.readdirSync(path.join(ROOT, 'js')).filter((name) => name.endsWith('.js'))) {
    const add = (list, text) => { if (word(text) && !SAME.has(plain(text))) list.push([plain(text), file]); };
    const template = (node) => node.quasis.map((q) => q.value.cooked).join('\u0001');
    const visit = (node) => {
      if (!node || typeof node !== 'object') return;
      if (Array.isArray(node)) { node.forEach(visit); return; }
      const name = node.callee?.name || node.callee?.property?.name;
      if (['CallExpression', 'NewExpression'].includes(node.type) && SHOWS.test(name || '')) {
        for (const arg of node.arguments) {
          if (typeof arg.value === 'string') add(whole, arg.value);
          // "Errore: " davanti al messaggio del server lo traduce toast().
          if (arg.type === 'BinaryExpression' && typeof arg.left.value === 'string' && arg.left.value !== 'Errore: ') add(pieces, arg.left.value);
          if (arg.type === 'TemplateLiteral' && !/[<>]/.test(template(arg))) add(pieces, template(arg));
        }
      }
      if (node.type === 'TemplateLiteral') {
        for (const [, text] of template(node).matchAll(/>([^<>{}]+)(?=<)/g)) {
          // Un valore che comincia con un tag non spezza la frase: "Formato" prima della sua tendina.
          if (!text.includes('\u0001')) add(whole, text);
          else if (!['Formato\u0001', '\u0001 — pod'].includes(plain(text))) add(pieces, text);
        }
      }
      Object.values(node).forEach(visit);
    };
    visit(parseAst(fs.readFileSync(path.join(ROOT, 'js', file), 'utf8')));
  }
  return { whole, pieces };
}

const dictionaries = Object.fromEntries(
  LANGUAGES.map((lang) => [lang, JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', `${lang}.json`), 'utf8'))]),
);

describe('i dizionari', () => {
  it('hanno tutte le frasi che il codice traduce', () => {
    const missing = [];
    for (const [text, file] of phrases()) {
      for (const lang of LANGUAGES) {
        if (!(text in dictionaries[lang])) missing.push(`${lang}: "${text}" (${file})`);
      }
    }
    expect(missing).toEqual([]);
  });

  it('hanno anche le frasi mostrate senza t()', () => {
    const { whole, pieces } = shownWithoutT();
    expect(whole.length).toBeGreaterThan(150);
    // Basta l'inglese: dove una lingua dice come l'italiano ("Calendario") la frase può mancare.
    expect(whole.filter(([text]) => !(text in dictionaries.en))).toEqual([]);
    expect(pieces).toEqual([]);
  });

  it('ricevono i valori che la frase aspetta, con lo stesso nome', () => {
    // Un nome diverso non dà errore: sullo schermo resta scritto "{tornei}".
    const calls = callsWithValues();
    expect(calls.length).toBeGreaterThan(150);
    expect(calls.filter((c) => c.slots.join() !== c.values.join())).toEqual([]);
  });

  it('non hanno traduzioni vuote', () => {
    const empty = [];
    for (const lang of LANGUAGES) {
      for (const [key, value] of Object.entries(dictionaries[lang])) {
        if (!String(value).trim()) empty.push(`${lang}: "${key}"`);
      }
    }
    expect(empty).toEqual([]);
  });

  it('tengono i segnaposto della frase italiana', () => {
    const broken = [];
    const slots = (text) => (text.match(/\{[a-z_]+\}/g) || []).sort().join(',');
    for (const lang of LANGUAGES) {
      for (const [key, value] of Object.entries(dictionaries[lang])) {
        if (slots(key) !== slots(String(value))) broken.push(`${lang}: "${key}" → "${value}"`);
      }
    }
    expect(broken).toEqual([]);
  });
});
