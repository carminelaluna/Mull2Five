/**
 * E2E smoke dell'app online (frontend unico, tutto via backend).
 * Copre l'avvio delle pagine chiave e il flusso reale di registrazione/login
 * contro il backend FastAPI (vedi webServer in playwright.config.js).
 */
import { test, expect } from '@playwright/test';
import { TOKEN_KEY, clean, loginAsOrganizer, uniqueEmail } from './helpers.js';

/* Registra un account nuovo dal modulo, come farebbe una persona: età minima
   e termini vanno spuntati, altrimenti il modulo si ferma con l'errore sul campo. */
async function register(page, { name, email, role = 'player' }) {
  await page.goto('/login.html');
  await page.click('#tabRegister');
  await page.fill('#regName', name);
  await page.fill('#regEmail', email);
  await page.fill('#regPassword', 'password123');
  await page.fill('#regConfirm', 'password123');
  await page.check('#regAge');
  await page.check('#regTerms');
  await page.selectOption('#regRole', role);
  await page.click('#formRegister button[type="submit"]');
}

test.beforeEach(({ page }) => clean(page));

test('da tastiera il primo Tab salta il menu', async ({ page }) => {
  await page.goto('/events.html');
  const skip = page.getByRole('link', { name: 'Salta al contenuto' });
  await expect(skip).toBeAttached();
  await page.keyboard.press('Tab');
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
  await expect(page).toHaveURL(/events\.html$/);
});

test('home pubblica: solo giocare e metagame, e i tornei arrivano', async ({ page }) => {
  await page.goto('/index.html');
  // Dal rebrand il marchio è un'immagine: il nome sta nell'alt, non nel testo.
  await expect(page.locator('.brand img')).toHaveAttribute('alt', 'Mull2Five');
  await expect(page.locator('h1')).toContainText('Trova dove giocare a Magic');
  // Chi non è entrato vede due parti: né la sua iscrizione né il back-office.
  await expect(page.locator('.hand-card:visible')).toHaveCount(2);
  await expect(page.locator('a[href="organizer.html"]')).toHaveCount(0);
  // I tornei li dà il backend: finito il caricamento c'è una riga con i posti
  // liberi o il messaggio di calendario vuoto, mai un errore.
  await expect(page.locator('#playFound')).toContainText(/non ci sono tornei in calendario|posti|posto/);
  // Le parti stanno una sotto l'altra: nessuna ne nasconde un'altra.
  await expect(page.locator('#playSay')).toBeVisible();
  await expect(page.locator('#metaSay')).toBeVisible();
});

test('"Registrati" apre la scheda giusta', async ({ page }) => {
  await page.goto('/index.html');
  await page.click('#publicAuth .primary-btn');
  await expect(page.locator('#formRegister')).toBeVisible();
  await expect(page.locator('h1')).toContainText('Crea un account');
});

test('login mostra i tab Accedi / Registrati', async ({ page }) => {
  await page.goto('/login.html');
  await expect(page.locator('#tabLogin')).toBeVisible();
  await expect(page.locator('#tabRegister')).toBeVisible();
  await page.click('#tabRegister');
  await expect(page.locator('#formRegister')).toBeVisible();
});

test('registrazione → redirect a "Le mie iscrizioni" con token salvato', async ({ page }) => {
  const email = uniqueEmail();
  await register(page, { name: 'E2E Tester', email });

  await page.waitForURL('**/my-registrations.html', { timeout: 15_000 });
  await expect(page.locator('h1')).toContainText('Le mie iscrizioni');
  const token = await page.evaluate((k) => localStorage.getItem(k), TOKEN_KEY);
  expect(token).toBeTruthy();
});

test('un organizzatore entra → back-office accessibile', async ({ page }) => {
  await loginAsOrganizer(page, 'E2E Organizer');

  // Un organizzatore viene portato direttamente al back-office.
  await page.waitForURL('**/organizer.html', { timeout: 15_000 });
  // Si apre sulla lista dei suoi eventi, vuota per un account appena creato.
  await expect(page.locator('.bo-nav-item[data-section="eventi"]')).toHaveAttribute('aria-current', 'page');
  await expect(page.locator('#boNew')).toBeVisible();
  await expect(page.locator('#panel')).toContainText('Nessun evento in corso');
});

test('chi si registra come organizzatore sceglie il nome del negozio, anche dopo', async ({ page }) => {
  await page.goto('/login.html');
  await page.click('#tabRegister');
  await expect(page.locator('#formRegister .reg-store-note')).toBeHidden();
  await page.selectOption('#regRole', 'organizer');
  await expect(page.locator('#formRegister .reg-store-note')).toBeVisible();

  // La prima cosa che vede è il nome del negozio, e lo può saltare.
  await register(page, { name: 'E2E Nuovo', email: uniqueEmail(), role: 'organizer' });
  await page.waitForURL('**/organizer.html', { timeout: 15_000 });
  await expect(page.locator('#nsName')).toBeVisible({ timeout: 15_000 });
  await page.click('#nsLater');
  await expect(page.locator('.bo-nav-item[data-section="eventi"]')).toHaveAttribute('aria-current', 'page');
  await expect(page.locator('#boNew')).toBeVisible();

  // Quando vuole lo apre, e il nome si cambia ancora.
  await page.click('.bo-nav-item[data-section="negozio"]');
  await page.fill('#nsName', 'La Tana');
  await page.click('#newStore button[type="submit"]');
  await expect(page.locator('#panel h3').first()).toContainText('La Tana', { timeout: 15_000 });
  await page.fill('#sName', 'La Tana del Drago');
  await page.click('#storeForm button[type="submit"]');
  await expect(page.locator('#panel h3').first()).toContainText('La Tana del Drago', { timeout: 15_000 });

  // Con un negozio si riparte dagli eventi.
  await page.reload();
  await expect(page.locator('.bo-nav-item[data-section="eventi"]')).toHaveAttribute('aria-current', 'page');
  await expect(page.locator('#boNew')).toBeVisible();
});

test('login con credenziali appena registrate', async ({ page }) => {
  const email = uniqueEmail();
  await register(page, { name: 'E2E Login', email });
  await page.waitForURL('**/my-registrations.html', { timeout: 15_000 });

  // Esci sta nel menu sul nome, e chiede conferma: chi annulla resta dentro
  // (col menu ancora aperto), chi conferma torna alla home.
  await page.click('.account-button');
  const logout = page.getByRole('menuitem', { name: 'Esci' });
  page.once('dialog', (dialog) => dialog.dismiss());
  await logout.click();
  expect(await page.evaluate((k) => localStorage.getItem(k), TOKEN_KEY)).toBeTruthy();
  page.once('dialog', (dialog) => {
    expect(dialog.message()).toBe('Uscire dal tuo account?');
    dialog.accept();
  });
  await logout.click();
  await page.waitForURL('**/index.html');
  expect(await page.evaluate((k) => localStorage.getItem(k), TOKEN_KEY)).toBeNull();
  await page.goto('/login.html');
  await page.fill('#loginEmail', email);
  await page.fill('#loginPassword', 'password123');
  await page.click('#formLogin button[type="submit"]');
  await page.waitForURL('**/my-registrations.html', { timeout: 15_000 });
  await expect(page.locator('h1')).toContainText('Le mie iscrizioni');
});

test('la registrazione senza termini accettati si ferma sul campo', async ({ page }) => {
  await page.goto('/login.html');
  await page.click('#tabRegister');
  await page.fill('#regName', 'E2E Senza Termini');
  await page.fill('#regEmail', uniqueEmail());
  await page.fill('#regPassword', 'password123');
  await page.fill('#regConfirm', 'password123');
  await page.check('#regAge');
  await page.click('#formRegister button[type="submit"]');
  await expect(page.locator('#regTerms')).toHaveAttribute('aria-invalid', 'true');
  await expect(page).toHaveURL(/login\.html/);
});

test('pagine legali e avviso privacy', async ({ page }) => {
  await page.evaluate(() => localStorage.removeItem('mull2five-privacy-notice-v1'));
  await page.goto('/privacy.html');
  await expect(page.locator('h1:visible')).toHaveText('Privacy');
  await expect(page.locator('.public-footer')).toContainText('Termini');
  const notice = page.locator('.privacy-notice');
  await expect(notice).toBeVisible();
  await notice.locator('button').click();
  await expect(notice).toHaveCount(0);
  await page.goto('/cookie.html');
  await expect(page.locator('.privacy-notice')).toHaveCount(0);
  // Nella lingua scelta si legge una sola versione, con la nota che fa fede l'italiano.
  await page.locator('.public-header .lang-select').selectOption('de');
  await expect(page.locator('article.legal:visible')).toHaveAttribute('lang', 'de');
  await expect(page.locator('.legal-lang-note')).toBeVisible();
});

test('una pagina riservata porta al login, non a una pagina rotta', async ({ page }) => {
  // `requireSession` chiamava `location.replace` e poi tornava null: la
  // navigazione parte dopo, quindi il modulo proseguiva e la riga successiva
  // esplodeva su `.role` o `.email`. Chi capitava qui senza essere entrato
  // vedeva una pagina rotta invece dell'invito ad accedere.
  const esplosioni = [];
  page.on('pageerror', (e) => esplosioni.push(String(e)));

  for (const pagina of ['organizer.html', 'my-registrations.html', 'decks.html', 'tickets.html']) {
    await page.goto(`/${pagina}`);
    await page.waitForURL(`**/login.html?next=${pagina}`, { timeout: 15_000 });
    await expect(page.locator('#tabLogin')).toBeVisible();
  }
  expect(esplosioni.filter((e) => e.includes('TypeError'))).toEqual([]);
});

test('un organizzatore crea un evento e se lo ritrova nella lista', async ({ page }) => {
  await loginAsOrganizer(page, 'E2E Crea');
  await page.waitForURL('**/organizer.html', { timeout: 15_000 });
  await expect(page.locator('#panel')).toContainText('Nessun evento in corso');

  const nome = `E2E Torneo ${Date.now()}`;
  await page.click('#boNew');
  await page.fill('#nName', nome);
  // Domani: un evento nel passato non comparirebbe fra quelli in programma.
  const domani = new Date(Date.now() + 86_400_000).toLocaleDateString('sv');
  await page.fill('#nDate', domani);
  await page.click('#nSubmit');

  // Creato, il back-office entra dentro l'evento: la scheda dei giocatori.
  await expect(page.locator('#panel')).toContainText('Giocatori', { timeout: 15_000 });

  // E tornando alla lista l'evento c'è, che è la cosa che conta davvero.
  await page.click('.bo-nav-item[data-section="eventi"]');
  await expect(page.locator('#panel')).toContainText(nome, { timeout: 15_000 });
  await expect(page.locator('#panel')).not.toContainText('Nessun evento in corso');
});

test('un torneo si avvia da dentro, dalla scheda Giocatori, e si apre la Regia', async ({ page }) => {
  await loginAsOrganizer(page, 'E2E Avvia');
  await page.waitForURL('**/organizer.html', { timeout: 15_000 });
  const headers = { Authorization: `Bearer ${await page.evaluate((k) => localStorage.getItem(k), TOKEN_KEY)}` };
  const domani = new Date(Date.now() + 86_400_000).toLocaleDateString('sv');
  const created = await page.request.post('/api/tournaments', {
    headers,
    data: {
      name: `E2E Avvio ${Date.now()}`, format: 'Modern', starts_on: domani, start_time: '20:00', capacity: 8,
      entry_fee_cents: 0, currency: 'EUR', status: 'published', pay_at_event: true, decklist_required: false,
    },
  });
  expect(created.status()).toBe(201);
  const { id, name, public_id: code } = await created.json();
  for (const player of ['Uno', 'Due']) {
    const added = await page.request.post(`/api/tournaments/${id}/walk-in`, {
      headers, data: { display_name: `E2E ${player}`, email: uniqueEmail() },
    });
    expect(added.status()).toBe(201);
  }

  await page.reload();
  await page.click(`[data-open="${id}"] .bo-event-name`);
  await expect(page.locator('#boCrumb')).toContainText(name);
  // Il torneo è domani: prima di partire lo si chiede.
  let asked = '';
  page.once('dialog', (dialog) => { asked = dialog.message(); dialog.accept(); });
  await page.click('#boCrumb [data-act="start"]');
  await expect.poll(() => asked).toContain('in calendario per domani');

  await expect(page.locator('#boCrumb')).toContainText('In corso', { timeout: 15_000 });
  await expect(page.locator('.bo-tab.active')).toContainText('Regia');
  await expect(page.locator('#panel')).toContainText('E2E Uno', { timeout: 15_000 });
  await expect(page.locator('#boCrumb [data-act="start"]')).toHaveCount(0);

  // La Regia è la scheda: nessun pulsante la apre a parte. Il link per i judge sta in Staff.
  await expect(page.locator('#boCrumb a[href^="control.html"]')).toHaveCount(0);
  await page.click('#boEventTabs [data-tab="staff"]');
  await expect(page.locator('#panel a[href^="control.html"]')).toHaveAttribute('href', `control.html?t=${code}`);

  // I link col numero, quelli di prima del codice, aprono lo stesso torneo.
  expect(code).toMatch(/^[a-z][a-z2-9]{9}$/);
  await page.goto(`/event.html?id=${id}`);
  await expect(page.locator('#eventDetail')).toContainText(name);
  await expect(page).toHaveURL(new RegExp(`/event\\.html\\?id=${code}$`));
  await page.goto(`/display.html?t=${code}`);
  await expect(page.locator('#tournamentName')).toContainText(name);
  await expect(page.locator('body')).toContainText('E2E Uno');
});

/* La testata si vedeva prima com'è scritta nell'HTML e poi com'è davvero. Qui gli script della
   pagina restano fermi: quello che si vede intanto deve essere già la testata finale. */
test('la testata è quella definitiva dal primo disegno', async ({ page }) => {
  const header = () => page.evaluate(() => {
    const place = (el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.width, b.height].map(Math.round).join(); };
    const seen = [...document.querySelectorAll('.testing-banner, .public-header, .public-header :is(a, button, select), .bottom-bar a')];
    return seen.filter((el) => el.offsetParent || el.matches('.testing-banner, .public-header'))
      .map((el) => `${el.className} ${el.matches('a') ? el.textContent.trim() : ''} ${place(el)}`).sort();
  });
  for (const [who, width] of [['visitatore', 870], ['visitatore', 1280], ['organizzatore', 870], ['organizzatore', 390]]) {
    await page.setViewportSize({ width, height: 800 });
    if (who === 'organizzatore' && !await page.evaluate((key) => localStorage.getItem(key), TOKEN_KEY)) {
      await loginAsOrganizer(page, 'Testata');
      await expect(page).toHaveURL(/organizer\.html/);
    }
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route(/\/js\/(site|circuits)\.js/, async (route) => { await held; await route.continue(); });
    await page.goto('/circuits.html', { waitUntil: 'commit' });
    await expect(page.locator('.public-header .public-auth')).toContainText(who === 'visitatore' ? 'Registrati' : 'Il mio account');
    await expect(page.locator('.public-footer')).toBeAttached();
    // early.js misura appena prima del primo disegno: su un computer lento si arrivava prima di lui.
    await page.evaluate(() => new Promise((drawn) => { requestAnimationFrame(drawn); }));
    const first = await header();
    release();
    await expect(page.locator('.skip-link')).toBeAttached();   // site.js ha finito
    expect(await header(), `${who} a ${width}`).toEqual(first);
    await page.unroute(/\/js\/(site|circuits)\.js/);
  }
});

test('la campanella si apre dentro lo schermo, dal telefono al computer', async ({ page }) => {
  await loginAsOrganizer(page, 'Campanella');
  await expect(page).toHaveURL(/organizer\.html/);
  for (const [width, height] of [[390, 800], [870, 800], [1280, 720], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    await page.goto('/circuits.html');
    await page.click('.inbox-bell');
    // Vuota o piena, la lista è l'ultima cosa che si legge: si deve vedere tutta.
    await expect(page.locator('.inbox-panel [data-list] > *').first()).toBeInViewport({ ratio: 1 });
    const box = await page.locator('.inbox-panel').boundingBox();
    expect(box.y + box.height, `a ${width}x${height}`).toBeLessThanOrEqual(height);
    expect(box.x + box.width, `a ${width}x${height}`).toBeLessThanOrEqual(width);
  }
});

test('accesso: il modulo è già al suo posto, e "Registrati" apre quello giusto', async ({ page }) => {
  await page.route('**/api/auth/rules', (route) => route.fulfill({ json: { min_account_age: 14, google_login: true } }));
  const places = () => page.evaluate(() => ['.auth-tabs', '#googleBox', '#formLogin', '#formRegister'].map((id) => {
    const el = document.querySelector(id);
    return `${id} ${el.offsetParent ? Math.round(el.getBoundingClientRect().top) : 'chiuso'}`;
  }));
  for (const [path, width, open] of [['', 390, '#formLogin'], ['#registrati', 390, '#formRegister'], ['?next=organizer.html', 1280, '#formLogin']]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/404.html');   // cambiare solo il cancelletto non riapre la pagina
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route(/\/js\/login-public\.js/, async (route) => { await held; await route.continue(); });
    await page.goto(`/login.html${path}`, { waitUntil: 'commit' });
    await expect(page.locator('.public-header .lang-select')).toBeAttached();   // early.js ha finito
    await expect(page.locator(open)).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const first = await places();
    const answered = page.waitForResponse('**/api/auth/rules');
    release();
    await answered;
    await expect(page.locator('.skip-link')).toBeAttached();
    expect(await places(), path || 'accedi').toEqual(first);
    await page.unroute(/\/js\/login-public\.js/);
  }
});

test('nelle altre lingue la pagina si vede solo già tradotta', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('mull2five-lang', 'de');
    window.titlesSeen = [];
    const look = () => {
      const title = document.querySelector('main h1');
      const text = title && getComputedStyle(title).visibility === 'visible' && title.textContent.trim();
      if (text && window.titlesSeen.at(-1) !== text) window.titlesSeen.push(text);
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  for (const [path, title] of [['circuits.html', 'Turnierserien'], ['login.html', 'Melde dich an und spiel weiter']]) {
    await page.goto(`/${path}`);
    await expect(page.locator('main h1')).toHaveText(title);
    await expect(page.locator('main h1')).toBeVisible();
    await expect.poll(() => page.evaluate(() => window.titlesSeen)).toEqual([title]);
  }
});

// Senza, col foglio di stile in ritardo Chrome annulla il passaggio e si vede la pagina ancora vuota.
test('il permesso per il passaggio animato è scritto nella pagina, prima di script e stili', async ({ request }) => {
  for (const path of ['/index.html', '/events.html', '/my-registrations.html', '/organizer.html']) {
    const html = await (await request.get(path)).text();
    const at = html.indexOf('@view-transition');
    expect(at, path).toBeGreaterThan(0);
    expect(at, path).toBeLessThan(html.indexOf('js/early.js'));
    expect(at, path).toBeLessThan(html.indexOf('rel="stylesheet"'));
  }
});

test('passando a un\'altra pagina "Caricamento…" non si vede: arriva già coi suoi dati', async ({ page }) => {
  await page.setViewportSize({ width: 870, height: 800 });
  await page.addInitScript(() => {
    window.seen = [];
    window.jumps = 0;   // la testata su una riga e poi su due: succede solo arrivando da un link
    new PerformanceObserver((list) => list.getEntries().forEach((e) => {
      // Di lato si assesta di qualche pixel col font: conta chi cambia riga. `value` no, è di tutta
      // la pagina, e ci finiva dentro il resto che si muove nello stesso istante.
      if (e.sources.some((s) => s.node?.closest?.('.public-header')
        && Math.abs(s.currentRect.y - s.previousRect.y) > 4)) window.jumps += 1;
    })).observe({ type: 'layout-shift', buffered: true });
    const look = () => {
      const main = document.querySelector('main');
      if (main && !document.documentElement.classList.contains('waiting')) {
        const text = main.querySelector('.skeleton') ? 'schede finte' : main.innerText.match(/Caricamento[^\n]*/)?.[0] || 'dati';
        if (window.seen.at(-1) !== text) window.seen.push(text);
      }
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  await page.route('**/api/**', async (route) => {
    await new Promise((done) => { setTimeout(done, 150); });
    await route.continue();
  });
  await page.goto('/cookie.html');
  for (const path of ['circuits.html', 'stores.html', 'events.html']) {
    await page.evaluate((to) => { setTimeout(() => { location.href = to; }); }, path);
    await page.waitForURL(`**/${path}`);
    await expect.poll(() => page.evaluate(() => window.seen), path).toEqual(['dati']);
    expect(await page.evaluate(() => window.jumps), path).toBe(0);
  }
});
