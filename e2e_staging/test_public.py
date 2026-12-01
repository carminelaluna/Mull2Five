"""
test_public.py — Il lato pubblico dello staging, come lo vede chi non ha un account.
"""
from __future__ import annotations

import re
import urllib.request
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import BASE_URL, api, console_errors, open_page, wait
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC


def test_health_reports_current_schema(health):
    assert health["status"] == "ok", health
    assert health["database"] == "ok"
    assert health["commit"], "manca il commit in /health"
    assert health["schema"]["indietro"] is False, health["schema"]


@pytest.mark.parametrize("path", ["", "events.html", "decklists.html", "stores.html", "circuits.html",
                                  "login.html", "privacy.html", "sitemap.xml", "robots.txt"])
def test_main_pages_answer_200(path):
    with urllib.request.urlopen(f"{BASE_URL}/{path}", timeout=30) as response:
        assert response.status == 200


def test_home_shows_brand_and_events_rail(browser):
    open_page(browser, "index.html")
    brand = wait(browser, EC.presence_of_element_located((By.CSS_SELECTOR, ".brand img")))
    assert brand.get_attribute("alt") == "Mull2Five"
    assert "Scopri" in browser.find_element(By.TAG_NAME, "h1").text
    rail = browser.find_element(By.ID, "eventsRail")
    wait(browser, lambda d: rail.text.strip() and "Caricamento" not in rail.text, message="rail vuoto")
    assert console_errors(browser) == []


def test_events_search_lists_concluded_tournaments(browser):
    open_page(browser, "events.html?stato=conclusi")
    wait(browser, lambda d: d.find_elements(By.CSS_SELECTOR, "#resultsBody tr[data-id]"),
         message="nessun torneo concluso nella ricerca")
    rows = browser.find_elements(By.CSS_SELECTOR, "#resultsBody tr[data-id]")
    assert all(r.get_attribute("data-done") == "1" for r in rows)
    assert console_errors(browser) == []


# ── Negozi: i conteggi sono quelli della ricerca ─────────────────────────────

def _search_counts(slug: str) -> tuple[int, int]:
    """In programma e conclusi di un negozio secondo la ricerca degli eventi."""
    today = date.today().isoformat()
    status, upcoming = api(f"/tournaments?stores={slug}&status=published,running&limit=500")
    assert status == 200, upcoming
    status, done = api(f"/tournaments?stores={slug}&status=completed&limit=500")
    assert status == 200, done
    return sum(t["starts_on"] >= today for t in upcoming), len(done)


def test_store_counts_match_the_event_search():
    status, stores = api("/organizations?limit=50")
    assert status == 200 and stores, stores
    for store in stores:
        expected = _search_counts(store["slug"])
        assert (store["upcoming_count"], store["past_count"]) == expected, store["slug"]


def test_store_page_shows_counts_and_concluded_section(browser):
    _, stores = api("/organizations?limit=50")
    store = max(stores, key=lambda s: s["past_count"])
    open_page(browser, f"store.html?s={store['slug']}")
    profile = browser.find_element(By.ID, "storeProfile")
    wait(browser, lambda d: profile.find_elements(By.CSS_SELECTOR, ".profile-stat"), message="profilo vuoto")
    stats = {s.find_element(By.TAG_NAME, "span").text: int(s.find_element(By.TAG_NAME, "strong").text)
             for s in profile.find_elements(By.CSS_SELECTOR, ".profile-stat")}
    assert stats["in programma"] == store["upcoming_count"]
    assert stats["conclusi"] == store["past_count"]
    assert "Eventi conclusi" in profile.text
    assert console_errors(browser) == []


# ── Metagame: il mosaico ─────────────────────────────────────────────────────

def _tiles(driver):
    return driver.find_elements(By.CSS_SELECTOR, "#metaPanel .mosaic-tile")


def _archetype_in_url(driver) -> str:
    return parse_qs(urlparse(driver.current_url).query).get("archetype", [""])[0]


def test_metagame_mosaic_filters_the_lists(browser):
    open_page(browser, "decklists.html")
    wait(browser, lambda d: len(_tiles(d)) >= 2, message="il mosaico non compare")
    tiles = _tiles(browser)
    assert len(tiles) <= 10
    assert "tile--lead" in tiles[0].get_attribute("class")
    assert all(t.get_attribute("aria-pressed") == "false" for t in tiles)
    # Le carte più giocate: due tabelle da cinque.
    assert len(browser.find_elements(By.CSS_SELECTOR, "#metaPanel table.meta-table")) == 2
    # La matrice dei matchup.
    wait(browser, lambda d: d.find_elements(By.CSS_SELECTOR, "#matchupPanel table.matchup-table"),
         message="manca la matrice dei matchup")

    target = next(t for t in tiles[1:] if t.get_attribute("data-archetype"))
    name = target.get_attribute("data-archetype")
    target.click()
    wait(browser, lambda d: _archetype_in_url(d) == name, message="il clic non filtra")
    pressed = wait(browser, lambda d: [t for t in _tiles(d) if t.get_attribute("aria-pressed") == "true"])
    assert [t.get_attribute("data-archetype") for t in pressed] == [name]
    wait(browser, lambda d: name in d.find_element(By.ID, "filterSummary").text, message="riepilogo senza filtro")
    # Ogni lista mostrata è di quell'archetipo.
    wait(browser, lambda d: (rows := d.execute_script(
        "return [...document.querySelectorAll('#resultsBody tr')].map((r) => r.innerText.toLowerCase())"))
        and all(name.lower() in r for r in rows), message="nella tabella restano liste di altri archetipi")

    # Un secondo clic sulla stessa tessera toglie il filtro.
    next(t for t in _tiles(browser) if t.get_attribute("data-archetype") == name).click()
    wait(browser, lambda d: _archetype_in_url(d) == "", message="il secondo clic non toglie il filtro")
    wait(browser, lambda d: all(t.get_attribute("aria-pressed") == "false" for t in _tiles(d)))
    assert console_errors(browser) == []


def test_metagame_signature_card_shows_its_image(browser):
    open_page(browser, "decklists.html")
    wait(browser, lambda d: len(_tiles(d)) >= 2)
    wait(browser, lambda d: d.find_elements(By.CSS_SELECTOR, "#metaPanel .tile-sig [data-image]"),
         message="nessuna carta firma con l'immagine (Scryfall dal server)")


def test_metagame_fits_a_phone(browser):
    browser.set_window_size(390, 844)
    open_page(browser, "decklists.html")
    wait(browser, lambda d: len(_tiles(d)) >= 2)
    wait(browser, lambda d: d.find_elements(By.CSS_SELECTOR, "#matchupPanel table.matchup-table"))
    width, scroll = browser.execute_script(
        "return [window.innerWidth, document.documentElement.scrollWidth]")
    assert scroll <= width, f"la pagina esce di {scroll - width}px"
    columns = browser.execute_script(
        "return getComputedStyle(document.querySelector('.mosaic')).gridTemplateColumns.split(' ').length")
    assert columns == 2


# ── Circuiti ─────────────────────────────────────────────────────────────────

def test_circuits_open_their_leaderboard(browser):
    open_page(browser, "circuits.html")
    link = wait(browser, EC.presence_of_element_located((By.CSS_SELECTOR, "#circuitGrid a[href*='series.html?c=']")))
    slug = parse_qs(urlparse(link.get_attribute("href")).query)["c"][0]
    open_page(browser, f"series.html?c={slug}")
    profile = browser.find_element(By.ID, "seriesProfile")
    wait(browser, lambda d: profile.find_elements(By.CSS_SELECTOR, "table tbody tr"), message="classifica vuota")
    assert console_errors(browser) == []


# ── Accesso ──────────────────────────────────────────────────────────────────

def test_login_tabs_and_terms_required(browser):
    open_page(browser, "login.html")
    assert browser.find_element(By.ID, "tabLogin").is_displayed()
    browser.find_element(By.ID, "tabRegister").click()
    wait(browser, EC.visibility_of_element_located((By.ID, "formRegister")))
    browser.find_element(By.ID, "regName").send_keys("E2E Senza Termini")
    browser.find_element(By.ID, "regEmail").send_keys("e2e-senza-termini@example.com")
    browser.find_element(By.ID, "regPassword").send_keys("nontiserve123")
    browser.find_element(By.ID, "regConfirm").send_keys("nontiserve123")
    browser.find_element(By.ID, "regAge").click()
    browser.find_element(By.CSS_SELECTOR, "#formRegister button[type=submit]").click()
    wait(browser, lambda d: d.find_element(By.ID, "regTerms").get_attribute("aria-invalid") == "true")
    assert "login.html" in browser.current_url


@pytest.mark.parametrize("page", ["organizer.html", "my-registrations.html", "decks.html", "tickets.html"])
def test_private_pages_send_to_login(browser, page):
    open_page(browser, page)
    wait(browser, lambda d: re.search(rf"login\.html\?next={re.escape(page)}", d.current_url),
         message=f"{page} non porta al login")
    assert browser.find_element(By.ID, "tabLogin").is_displayed()
