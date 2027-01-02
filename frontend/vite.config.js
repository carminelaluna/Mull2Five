import { createHash } from 'node:crypto';
import fs from 'node:fs';
import { build, defineConfig } from 'vite';

/* In WSL2, 'localhost' può risolvere a ::1 (IPv6) ma uvicorn ascolta solo
   su IPv4. Usiamo 127.0.0.1 esplicitamente per forzare IPv4. */
const BACKEND = 'http://127.0.0.1:8000';

/* L'indirizzo pubblico del sito, per og:image, og:url e canonical: i social
   vogliono indirizzi assoluti. Nelle pagine si scrive __SITE_URL__. */
const SITE_URL = (process.env.SITE_URL || 'https://mull2five.onrender.com').replace(/\/$/, '');
const siteUrl = {
  name: 'site-url',
  transformIndexHtml: (html) => html.replaceAll('__SITE_URL__', SITE_URL),
};

/* I primi dati di una pagina si chiedono subito, senza aspettare tutti gli script: i giochi
   dove si usa js/games.js, e quelli qui sotto. Solo risposte uguali per tutti, chieste dagli
   script con publicGet e lo stesso indirizzo, o il browser le scarica due volte. Il font no:
   provato, su una rete da telefono ruba il posto al CSS e la pagina si vede più tardi. */
const FIRST_DATA = {
  '/index.html': ['/api/tournaments?status=published&days=90', '/api/decklists/meta?days=30'],
  '/decklists.html': ['/api/decklists/meta?days=90'],
  '/circuits.html': ['/api/seasons/public'],
  '/stores.html': ['/api/organizations'],
};
const usesGames = (chunk, bundle, seen = new Set()) => {
  if (!chunk || chunk.type !== 'chunk' || seen.has(chunk.fileName)) return false;
  seen.add(chunk.fileName);
  return chunk.moduleIds.some((id) => id.endsWith('/js/games.js'))
    || chunk.imports.some((name) => usesGames(bundle[name], bundle, seen));
};
const firstData = {
  name: 'first-data',
  transformIndexHtml: {
    order: 'post',
    handler: (html, { path, chunk, bundle }) => (bundle
      ? [...(usesGames(chunk, bundle) ? ['/api/games'] : []), ...(FIRST_DATA[path] || [])] : [])
      .map((href) => ({ tag: 'link', attrs: { rel: 'preload', href, as: 'fetch', crossorigin: '' }, injectTo: 'head' })),
  },
};

/* Le parole della testata nelle altre lingue, prese dai dizionari: early.js non può aspettare
   un dizionario intero. */
const FRAME_WORDS = ['Eventi', 'Iscrizioni', 'Metagame', 'Circuiti', 'Negozi', 'Organizza', 'Accedi', 'Registrati',
  'Il mio account', 'Notifiche', 'Lingua', 'Navigazione', 'Profilo', 'Manifestazioni', 'Negozio', '← Torna al sito', 'Sito in testing: puoi trovare errori o pagine incomplete.'];
const frameWords = {
  name: 'frame-words',
  resolveId: (id) => (id === 'virtual:frame-words' ? `\0${id}` : null),
  load(id) {
    if (id !== '\0virtual:frame-words') return null;
    const words = Object.fromEntries(['en', 'es', 'fr', 'de'].map((lang) => {
      const all = JSON.parse(fs.readFileSync(new URL(`./locales/${lang}.json`, import.meta.url), 'utf8'));
      const missing = FRAME_WORDS.filter((word) => !all[word]);
      if (missing.length) throw new Error(`Testata senza traduzione in ${lang}: ${missing.join(', ')}`);
      return [lang, Object.fromEntries(FRAME_WORDS.map((word) => [word, all[word]]))];
    }));
    return `export default ${JSON.stringify(words)};`;
  },
};

/* js/early.js nel <head>, e il browser lo aspetta prima di disegnare. Vite scrive solo moduli,
   che girano a pagina già vista: questo si compila a parte, in un file normale con il suo hash. */
let earlyFile = null;
// data-en="/assets/en-….js" e data-font: early.js li chiede subito a chi non legge in italiano.
const font = /url\("(\/fonts\/archivo[^"]+)"\)/.exec(fs.readFileSync(new URL('./styles.css', import.meta.url), 'utf8'))[1];
const neededEarly = (bundle) => Object.fromEntries(Object.values(bundle)
  .map((chunk) => [/\/locales\/(\w+)\.json$/.exec(chunk.facadeModuleId || '')?.[1], `/${chunk.fileName}`])
  .filter(([lang]) => lang).sort().concat([['font', font]]).map(([name, file]) => [`data-${name}`, file]));
/* Il permesso per il passaggio animato fra le pagine sta scritto nella pagina, non solo in styles.css: se il
   foglio arriva un attimo tardi Chrome lo annulla, e la pagina di prima sparisce prima che ci siano i dati. */
const PAGE_TRANSITION = '@view-transition { navigation: auto; types: page; }';

const earlyFrame = {
  name: 'early-frame',
  async buildStart() {
    if (this.meta.watchMode) return;   // con `npx vite` basta il modulo
    const made = await build({
      configFile: false, root: import.meta.dirname, publicDir: false, logLevel: 'warn', plugins: [frameWords],
      build: { write: false, target: 'es2022', lib: { entry: 'js/early.js', formats: ['iife'], name: 'Mull2FiveEarly' } },
    });
    const { code } = [made].flat()[0].output[0];
    earlyFile = `assets/early-${createHash('sha256').update(code).digest('hex').slice(0, 8)}.js`;
    this.emitFile({ type: 'asset', fileName: earlyFile, source: code });
  },
  transformIndexHtml: {
    order: 'post',
    handler: (html, { bundle }) => (html.includes('class="public-header"') ? [{
      tag: 'style', injectTo: 'head-prepend', children: PAGE_TRANSITION,
    }, {
      tag: 'script', injectTo: 'head-prepend',   // prima dei fogli di stile: dopo, li aspetterebbe
      attrs: earlyFile ? { src: `/${earlyFile}`, ...neededEarly(bundle) } : { type: 'module', blocking: 'render', src: '/js/early.js' },
    }] : []),
  },
};

export default defineConfig({
  root: '.',
  publicDir: 'public',   // asset statici: brand/, icone, site.webmanifest, sw.js
  plugins: [siteUrl, firstData, frameWords, earlyFrame],

  server: {
    port: 5173,
    proxy: {
      '/api':    { target: BACKEND, changeOrigin: true },
      '/health': { target: BACKEND, changeOrigin: true },
      '/robots.txt':  { target: BACKEND, changeOrigin: true },
      '/sitemap.xml': { target: BACKEND, changeOrigin: true },
    },
  },

  build: {
    outDir: 'dist',
    // es2022 per il top-level await di js/lang.js: la pagina aspetta la sua lingua.
    target: 'es2022',
    rollupOptions: {
      input: {
        /* App online — frontend unico (rimosso il tool offline) */
        index:              'index.html',          // home "Scopri" a rail
        events:             'events.html',         // ricerca eventi con facet
        stores:             'stores.html',         // elenco negozi
        store:              'store.html',          // profilo negozio
        series:             'series.html',         // pagina circuito
        circuits:           'circuits.html',       // elenco circuiti
        coverage:           'coverage.html',       // scheda social del torneo
        qr:                 'qr.html',             // QR dell'iscrizione, da stampare
        'event-page':       'event-page.html',     // programma di una manifestazione
        login:              'login.html',
        history:            'history.html',
        tickets:            'tickets.html',       // segnalazioni: le mie e quelle ricevute
        event:              'event.html',
        'my-registrations': 'my-registrations.html',
        decks:              'decks.html',          // le mie liste e il costruttore
        account:            'account.html',        // profilo: privacy, password, email, Google
        decklists:          'decklists.html',      // archivio pubblico delle liste
        player:             'player.html',
        leaderboard:        'leaderboard.html',
        'sandbox-checkout': 'sandbox-checkout.html',
        organizer:          'organizer.html',      // back-office organizzatore
        control:            'control.html',         // console Regia
        /* Schermi condivisi e pagine auth */
        timer:             'timer.html',
        display:           'display.html',
        'forgot-password': 'forgot-password.html',
        'reset-password':  'reset-password.html',
        'confirm-email':   'confirm-email.html',   // il link che conferma la nuova email
        /* Pagine di servizio: errore, ringraziamento, testi legali */
        'not-found':       '404.html',
        maintenance:       'maintenance.html',    // la manda il server quando il sito è chiuso
        iphone:            'iphone.html',         // il sito sulla schermata Home dell'iPhone
        organizers:        'organizers.html',     // cosa offre il sito a chi organizza, e quanto costa
        tester:            'tester.html',         // l'invito a provare l'app Android
        grazie:            'grazie.html',          // dopo l'iscrizione e il pagamento
        privacy:           'privacy.html',
        termini:           'termini.html',
        cookie:            'cookie.html',
        'elimina-account': 'elimina-account.html', // il link di Google Play per eliminare l'account
      },
    },
  },
});
