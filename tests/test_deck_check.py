"""
test_deck_check.py — Tante liste insieme non fermano il sito.

Le ricerche a Scryfall vanno in fila, due al secondo: prima ogni lista aspettava il
suo turno tenendo occupata una connessione al database, e con sedici liste insieme
le pagine si fermavano per tutti. Scryfall è quello finto di test_card_names.py.
"""
import threading

import pytest

from backend.app.models import Decklist, SavedDeck
from backend.app.services import card_names, deck_check
from tests.test_card_names import (  # noqa: F401 — sono fixture
    ENGLISH,
    ITALIAN,
    _fresh_caches,
    _user,
    scryfall,
    tournament,
)


@pytest.fixture
def left_for_later(monkeypatch):
    """Le liste da finire dopo la risposta: qui le finisce il test, quando vuole."""
    waiting = []
    for module in ("decks", "tournament_registrations"):
        monkeypatch.setattr(f"backend.app.routers.{module}.finish_later", lambda *job: waiting.append(job))
    return waiting


@pytest.fixture
def all_busy():
    """Altre liste occupano tutti i posti per chiedere a Scryfall."""
    for _ in range(deck_check.AT_ONCE):
        deck_check._asking.acquire()
    freed = threading.Event()

    def free():
        if not freed.is_set():
            freed.set()
            for _ in range(deck_check.AT_ONCE):
                deck_check._asking.release()
    yield free
    free()


def _send(client, tid, headers, text=ITALIAN):
    return client.post(f"/api/tournaments/{tid}/decklist", headers=headers, json={"raw_text": text, "archetype": "Burn"})


def _player(client, tid, email="liste@example.com"):
    player = _user(client, email)
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={}).status_code == 201
    return player


@pytest.fixture
def connection_held(scryfall, db_session, monkeypatch):  # noqa: F811
    """A ogni domanda a Scryfall, se la richiesta tiene ancora una connessione."""
    held = []
    for verb in ("get", "post"):
        answer = getattr(scryfall, verb)

        def ask(*args, _answer=answer, **kwargs):
            held.append(db_session.in_transaction())
            return _answer(*args, **kwargs)
        monkeypatch.setattr(f"httpx.{verb}", ask)
    return held


def test_nobody_holds_the_database_while_asking_scryfall(client, connection_held, tournament):  # noqa: F811
    tid, organizer = tournament
    player = _player(client, tid)
    assert _send(client, tid, player).status_code == 200
    reg = client.get(f"/api/tournaments/{tid}/registrations", headers=organizer).json()[0]["id"]
    assert client.post(f"/api/tournaments/{tid}/registrations/{reg}/decklist", headers=organizer,
                       json={"raw_text": "4 Palla di Fuoco\n56 Isola"}).status_code == 200
    body = {"name": "Burn", "format": "Modern", "raw_text": "4 Blitzschlag\n56 Foresta"}
    saved = client.post("/api/decks", headers=player, json=body)
    assert saved.status_code == 201
    assert client.put(f"/api/decks/{saved.json()['id']}", headers=player,
                      json={**body, "raw_text": "4 Città d'Ottone"}).status_code == 200
    assert client.post("/api/decks/validate", headers=player, json={
        "raw_text": "4 Carta Incantata", "format": "Modern", "legality": True}).status_code == 200
    assert len(connection_held) >= 10 and not any(connection_held)


def test_a_list_sent_when_everyone_does_is_saved_now_and_finished_later(
    client, db_session, scryfall, tournament, left_for_later, all_busy,  # noqa: F811
):
    tid, _ = tournament
    player = _player(client, tid)
    sent = _send(client, tid, player)
    # Salvata com'è scritta, senza dire che "Montagna" non esiste o che sono troppe.
    assert (sent.status_code, sent.json()["raw_text"], sent.json()["status"]) == (200, ITALIAN, "valid")
    assert not scryfall.collection and not scryfall.searches

    all_busy()
    [(finish, decklist_id, text)] = left_for_later
    finish(decklist_id, text)
    db_session.expire_all()
    decklist = db_session.get(Decklist, decklist_id)
    assert (decklist.raw_text, decklist.status, decklist.validation_errors) == (ENGLISH, "valid", "")
    assert client.get(f"/api/tournaments/{tid}/decklist", headers=player).json()["raw_text"] == ENGLISH


def test_finishing_also_checks_what_can_be_played(
    client, db_session, scryfall, tournament, left_for_later, all_busy,  # noqa: F811
):
    tid, _ = tournament
    player = _player(client, tid)
    assert _send(client, tid, player, "8 Xyzzy Plugh Qwerty").json()["validation_errors"] == (
        "Il main deck deve contenere almeno 60 carte.")      # questo si sa subito
    all_busy()
    [(finish, decklist_id, text)] = left_for_later
    finish(decklist_id, text)
    db_session.expire_all()
    assert "Carta non trovata: Xyzzy Plugh Qwerty" in db_session.get(Decklist, decklist_id).validation_errors


def test_a_list_changed_in_the_meantime_is_not_touched(
    client, db_session, scryfall, tournament, left_for_later, monkeypatch,  # noqa: F811
):
    tid, _ = tournament
    player = _player(client, tid)
    monkeypatch.setattr(card_names, "TIME_LIMIT", -1)      # la fila è lunga: niente ricerche
    _send(client, tid, player)
    monkeypatch.undo()
    db_session.query(Decklist).update({"raw_text": "60 Mountain"})
    db_session.commit()
    [(finish, decklist_id, text)] = left_for_later
    monkeypatch.setattr("httpx.post", scryfall.post)
    monkeypatch.setattr("httpx.get", scryfall.get)
    finish(decklist_id, text)
    db_session.expire_all()
    assert db_session.get(Decklist, decklist_id).raw_text == "60 Mountain"
    finish(decklist_id + 100, text)                          # e una lista tolta non è un errore


def test_a_saved_list_is_finished_later_too(client, db_session, scryfall, left_for_later, all_busy):  # noqa: F811
    player = _user(client, "salvata@example.com")
    saved = client.post("/api/decks", headers=player, json={"name": "Burn", "format": "Modern", "raw_text": ITALIAN})
    assert (saved.status_code, saved.json()["raw_text"]) == (201, ITALIAN)
    check = client.post("/api/decks/validate", headers=player, json={
        "raw_text": ITALIAN, "format": "Modern", "legality": True}).json()
    assert check["errors"] == ["Validazione Scryfall non disponibile: riprova più tardi."]
    all_busy()
    [(finish, deck_id, text)] = left_for_later
    finish(deck_id, text)
    db_session.expire_all()
    assert db_session.get(SavedDeck, deck_id).raw_text == ENGLISH


def test_the_lists_left_behind_are_finished_one_at_a_time():
    running, most, done = 0, 0, threading.Semaphore(0)

    def finish(row_id, text):
        nonlocal running, most
        running += 1
        most = max(most, running)
        threading.Event().wait(0.01)
        running -= 1
        done.release()
        if row_id == 1:
            raise RuntimeError("una che si rompe non ferma le altre")

    for row_id in range(5):
        deck_check.finish_later(finish, row_id, "")
    assert all(done.acquire(timeout=5) for _ in range(5))
    assert most == 1


def test_a_registration_removed_while_checking_is_a_404(client, db_session, scryfall, tournament, monkeypatch):  # noqa: F811
    tid, _ = tournament
    player = _player(client, tid)
    search = scryfall.get

    def removed(*args, **kwargs):
        from backend.app.models import Registration
        db_session.query(Registration).filter_by(tournament_id=tid).delete()
        db_session.commit()
        return search(*args, **kwargs)

    monkeypatch.setattr("httpx.get", removed)
    assert _send(client, tid, player).status_code == 404
