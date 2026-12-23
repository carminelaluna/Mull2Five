/**
 * my-common.js — Quello che le parti della pagina Iscrizioni hanno in comune.
 */
import { apiRequest } from './session.js';

// Chi gestisce il profilo di un figlio vede e fa le cose per lui (X-Act-As).
export const apiFetch = (path, opts = {}) => apiRequest(path, { acting: true, requireLogin: true, ...opts });
