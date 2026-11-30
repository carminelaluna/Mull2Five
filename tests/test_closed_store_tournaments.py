"""
test_closed_store_tournaments.py — Il calendario di un negozio che chiude.

Quando l'ultimo organizzatore elimina l'account il negozio si chiude
(test_store_closure.py), ma i suoi tornei in calendario restavano pubblici,
iscrivibili e pagabili, senza più nessuno a gestirli. Ora si annullano come
con "Elimina" del back-office: quote restituite o da decidere, e un avviso a
ogni iscritto. Lo stesso fa il giro dei dieci minuti per i negozi chiusi
dalla migrazione 0017.
"""
from datetime import date, timedelta

import anyio
from sqlalchemy import select

from backend.app.models import (
    Notification,
    Organization,
    Payment,
    PaymentStatus,
    Tournament,
    TournamentStatus,
    User,
    now_utc,
)
from backend.app.routers.tournaments import cancel_closed_store_tournaments


def _user(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0],
        "password": "supersecret123", "role": role,
    })
    login = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _tournament(client, headers, name="Serata del negozio", **extra):
    created = client.post("/api/tournaments", headers=headers, json={
        "name": name, "format": "Modern",
        "starts_on": str(date.today() + timedelta(days=5)), "start_time": "20:00",
        "capacity": 16, "entry_fee_cents": 1500, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": False, **extra,
    })
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _paid_walk_in(client, headers, tid, email):
    walk_in = client.post(f"/api/tournaments/{tid}/walk-in", headers=headers, json={
        "email": email, "display_name": "Ha pagato", "mark_paid": True,
    })
    assert walk_in.status_code == 201, walk_in.text
    return walk_in.json()["id"]


def test_deleting_the_last_organizer_cancels_the_calendar_and_tells_the_players(client, db_session):
    organizer = _user(client, "calendar-owner@example.com", role="organizer")
    tid = _tournament(client, organizer)
    registration_id = _paid_walk_in(client, organizer, tid, "calendar-paid@example.com")
    free_player = _user(client, "calendar-free@example.com")
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=free_player,
                       json={"payment_method": "at_event"}).status_code == 201
    # Un torneo già giocato resta com'è: è storico.
    past_id = _tournament(client, organizer, name="Serata già giocata")
    db_session.get(Tournament, past_id).status = TournamentStatus.COMPLETED
    db_session.commit()

    assert client.delete("/api/auth/me", headers=organizer).status_code == 200

    db_session.expire_all()
    assert db_session.get(Tournament, tid).status == TournamentStatus.CANCELLED
    assert db_session.get(Tournament, past_id).status == TournamentStatus.COMPLETED
    # Pagata al banco: non si restituisce da sola, resta da decidere (all'admin).
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == registration_id))
    assert (payment.status, payment.refund_reason) == (PaymentStatus.REFUND_REQUESTED,
                                                       "Torneo annullato dal negozio")
    # Fuori dal calendario, e nessuno si iscrive più.
    assert tid not in [t["id"] for t in client.get("/api/tournaments").json()]
    late = _user(client, "calendar-late@example.com")
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=late, json={}).status_code == 404
    # Gli iscritti lo sanno dalla campanella (e dall'email).
    told = set(db_session.scalars(
        select(User.email).join(Notification, Notification.user_id == User.id)
        .where(Notification.kind == "cancelled")
    ))
    assert told == {"calendar-paid@example.com", "calendar-free@example.com"}


def test_a_store_that_keeps_its_staff_keeps_its_calendar(client, db_session):
    owner = _user(client, "calendar-owner2@example.com", role="organizer")
    tid = _tournament(client, owner)
    slug = db_session.scalar(
        select(Organization.slug).join(Tournament, Tournament.organization_id == Organization.id)
        .where(Tournament.id == tid)
    )
    _user(client, "calendar-staff@example.com")
    assert client.post(f"/api/organizations/{slug}/members", headers=owner, json={
        "email": "calendar-staff@example.com", "role": "organizer"}).status_code == 201

    assert client.delete("/api/auth/me", headers=owner).status_code == 200

    db_session.expire_all()
    assert db_session.get(Tournament, tid).status == TournamentStatus.PUBLISHED


def test_the_sweep_cancels_what_a_closed_store_left_in_the_calendar(client, db_session):
    organizer = _user(client, "calendar-legacy@example.com", role="organizer")
    upcoming = _tournament(client, organizer, name="In calendario")
    running = _tournament(client, organizer, name="In corso")
    db_session.get(Tournament, running).status = TournamentStatus.RUNNING
    # Chiuso dalla migrazione 0017, senza passare dall'eliminazione dell'account.
    store = db_session.get(Organization, db_session.get(Tournament, upcoming).organization_id)
    store.closed_at = now_utc()
    db_session.commit()

    assert anyio.run(cancel_closed_store_tournaments, db_session) == 1
    db_session.expire_all()
    assert db_session.get(Tournament, upcoming).status == TournamentStatus.CANCELLED
    # Un torneo già iniziato non lo annulla nessun giro: si chiude dal tavolo.
    assert db_session.get(Tournament, running).status == TournamentStatus.RUNNING
    # Il giro dopo non trova più niente.
    assert anyio.run(cancel_closed_store_tournaments, db_session) == 0


def test_a_cancelled_tournament_takes_no_payment(client, db_session):
    organizer = _user(client, "calendar-pay-org@example.com", role="organizer")
    tid = _tournament(client, organizer, pay_stripe=True)
    player = _user(client, "calendar-pay@example.com")
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=player,
                       json={"payment_method": "at_event"}).status_code == 201
    db_session.get(Tournament, tid).status = TournamentStatus.CANCELLED
    db_session.commit()

    paying = client.post(f"/api/tournaments/{tid}/checkout", headers=player, json={"provider": "stripe"})
    assert paying.status_code == 409
    assert paying.json()["detail"] == "Il torneo è stato annullato: non c'è niente da pagare"
