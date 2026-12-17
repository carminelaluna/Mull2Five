"""
test_card_names.py — I nomi delle carte riportati all'inglese quando si carica una lista.

Scryfall è finto: conosce solo le carte qui sotto, e risponde come quello vero
alle tre domande che gli fa services/card_names.py (le carte per nome inglese, la
ricerca sui nomi stampati, l'elenco di tutti i nomi). Come quello vero, per nome
inglese trova "Fire" ma non "Fire // Ice".
"""
import re
from datetime import timedelta

import httpx
import pytest

from backend.app.core.clock import local_today
from backend.app.models import DecklistRevision
from backend.app.services import card_names, decklists
from backend.app.services.card_names import english_deck
from backend.app.services.decklists import card_key, parse_decklist


def _card(name, layout="normal", **printed):
    """Una carta e i suoi nomi stampati: `it="Fulmine"`, o una coppia per le due facce."""
    return {"name": name, "layout": layout, "type_line": "Instant", "legalities": {"modern": "legal"},
            "printed": printed}


CARDS = [
    _card("Lightning Bolt", it="Fulmine", de="Blitzschlag"),
    _card("Counterspell", it="Contromagia"),
    _card("Mountain", it="Montagna"),
    _card("Forest", it="Foresta"),
    _card("Island", it="Isola"),
    _card("Isolate", it="Isolare"),
    _card("City of Brass", it="Città d'Ottone"),
    _card("Fireball", it="Palla di Fuoco"),
    _card("Snowball", it="Palla di Neve"),
    _card("The Iron Throne", it="Il Trono di Ferro"),
    _card("Blood-Soaked Champion", it="Campione Grondante Sangue"),
    _card("Magicked Card", it="Carta Incantata"),
    _card("Grim Tutor", it="Maestro Cupo"),
    _card("Dark Master", it="Maestro Cupo"),              # lo stesso nome stampato su due carte
    _card("Thunderbolt", es="Rayo"),
    _card("Ray of Light", it="Rayo"),                     # e qui in due lingue diverse
    _card("Goblin Guide"),
    _card("Goblin Guile"),
    _card("Delver of Secrets // Insectile Aberration", "transform",
          it=("Scopritore di Segreti", "Insetto Aberrante")),
    _card("Wear // Tear", "split", it=("Logorare", "Lacerare")),
    _card("Fire // Ice", "split"),
]


class _Response:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("GET", decklists.SCRYFALL)
            raise httpx.HTTPStatusError("errore", request=request, response=httpx.Response(self.status_code))


def _print(card, lang):
    printed = card["printed"][lang]
    body = {key: value for key, value in card.items() if key != "printed"} | {"lang": lang}
    if isinstance(printed, tuple):
        body["card_faces"] = [{"name": name, "printed_name": local}
                              for name, local in zip(card["name"].split(" // "), printed, strict=True)]
    else:
        body["printed_name"] = printed
    return body


class FakeScryfall:
    def __init__(self):
        self.collection, self.searches, self.catalogs = [], [], 0
        self.down_from = None          # da quale ricerca in poi non risponde più

    def post(self, url, json, headers, timeout):
        assert url.endswith("/cards/collection")
        asked = [item["name"] for item in json["identifiers"]]
        self.collection.append(asked)
        known = {card_key(half): card for card in CARDS for half in card["name"].split(" // ")}
        return _Response({"data": [known[card_key(name)] for name in asked
                                   if " // " not in name and card_key(name) in known]})

    def get(self, url, params, headers, timeout):
        if url.endswith("/catalog/card-names"):
            self.catalogs += 1
            return _Response({"data": [card["name"] for card in CARDS]})
        assert url.endswith("/cards/search")
        query = params["q"]
        assert len(query) <= 1000, "Scryfall tronca le ricerche più lunghe"
        self.searches.append(query)
        if self.down_from is not None and len(self.searches) >= self.down_from:
            raise httpx.ReadTimeout("giù")
        lang, terms = re.fullmatch(r"lang:(\w+) \((.+)\)", query).groups()
        exact = {card_key(name) for name in re.findall(r'!"([^"]*)"', terms)}
        loose = [] if exact else [group.split() for group in re.findall(r"\(([^()]+)\)", terms)]
        found = []
        for card in CARDS:
            for language, printed in card["printed"].items():
                names = printed if isinstance(printed, tuple) else (printed,)
                text = decklists.plain_letters(" ".join(names))
                if lang in ("any", language) and (
                        exact & {card_key(name) for name in names}
                        or any(all(word in text for word in group) for group in loose)):
                    found.append(_print(card, language))
                    break                # unique=cards: una stampa sola per carta
        return _Response({"data": found}) if found else _Response({}, status=404)


@pytest.fixture(autouse=True)
def _fresh_caches():
    for cache in (decklists._cards_cache, card_names._names_cache, card_names._catalog_cache):
        cache.clear()


@pytest.fixture
def scryfall(monkeypatch):
    fake = FakeScryfall()
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(card_names, "SEARCH_PAUSE", 0)
    return fake


def _english(text):
    return english_deck(text)[0]


# ── Il testo della lista ───────────────────────────────────────


def test_an_italian_list_becomes_english_and_nothing_else_changes(scryfall):
    text, renamed, _ = english_deck(
        "Deck\n4x fulmine \n2 Città d’Ottone\n  3 CONTROMAGIA (ICE) 64 *F*\n\n\n"
        "Sideboard\n2x Fulmine\nSB: 1 citta d ottone\n")
    assert text == (
        "Deck\n4x Lightning Bolt \n2 City of Brass\n  3 Counterspell (ICE) 64 *F*\n\n\n"
        "Sideboard\n2x Lightning Bolt\nSB: 1 City of Brass\n")
    assert ("Fulmine", "Lightning Bolt") in renamed
    assert [(entry.section, entry.quantity) for entry in parse_decklist(text)] == [
        ("main", 4), ("main", 2), ("main", 3), ("side", 2), ("side", 1)]


def test_an_english_list_stays_as_it_is(scryfall):
    deck = "4 Lightning Bolt\r\n56 Mountain\r\n\r\nSideboard\r\n2 Counterspell (ICE) 64"
    assert english_deck(deck) == (deck, [], True)
    assert not scryfall.searches and not scryfall.catalogs        # niente richieste in più


def test_capitals_and_punctuation_are_fixed_without_saying_it(scryfall):
    assert english_deck("4 lightning bolt\n1 blood soaked champion") == (
        "4 Lightning Bolt\n1 Blood-Soaked Champion", [], True)


def test_other_languages_are_read_too(scryfall):
    assert _english("4 Blitzschlag") == "4 Lightning Bolt"


def test_basic_lands_in_the_plural(scryfall):
    assert _english("2 foreste\n3 Montagne\n4 Isola") == "2 Forest\n3 Mountain\n4 Island"


def test_double_faced_cards(scryfall):
    """La faccia davanti, com'è scritta nelle liste; intere solo le split."""
    assert _english("4 Scopritore di Segreti") == "4 Delver of Secrets"
    assert _english("1 Logorare // Lacerare") == "1 Wear // Tear"
    assert _english("1 Logorare") == "1 Wear // Tear"


def test_full_english_names_of_double_faced_cards_are_known(scryfall):
    deck = "1 Fire // Ice\n4 Delver of Secrets // Insectile Aberration"
    assert english_deck(deck) == (deck, [], True)
    assert scryfall.collection == [["Fire", "Delver of Secrets"]]
    assert decklists.scryfall_cards(["Fire // Ice"])["fire // ice"]["name"] == "Fire // Ice"


def test_unknown_names_are_left_alone(scryfall):
    deck = "4 Carta Inventata\n1 Xyzzy"          # "Carta Incantata" esiste, ma cambia due lettere
    assert english_deck(deck) == (deck, [], True)


@pytest.mark.parametrize("typed", ["2 Maestro Cupo", "2 Goblin Guie"])
def test_two_possible_cards_is_a_doubt(scryfall, typed):
    assert _english(typed) == typed


def test_the_same_name_in_two_languages_is_read_in_italian(scryfall):
    assert _english("2 Rayo") == "2 Ray of Light"


# ── Errori di battitura ────────────────────────────────────────


@pytest.mark.parametrize(("typed", "card"), [
    ("Lightnig Bolt", "Lightning Bolt"),             # una lettera in meno
    ("Countrespell", "Counterspell"),                # due lettere scambiate
    ("Throne Iron", "The Iron Throne"),              # le parole in un altro ordine
    ("blood soacked chanpion", "Blood-Soaked Champion"),
    ("Insectile Aberation", "Insectile Aberration"),
    ("Pala di Fuoco", "Fireball"),                   # e in italiano
    ("Trono di Fero", "The Iron Throne"),
])
def test_typos(scryfall, typed, card):
    assert english_deck(f"4 {typed}") == (f"4 {card}", [(typed, card)], True)


def test_an_italian_name_wins_over_a_similar_english_one(scryfall):
    """"Isola" somiglia a "Isolate": il nome stampato si guarda prima."""
    assert _english("4 Isola") == "4 Island"
    assert not scryfall.catalogs


def test_several_italian_typos_are_one_search(scryfall):
    assert _english("1 Pala di Fuoco\n1 Trono di Fero") == "1 Fireball\n1 The Iron Throne"
    assert len(scryfall.searches) == 2          # i nomi esatti, poi i due refusi insieme


# ── Quando Scryfall non risponde ───────────────────────────────


def test_scryfall_down_leaves_the_list_as_written():
    deck = "4 Fulmine\n56 Montagna"             # scryfall_spento, in conftest.py
    assert english_deck(deck) == (deck, [], True)


def test_scryfall_down_halfway_keeps_what_was_found(scryfall):
    scryfall.down_from = 2
    assert _english("4 Fulmine\n1 Pala di Fuoco") == "4 Lightning Bolt\n1 Pala di Fuoco"
    scryfall.down_from = None                   # la volta dopo si riprova
    assert _english("4 Fulmine\n1 Pala di Fuoco") == "4 Lightning Bolt\n1 Fireball"


def test_an_answer_that_is_not_json_is_like_no_answer(scryfall, monkeypatch):
    class Html(_Response):
        def json(self):
            raise ValueError("<html>")

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: Html({}))
    assert _english("4 Fulmine") == "4 Fulmine"


def test_the_time_to_search_is_limited(scryfall, monkeypatch):
    monkeypatch.setattr(card_names, "TIME_LIMIT", -1)
    assert english_deck("4 Fulmine") == ("4 Fulmine", [], False)       # si finisce dopo
    assert not scryfall.searches


def test_long_lists_are_searched_in_parts(scryfall):
    """Un Commander di cento nomi non sta in una ricerca sola: il finto Scryfall
    rifiuta quelle troppo lunghe."""
    names = [f"Carta Che Non Esiste Numero {'x' * (i + 4)}" for i in range(60)]
    deck = "\n".join(f"1 {name}" for name in names) + "\n1 Fulmine"
    assert _english(deck).endswith("\n1 Lightning Bolt")


def test_too_many_names_are_not_a_list(scryfall):
    deck = "\n".join(f"1 Nome {i}" for i in range(card_names.MAX_NAMES + 1))
    assert english_deck(deck) == (deck, [], True)
    assert not scryfall.collection


# ── Da dove entra una lista ────────────────────────────────────


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role})
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


ITALIAN = "4 Fulmine\n56 Montagna\n\nSideboard\n2 Contromagia"
ENGLISH = "4 Lightning Bolt\n56 Mountain\n\nSideboard\n2 Counterspell"


@pytest.fixture
def tournament(client):
    organizer = _user(client, "names-org@example.com", role="organizer")
    created = client.post("/api/tournaments", headers=organizer, json={
        "name": "Modern", "format": "Modern", "starts_on": str(local_today() + timedelta(days=5)),
        "capacity": 8, "entry_fee_cents": 0, "currency": "EUR", "status": "published",
        "decklist_required": True, "pay_at_event": True, "legal_validation_enabled": True,
    })
    assert created.status_code == 201, created.text
    return created.json()["id"], organizer


def test_the_player_sends_an_italian_list(client, db_session, scryfall, tournament):
    tid, _ = tournament
    player = _user(client, "names-player@example.com")
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={}).status_code == 201
    sent = client.post(f"/api/tournaments/{tid}/decklist", headers=player,
                       json={"raw_text": ITALIAN, "archetype": "Burn"})
    assert sent.status_code == 200, sent.text
    assert {"typed": "Fulmine", "name": "Lightning Bolt"} in sent.json()["renamed"]
    # La legalità si controlla sui nomi inglesi: prima diceva "Carta non trovata: Fulmine".
    assert (sent.json()["status"], sent.json()["validation_errors"]) == ("valid", "")
    again = client.get(f"/api/tournaments/{tid}/decklist", headers=player).json()
    assert (again["raw_text"], again["main_count"], again["side_count"]) == (ENGLISH, 60, 2)
    # Nello storico resta quello che ha scritto.
    assert [revision.raw_text for revision in db_session.query(DecklistRevision)] == [ITALIAN]


def test_the_staff_uploads_an_italian_list(client, scryfall, tournament):
    tid, organizer = tournament
    walk_in = client.post(f"/api/tournaments/{tid}/walk-in", headers=organizer,
                          json={"display_name": "Ospite", "wizards_account": ""})
    assert walk_in.status_code == 201, walk_in.text
    sent = client.post(f"/api/tournaments/{tid}/registrations/{walk_in.json()['id']}/decklist", headers=organizer,
                       json={"raw_text": ITALIAN, "archetype": "Burn"})
    assert (sent.status_code, sent.json()["raw_text"]) == (200, ENGLISH)


def test_saved_lists_are_english_too(client, scryfall):
    player = _user(client, "names-saved@example.com")
    body = {"name": "Burn", "format": "Modern", "raw_text": ITALIAN}
    saved = client.post("/api/decks", headers=player, json=body).json()
    assert saved["raw_text"] == ENGLISH and len(saved["renamed"]) == 3
    updated = client.put(f"/api/decks/{saved['id']}", headers=player, json={**body, "raw_text": "60 Montagna"}).json()
    assert updated["raw_text"] == "60 Mountain"
    listed = client.get("/api/decks", headers=player).json()
    assert [(deck["raw_text"], deck["renamed"]) for deck in listed] == [("60 Mountain", [])]
    check = client.post("/api/decks/validate", headers=player,
                        json={"raw_text": ITALIAN, "format": "Modern", "legality": True}).json()
    assert check["errors"] == []


def test_the_upload_succeeds_without_scryfall(client, tournament):
    tid, _ = tournament
    player = _user(client, "names-offline@example.com")
    client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={})
    sent = client.post(f"/api/tournaments/{tid}/decklist", headers=player,
                       json={"raw_text": ITALIAN, "archetype": "Burn"})
    assert sent.status_code == 200, sent.text
    assert (sent.json()["raw_text"], sent.json()["renamed"]) == (ITALIAN, [])


def test_other_games_are_left_alone(scryfall):
    assert english_deck("4 Fulmine", "pokemon") == ("4 Fulmine", [], True)
    assert not scryfall.collection
