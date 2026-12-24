/** sentence.js — Le frasi con dentro parole in evidenza. Da solo, perché serve anche a early.js. */
import { esc } from './escape.js';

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
