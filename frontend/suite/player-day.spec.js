/**
 * player-day.spec.js — Un giocatore dal primo accesso all'uscita, con i pulsanti veri, da telefono.
 */
import { test, expect } from '@playwright/test';
import { enter, overflow, settled, watch } from './checks.js';
import { account, api, DECK, linkToken, organizer, PASSWORD, tournament, unique, walkIns, world } from './world.js';

test.use({ viewport: { width: 390, height: 844 } });
const today = () => new Date().toISOString().slice(0, 10);
let org;
test.beforeAll(async () => { org = await organizer('Day Owner', `Day Shop ${unique()}`); });

test('si registra, conferma con il link e resta dentro', async ({ page }) => {
  const email = `new-${unique()}@example.com`;
  await enter(page, null);
  await page.goto('/login.html#registrati');
  await page.click('#tabRegister');
  await page.fill('#regName', 'New Player');
  await page.fill('#regEmail', email);
  await page.fill('#regPassword', PASSWORD);
  await page.fill('#regConfirm', PASSWORD);
  await page.check('#regAge');
  await page.check('#regTerms');
  await page.click('#formRegister button[type="submit"]');
  await page.waitForURL('**/my-registrations.html');
  await page.goto(`/confirm-email.html?token=${encodeURIComponent(await linkToken(email, 'confirm-email'))}`);
  await page.click('#confirmBtn');
  await expect(page.locator('main')).toContainText(/confermat/i);
});

test('dimentica la password, la cambia col link, e la vecchia non apre più', async ({ page }) => {
  const user = await account('Forgetful Fred');
  await enter(page, null);
  await page.goto('/forgot-password.html');
  await page.fill('#forgotEmail', user.email);
  await page.click('#forgotBtn');
  await expect(page.locator('#forgotOk')).toBeVisible();
  const token = await linkToken(user.email, 'reset-password');
  await page.goto(`/reset-password.html?token=${encodeURIComponent(token)}`);
  await page.fill('#resetPassword', 'nuova-password-1');
  await page.fill('#resetConfirm', 'nuova-password-1');
  await page.click('#resetBtn');
  await expect(page.locator('#resetOk')).toBeVisible();
  for (const [password, works] of [[PASSWORD, false], ['nuova-password-1', true]]) {
    await page.goto('/login.html');
    await page.fill('#loginEmail', user.email);
    await page.fill('#loginPassword', password);
    await page.click('#formLogin button[type="submit"]');
    if (works) await page.waitForURL((url) => !url.pathname.includes('login'));
    else await expect(page.locator('#errLogin')).not.toBeEmpty();
  }
});

test('si iscrive, manda la lista, si ritrova dentro, e annulla', async ({ page }) => {
  const user = await account('Regular Rob');
  const t = await tournament(org, `Signup ${unique()}`, { decklist_required: true });
  const found = watch(page, { quiet: ['/my-registration', '/cards/lookup'] });
  page.on('dialog', (dialog) => dialog.accept());
  await enter(page, user);
  await page.goto(`/event.html?id=${t.public_id}`);
  await page.click('#registerBtn');
  await page.click('#confirmRegister');
  await page.waitForURL('**/grazie.html**');
  await expect(page.locator('main')).toContainText(t.name);

  await page.goto('/my-registrations.html');
  await page.locator('[data-action="upload-deck"]').first().click();
  await page.fill('#deckText', DECK);
  await page.locator('#deckNameRow select').first().selectOption({ index: 2 });
  await page.click('#submitDeck');
  await expect(page.locator('[data-action="view-deck"]').first()).toBeVisible();

  await page.locator('[data-action="self-cancel"]').first().click();
  await expect(page.locator('[data-action="self-cancel"]')).toHaveCount(0);
  const { registered_players: left } = await api('GET', `/tournaments/${t.id}`);
  expect(left).toBe(0);
  expect(found.errors).toEqual([]);
});

test('pieno: si mette in fila, e quando un posto si libera è dentro', async ({ page }) => {
  const [first, second] = await Promise.all([account('First In'), account('Second In')]);
  const t = await tournament(org, `Full ${unique()}`, { capacity: 2 });
  await walkIns(org, t.id, ['Filler One']);
  await api('POST', `/tournaments/${t.id}/registrations`, first.token, {});
  await enter(page, second);
  await page.goto(`/event.html?id=${t.public_id}`);
  await page.click('#registerBtn');
  await page.click('#confirmRegister');
  await page.waitForURL('**/grazie.html**');
  await expect(page.locator('main')).toContainText(/attesa|fila/i);
  await api('POST', `/tournaments/${t.id}/my-registration/cancel`, first.token);
  await page.goto('/my-registrations.html');
  await settled(page);
  await expect(page.locator('#registrationsList')).not.toContainText(/lista d.attesa/i);
});

test('due telefoni, un tavolo: uno scrive il risultato, l\'altro conferma', async ({ browser }) => {
  const [ann, bob] = await Promise.all([account('Ann Table'), account('Bob Table')]);
  const t = await tournament(org, `Table ${unique()}`, { starts_on: today(), entry_fee_cents: 0 });
  for (const user of [ann, bob]) await api('POST', `/tournaments/${t.id}/registrations`, user.token, {});
  await api('POST', `/tournaments/${t.id}/start`, org.token);
  const phone = async (user) => {
    const page = await (await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'it-IT', serviceWorkers: 'block' })).newPage();
    await enter(page, user);
    await page.goto('/my-registrations.html');
    return page;
  };
  const [a, b] = [await phone(ann), await phone(bob)];
  await a.locator('[data-action="submit-result"]').click();
  await a.selectOption('#resultSelect', { index: 1 });
  await a.click('#submitResult');
  await expect(a.locator('#registrationsList')).toContainText(/in attesa di conferma/);
  await b.reload();
  await b.locator('[data-action="confirm-result"]').click();
  await expect(b.locator('#registrationsList')).toContainText(/Risultato confermato/);
  const [round] = await api('GET', `/tournaments/${t.id}/rounds`, org.token);
  expect(round.pairings[0].result).toBeTruthy();
});

test('un avversario dal nome lungo sta nella home e nelle iscrizioni, su un telefono stretto', async ({ page }) => {
  const [me, long] = [await account('Short Sue'), await account('Alexandria Montgomery-Featherstonehaugh')];
  const t = await tournament(org, `Long ${unique()}`, { starts_on: today(), entry_fee_cents: 0 });
  for (const user of [me, long]) await api('POST', `/tournaments/${t.id}/registrations`, user.token, {});
  await api('POST', `/tournaments/${t.id}/start`, org.token);
  await enter(page, me);
  await page.setViewportSize({ width: 360, height: 800 });
  const wide = [];
  for (const url of ['/index.html', '/my-registrations.html']) {
    await page.goto(url);
    await settled(page);
    const problem = await overflow(page);
    if (problem) wide.push(`${url} ${problem}`);
  }
  expect(wide).toEqual([]);
});

test('scrive una segnalazione, l\'organizzatore risponde, lui la chiude', async ({ page }) => {
  const user = await account('Asking Amy');
  const t = await tournament(org, `Ticket ${unique()}`);
  await api('POST', `/tournaments/${t.id}/registrations`, user.token, {});
  await enter(page, user);
  await page.goto('/tickets.html');
  await page.click('#newTicket');
  await page.selectOption('#tkScope', 'organizer');
  await page.selectOption('#tkTournament', String(t.id));
  await page.fill('#tkSubject', 'Parking');
  await page.fill('#tkBody', 'Is there any parking nearby?');
  await page.click('#tkSend');
  await expect(page.locator('main')).toContainText('Parking');
  const [ticket] = await api('GET', '/tickets/mine', user.token);
  await api('POST', `/tickets/${ticket.id}/messages`, org.token, { body: 'Behind the shop.' });
  await page.reload();
  await page.locator('[data-open]').first().click();
  await expect(page.locator('main')).toContainText('Behind the shop.');
  await page.locator('[data-close]').first().click();
  await expect.poll(async () => (await api('GET', `/tickets/${ticket.id}`, user.token)).status).toBe('closed');
});

test('costruisce una lista, la salva, la ritrova e la elimina', async ({ page }) => {
  const user = await account('Brewer Bea');
  page.on('dialog', (dialog) => dialog.accept());
  await enter(page, user);
  await page.goto('/decks.html');
  await page.fill('#dName', 'Weekend Brew');
  await page.locator('[data-mode="text"]').click();
  await page.fill('#dText', DECK);
  await page.click('#dSave');
  await expect(page.locator('#decksList')).toContainText('Weekend Brew');
  await page.reload();
  await page.locator('#decksList [data-deck]').first().click();
  await expect(page.locator('#dName')).toHaveValue('Weekend Brew');
  await page.click('#dDelete');
  await expect(page.locator('#decksList')).not.toContainText('Weekend Brew');
});

test('cambia lingua dal menu, e resta', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('mull2five-privacy-notice-v1', '1'));
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/events.html');
  await page.locator('.lang-select').first().selectOption('en');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await page.goto('/stores.html');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
});

test('elimina l\'account, e con quell\'email non si entra più', async ({ page }) => {
  const user = await account('Leaving Lou');
  page.on('dialog', (dialog) => (dialog.type() === 'prompt' ? dialog.accept(user.email) : dialog.accept()));
  await enter(page, user);
  await page.goto('/account.html');
  await page.click('#deleteAccount');
  await page.waitForURL((url) => !url.pathname.includes('account'));
  expect(await page.evaluate(() => localStorage.getItem('mull2five-jwt-v1'))).toBeNull();
  await expect(api('POST', '/auth/login', null, { email: user.email, password: PASSWORD })).rejects.toThrow('401');
});

test('una pagina riservata riporta lì dopo l\'accesso, e non altrove', async ({ page }) => {
  const user = await account('Return Ron');
  await enter(page, null);
  for (const [next, lands] of [['decks.html', /decks\.html/], ['https://example.org/', /localhost/], ['//example.org', /localhost/], ['javascript:alert(1)', /localhost/]]) {
    await page.goto(`/login.html?next=${encodeURIComponent(next)}`);
    await page.evaluate(() => localStorage.removeItem('mull2five-jwt-v1'));
    await page.reload();
    await page.fill('#loginEmail', user.email);
    await page.fill('#loginPassword', PASSWORD);
    await page.click('#formLogin button[type="submit"]');
    await page.waitForURL((url) => !url.pathname.includes('login'));
    expect(page.url()).toMatch(lands);
  }
});

test('un ruolo tolto non lascia il back-office aperto a chi visita', async ({ page }) => {
  await enter(page, null);
  await page.goto(`/organizer.html?t=${world().t.running.public_id}`);
  await page.waitForURL('**/login.html**');
});
