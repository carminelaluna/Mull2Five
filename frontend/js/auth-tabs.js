/**
 * auth-tabs.js — Accedi o Registrati: quale modulo si vede, e la frase grande che dice
 * perché si entra. Lo fa early.js prima che la pagina si veda, e poi login-public.js.
 */
import { sentence, strong } from './sentence.js';

/** L'iscrizione lasciata a metà, il back-office, o il primo torneo. */
export function sayWhy(tr) {
  const [page, query] = (new URLSearchParams(location.search).get('next') || '').trim().replace(/^\//, '').split('?');
  const signingUp = page === 'event.html' && new URLSearchParams(query).has('iscriviti');
  const registering = !document.querySelector('#formRegister').classList.contains('hidden');
  const organizes = registering ? document.querySelector('#regRole').value === 'organizer' : page === 'organizer.html';
  const goal = signingUp && !organizes ? tr('completa l’iscrizione al torneo')
    : organizes ? (registering ? tr('organizza il tuo primo torneo') : tr('gestisci i tuoi tornei'))
      : registering ? tr('iscriviti al primo torneo') : tr('torna a giocare');
  document.querySelector('#authSay').innerHTML = sentence(
    registering ? tr('Crea un account e {cosa}') : tr('Entra e {cosa}'), { cosa: strong(goal) });
}

export function openTab(registering, tr) {
  document.querySelector('#tabLogin').classList.toggle('active', !registering);
  document.querySelector('#tabRegister').classList.toggle('active', registering);
  document.querySelector('#formLogin').classList.toggle('hidden', registering);
  document.querySelector('#formRegister').classList.toggle('hidden', !registering);
  document.querySelector('#googleLabel').textContent = registering ? tr('Registrati con Google') : tr('Accedi con Google');
  sayWhy(tr);
}

/** "Registrati" porta a login.html#registrati: si apre già la scheda giusta. Da «Per chi
    organizza» si arriva con #organizza, e la scelta è già fatta. */
export function openAskedTab(tr) {
  const organizes = location.hash === '#organizza';
  if (organizes) {
    document.querySelectorAll('#regRole, #googleRole').forEach((select) => { select.value = 'organizer'; });
    document.querySelectorAll('.reg-store-note').forEach((note) => { note.hidden = false; });
  }
  openTab(organizes || location.hash === '#registrati', tr);
}
