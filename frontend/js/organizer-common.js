/**
 * organizer-common.js — I pezzi che tutte le sezioni del back-office usano.
 *
 * Stanno qui perche il back-office e diviso in piu file (organizer.js e
 * organizer-store.js) e questi servono a tutti: la sessione, la chiamata
 * all'API che porta al login se scade, e tre formattatori.
 */
import { apiRequest, requireSession } from './session.js';

// Pagina riservata: senza sessione valida si va al login, e poi si torna qui.
export const session = requireSession();

export const apiFetch = (path, opts = {}) => apiRequest(path, { requireLogin: true, ...opts });

/* Quale schermata sta nel pannello. Ognuna carica i suoi dati e disegna quando
   arrivano: se intanto si è passati a un'altra, non deve scriverci sopra (con la
   rete lenta "Impostazioni" mostrava i giocatori). */
let _screen = '';
let _draw = 0;

/** Lo dice render(), a ogni cambio di sezione, torneo o scheda. */
export function setScreen(name) { _screen = name; _draw += 1; }

export const isScreen = (name) => name === _screen;

/** Chi disegna la schermata comincia da qui, e dopo ogni attesa chiede se tocca
    ancora a lui: no, se se n'è aperta un'altra o se questa è già stata ridisegnata. */
export function startDraw(name) {
  if (!isScreen(name)) return () => false;
  _draw += 1;
  const mine = _draw;
  return () => mine === _draw;
}

export const $ = (s) => document.querySelector(s);
export const money = (c, cur = 'EUR') => ((c || 0) / 100).toLocaleString('it-IT', { style: 'currency', currency: cur });
export const fmtDate = (d) => d ? d.substring(0, 10).split('-').reverse().join('/') : '—';
