"""
test_entry_options.py — I tipi di biglietto: «Torneo e cena, 30 €».

La quota resta il biglietto di base. Qui si muovono soldi: contano lo sconto (solo
sulla quota), l'ultimo biglietto, e chi ha già scelto, a cui non cambia il prezzo.
"""
import threading
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.pool import StaticPool

from backend.app.db import engine, get_db
from backend.app.main import app
from backend.app.models import Payment, PaymentStatus, Registration
from backend.app.services.payments import amount_due
from tests.test_discount_codes import _codice, _incassato, _torneo, _utente
from tests.test_tables_of_four import _run


@pytest.fixture
def org(client):
    return _utente(client, "biglietti-org@example.com", role="organizer")


def _biglietto(client, org, tid, **extra):
    return client.post(f"/api/tournaments/{tid}/entry-options", headers=org,
                       json={"name": "Torneo e cena", "price_cents": 3000, **extra})


def _iscrivi(client, tid, email, option=None, **extra):
    player = _utente(client, email)
    return player, client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                               json={"entry_option_id": option, **extra})


def _venduti(client, org, tid):
    return {o["name"]: (o["taken"], o["sold_out"], o["closed"])
            for o in client.get(f"/api/tournaments/{tid}/entry-options/sold", headers=org).json()}


@pytest.mark.parametrize("percent, cents, due", [(0, 0, 3000), (20, 0, 2700), (100, 0, 1500), (0, 500, 2500), (0, 9999, 1500)])
def test_the_discount_is_on_the_fee_and_not_on_the_dinner(percent, cents, due):
    registration = SimpleNamespace(
        tournament=SimpleNamespace(entry_fee_cents=1500), entry_option=SimpleNamespace(price_cents=3000),
        discount_code=SimpleNamespace(percent_off=percent, cents_off=cents))
    assert amount_due(registration) == due


def test_who_picks_a_ticket_owes_and_pays_its_price(client, db_session, org):
    tid = _torneo(client, org, quota=1500)
    _codice(client, org, tid)
    made = _biglietto(client, org, tid, places=20)
    assert made.status_code == 201, made.text
    option = made.json()["id"]
    # Il modulo, anche senza accesso: nome, prezzo ed esaurito, non quanti.
    assert client.get(f"/api/tournaments/{tid}/entry-options").json() == [
        {"id": option, "name": "Torneo e cena", "price_cents": 3000, "sold_out": False}]

    _, base = _iscrivi(client, tid, "base@example.com")          # l'app di oggi non manda niente
    assert (base.json()["amount_due_cents"], base.json()["entry_option"]) == (1500, "")
    _, dinner = _iscrivi(client, tid, "cena@example.com", option, discount_code="amici20")
    assert (dinner.json()["amount_due_cents"], dinner.json()["entry_option"]) == (2700, "Torneo e cena")
    for answer in (base, dinner):
        paid = client.post(f"/api/tournaments/{tid}/registrations/{answer.json()['id']}/mark-paid", headers=org)
        assert paid.status_code == 200, paid.text
    assert sorted(_incassato(db_session, tid)) == [1500, 2700]
    assert _venduti(client, org, tid) == {"Torneo e cena": (1, False, False)}
    csv = client.get(f"/api/tournaments/{tid}/export.csv", headers=org).text
    assert "Waitlist,Biglietto" in csv and "no,Torneo e cena" in csv


def test_the_last_ticket_goes_once_and_comes_back_when_dropped(client, org):
    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid, places=1).json()["id"]
    first, taken = _iscrivi(client, tid, "prima@example.com", option)
    assert taken.status_code == 201, taken.text
    second, refused = _iscrivi(client, tid, "seconda@example.com", option)
    assert refused.status_code == 409 and refused.json()["detail"] == "Questo biglietto è esaurito"
    assert client.get(f"/api/tournaments/{tid}/entry-options").json()[0]["sold_out"]
    assert client.post(f"/api/tournaments/{tid}/my-registration/cancel", headers=first).status_code == 200
    again = client.post(f"/api/tournaments/{tid}/registrations", headers=second, json={"entry_option_id": option})
    assert again.status_code == 201, again.text


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Il lock è un FOR UPDATE: SQLite non lo conosce")
def test_two_players_racing_for_the_last_ticket(client, db_session, org, monkeypatch):
    from backend.app.routers import tournament_registrations as router

    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid, places=1).json()["id"]
    racers = [_utente(client, f"gara-{i}@example.com") for i in range(2)]
    meeting, original = threading.Barrier(2, timeout=3), router.check_not_suspended

    def wait_for_the_other(*args, **kwargs):
        try:
            meeting.wait()
        except threading.BrokenBarrierError:
            pass
        return original(*args, **kwargs)

    monkeypatch.setattr(router, "check_not_suspended", wait_for_the_other)
    shared = app.dependency_overrides.pop(get_db)
    codes = []
    try:
        threads = [threading.Thread(target=lambda h=h: codes.append(TestClient(app).post(
            f"/api/tournaments/{tid}/registrations", headers=h, json={"entry_option_id": option}).status_code))
            for h in racers]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        app.dependency_overrides[get_db] = shared
    assert sorted(codes) == [201, 409]


def test_a_taken_ticket_closes_and_an_untouched_one_goes_away(client, org):
    tid = _torneo(client, org, quota=1500)
    taken, untouched = (_biglietto(client, org, tid, name=n).json()["id"] for n in ("Cena", "Tappetino"))
    player, _ = _iscrivi(client, tid, "chiuso@example.com", taken)
    for option in (taken, untouched):
        assert client.delete(f"/api/tournaments/{tid}/entry-options/{option}", headers=org).status_code == 204
    assert client.get(f"/api/tournaments/{tid}/entry-options").json() == []
    assert _venduti(client, org, tid) == {"Cena": (1, False, True)}
    mine = client.get(f"/api/tournaments/{tid}/my-registration", headers=player).json()
    assert (mine["amount_due_cents"], mine["entry_option"]) == (3000, "Cena")
    _, late = _iscrivi(client, tid, "tardi@example.com", taken)
    assert late.status_code == 422


def test_what_a_ticket_cannot_be(client, org):
    tid, free = _torneo(client, org, quota=1500), _torneo(client, org, quota=0)
    assert _biglietto(client, org, tid, price_cents=1499).status_code == 422
    assert _biglietto(client, org, free).status_code == 409
    mine = _biglietto(client, org, tid).json()["id"]
    assert _biglietto(client, org, tid).status_code == 409, "due biglietti con lo stesso nome"
    # La quota non supera un biglietto aperto, e non torna a zero.
    for fee in (3001, 0):
        answer = client.patch(f"/api/tournaments/{tid}", headers=org, json={"entry_fee_cents": fee})
        assert answer.status_code == 409, answer.text
    assert client.patch(f"/api/tournaments/{tid}", headers=org, json={"entry_fee_cents": 2000}).status_code == 200
    # Il biglietto di un altro torneo non vale qui.
    other = _torneo(client, org, quota=1500)
    _, wrong = _iscrivi(client, other, "altrove@example.com", mine)
    assert wrong.status_code == 422


def test_the_ticket_changes_only_before_paying(client, db_session, org):
    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid, places=1).json()["id"]
    _, base = _iscrivi(client, tid, "cambia@example.com")
    url = f"/api/tournaments/{tid}/registrations/{base.json()['id']}/entry-option"
    assert client.put(url, headers=org, json={"entry_option_id": option}).json()["amount_due_cents"] == 3000
    assert client.put(url, headers=org, json={"entry_option_id": option}).status_code == 200, "il suo posto è già suo"
    assert client.put(url, headers=org, json={"entry_option_id": None}).json()["amount_due_cents"] == 1500
    client.put(url, headers=org, json={"entry_option_id": option})
    client.post(f"/api/tournaments/{tid}/registrations/{base.json()['id']}/mark-paid", headers=org)
    assert client.put(url, headers=org, json={"entry_option_id": None}).status_code == 409
    assert _incassato(db_session, tid) == [3000]


def test_changing_the_ticket_throws_away_the_open_payment_page(client, db_session, org, monkeypatch):
    """La pagina di Stripe aperta prima ha la cifra di prima: si chiude, o non si cambia niente."""
    from backend.app.routers import entry_options as router

    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid).json()["id"]
    _, base = _iscrivi(client, tid, "pagina@example.com")
    reg_id = base.json()["id"]
    db_session.add(Payment(registration_id=reg_id, provider="stripe", status=PaymentStatus.PENDING, amount_cents=1500,
                           provider_checkout_id="cs_vecchia"))
    db_session.commit()
    url = f"/api/tournaments/{tid}/registrations/{reg_id}/entry-option"
    monkeypatch.setattr(router, "close_open_page", lambda payment, db: False)
    assert client.put(url, headers=org, json={"entry_option_id": option}).status_code == 409
    monkeypatch.setattr(router, "close_open_page", lambda payment, db: True)
    assert client.put(url, headers=org, json={"entry_option_id": option}).json()["amount_due_cents"] == 3000
    db_session.expire_all()
    assert not db_session.scalar(select(func.count(Payment.id)).where(Payment.registration_id == reg_id))


def test_the_desk_sells_it_and_a_copy_keeps_the_open_ones(client, db_session, org):
    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid, places=2).json()["id"]
    sold = client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                       json={"display_name": "Al banco", "mark_paid": True, "entry_option_id": option})
    assert sold.status_code == 201 and sold.json()["entry_option"] == "Torneo e cena", sold.text
    assert _incassato(db_session, tid) == [3000]
    closed = _biglietto(client, org, tid, name="Chiuso").json()["id"]
    client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                json={"display_name": "Un altro", "mark_paid": False, "entry_option_id": closed})
    client.delete(f"/api/tournaments/{tid}/entry-options/{closed}", headers=org)
    copy = client.post(f"/api/tournaments/{tid}/duplicate", headers=org, json={"starts_on": "2030-01-01"})
    assert copy.status_code == 201, copy.text
    assert _venduti(client, org, copy.json()["id"]) == {"Torneo e cena": (0, False, False)}


def test_the_ticket_is_in_the_exported_data(client, org):
    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid).json()["id"]
    player, _ = _iscrivi(client, tid, "dati@example.com", option)
    assert client.get("/api/auth/me/export", headers=player).json()["registrations"][0]["ticket"] == "Torneo e cena"


def test_someone_else_cannot_touch_the_tickets(client, db_session, org):
    tid = _torneo(client, org, quota=1500)
    option = _biglietto(client, org, tid).json()["id"]
    _, base = _iscrivi(client, tid, "vittima@example.com")
    rival = _utente(client, "biglietti-rivale@example.com", role="organizer")
    assert _biglietto(client, rival, tid).status_code in (403, 404)
    assert client.get(f"/api/tournaments/{tid}/entry-options/sold", headers=rival).status_code in (403, 404)
    assert client.delete(f"/api/tournaments/{tid}/entry-options/{option}", headers=rival).status_code in (403, 404)
    assert client.put(f"/api/tournaments/{tid}/registrations/{base.json()['id']}/entry-option", headers=rival,
                      json={"entry_option_id": option}).status_code in (403, 404)
    assert db_session.scalar(select(Registration.entry_option_id).where(Registration.id == base.json()["id"])) is None


def test_the_migration_leaves_the_registrations_alone():
    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        for sql in ("CREATE TABLE tournaments (id INTEGER PRIMARY KEY)", "INSERT INTO tournaments VALUES (1)",
                    "CREATE TABLE registrations (id INTEGER PRIMARY KEY, name TEXT)",
                    "INSERT INTO registrations VALUES (1, 'Ada'), (2, 'Bruno')"):
            connection.execute(sa.text(sql))
        for _ in range(2):   # anche se riparte da capo
            _run(connection, "upgrade", "0032_entry_options")
        connection.execute(sa.text("INSERT INTO registrations (id, name) VALUES (3, 'Carla')"))   # dal sito vecchio
        assert connection.execute(sa.text("SELECT entry_option_id FROM registrations")).scalars().all() == [None] * 3
        _run(connection, "downgrade", "0032_entry_options")
        assert connection.execute(sa.text("SELECT * FROM registrations")).all() == [(1, "Ada"), (2, "Bruno"), (3, "Carla")]
