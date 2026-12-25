/**
 * pages-failure.test.js — Le pagine pubbliche quando il server non risponde: dicono che
 * non si sono caricate, non che non c'è niente, e si riprova da lì.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { setToken } from '../js/session.js';

const $ = (selector) => document.querySelector(selector);
const answers = [   // la prima che combacia; il resto è un elenco vuoto
  ['/decklists/meta', { formats: [], archetypes: [], total_lists: 0 }],
  ['/decklists?', { total: 0, page: 1, per_page: 20, items: [] }],
  ['/notifications?', { items: [], unread: 0 }],
  ['/notifications/unread', { unread: 0 }],
  ['/public-results', { standings_public: false, standings: [] }],
];
let broken;   // il pezzo di indirizzo che risponde male
let status;

/** La pagina vera, senza i suoi script: il modulo lo carica il test. */
function openPage(name, search = '') {
  const html = readFileSync(resolve(process.cwd(), `${name}.html`), 'utf-8');
  document.body.innerHTML = html.slice(html.indexOf('<body'), html.indexOf('</body>')).replace(/<script[\s\S]*?<\/script>/g, '');
  vi.stubGlobal('location', { pathname: `/${name}.html`, search, hash: '', origin: 'http://localhost', href: `http://localhost/${name}.html${search}`, replace: vi.fn(), reload: vi.fn() });
}
const logIn = () => setToken(`h.${btoa(JSON.stringify({ sub: '7', email: 'prova@example.com', role: 'player', exp: Math.floor(Date.now() / 1000) + 3600 }))}.s`);

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
  status = 500;
  HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const ko = Boolean(broken) && String(url).includes(broken);
    const body = ko ? { detail: 'Errore interno' } : (answers.find(([path]) => String(url).includes(path)) || [0, []])[1];
    return { ok: !ko, status: ko ? status : 200, headers: new Headers(), json: async () => body, text: async () => JSON.stringify(body) };
  }));
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });

async function failsThenLoads(box) {
  await vi.waitFor(() => expect($(box).textContent).toContain('Errore interno'));
  broken = '';
  $(`${box} [data-retry]`).click();
  await vi.waitFor(() => expect($(box).textContent).not.toContain('Errore interno'));
}

it.each([
  ['events', '/tournaments?', '#resultsBody'],
  ['history', '/tournaments?', '#histList'],
  ['stores', '/organizations', '#storeGrid'],
  ['circuits', '/seasons/public', '#circuitGrid'],
  ['decklists', '/decklists?', '#resultsBody'],
])('%s si riprova', async (page, path, box) => {
  broken = path;
  openPage(page);
  await import(`../js/${page}.js`);
  await failsThenLoads(box);
});

it.each([['/tournaments?', '#playFound'], ['/decklists/meta', '#metaBars']])('la home senza %s si riprova', async (path, box) => {
  broken = path;
  openPage('index');
  await import('../js/app.js');
  await vi.waitFor(() => expect($(box).textContent).toContain('Errore interno'));
  expect($('#metaSay').textContent).not.toBe(path.includes('meta') ? 'Il metagame arriva con le prime liste' : '');
  await failsThenLoads(box);
});

it.each([['history', '/tournaments?', '#histSearch', '#histList'], ['stores', '/organizations', '#storeSearch', '#storeGrid']])(
  'cercare in %s dopo un guasto non dice che non c\'è niente', async (page, path, field, box) => {
    broken = path;
    openPage(page);
    await import(`../js/${page}.js`);
    await vi.waitFor(() => expect($(box).textContent).toContain('Errore interno'));
    $(field).value = 'mo';
    $(field).dispatchEvent(new Event('input'));
    expect($(box).textContent).toContain('Errore interno');
  });

it.each([['qr', '#qrPage'], ['coverage', '#coverPage']])('%s: un guasto si riprova, un torneo che non c\'è no', async (page, box) => {
  broken = '/tournaments/';
  openPage(page, '?t=5');
  await import(`../js/${page}.js`);
  await vi.waitFor(() => expect($(`${box} [data-retry]`)).not.toBe(null));
  $(`${box} [data-retry]`).click();
  expect(location.reload).toHaveBeenCalled();
  status = 404;
  vi.resetModules();
  openPage(page, '?t=5');
  await import(`../js/${page}.js`);
  await vi.waitFor(() => expect($(box).textContent).toContain('Cerca un torneo'));
  expect($(`${box} [data-retry]`)).toBe(null);
});

it('la classifica di un torneo si riprova', async () => {
  broken = '/public-results';
  document.body.innerHTML = '<div id="results"></div>';
  const { showResults } = await import('../js/results.js');
  showResults($('#results'), 5);
  await failsThenLoads('#results');
});

it('la campanella si riprova', async () => {
  broken = '/notifications?';
  document.body.innerHTML = '<header class="public-header"><nav class="public-auth"></nav></header>';
  logIn();
  const { mountInbox } = await import('../js/inbox.js');
  mountInbox();
  $('.inbox-bell').click();
  await failsThenLoads('[data-list]');
  expect($('[data-list]').textContent).toContain('Nessuna notifica');
});

it('una segnalazione: i tornei si riprovano, e quello che si è scritto resta', async () => {
  broken = '/me/registrations';
  openPage('tickets');
  logIn();
  await import('../js/tickets.js');
  await vi.waitFor(() => expect($('#ticketList').textContent).toContain('Non hai aperto'));
  $('#newTicket').click();
  await vi.waitFor(() => expect($('#tkError').textContent).toContain('Errore interno'));
  expect($('#tkTournament').textContent).not.toContain('Nessun torneo');
  $('#tkBody').value = 'Il QR non si apre';
  await failsThenLoads('#tkError');
  expect($('#tkTournament').textContent).toContain('Nessun torneo');
  expect($('#tkBody').value).toBe('Il QR non si apre');
});
