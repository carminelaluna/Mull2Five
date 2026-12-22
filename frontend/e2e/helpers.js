/**
 * helpers.js — Quello che serve a tutte le prove nel browser.
 */
import { expect } from '@playwright/test';

export const TOKEN_KEY = 'mull2five-jwt-v1';
export const uniqueEmail = () => `e2e_${Date.now()}_${Math.floor(Math.random() * 1e4)}@test.it`;

/* Un browser pulito, con l'avviso privacy già chiuso: così non copre i pulsanti. */
export async function clean(page) {
  await page.goto('/index.html');
  await page.evaluate(() => { localStorage.clear(); localStorage.setItem('mull2five-privacy-notice-v1', '1'); });
}

/* Un organizzatore con il negozio già aperto, fatto dall'API, che entra dal login. */
export async function loginAsOrganizer(page, name) {
  const email = uniqueEmail();
  const created = await page.request.post('/api/auth/register', {
    data: { display_name: name, email, password: 'password123', role: 'organizer', age_confirmed: true, terms_accepted: true },
  });
  expect(created.status()).toBe(201);
  const opened = await page.request.post('/api/organizations/mine', {
    headers: { Authorization: `Bearer ${(await created.json()).access_token}` }, data: { name: `Negozio di ${name}` },
  });
  expect(opened.status()).toBe(201);
  await page.goto('/login.html');
  await page.fill('#loginEmail', email);
  await page.fill('#loginPassword', 'password123');
  await page.click('#formLogin button[type="submit"]');
}
