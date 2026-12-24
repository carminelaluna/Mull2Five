/**
 * token.js — Leggere il token di accesso, e basta. Sta da solo perché serve anche a
 * early.js, che gira prima che la pagina si disegni e deve restare piccolo.
 * Tutto il resto della sessione è in session.js, che ripete questi nomi.
 */
export const TOKEN_KEY = 'mull2five-jwt-v1';

export function getToken() {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}

/** Il contenuto del token, senza verificarlo: la verifica la fa il server. */
export function decodeToken(token = getToken()) {
  if (!token) return null;
  try {
    return JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
  } catch {
    return null;
  }
}

/** Chi è collegato (email, ruolo, id), se il token c'è e non è scaduto. */
export function getSession() {
  const payload = decodeToken();
  return payload && payload.exp * 1000 > Date.now() ? payload : null;
}
