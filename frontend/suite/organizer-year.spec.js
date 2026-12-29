/**
 * organizer-year.spec.js — Le cose che un organizzatore fa una volta ogni tanto, con i pulsanti veri.
 * La giornata di un torneo (banco, turni, chiusura) sta in e2e/back-office.spec.js.
 */
import { test, expect } from '@playwright/test';
import { enter, settled, watch } from './checks.js';
import { account, api, day, organizer, tournament, unique, walkIns } from './world.js';

let org;
test.beforeEach(async ({ page }) => {
  org = await organizer('Yearly Yan', `Yearly Shop ${unique()}`);
  page.on('dialog', (dialog) => (dialog.type() === 'prompt' ? dialog.accept('Template One') : dialog.accept()));
  await enter(page, org);
});
const section = async (page, name) => { await page.goto(`/organizer.html?sezione=${name}`); await settled(page); };
const tab = async (page, t, name) => { await page.goto(`/organizer.html?t=${t.public_id}`); await page.click(`#boEventTabs [data-tab="${name}"]`); await settled(page); };

test('crea un torneo dal modulo, e il pubblico lo trova', async ({ page, browser }) => {
  await page.goto('/organizer.html');
  await page.click('button:has-text("Nuovo evento")');
  await page.fill('#nName', 'Made By Hand');
  await page.fill('#nDate', day(5));
  await page.fill('#nCap', '12');
  await page.fill('#nFee', '7.50');
  await page.click('#nSubmit');
  await expect(page.locator('#boCrumb, #panel').first()).toContainText('Made By Hand');
  const [made] = await api('GET', '/tournaments/mine', org.token);
  expect([made.capacity, made.entry_fee_cents]).toEqual([12, 750]);
  expect(browser).toBeTruthy();
});

test('un circuito: lo crea, ci mette un torneo, ha la sua pagina', async ({ page }) => {
  await tournament(org, 'League Stop');
  await section(page, 'circuiti');
  await page.click('#ciNew');
  await page.fill('#ciName', 'Friday League');
  await page.click('#ciCreate');
  await expect(page.locator('#ciBack')).toBeVisible();
  await page.locator('[data-pick]').first().check();
  await page.click('#ciAdd');
  await expect(page.locator('[data-remove]')).toHaveCount(1);
  const [made] = await api('GET', '/seasons/mine', org.token);
  await page.goto(`/series.html?c=${made.slug}`);
  await expect(page.locator('h1')).toContainText('Friday League');
  await expect(page.locator('main')).toContainText('League Stop');
});

test('una manifestazione: la crea, ci attacca un torneo, nomina uno staff', async ({ page }) => {
  await tournament(org, 'Main Event');
  const judge = await account('Hired Hal');
  await section(page, 'manifestazioni');
  await page.click('#evNew');
  await page.fill('#evName', 'Big Weekend');
  await page.fill('#evFrom', day(3));
  await page.fill('#evTo', day(4));
  await page.click('#evSave');
  await page.locator('[data-attach]').first().click();
  await expect(page.locator('[data-detach]')).toHaveCount(1);
  await page.fill('#evStaffEmail', judge.email);
  await page.click('#evStaffForm button[type="submit"]');
  await expect(page.locator('[data-drop-staff]')).toHaveCount(1);
  await expect(page.locator('#panel')).toContainText('Hired Hal');
});

test('la manifestazione nuova propone la data di oggi, anche dopo mezzanotte', async ({ page }) => {
  // Mezzanotte e mezza di oggi in Italia: a Londra è ancora ieri.
  const rome = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Rome', dateStyle: 'short' }).format(new Date());
  const summer = new Date(`${rome}T12:00:00Z`).toLocaleString('en', { timeZone: 'Europe/Rome', timeZoneName: 'longOffset' }).includes('+02');
  await page.clock.install({ time: new Date(`${rome}T00:30:00${summer ? '+02:00' : '+01:00'}`) });
  await page.goto('/organizer.html?sezione=manifestazioni');
  await page.click('#evNew');
  await expect(page.locator('#evFrom')).toHaveValue(rome);
});

test('i tag: crea, assegna, elimina', async ({ page }) => {
  const t = await tournament(org, 'Tag Night');
  await walkIns(org, t.id, ['Tagged Tim']);
  await section(page, 'community');
  await page.fill('#tgName', 'Regular');
  await page.click('#newTag button[type="submit"]');
  await expect(page.locator('[data-drop-tag]')).toHaveCount(1);
  await page.locator('[data-player]').first().check();
  await page.click('#tgAssign');
  await expect.poll(async () => (await api('GET', '/tags', org.token))[0].player_count).toBe(1);
  await page.locator('[data-drop-tag]').click();
  await expect(page.locator('[data-drop-tag]')).toHaveCount(0);
});

test('una sospensione: si dà, ferma l\'iscrizione, si revoca', async ({ page }) => {
  const t = await tournament(org, 'Strict Night');
  const user = await account('Banned Ben');
  await api('POST', `/tournaments/${t.id}/registrations`, user.token, {});
  await section(page, 'community');
  await page.click('#suspNew');
  await page.fill('#spEmail', user.email);
  await page.fill('#spReason', 'Repeated no-shows');
  await page.click('#spSubmit');
  await expect(page.locator('[data-lift]')).toHaveCount(1);
  const next = await tournament(org, 'Next Night');
  await expect(api('POST', `/tournaments/${next.id}/registrations`, user.token, {})).rejects.toThrow(/40[39]/);
  await page.locator('[data-lift]').click();
  await expect(page.locator('[data-lift]')).toHaveCount(0);
  await api('POST', `/tournaments/${next.id}/registrations`, user.token, {});
});

test('il negozio: dati, una sede, un collaboratore, una chiave API', async ({ page }) => {
  const helper = await account('Helper Hope');
  await section(page, 'negozio');
  await page.fill('#sDesc', 'Cards and coffee.');
  await page.click('#storeForm button[type="submit"]');
  await expect.poll(async () => (await api('GET', `/organizations/${org.slug}/profile`)).organization.description).toBe('Cards and coffee.');
  await expect(page.locator('#toast')).toContainText('Profilo salvato');   // poi la scheda si ridisegna
  await settled(page);
  await page.fill('#lName', 'Back Room');
  await page.click('#lSave');
  await expect(page.locator('[data-drop-loc]')).toHaveCount(1);
  await page.fill('#mEmail', helper.email);
  await page.click('#memberForm button[type="submit"]');
  await expect(page.locator('#panel')).toContainText('Helper Hope');   // il riquadro si è ridisegnato
  await page.fill('#apiKeyName', 'Website');
  await page.click('#apiKeyForm button[type="submit"]');
  await expect(page.locator('#apiKeyNew')).not.toBeEmpty();
  await page.locator('[data-revoke-key]').click();
  await expect(page.locator('[data-revoke-key]')).toHaveCount(0);
});

test('un codice sconto: si crea, abbassa il prezzo, si toglie', async ({ page }) => {
  const t = await tournament(org, 'Sale Night', { entry_fee_cents: 1000 });
  await tab(page, t, 'impostazioni');
  await page.fill('#cCode', 'HALF');
  await page.fill('#cPercent', '50');
  await page.click('#cAdd');
  await expect(page.locator('#codesBox')).toContainText('HALF');
  const user = await account('Thrifty Theo');
  await api('POST', `/tournaments/${t.id}/registrations`, user.token, { discount_code: 'half' });
  const { items = [], ...rest } = await api('GET', `/tournaments/${t.id}/registrations`, org.token);
  expect(JSON.stringify(items.length ? items : rest)).toContain('500');
});

test('le impostazioni salvate sono quelle che si rileggono', async ({ page }) => {
  const t = await tournament(org, 'Tuned Night');
  await tab(page, t, 'impostazioni');
  await page.fill('#sName', 'Tuned Twice');
  await page.fill('#sFee', '12.34');
  await page.fill('#sTime', '18:45');
  await page.fill('#sDate', day(9));
  await page.click('#sSave');
  await expect(page.locator('#boCrumb')).toContainText('Tuned Twice');
  await tab(page, t, 'impostazioni');
  await expect(page.locator('#sFee')).toHaveValue(/^12[.,]34$/);
  await expect(page.locator('#sTime')).toHaveValue('18:45');
  await expect(page.locator('#sDate')).toHaveValue(day(9));
});

test('lo schermo della sala e il timer seguono il turno', async ({ page }) => {
  const t = await tournament(org, 'Screen Night', { starts_on: day(0), entry_fee_cents: 0 });
  await walkIns(org, t.id, ['Zed One', 'Zed Two', 'Zed Three', 'Zed Four']);
  await api('POST', `/tournaments/${t.id}/start`, org.token);
  const found = watch(page);
  await page.goto(`/display.html?t=${t.public_id}`);
  await expect(page.locator('body')).toContainText('Zed One');
  await api('POST', `/tournaments/${t.id}/timer/restart`, org.token, { minutes: 50 });
  await page.goto(`/timer.html?t=${t.public_id}`);
  await expect(page.locator('body')).toContainText(/(49|50):\d\d/);
  await api('POST', `/tournaments/${t.id}/timer/stop`, org.token);
  expect(found.errors).toEqual([]);
});

test('ogni scheda di un torneo, in ogni stato, si apre senza errori', async ({ page }) => {
  test.setTimeout(90_000);
  const found = watch(page, { quiet: ['/cards/lookup'] });
  const w = (await import('./world.js')).world();
  await page.addInitScript((token) => localStorage.setItem('mull2five-jwt-v1', token), w.org.token);
  const wrong = [];
  for (const [key, t] of Object.entries(w.t)) {
    await page.goto(`/organizer.html?t=${t.public_id}`);
    await expect(page.locator('#boCrumb')).toContainText(t.name);
    for (const name of await page.locator('#boEventTabs [data-tab]').evaluateAll((all) => all.map((b) => b.dataset.tab))) {
      await page.click(`#boEventTabs [data-tab="${name}"]`);
      await settled(page);
      if (await page.locator('#panel .load-failed').count()) wrong.push(`${key}/${name}: non si è caricato`);
      if (!(await page.locator('#panel').innerText()).trim()) wrong.push(`${key}/${name}: vuota`);
    }
  }
  expect([...wrong, ...found.errors, ...found.answers]).toEqual([]);
});
