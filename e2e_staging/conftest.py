"""
conftest.py — Selenium contro lo staging (o un altro indirizzo con STAGING_URL).

Si lancia da Windows, con Chrome installato:

    .\\.venv-win\\Scripts\\python.exe -m pytest e2e_staging -q

Chrome gira senza finestra (E2E_HEADED=1 per vederlo). Un test che fallisce lascia
la schermata in reports/e2e-staging/, fuori dal repository.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.support.ui import WebDriverWait

BASE_URL = os.environ.get("STAGING_URL", "https://mull2five-staging.onrender.com").rstrip("/")
SHOTS = Path(__file__).resolve().parent.parent / "reports" / "e2e-staging"
PRIVACY_KEY = "mull2five-privacy-notice-v1"
TOKEN_KEY = "mull2five-jwt-v1"
DESKTOP = (1366, 900)


def api(path: str, method: str = "GET", token: str | None = None, body: dict | None = None):
    """Chiama l'API dello staging; ritorna (stato, json o testo)."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}/api{path}", data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw, status = response.read(), response.status
    except urllib.error.HTTPError as err:
        raw, status = err.read(), err.code
    try:
        return status, json.loads(raw or b"null")
    except ValueError:
        return status, raw.decode(errors="replace")


@pytest.fixture(scope="session")
def health():
    """Aspetta che lo staging risponda (si sveglia in un paio di minuti al massimo)."""
    deadline = time.monotonic() + 180
    while True:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/health", timeout=20) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, ValueError):
            if time.monotonic() > deadline:
                pytest.exit(f"{BASE_URL} non risponde", returncode=2)
            time.sleep(5)


@pytest.fixture(scope="session")
def _chrome(health):
    options = webdriver.ChromeOptions()
    if not os.environ.get("E2E_HEADED"):
        options.add_argument("--headless=new")
    options.add_argument(f"--window-size={DESKTOP[0]},{DESKTOP[1]}")
    options.add_argument("--lang=it-IT")
    options.add_experimental_option("prefs", {"intl.accept_languages": "it-IT,it"})
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(60)
    yield driver
    driver.quit()


@pytest.fixture
def browser(_chrome):
    """Un browser pulito: niente sessione, avviso privacy già chiuso, misura desktop."""
    _chrome.set_window_size(*DESKTOP)
    _chrome.get(f"{BASE_URL}/404-e2e")          # una pagina qualunque dello stesso sito
    _chrome.execute_script(
        "localStorage.clear(); sessionStorage.clear(); localStorage.setItem(arguments[0], '1');", PRIVACY_KEY)
    _chrome.delete_all_cookies()
    _chrome.get_log("browser")                   # svuota i messaggi di prima
    yield _chrome


def open_page(driver, path: str):
    driver.get(f"{BASE_URL}/{path.lstrip('/')}")


def wait(driver, condition, timeout: float = 20, message: str = ""):
    """Aspetta la condizione. Le pagine ridisegnano i pannelli con innerHTML: un
    elemento letto un attimo prima può non esserci più, e si riprova."""
    return WebDriverWait(driver, timeout, ignored_exceptions=(StaleElementReferenceException,)).until(
        condition, message)


def console_errors(driver) -> list[str]:
    """Gli errori della console, tolti i 401 attesi di chi non ha fatto l'accesso."""
    return [
        entry["message"] for entry in driver.get_log("browser")
        if entry["level"] == "SEVERE" and "status of 401" not in entry["message"]
    ]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    driver = item.funcargs.get("browser")
    if report.when == "call" and report.failed and driver is not None:
        SHOTS.mkdir(parents=True, exist_ok=True)
        driver.save_screenshot(str(SHOTS / f"{item.name}.png"))
