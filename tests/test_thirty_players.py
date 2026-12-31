"""
test_thirty_players.py — Trenta persone che fanno la stessa cosa nello stesso istante.

È l'inizio di un torneo in negozio: tutti sul QR, poi tutti sul check-in, poi tutti
a guardare il tavolo e a scrivere il risultato. Qui c'è un server vero, con un solo
indirizzo per tutti (il Wi-Fi) e i limiti di richieste accesi, e le connessioni al
database sono quelle della produzione: 5, più 5 nei momenti di punta.
"""
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.limiter import limiter
from backend.app.db import connect_args, engine, get_db
from backend.app.main import app

PLAYERS = 30
SEATS = 28

pytestmark = pytest.mark.skipif(
    engine.dialect.name != "postgresql",
    reason="Su SQLite scrive uno alla volta: trenta insieme non dicono niente della produzione")


@pytest.fixture
def shop(db_session):
    """L'indirizzo di un server acceso davvero, con le connessioni della produzione."""
    db_session.close()
    production = create_engine(engine.url, connect_args=connect_args, pool_size=5, max_overflow=5, pool_timeout=30)
    session = sessionmaker(bind=production, autocommit=False, autoflush=False)

    def few_connections():
        with session() as db:
            yield db

    app.dependency_overrides[get_db] = few_connections
    listener = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "Il server di prova non è partito"
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}/api"
    finally:
        limiter.enabled = False
        limiter.reset()
        server.should_exit = True
        thread.join(timeout=20)
        app.dependency_overrides.clear()
        production.dispose()


def _account(http, name, role="player"):
    answer = http.post("/auth/register", json={
        "email": f"{name}@example.com", "display_name": name, "password": "supersecret123",
        "role": role, "age_confirmed": True, "terms_accepted": True})
    assert answer.status_code == 201, answer.text
    http.headers["Authorization"] = f"Bearer {answer.json()['access_token']}"


def _together(people, what):
    """Tutti nello stesso istante: si aspettano, poi partono. Le risposte, in ordine."""
    ready = threading.Barrier(len(people))

    def go(person):
        ready.wait(timeout=30)
        return what(person)

    with ThreadPoolExecutor(len(people)) as pool:
        return list(pool.map(go, people))


def _codes(answers):
    return sorted({a.status_code for a in answers})


def test_a_shop_full_of_players_from_the_qr_to_the_second_round(shop):
    phones = [httpx.Client(base_url=shop, timeout=60) for _ in range(PLAYERS)]
    desk = httpx.Client(base_url=shop, timeout=60)
    try:
        _account(desk, "banco", role="organizer")
        assert desk.post("/organizations/mine", json={"name": "Negozio pieno"}).status_code == 201
        created = desk.post("/tournaments", json={
            "name": "Sala piena", "format": "Modern", "starts_on": "2027-06-01", "capacity": SEATS,
            "entry_fee_cents": 0, "currency": "EUR", "status": "published", "pay_at_event": True,
            "decklist_required": False})
        assert created.status_code == 201, created.text
        event = f"/tournaments/{created.json()['id']}"

        # Dal QR: chi non ha un account lo apre, e si iscrive. Il Wi-Fi è uno per tutti.
        limiter.reset()
        limiter.enabled = True
        _together(list(enumerate(phones)), lambda p: _account(p[1], f"tavolo-{p[0]}"))
        joined = _together(phones, lambda http: http.post(f"{event}/registrations", json={}))
        assert _codes(joined) == [201], [a.text for a in joined if a.status_code != 201][:3]
        seated = [phone for phone, a in zip(phones, joined, strict=True) if not a.json()["waitlisted"]]
        assert len(seated) == SEATS   # i posti sono quelli, gli altri aspettano

        assert desk.patch(f"{event}/controls", json={"self_check_in_enabled": True}).status_code == 200
        assert _codes(_together(seated, lambda http: http.patch(f"{event}/self-check-in"))) == [200]
        started = desk.post(f"{event}/start")
        assert started.status_code == 200, started.text

        # Esce il turno: ognuno cerca il suo tavolo, e intanto guarda la classifica.
        rounds = _together(seated, lambda http: http.get(f"{event}/my-pairings"))
        assert _codes(rounds) == [200]
        assert _codes(_together(seated, lambda http: http.get(f"{event}/public-display"))) == [200]
        tables = {}
        for phone, answer in zip(seated, rounds, strict=True):
            [table] = answer.json()[-1]["pairings"]
            tables.setdefault(table["id"], []).append(phone)
        assert len(tables) == SEATS // 2
        assert all(len(pair) == 2 for pair in tables.values())

        # Finisce il tempo: a ogni tavolo uno scrive il risultato, l'altro conferma.
        pairs = list(tables.items())
        reported = _together(pairs, lambda t: t[1][0].patch(
            f"{event}/pairings/{t[0]}/player-result", json={"match_wins_a": 2, "match_wins_b": 0}))
        assert _codes(reported) == [200], [a.text for a in reported if a.status_code != 200][:3]
        confirmed = _together(pairs, lambda t: t[1][1].post(f"{event}/pairings/{t[0]}/player-result/confirm"))
        assert _codes(confirmed) == [200], [a.text for a in confirmed if a.status_code != 200][:3]

        standings = desk.get(f"{event}/standings").json()
        assert sorted(row["points"] for row in standings) == [0] * (SEATS // 2) + [3] * (SEATS // 2)

        # "Genera turno" premuto da tre dello staff insieme: di turni ne nasce uno.
        again = _together([desk] * 3, lambda http: http.post(f"{event}/rounds"))
        assert _codes(again)[0] == 200
        assert set(_codes(again)) <= {200, 409}, [a.text for a in again]
        made = desk.get(f"{event}/rounds").json()
        assert [r["number"] for r in made] == [1, 2]
        assert len(made[-1]["pairings"]) == SEATS // 2
    finally:
        for http in (*phones, desk):
            http.close()


def _one_table(desk, phones):
    """Un torneo avviato con due giocatori: il suo indirizzo e quello del tavolo."""
    _account(desk, "banco", role="organizer")
    created = desk.post("/tournaments", json={
        "name": "Due insieme", "format": "Modern", "starts_on": "2027-06-01", "capacity": 8,
        "entry_fee_cents": 0, "currency": "EUR", "status": "published", "pay_at_event": True,
        "decklist_required": False})
    event = f"/tournaments/{created.json()['id']}"
    for i, phone in enumerate(phones):
        _account(phone, f"rivale-{i}")
        assert phone.post(f"{event}/registrations", json={}).status_code == 201
    assert desk.post(f"{event}/start").status_code == 200
    [table] = phones[0].get(f"{event}/my-pairings").json()[-1]["pairings"]
    return event, f"{event}/pairings/{table['id']}"


def test_two_opponents_writing_the_result_together_leave_one_answer(shop):
    """I due al tavolo scrivono nello stesso istante, e non la stessa cosa: uno
    conferma quello che vede, e in classifica ci va quello."""
    phones = [httpx.Client(base_url=shop, timeout=60) for _ in range(2)]
    desk = httpx.Client(base_url=shop, timeout=60)
    try:
        event, table = _one_table(desk, phones)
        result = f"{table}/player-result"

        said = _together([(phones[0], 2, 0), (phones[1], 0, 2)], lambda p: p[0].patch(
            result, json={"match_wins_a": p[1], "match_wins_b": p[2]}))
        assert 200 in _codes(said)
        assert set(_codes(said)) <= {200, 409}, [a.text for a in said]

        closed = _together(phones, lambda http: http.post(f"{result}/confirm"))
        assert sorted(a.status_code for a in closed) == [200, 409], [a.text for a in closed]
        assert sorted(row["points"] for row in desk.get(f"{event}/standings").json()) == [0, 3]
    finally:
        for http in (*phones, desk):
            http.close()


def test_the_desk_and_a_player_writing_together_do_not_mix_the_score(shop):
    """Il banco scrive 2-0 mentre un giocatore conferma 0-2: ognuno salvava solo il numero
    che aveva cambiato, e il tavolo restava 2-2. Chiunque arrivi primo, vale quello del banco."""
    phones = [httpx.Client(base_url=shop, timeout=60) for _ in range(2)]
    desk = httpx.Client(base_url=shop, timeout=60)
    try:
        event, table = _one_table(desk, phones)
        assert phones[0].patch(f"{table}/player-result", json={
            "match_wins_a": 0, "match_wins_b": 2}).status_code == 200
        confirmed, written = _together([
            lambda: phones[1].post(f"{table}/player-result/confirm"),
            lambda: desk.patch(f"{table}/result", json={"match_wins_a": 2, "match_wins_b": 0}),
        ], lambda act: act())
        assert written.status_code == 200, written.text
        assert confirmed.status_code in {200, 409}, confirmed.text
        [seen] = phones[0].get(f"{event}/my-pairings").json()[-1]["pairings"]
        assert (seen["match_wins_a"], seen["match_wins_b"], seen["result"]) == (2, 0, "A")
    finally:
        for http in (*phones, desk):
            http.close()
