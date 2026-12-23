/**
 * home-text.test.js — Le frasi della home: come si compongono, come si dice una
 * data, quali tornei rispondono.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { cardFromHash } from '../js/hand.js';
import { dayText, daysTo, firstWindow, latest, matching, roundPlan, sentence, whenText, whereText, word, writeSentence } from '../js/home-text.js';

const NOW = new Date('2026-12-21T22:30:00');
const t = (extra) => ({ format: 'Modern', city: 'Milano', starts_on: '2026-12-21', start_time: '20:30', ...extra });

describe('writeSentence', () => {
  it('dice quanto è lunga la scelta fatta, e lo ridice quando cambia', () => {
    const box = document.createElement('h2');
    writeSentence(box, sentence('Gioco {quando}', { quando: word('q', 'Quando', [[0, 'oggi'], [90, 'nei prossimi tre mesi']], 0) }));
    expect(box.style.getPropertyValue('--chars')).toBe('4');
    const pick = box.querySelector('select');
    pick.value = '90';
    pick.dispatchEvent(new Event('change', { bubbles: true }));
    expect(box.style.getPropertyValue('--chars')).toBe('21');
  });
});

describe('sentence', () => {
  it('riempie i segnaposto e protegge il resto', () => {
    expect(sentence('Gioca <a> {dove}, {manca}', { dove: '<b>qui</b>' })).toBe('Gioca &lt;a&gt; <b>qui</b>, {manca}');
  });

  it('la parola da cambiare è una tendina vera, con i testi protetti', () => {
    const html = word('x', 'Dove', [['', 'ovunque'], ['L"A', 'L<A']], 'L"A');
    const select = new DOMParser().parseFromString(html, 'text/html').querySelector('select');
    expect([select.value, select.getAttribute('aria-label'), select.selectedOptions[0].textContent]).toEqual(['L"A', 'Dove', 'L<A']);
  });
});

describe('le date', () => {
  it('contano i giorni di calendario, non le ore', () => {
    expect(daysTo('2026-12-22', NOW)).toBe(1);
    expect(dayText('2026-12-21', { now: NOW })).toBe('oggi');
    expect(whenText(t({ starts_on: '2026-12-22' }), { now: NOW })).toBe('domani alle 20:30');
    expect(whenText(t({ start_time: null }), { now: NOW })).toBe('oggi');
  });

  it('più in là, il giorno per esteso', () => {
    expect(dayText('2026-12-25', { now: NOW, long: true })).toBe('venerdì 25 dicembre');
  });
});

describe('matching', () => {
  const list = [
    t({ id: 1, starts_on: '2027-01-10', city: 'Pescara', distance_km: 12 }),
    t({ id: 2, format: 'Pauper', starts_on: '2026-12-23', distance_km: 400 }),
    t({ id: 3, starts_on: '2026-12-23', start_time: '15:00', distance_km: null }),
    t({ id: 4, starts_on: '2026-12-20' }),
  ];
  const ids = (choice) => matching(list, choice, NOW).map((x) => x.id);

  it('formato, giorni e città, in ordine di data e ora, mai quelli passati', () => {
    expect(ids({})).toEqual([3, 2, 1]);
    expect(ids({ format: 'Pauper' })).toEqual([2]);
    expect(ids({ days: 7 })).toEqual([3, 2]);
    expect(ids({ place: 'Pescara' })).toEqual([1]);
  });

  it('"vicino a me" è entro cento chilometri, e chi non ha una posizione resta fuori', () => {
    expect(ids({ place: 'near' })).toEqual([1]);
  });

  it('la frase si apre sul periodo più corto in cui si gioca', () => {
    expect(firstWindow(list, '', NOW)).toBe(7);
    expect(firstWindow(list, 'Pescara', NOW)).toBe(30);
    expect(firstWindow([], '', NOW)).toBe(30);
  });
});

it('il negozio non si ripete quando è anche il luogo', () => {
  expect(whereText(t({ organization_name: 'Alfa', venue: 'Alfa' }))).toBe('Alfa, Milano');
  expect(whereText(t({ organization_name: 'Alfa', venue: 'Sala grande' }))).toBe('Alfa, Sala grande, Milano');
  expect(whereText(t({ organization_name: '', venue: '' }))).toBe('Milano');
  expect(whereText(t({ is_online: true }))).toBe('Online');
});

it('gli orari dei turni passano la mezzanotte', () => {
  expect(roundPlan(16, '20:30')).toEqual({ rounds: 4, times: ['20:30', '21:30', '22:30', '23:30'], end: '00:30' });
  expect(roundPlan(8, '10:00').rounds).toBe(3);
});

it('la carta chiesta dall’indirizzo', () => {
  expect(cardFromHash('#carta-metagame')).toBe('metagame');
  expect(cardFromHash('#altro')).toBe('');
});

describe('gli ultimi giocati', () => {
  it('sono i più recenti, e l\'elenco di partenza resta com\'è', () => {
    const played = [{ id: 1, starts_on: '2026-12-03' }, { id: 2, starts_on: '2026-12-18' }, { id: 3, starts_on: '2026-12-08' }];
    expect(latest(played, 2).map((t) => t.id)).toEqual([2, 3]);
    expect(played.map((t) => t.id)).toEqual([1, 2, 3]);
  });
});

it('la frase scritta nella pagina è quella che compone home-play.js', () => {
  // Se cambiano le righe che occupa, arrivati i dati la Home si sposta.
  const read = (file) => fs.readFileSync(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', file), 'utf8');
  const say = new DOMParser().parseFromString(read('index.html'), 'text/html').querySelector('#playSay');
  const [text, ...words] = ['Voglio giocare a {formato} {quando} {dove}', 'qualsiasi formato', 'questo mese', 'ovunque'];
  expect(say.textContent).toBe(words.reduce((out, w) => out.replace(/\{\w+\}/, w), text));
  for (const piece of [text, ...words]) expect(read('js/home-play.js')).toContain(`tr('${piece}')`);
});
