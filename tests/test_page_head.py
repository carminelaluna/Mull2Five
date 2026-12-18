"""
test_page_head.py — La testa delle pagine pubbliche scritta dal server: titolo,
descrizione, indirizzo canonico e i dati Event di schema.org per Google e per le
anteprime dei link (services/page_head.py, routers/site.py).
"""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from backend.app.core.config import get_settings
from backend.app.routers import site

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


@pytest.fixture
def dist(tmp_path):
    """Una build finta con le tre pagine vere: la testa è quella che scrive Vite."""
    for page in ("event.html", "store.html", "series.html"):
        (tmp_path / page).write_text((FRONTEND / page).read_text(encoding="utf-8"), encoding="utf-8")
    settings = get_settings()
    before = settings.frontend_dist
    settings.frontend_dist = str(tmp_path)
    site._page_file.cache_clear()
    yield tmp_path
    settings.frontend_dist = before
    site._page_file.cache_clear()


def _register(client, email, role="organizer"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _store(client):
    owner = _register(client, "seo-owner@example.com")
    slug = client.post("/api/organizations/mine", headers=owner,
                       json={"name": "Carte e Draghi", "city": "Pavia"}).json()["slug"]
    location = client.post(f"/api/organizations/{slug}/locations", headers=owner, json={
        "name": "Sala grande", "address": "Via Roma 1", "city": "Pavia", "latitude": 45.18, "longitude": 9.15,
    })
    assert location.status_code == 201, location.text
    return owner, slug, location.json()["id"]


def _tournament(client, owner, location_id, **extra):
    body = {
        "name": "Modern del venerdì", "format": "Modern", "starts_on": str(date(2027, 1, 15)),
        "start_time": "20:30", "capacity": 16, "entry_fee_cents": 650, "status": "published",
        "decklist_required": False, "location_id": location_id,
    }
    body.update(extra)
    created = client.post("/api/tournaments", headers=owner, json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _structured(html):
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return json.loads(found.group(1)) if found else None


def _description(html):
    return re.search(r'<meta name="description" content="([^"]*)"', html).group(1)


def test_a_tournament_page_carries_its_name_and_event_data(client, dist):
    owner, slug, location_id = _store(client)
    tid = _tournament(client, owner, location_id)

    code = client.get(f"/api/tournaments/{tid}").json()["public_id"]
    page = client.get(f"/event.html?id={code}")
    # Il link di prima, col numero, è la stessa pagina e dichiara l'indirizzo nuovo.
    assert client.get(f"/event.html?id={tid}").text == page.text
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    html = page.text
    assert "<title>Modern del venerdì — Mull2Five</title>" in html
    assert html.count("<title>") == 1
    assert '<meta property="og:title" content="Modern del venerdì — Mull2Five" />' in html
    assert f'<link rel="canonical" href="http://testserver/event.html?id={code}" />' in html
    description = _description(html)
    assert "15 gennaio 2027 alle 20:30" in description and "6,50 €" in description
    assert "Carte e Draghi" in description and len(description) <= 160

    event = _structured(html)
    assert event["@type"] == "Event" and event["name"] == "Modern del venerdì"
    assert event["startDate"] == "2027-01-15T20:30:00+01:00"     # ora del negozio, inverno
    assert event["eventAttendanceMode"].endswith("OfflineEventAttendanceMode")
    assert event["location"]["address"]["streetAddress"] == "Via Roma 1"
    assert event["location"]["address"]["addressLocality"] == "Pavia"
    assert event["offers"]["price"] == "6.50" and event["offers"]["priceCurrency"] == "EUR"
    assert event["offers"]["availability"].endswith("InStock")
    assert event["organizer"]["url"] == f"http://testserver/store.html?s={slug}"


def test_drafts_unknown_ids_and_garbage_get_the_plain_page(client, dist):
    owner, _, location_id = _store(client)
    draft = _tournament(client, owner, location_id, name="Bozza segreta", status="draft")
    for query in (f"id={draft}", "id=999999", "id=abc", "id=" + "9" * 30, "id=%C2%B2", "id=%00", ""):
        page = client.get(f"/event.html?{query}")
        assert page.status_code == 200
        assert "<title>Torneo — Mull2Five</title>" in page.text
        assert "Bozza segreta" not in page.text and "ld+json" not in page.text


def test_a_name_cannot_break_out_of_the_head(client, dist):
    owner, _, location_id = _store(client)
    tid = _tournament(client, owner, location_id, name='Torneo </script><img src=x onerror=alert(1)> "x"')
    html = client.get(f"/event.html?id={tid}").text
    assert "<img src=x" not in html                                  # niente tag veri
    assert "&lt;/script&gt;&lt;img" in html                          # nel titolo, scappato
    assert _structured(html)["name"].startswith("Torneo </script>")  # nel JSON, intatto per chi lo legge


def test_an_online_tournament_and_a_full_one(client, dist):
    owner, _, _ = _store(client)
    tid = _tournament(client, owner, None, name="Arena online", capacity=2,
                      is_online=True, online_platform="arena")
    for n in range(2):
        player = _register(client, f"seo-player{n}@example.com", role="player")
        joined = client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                             json={"game_handle": f"Giocatore#1234{n}"})
        assert joined.status_code == 201, joined.text
    event = _structured(client.get(f"/event.html?id={tid}").text)
    assert event["eventAttendanceMode"].endswith("OnlineEventAttendanceMode")
    assert event["location"]["@type"] == "VirtualLocation"
    assert event["offers"]["availability"].endswith("SoldOut")


def test_store_and_circuit_pages_carry_their_names(client, dist):
    owner, slug, _ = _store(client)
    store = client.get(f"/store.html?s={slug}").text
    assert "<title>Carte e Draghi — Mull2Five</title>" in store
    assert f'href="http://testserver/store.html?s={slug}"' in store
    assert "Pavia" in _description(store)
    assert "<title>Negozio — Mull2Five</title>" in client.get("/store.html?s=non-esiste").text

    circuit = client.post("/api/seasons", headers=owner, json={
        "name": "Lega Modern Inverno", "points_win": 3, "points_draw": 1, "is_public": True,
    })
    assert circuit.status_code == 201, circuit.text
    page = client.get(f"/series.html?c={circuit.json()['slug']}").text
    assert "<title>Lega Modern Inverno — Mull2Five</title>" in page


def test_head_requests_and_no_build(client, dist):
    assert client.head("/store.html?s=x").status_code == 200
    get_settings().frontend_dist = None
    assert client.get("/event.html?id=1").status_code == 404   # in sviluppo le pagine le serve Vite


def test_i_formati_della_ricerca_sono_quelli_del_server():
    """La ricerca eventi disegna i filtri con i formati scritti nel frontend, senza
    aspettare il server: se i due elenchi cambiano, i filtri saltano sotto gli occhi."""
    from backend.app.games import get_game
    source = (FRONTEND / "js" / "catalog.js").read_text(encoding="utf-8")
    written = re.search(r"export const FORMATS = \[(.*?)\];", source, re.S).group(1)
    assert re.findall(r"'([^']+)'", written) == list(get_game("mtg").formats)
