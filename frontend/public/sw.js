/**
 * Service Worker — Mull2Five.
 * Strategia: le pagine HTML dalla rete (la cache solo da offline), cosi' dopo
 * un aggiornamento non si vede la versione vecchia. I file con
 * l'hash nel nome (/assets/) li tiene gia' il browser per un anno: qui
 * resterebbero per sempre anche quelli delle versioni vecchie.
 * Riceve anche le notifiche, e lo registra solo chi le accende (js/push.js).
 */

const CACHE = 'mull2five-v4';   // nuova versione: pagine e manifest in cache si riscaricano

/* Solo file che hanno lo stesso nome in sviluppo e nella build. */
const STATIC = [
  '/', '/index.html', '/login.html', '/event.html', '/my-registrations.html',
  '/player.html', '/organizer.html', '/control.html',
  '/site.webmanifest', '/icon-192.png',
];

self.addEventListener('install', e => {
  // Un file mancante non deve bloccare l'installazione. Con addAll bastava un 404
  // e il service worker non partiva mai, notifiche push comprese.
  e.waitUntil(
    caches.open(CACHE)
      .then(c => Promise.allSettled(STATIC.map(url => c.add(url))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* La copia si fa subito: dopo, la pagina ha gia' letto la risposta e non si puo' piu'. */
function keep(request, resp) {
  if (!resp.ok || request.method !== 'GET') return;
  const copy = resp.clone();
  caches.open(CACHE).then((c) => c.put(request, copy)).catch(() => {});
}

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  /* L'API, i file con l'hash e gli altri siti vanno per la loro strada. Le immagini
     delle carte soprattutto: chieste da qui le bloccherebbe la CSP (connect-src). */
  if (url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/assets/')) return;

  /* Pagine: prima la rete, la cache solo come rete di sicurezza offline. */
  if (e.request.mode === 'navigate' || e.request.destination === 'document') {
    e.respondWith(
      fetch(e.request)
        .then((resp) => {
          if (!url.search) keep(e.request, resp);   // negli indirizzi ci sono anche i codici del reset password
          return resp;
        })
        .catch(() => caches.match(e.request, { ignoreSearch: true }).then((cached) => cached || caches.match('/index.html')))
    );
    return;
  }

  /* Icone, font e simili: dalla cache, e intanto si aggiornano. */
  e.respondWith(
    caches.match(e.request).then(cached => {
      const network = fetch(e.request).then(resp => {
        keep(e.request, resp);
        return resp;
      });
      return cached || network;
    })
  );
});


/* ── Web Push ───────────────────────────────────────────
   Riceve dal server quello che finisce nella campanella, gia' scritto nella lingua
   giusta (services/browser_push.py), e lo mostra anche a sito chiuso. Il click apre/focalizza l'app sulla URL indicata. */
self.addEventListener('push', e => {
  let data = { title: 'Mull2Five', body: '', url: '/my-registrations.html' };
  try { data = { ...data, ...(e.data ? e.data.json() : {}) }; } catch { /* payload non-JSON */ }
  e.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      icon: '/icon-192.png',
      // Android disegna il badge in un colore solo: un'icona piena diventa un quadrato.
      badge: '/icon-monochrome-512.png',
      data: { url: data.url || '/' },
    })
  );
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const target = (e.notification.data && e.notification.data.url) || '/';
  e.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
      for (const c of list) {
        if (c.url.includes(target) && 'focus' in c) return c.focus();
      }
      return self.clients.openWindow(target);
    })
  );
});
