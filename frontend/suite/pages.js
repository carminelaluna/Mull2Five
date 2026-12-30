/**
 * pages.js — Tutte le pagine del sito, con chi le apre. Una pagina nuova si aggiunge qui e
 * passa da ogni prova; pages.spec.js controlla che non ne manchi nessuna.
 */
import { world } from './world.js';

/** [nome, chi la apre (null: chi visita), indirizzo] */
export function pages() {
  const w = world();
  const id = (key) => w.t[key].public_id;
  return [
    ['home', null, '/index.html'],
    ['home di un giocatore', 'player', '/index.html'],
    ['eventi', null, '/events.html'],
    ['eventi, filtro senza risultati', null, '/events.html?name=zzzzzz'],
    ['torneo aperto', null, `/event.html?id=${id('open')}`],
    ['torneo aperto, iscritto', 'player', `/event.html?id=${id('open')}`],
    ['torneo pieno', 'player', `/event.html?id=${id('full')}`],
    ['torneo in corso', 'player', `/event.html?id=${id('running')}`],
    ['torneo concluso', null, `/event.html?id=${id('closed')}`],
    ['torneo con tabellone', null, `/event.html?id=${id('cut')}`],
    ['torneo a squadre', null, `/event.html?id=${id('teams')}`],
    ['torneo che non esiste', null, '/event.html?id=zzzzzzzzzz'],
    ['negozi', null, '/stores.html'],
    ['negozio', null, `/store.html?s=${w.org.slug}`],
    ['circuiti', null, '/circuits.html'],
    ['circuito', null, `/series.html?c=${w.series.slug}`],
    ['classifica del circuito', null, '/leaderboard.html'],
    ['manifestazione', null, `/event-page.html?e=${w.event.slug}`],
    ['metagame', null, '/decklists.html'],
    ['scheda social', null, `/coverage.html?t=${id('closed')}`],
    ['profilo pubblico', null, `/player.html?p=${w.playerId}`],
    ['schermo abbinamenti', null, `/display.html?t=${id('running')}`],
    ['timer', null, `/timer.html?t=${id('running')}`],
    ['QR da stampare', 'org', `/qr.html?t=${id('open')}`],
    ['accesso', null, '/login.html'],
    ['registrazione', null, '/login.html#registrati'],
    ['password dimenticata', null, '/forgot-password.html'],
    ['password nuova', null, '/reset-password.html?token=x'],
    ['conferma email', null, '/confirm-email.html?token=x'],
    ['le mie iscrizioni', 'player', '/my-registrations.html'],
    ['le mie iscrizioni, vuota', 'judge', '/my-registrations.html'],
    ['le mie liste', 'player', '/decks.html'],
    ['una lista', 'player', `/decks.html?deck=${w.deck.id}`],
    ['storico', 'player', '/history.html'],
    ['segnalazioni', 'player', '/tickets.html'],
    ['account', 'player', '/account.html'],
    ['grazie', 'player', `/grazie.html?t=${id('open')}`],
    ['pagamento di prova', 'player', '/sandbox-checkout.html?payment=1'],
    ['back-office', 'org', '/organizer.html'],
    ['back-office, negozio nuovo', 'empty', '/organizer.html'],
    ['back-office, un giocatore', 'player', '/organizer.html'],
    ['back-office, admin', 'admin', '/organizer.html?sezione=negozio'],
    ['back-office, manifestazioni', 'org', '/organizer.html?sezione=manifestazioni'],
    ['back-office, circuiti', 'org', '/organizer.html?sezione=circuiti'],
    ['back-office, community', 'org', '/organizer.html?sezione=community'],
    ['back-office, negozio', 'org', '/organizer.html?sezione=negozio'],
    ['back-office, torneo', 'org', `/organizer.html?t=${id('open')}`],
    ['back-office, regia', 'org', `/organizer.html?t=${id('running')}`],
    ['regia a parte', 'org', `/control.html?t=${id('running')}`],
    ['regia di un torneo chiuso', 'org', `/control.html?t=${id('closed')}`],
    ['404', null, '/404.html'],
    ['manutenzione', null, '/maintenance.html'],
    ['iPhone', null, '/iphone.html'],
    ['tester', null, '/tester.html'],
    ['per chi organizza', null, '/organizers.html'],
    ['privacy', null, '/privacy.html'],
    ['termini', null, '/termini.html'],
    ['cookie', null, '/cookie.html'],
    ['elimina account', null, '/elimina-account.html'],
  ];
}

// L'elenco dei nomi serve prima che il negozio esista: qui con un segnaposto al suo posto.
export const NAMES = [
  'home', 'home di un giocatore', 'eventi', 'eventi, filtro senza risultati', 'torneo aperto', 'torneo aperto, iscritto', 'torneo pieno',
  'torneo in corso', 'torneo concluso', 'torneo con tabellone', 'torneo a squadre', 'torneo che non esiste', 'negozi', 'negozio', 'circuiti',
  'circuito', 'classifica del circuito', 'manifestazione', 'metagame', 'scheda social', 'profilo pubblico', 'schermo abbinamenti', 'timer',
  'QR da stampare', 'accesso', 'registrazione', 'password dimenticata', 'password nuova', 'conferma email', 'le mie iscrizioni',
  'le mie iscrizioni, vuota', 'le mie liste', 'una lista', 'storico', 'segnalazioni', 'account', 'grazie', 'pagamento di prova', 'back-office',
  'back-office, negozio nuovo', 'back-office, un giocatore', 'back-office, admin', 'back-office, manifestazioni', 'back-office, circuiti',
  'back-office, community', 'back-office, negozio', 'back-office, torneo', 'back-office, regia', 'regia a parte', 'regia di un torneo chiuso',
  '404', 'manutenzione', 'iPhone', 'tester', 'per chi organizza', 'privacy', 'termini', 'cookie', 'elimina account',
];
export const LEGAL = ['privacy', 'termini', 'cookie', 'elimina account'];   // testi legali: solo in italiano
