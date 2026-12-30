/**
 * first-data.js — I primi dati delle pagine il cui indirizzo dice cosa mostrare.
 *
 * early.js li chiede mentre la pagina si apre, invece che dopo tutti gli script. L'indirizzo deve
 * essere lo stesso, lettera per lettera, che chiede poi la pagina, e con publicGet: sennò la
 * richiesta parte due volte. Per le pagine senza parametri c'è FIRST_DATA in vite.config.js, per
 * quella del torneo un'intestazione del server (routers/site.py).
 */
const PAGES = {
  '/store.html': ['s', (slug) => `/organizations/${slug}/profile`],
  '/series.html': ['c', (slug) => `/seasons/by-slug/${slug}`],
  '/event-page.html': ['e', (slug) => `/events/by-slug/${slug}`],
};

export function firstData({ pathname, search }) {
  if (pathname === '/events.html') {
    return search ? [] : ['/api/tournaments?status=published%2Crunning&days=14', '/api/events/public?upcoming=true&limit=4'];
  }
  const [param, path] = PAGES[pathname] || [];
  const value = param && new URLSearchParams(search).get(param);
  return value ? [`/api${path(encodeURIComponent(value))}`] : [];
}
