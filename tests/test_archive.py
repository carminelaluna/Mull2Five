"""
test_archive.py — L'archivio pubblico delle liste e il suo metagame.

In archivio vanno solo le liste dei tornei conclusi con classifica e liste
pubbliche; i filtri lavorano su formato, archetipo, carta (nome esatto),
periodo e posizione.
"""
from datetime import timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.routers import archive

BURN = "4 Lightning Bolt\n4 Lava Spike\n52 Mountain"
TRON = "4 Karn Liberated\n4 Expedition Map\n52 Wastes"
DELVER = "4 Delver of Secrets\n4 Brainstorm\n52 Island"
BURN_LEGACY = "4 Lightning Bolt\n4 Chain Lightning\n52 Mountain"


@pytest.fixture(autouse=True)
def _fresh_standings():
    # Ogni test ha un database nuovo: gli id dei tornei ripartono da 1.
    archive._standings_cache.clear()


def _organizer(client):
    client.post("/api/auth/register", json={
        "email": "archive-org@example.com", "display_name": "Archivio",
        "password": "supersecret123", "role": "organizer",
    })
    login = client.post("/api/auth/login", json={"email": "archive-org@example.com", "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _completed(client, org, name, fmt, winner, loser, *, days_ago=10, public=True, emails=False):
    """Torneo concluso a due giocatori: chi ha la lista `winner` vince 2-0.
    Con `emails` i due iscritti al banco hanno un account, altrimenti sono ospiti."""
    created = client.post("/api/tournaments", headers=org, json={
        "name": name, "format": fmt, "starts_on": str(local_today() - timedelta(days=days_ago)),
        "capacity": 8, "entry_fee_cents": 1000, "currency": "EUR", "status": "published", "pay_at_event": True,
        "decklist_required": False, "pairings_public": True, "standings_public": public, "decklists_public": public,
    })
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    for seat in ("A", "B"):
        player = {"display_name": f"{name} {seat}", "mark_paid": True}
        if emails:
            player["email"] = f"archive-{tid}-{seat.lower()}@example.com"
        walk_in = client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json=player)
        assert walk_in.status_code == 201, walk_in.text
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    pairing = next(p for p in started.json()["pairings"] if p["player_b"])
    ids = []
    for registration_id, (archetype, text) in ((pairing["player_a_registration_id"], winner),
                                               (pairing["player_b_registration_id"], loser)):
        sent = client.post(f"/api/tournaments/{tid}/registrations/{registration_id}/decklist", headers=org,
                           json={"raw_text": text, "archetype": archetype})
        ids.append(sent.json()["id"])
    client.patch(f"/api/tournaments/{tid}/pairings/{pairing['id']}/result", headers=org,
                 json={"match_wins_a": 2, "match_wins_b": 0, "draws": 0})
    assert client.post(f"/api/tournaments/{tid}/close", headers=org).status_code == 200
    return tid, ids


def _search(client, **params):
    response = client.get("/api/decklists", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_only_public_completed_lists_and_the_filters(client):
    org = _organizer(client)
    _, july = _completed(client, org, "Modern di luglio", "Modern", ("Burn", BURN), ("Tron", TRON))
    _, hidden = _completed(client, org, "Modern privato", "Modern", ("Burn", BURN), ("Tron", TRON), public=False)
    _completed(client, org, "Legacy d'inverno", "Legacy", ("Delver", DELVER), ("Burn", BURN_LEGACY), days_ago=200)

    recent = _search(client)                                  # ultimi 90 giorni
    assert [(d["tournament_name"], d["position"], d["archetype"]) for d in recent["items"]] == [
        ("Modern di luglio", 1, "Burn"), ("Modern di luglio", 2, "Tron"),
    ]
    assert recent["items"][0]["players"] == 2 and recent["items"][0]["record"] == "1/0/0"

    assert _search(client, days=0)["total"] == 4                # il torneo privato non c'è mai
    assert {d["tournament_name"] for d in _search(client, days=0, format="legacy")["items"]} == {"Legacy d'inverno"}
    assert [d["tournament_name"] for d in _search(client, days=0, archetype="burn")["items"]] == [
        "Modern di luglio", "Legacy d'inverno"]
    assert _search(client, days=0, card="lightning bolt")["total"] == 2
    assert _search(client, days=0, card="Bolt")["total"] == 0    # il nome della carta è esatto
    assert [d["archetype"] for d in _search(client, days=0, top=1)["items"]] == ["Burn", "Delver"]

    detail = client.get(f"/api/decklists/{july[0]}").json()
    assert detail["raw_text"] == BURN and detail["position"] == 1
    assert client.get(f"/api/decklists/{hidden[0]}").status_code == 404


def test_metagame_shares_and_most_played_cards(client):
    org = _organizer(client)
    _completed(client, org, "Modern 1", "Modern", ("Burn", BURN), ("Tron", TRON))
    _completed(client, org, "Modern 2", "Modern", ("tron", TRON), ("Burn", BURN))
    _completed(client, org, "Legacy", "Legacy", ("Delver", DELVER), ("Burn", BURN_LEGACY))

    meta = client.get("/api/decklists/meta", params={"format": "Modern", "days": 0}).json()
    assert meta["total_lists"] == 4
    assert [(a["archetype"], a["lists"], a["share"], a["wins"]) for a in meta["archetypes"]] == [
        ("Burn", 2, 50.0, 1), ("Tron", 2, 50.0, 1),           # "tron" e "Tron" sono lo stesso archetipo
    ]
    cards = {c["name"]: c for c in meta["top_cards"]}
    assert (cards["Lightning Bolt"]["lists"], cards["Lightning Bolt"]["share"], cards["Lightning Bolt"]["copies"]) == (2, 50.0, 4.0)
    assert "Mountain" not in cards and "Wastes" not in cards   # le terre base non dicono niente


def test_metagame_says_which_format_is_played_most(client):
    """Un metagame di tutti i formati insieme non dice niente: la pagina parte
    dal formato con più liste, e per saperlo legge `formats`."""
    org = _organizer(client)
    _completed(client, org, "Modern 1", "Modern", ("Burn", BURN), ("Tron", TRON))
    _completed(client, org, "Modern 2", "modern", ("Tron", TRON), ("Burn", BURN))
    _completed(client, org, "Legacy", "Legacy", ("Delver", DELVER), ("Burn", BURN_LEGACY))

    meta = client.get("/api/decklists/meta", params={"days": 0}).json()
    assert meta["formats"] == [{"format": "Modern", "lists": 4}, {"format": "Legacy", "lists": 2}]
    legacy = client.get("/api/decklists/meta", params={"format": "Legacy", "days": 0}).json()
    assert legacy["formats"] == [{"format": "Legacy", "lists": 2}]


def test_mosaic_signature_card_and_top8_per_tournament(client, monkeypatch):
    """Il mosaico del Metagame: per ogni archetipo la carta che lo distingue e i
    suoi Top 8 negli ultimi tornei, dal più vecchio."""
    prowess = "4 Lightning Bolt\n4 Monastery Swiftspear\n52 Mountain"
    org = _organizer(client)
    _completed(client, org, "Modern 1", "Modern", ("Burn", BURN), ("Tron", TRON), days_ago=20)
    _completed(client, org, "Modern 2", "Modern", ("Prowess", prowess), ("Burn", BURN), days_ago=10)

    meta = client.get("/api/decklists/meta", params={"format": "Modern", "days": 0}).json()
    assert [s["name"] for s in meta["stages"]] == ["Modern 1", "Modern 2"]
    by_name = {a["archetype"]: a for a in meta["archetypes"]}
    # Lightning Bolt sta in Burn ma anche in Prowess: la firma di Burn è Lava Spike.
    assert {name: a["signature"] for name, a in by_name.items()} == {
        "Burn": "Lava Spike", "Prowess": "Monastery Swiftspear", "Tron": "Karn Liberated"}
    assert {name: a["spark"] for name, a in by_name.items()} == {
        "Burn": [1, 1], "Prowess": [0, 1], "Tron": [1, 0]}

    monkeypatch.setattr(archive, "SPARK_STAGES", 1)            # solo gli ultimi tornei
    meta = client.get("/api/decklists/meta", params={"format": "Modern", "days": 0}).json()
    assert [s["name"] for s in meta["stages"]] == ["Modern 2"]
    assert {a["archetype"]: a["spark"] for a in meta["archetypes"]} == {"Burn": [1], "Prowess": [1], "Tron": [0]}


def test_limited_lists_stay_out_of_search_and_metagame(client):
    # Sealed e Draft: il mazzo nasce al tavolo, le liste quasi mai si caricano.
    org = _organizer(client)
    _completed(client, org, "Modern", "Modern", ("Burn", BURN), ("Tron", TRON))
    _completed(client, org, "Draft del venerdì", "Draft", ("Draft UW", DELVER), ("Draft R", BURN))

    assert {d["tournament_name"] for d in _search(client, days=0)["items"]} == {"Modern"}
    assert _search(client, days=0, format="draft")["total"] == 0
    meta = client.get("/api/decklists/meta", params={"days": 0}).json()
    assert {a["archetype"] for a in meta["archetypes"]} == {"Burn", "Tron"}


def test_matchup_matrix_counts_matches_between_archetypes(client):
    org = _organizer(client)
    _completed(client, org, "Modern 1", "Modern", ("Burn", BURN), ("Tron", TRON))
    _completed(client, org, "Modern 2", "Modern", ("tron", TRON), ("Burn", BURN))
    _completed(client, org, "Modern 3", "Modern", ("Burn", BURN), ("Tron", TRON))
    _completed(client, org, "Modern 4", "Modern", ("Burn", BURN), ("Burn", BURN))       # mirror: non conta
    _completed(client, org, "Modern 5", "Modern", ("Burn", BURN), ("", TRON))           # senza archetipo

    matrix = client.get("/api/decklists/matchups", params={"format": "Modern", "days": 0}).json()
    assert matrix["archetypes"] == ["Burn", "Tron"]
    assert matrix["matches"] == 3
    cells = {(c["archetype"], c["opponent"]): c for c in matrix["cells"]}
    assert set(cells) == {("Burn", "Tron"), ("Tron", "Burn")}
    burn = cells[("Burn", "Tron")]
    assert (burn["wins"], burn["losses"], burn["draws"], burn["win_rate"]) == (2, 1, 0, 66.7)
    assert (cells[("Tron", "Burn")]["wins"], cells[("Tron", "Burn")]["win_rate"]) == (1, 33.3)


def test_archive_links_to_the_profile_of_players_with_an_account(client):
    org = _organizer(client)
    _completed(client, org, "Con account", "Modern", ("Burn", BURN), ("Tron", TRON), emails=True)
    _completed(client, org, "Ospiti", "Modern", ("Burn", BURN), ("Tron", TRON), days_ago=20)

    items = _search(client, days=0)["items"]
    linked = {d["tournament_name"]: d["player_public_id"] for d in items}
    assert linked["Ospiti"] is None                   # un ospite non ha un profilo
    public_id = next(d["player_public_id"] for d in items if d["tournament_name"] == "Con account")
    profile = client.get(f"/api/tournaments/players/{public_id}/public-history")
    assert profile.status_code == 200 and profile.json()["rows"][0]["tournament_name"] == "Con account"


def test_deck_gives_exactly_the_lists_counted_by_its_tile(client):
    """Il mazzo aperto dal mosaico: nome intero, maiuscole a parte."""
    org = _organizer(client)
    _, first = _completed(client, org, "Primo", "Modern", ("Burn", BURN), ("Rakdos Burn", BURN))
    _, second = _completed(client, org, "Secondo", "Modern", ("burn ", BURN), ("", TRON))

    def ids(deck):
        return {item["decklist_id"] for item in _search(client, deck=deck, format="Modern", days=0)["items"]}

    meta = client.get("/api/decklists/meta", params={"format": "Modern", "days": 0}).json()
    tiles = {a["archetype"]: a["lists"] for a in meta["archetypes"]}
    assert tiles == {"Burn": 2, "Rakdos Burn": 1, "Non indicato": 1}
    assert ids("Burn") == {first[0], second[0]}
    assert ids("Rakdos Burn") == {first[1]}
    assert ids("") == {second[1]}              # la tessera "Non indicato"
    assert _search(client, archetype="burn", days=0)["total"] == 3   # il filtro cerca anche un pezzo
