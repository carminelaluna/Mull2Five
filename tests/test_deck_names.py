"""
test_deck_names.py — I nomi dei mazzi fra cui si sceglie caricando una lista.

Un nome proposto non deve dire che cosa si gioca in un torneo non ancora finito,
e l'app di prima, che non manda il nome, non deve cancellare quello che c'è.
"""
from datetime import timedelta

from backend.app.core.clock import local_today

LIST = "4 Lightning Bolt\n56 Mountain"


def _login(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, org, names, *, public=True, close=True, fmt="Modern"):
    """Un torneo con una lista per ogni nome, giocato e concluso se `close`."""
    tid = client.post("/api/tournaments", headers=org, json={
        "name": "Serata", "format": fmt, "starts_on": str(local_today() + timedelta(days=1)), "capacity": 16,
        "entry_fee_cents": 0, "currency": "EUR", "status": "published", "pay_at_event": True,
        "decklist_required": False, "standings_public": public, "decklists_public": public,
    }).json()["id"]
    for i, name in enumerate(names):
        reg = client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={"display_name": f"Giocatore {i}"})
        sent = client.post(f"/api/tournaments/{tid}/registrations/{reg.json()['id']}/decklist", headers=org,
                           json={"raw_text": LIST, "archetype": name})
        assert sent.status_code == 200, sent.text
    if close:
        assert client.post(f"/api/tournaments/{tid}/start", headers=org).status_code == 200
        assert client.post(f"/api/tournaments/{tid}/close", headers=org).status_code == 200
    return tid


def _names(client, fmt="Modern", game="mtg"):
    res = client.get("/api/decks/names", params={"format": fmt, "game": game})
    assert res.status_code == 200, res.text
    return res.json()["names"]


def test_each_format_has_its_names_in_order(client):
    modern = _names(client, "modern")
    assert "Boros Energy" in modern
    assert modern == sorted(modern, key=str.lower)
    assert "Boros Energy" not in _names(client, "Pauper")
    assert _names(client, "Formato di casa") == []
    assert _names(client, "") == []
    assert _names(client, "Standard", game="pokemon") == []   # i nomi di base sono di Magic


def test_names_used_twice_in_public_lists_are_offered_once(client):
    org = _login(client, "names-org@example.com", "organizer")
    _tournament(client, org, ["Pesci", "pesci", "Pesci", "Scritto una volta", "burn", "burn"])
    names = _names(client)
    assert names.count("Pesci") == 1 and "pesci" not in names
    assert "Scritto una volta" not in names
    assert "Burn" in names and "burn" not in names   # resta la grafia di base


def test_names_do_not_reveal_open_or_private_tournaments(client):
    org = _login(client, "names-org@example.com", "organizer")
    _tournament(client, org, ["Segreto in corso"] * 2, close=False)
    _tournament(client, org, ["Segreto privato"] * 2, public=False)
    assert not [n for n in _names(client) if n.startswith("Segreto")]


def test_the_player_reads_the_name_back_and_an_empty_one_keeps_it(client):
    org = _login(client, "names-org@example.com", "organizer")
    player = _login(client, "names-player@example.com")
    tid = _tournament(client, org, [], close=False)
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                       json={"wizards_account": ""}).status_code == 201
    url = f"/api/tournaments/{tid}/decklist"
    sent = client.post(url, headers=player, json={"raw_text": LIST, "archetype": " Burn "})
    assert sent.json()["archetype"] == "Burn"
    # L'app di prima manda la lista incollata senza nome.
    assert client.post(url, headers=player, json={"raw_text": LIST, "archetype": ""}).status_code == 200
    assert client.get(url, headers=player).json()["archetype"] == "Burn"
    # Più lungo della colonna è un errore chiaro, non un 500 su PostgreSQL.
    assert client.post(url, headers=player, json={"raw_text": LIST, "archetype": "x" * 121}).status_code == 422
