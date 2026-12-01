"""
test_organizer.py — Un organizzatore nuovo, dall'iscrizione al primo evento.

L'account è usa e getta: email casuale su example.com, password generata qui e
mai stampata. Alla fine si elimina dal profilo (DELETE /api/auth/me), che chiude
anche il negozio nato col primo evento: lo staging resta come l'abbiamo trovato.
"""
from __future__ import annotations

import secrets
import time
from datetime import date, timedelta

import pytest
from conftest import TOKEN_KEY, api, console_errors, open_page, wait
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select


class Account(dict):
    """Le credenziali di prova: pytest stampa gli argomenti di un test che fallisce,
    e password e token non devono finire nel terminale."""
    def __repr__(self) -> str:
        return f"Account({self['email']})"


@pytest.fixture
def throwaway():
    account = Account(
        email=f"e2e-{int(time.time())}-{secrets.token_hex(3)}@example.com",
        password=secrets.token_urlsafe(18),
        token=None,
    )
    yield account
    # Pulizia anche se il test si ferma a metà.
    if not account["token"] and account["password"]:
        status, body = api("/auth/login", "POST", body={"email": account["email"], "password": account["password"]})
        account["token"] = body.get("access_token") if status == 200 else None
    if account["token"]:
        api("/auth/me", "DELETE", token=account["token"])


def _register(driver, name, account, role="organizer"):
    open_page(driver, "login.html")
    driver.find_element(By.ID, "tabRegister").click()
    wait(driver, EC.visibility_of_element_located((By.ID, "formRegister")))
    driver.find_element(By.ID, "regName").send_keys(name)
    driver.find_element(By.ID, "regEmail").send_keys(account["email"])
    driver.find_element(By.ID, "regPassword").send_keys(account["password"])
    driver.find_element(By.ID, "regConfirm").send_keys(account["password"])
    driver.find_element(By.ID, "regAge").click()
    driver.find_element(By.ID, "regTerms").click()
    Select(driver.find_element(By.ID, "regRole")).select_by_value(role)
    driver.find_element(By.CSS_SELECTOR, "#formRegister button[type=submit]").click()


def test_new_organizer_creates_an_event_then_deletes_the_account(browser, throwaway):
    _register(browser, "E2E Selenium", throwaway)
    wait(browser, EC.url_contains("organizer.html"), timeout=30, message="la registrazione non porta al back-office")
    throwaway["token"] = browser.execute_script("return localStorage.getItem(arguments[0])", TOKEN_KEY)
    assert throwaway["token"]
    panel = browser.find_element(By.ID, "panel")
    wait(browser, lambda d: "Nessun evento in corso" in panel.text, message="back-office non vuoto")

    name = f"E2E Selenium {secrets.token_hex(3)}"
    browser.find_element(By.ID, "boNew").click()
    wait(browser, EC.visibility_of_element_located((By.ID, "nName"))).send_keys(name)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    browser.execute_script(
        "const f = document.getElementById('nDate'); f.value = arguments[0];"
        "f.dispatchEvent(new Event('input', {bubbles: true})); f.dispatchEvent(new Event('change', {bubbles: true}));",
        tomorrow)
    browser.find_element(By.ID, "nSubmit").click()
    # Creato, il back-office entra nell'evento: la scheda dei giocatori.
    wait(browser, lambda d: "Giocatori" in d.find_element(By.ID, "panel").text, timeout=30,
         message="l'evento non si apre dopo la creazione")
    # E tornando alla lista c'è.
    browser.find_element(By.CSS_SELECTOR, 'button.bo-nav-item[data-section="eventi"]').click()
    wait(browser, lambda d: name in d.find_element(By.ID, "panel").text, message="l'evento non è nella lista")
    # Prima del primo evento non ha un negozio: il back-office lo chiede e riceve 404.
    assert [e for e in console_errors(browser) if "/api/organizations/mine" not in e] == []

    # Il primo evento gli ha aperto un negozio col suo nome.
    status, store = api("/organizations/mine", token=throwaway["token"])
    assert status == 200 and store["name"], store

    # Eliminare l'account spegne le credenziali.
    status, _ = api("/auth/me", "DELETE", token=throwaway["token"])
    assert status == 200
    status, _ = api("/auth/login", "POST", body={"email": throwaway["email"], "password": throwaway["password"]})
    assert status == 401
    throwaway["token"] = None
    throwaway["password"] = ""      # la pulizia non ha più niente da fare
