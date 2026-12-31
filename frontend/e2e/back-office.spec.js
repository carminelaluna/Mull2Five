/**
 * back-office.spec.js — La giornata di un organizzatore, con il mouse.
 *
 * Il lavoro di tutti i giorni: iscrivere al banco, importare, far partire il torneo,
 * scrivere i risultati, chiuderlo. Le pagine e il server sono quelli veri.
 */
import { test, expect } from '@playwright/test';
import { TOKEN_KEY, clean, loginAsOrganizer, uniqueEmail } from './helpers.js';

const SLOW = { timeout: 15_000 };
// Il giorno di qui, non quello di Greenwich: fra mezzanotte e l'una sono diversi.
const tomorrow = () => new Date(Date.now() + 86_400_000).toLocaleDateString('sv');

/* Un organizzatore già dentro, e un torneo suo fatto dall'API. */
async function openTournament(page, { players = [], ...settings } = {}) {
  await loginAsOrganizer(page, 'E2E Banco');
  await page.waitForURL('**/organizer.html', SLOW);
  const headers = { Authorization: `Bearer ${await page.evaluate((k) => localStorage.getItem(k), TOKEN_KEY)}` };
  const post = async (path, data) => {
    const answer = await page.request.post(`/api/tournaments${path}`, { headers, data });
    expect(answer.ok(), await answer.text()).toBe(true);
    return answer.json();
  };
  const event = await post('', {
    name: `E2E ${Date.now()}`, format: 'Modern', starts_on: tomorrow(), start_time: '20:00', capacity: 8,
    entry_fee_cents: 500, currency: 'EUR', status: 'published', pay_at_event: true, decklist_required: false, ...settings,
  });
  for (const name of players) await post(`/${event.id}/walk-in`, { display_name: name, email: uniqueEmail(), mark_paid: true });
  await page.reload();
  await page.click(`[data-open="${event.id}"] .bo-event-name`);
  await expect(page.locator('#boCrumb')).toContainText(event.name);
  return { event, post, headers };
}

const tab = (page, id) => page.click(`#boEventTabs [data-tab="${id}"]`);
const player = (page, name) => page.locator('#gBody tr', { hasText: name });

/* Il pulsante cambia subito aspetto, il server risponde dopo: si aspetta la risposta. */
const press = (page, button, path) => Promise.all([
  page.waitForResponse((r) => r.url().includes(path) && r.ok(), SLOW), button.click(),
]);

/* Il risultato di ogni tavolo del turno: vince sempre chi è scritto per primo. */
async function firstPlayersWin(page, tables) {
  const open = page.locator('#panel .ctl-table.is-open');
  // Il risultato è un tocco: una scheda che si sposta è un tavolo sbagliato.
  // In un colpo solo: fra il trovare la scheda e il misurarla la regia può averla ridisegnata.
  const place = () => page.evaluate(() => Math.round([...document.querySelectorAll('#panel .ctl-table')].at(-1).getBoundingClientRect().top + window.scrollY));
  await expect(open).toHaveCount(tables, SLOW);
  const before = await place();
  for (let left = tables; left > 0; left -= 1) {
    await expect(open).toHaveCount(left, SLOW);
    expect(await place()).toBe(before);
    await open.first().locator('[data-score="2-0"]').click();
  }
  await expect(open).toHaveCount(0, SLOW);
}

test.beforeEach(({ page }) => clean(page));

test('la giornata di un torneo: banco, importazione, turni, chiusura', async ({ page }) => {
  await openTournament(page, { swiss_rounds: 2 });

  // Al banco arriva uno che paga dopo.
  await page.click('#gWalkIn');
  await page.fill('#wName', 'Anna Banco');
  await page.uncheck('#wPaid');
  await page.click('#wSubmit');
  await expect(player(page, 'Anna Banco')).toBeVisible(SLOW);

  // Gli altri da un elenco incollato: l'anteprima parte da sola.
  await page.click('#gImport');
  await page.fill('#imText', `email;nome\n${['Bruno', 'Carla', 'Dino'].map((n) => `${uniqueEmail()};${n} Elenco`).join('\n')}`);
  await expect(page.locator('#imGo')).toBeEnabled(SLOW);
  await expect(page.locator('#imGo')).toContainText('3');
  await page.click('#imGo');
  await expect(page.locator('#gBody tr')).toHaveCount(4, SLOW);

  // Anna paga e si presenta; salvata la sua lista l'elenco si rilegge, ed è rimasto scritto.
  await press(page, player(page, 'Anna Banco').locator('[data-act="pay"]'), '/mark-paid');
  await press(page, player(page, 'Anna Banco').locator('[data-act="checkin"]'), '/check-in');
  await expect(player(page, 'Anna Banco').locator('[data-act="pay"]')).toHaveCount(0);
  await expect(page.locator('#gBody [data-act="pay"]')).toHaveCount(3);
  await player(page, 'Anna Banco').locator('[data-act="deck-edit"]').click();
  await page.fill('#duText', '4 Lightning Bolt\n56 Mountain');
  // Le prime due voci sono «Scegli» e «Altro».
  await page.selectOption('#duName', { index: 2 });
  await page.click('#duSubmit');
  await expect(player(page, 'Anna Banco').locator('[data-act="deck-view"]')).toBeVisible(SLOW);
  await expect(player(page, 'Anna Banco').locator('[data-act="checkin"]')).toHaveText('Annulla');
  await expect(player(page, 'Anna Banco')).toContainText('Pagato');

  // Pagano anche gli altri, e si parte.
  for (let left = 3; left > 0; left -= 1) {
    await press(page, page.locator('#gBody [data-act="pay"]').first(), '/mark-paid');
    await expect(page.locator('#gBody [data-act="pay"]')).toHaveCount(left - 1);
  }
  page.on('dialog', (dialog) => dialog.accept());
  await page.click('#boCrumb [data-act="start"]');
  await expect(page.locator('#boCrumb')).toContainText('In corso', SLOW);

  await firstPlayersWin(page, 2);
  await page.click('[data-el="genRound"]');
  await expect(page.locator('.ctl-tab[data-round]')).toHaveCount(2, SLOW);
  await firstPlayersWin(page, 2);
  await page.click('[data-el="closeTournament"]');
  await expect(page.locator('[data-el="closedBanner"]')).toBeVisible(SLOW);

  // Due turni da due tavoli: uno le vince tutte, uno le perde tutte.
  await tab(page, 'risultati');
  const board = page.locator('#panel table', { hasText: 'V/S/P' }).first().locator('tbody tr');
  await expect(board).toHaveCount(4, SLOW);
  await expect(board.first()).toContainText('2/0/0');
  await expect(board.last()).toContainText('0/2/0');
  // I mazzi giocati si vedono da soli, senza cercare il pulsante «Meta» fra gli incassi.
  await expect(page.locator('#eventMeta tbody tr')).toHaveCount(2, SLOW);

  // Chiuso, i giocatori si guardano e basta.
  await tab(page, 'giocatori');
  await expect(page.locator('#gBody tr')).toHaveCount(4, SLOW);
  await expect(page.locator('#gWalkIn')).toHaveCount(0);
  await expect(page.locator('#gBody [data-act="checkin"]')).toHaveCount(0);
});

test('un risultato sbagliato si corregge, e la classifica cambia', async ({ page }) => {
  const { post, event, headers } = await openTournament(page, { players: ['Elena Prova', 'Fabio Prova'] });
  await post(`/${event.id}/start`);
  await page.reload();
  await page.click(`[data-open="${event.id}"] .bo-event-name`);
  await tab(page, 'regia');

  await firstPlayersWin(page, 1);
  await page.click('[data-action="edit"]');
  await page.click('[data-action="score"][data-score="0-2"]');
  await expect(page.locator('.ctl-table .won .ctl-games')).toHaveText('2', SLOW);
  await expect(page.locator('.ctl-table .ctl-side').nth(1)).toHaveClass(/won/);
  const [round] = await (await page.request.get(`/api/tournaments/${event.id}/rounds`, { headers })).json();

  await tab(page, 'risultati');
  const board = page.locator('#panel table', { hasText: 'V/S/P' }).first().locator('tbody tr');
  await expect(board).toHaveCount(2, SLOW);
  await expect(board.first()).toContainText('1/0/0');
  await expect(board.first()).toContainText(round.pairings[0].player_b);
});

test('un annuncio parte e resta scritto, e le impostazioni si salvano', async ({ page }) => {
  const { event } = await openTournament(page, { players: ['Gina Prova'] });

  await tab(page, 'annunci');
  await page.fill('#aTitle', 'Pausa pranzo');
  await page.fill('#aBody', 'Si riprende alle 14.');
  await page.click('#aSend');
  await expect(page.locator('.ann-row')).toContainText('Pausa pranzo', SLOW);

  await tab(page, 'impostazioni');
  await page.fill('#sName', 'E2E Nome cambiato');
  await page.fill('#sCap', '12');
  await page.click('#sSave');
  await expect(page.locator('#boCrumb')).toContainText('E2E Nome cambiato', SLOW);
  await page.reload();
  await page.click(`[data-open="${event.id}"] .bo-event-name`);
  await tab(page, 'impostazioni');
  await expect(page.locator('#sCap')).toHaveValue('12', SLOW);
});

/* I pulsanti in fondo alle righe finivano fuori dallo schermo, e la pagina
   si allargava: da telefono non si vedeva "Ritira", né "Rimuovi". */
test('da telefono i pulsanti restano nello schermo', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  const { post, event } = await openTournament(page, { players: ['Un Nome Davvero Molto Lungo Di Prova', 'Ivo Prova'] });
  const outside = () => page.evaluate(() => {
    const wide = document.documentElement.scrollWidth > window.innerWidth ? ['la pagina'] : [];
    return wide.concat([...document.querySelectorAll('#panel button, #panel select')]
      .filter((b) => b.getClientRects().length && (b.getBoundingClientRect().right > window.innerWidth || b.getBoundingClientRect().left < 0))
      .map((b) => b.textContent.trim().slice(0, 40)));
  });

  await expect(page.locator('#gBody tr')).toHaveCount(2, SLOW);
  expect(await outside()).toEqual([]);

  await post(`/${event.id}/start`);
  await page.reload();
  await page.click(`[data-open="${event.id}"] .bo-event-name`);
  for (const [id, ready] of [['regia', '.ctl-score'], ['giocatori', '#gBody tr'], ['risultati', '#panel table.bo tbody tr'],
    ['annunci', '#annForm'], ['staff', '#panel form'], ['impostazioni', '#setForm']]) {
    const menu = page.locator('#boEventTabs select');
    if (await menu.count() && await menu.isVisible()) await menu.selectOption(id); else await tab(page, id);
    await expect(page.locator(ready).first()).toBeVisible(SLOW);
    expect(await outside(), id).toEqual([]);
  }
});
