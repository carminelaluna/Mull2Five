/**
 * escape.js — Testo dentro l'HTML, in un posto solo.
 *
 * Converte anche le virgolette. Il testo degli utenti finisce spesso dentro
 * attributi "..." (data-name, value, title): con le copie di esc che lasciavano
 * passare `"`, un nome come  x" onmouseover="…  chiudeva l'attributo e ne apriva
 * un altro, e quel codice girava nel browser di chi guardava — l'avversario, il
 * judge, l'organizzatore — con il suo token di sessione a portata di mano.
 *
 * Solo per l'HTML. Dove il testo va in textContent, confirm() o alert() si passa
 * così com'è: lì le entità si vedrebbero scritte.
 */
const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ENTITIES[c]);

/** Il nome in testa a una pagina. Dice al foglio quanto è lunga la sua parola più lunga (--chars in
    app.css): sul telefono un cognome lungo si fa più piccolo, invece di spezzarsi a metà.
    Una maiuscola occupa circa un quarto in più. */
export function bigName(name) {
  const width = (word) => word.length + (word.match(/\p{Lu}/gu)?.length || 0) / 4;
  return `<h1 style="--chars:${Math.ceil(Math.max(1, ...String(name ?? '').split(/[\s-]+/).map(width)))}">${esc(name)}</h1>`;
}
