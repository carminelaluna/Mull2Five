"""
test_stale_tournaments.py — I tornei pubblicati che nessuno ha mai avviato.

Un torneo pubblicato e mai partito restava "in calendario" per sempre: la
ricerca non lo trovava né in programma né fra i conclusi, e il negozio lo
contava fra i passati. Ora, tre giorni dopo la sua data, il giro dei dieci minuti lo annulla come "Elimina" del back-office:
quote da restituire e un avviso a ogni iscritto. Le bozze e i tornei avviati no,
e nemmeno quelli inseriti a cose fatte: i tre giorni partono da quando nascono.
"""
from datetime import UTC, date, datetime, timedelta

import anyio
from sqlalchemy import select

from backend.app.models import (
    Notification,
    Payment,
    PaymentStatus,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.routers.tournaments import STALE_AFTER_DAYS, cancel_stale_tournaments


def _organizer(client):
    client.post("/api/auth/register", json={
        "email": "stale-org@example.com", "display_name": "Negozio",
        "password": "supersecret123", "role": "organizer",
    })
    login = client.post("/api/auth/login", json={"email": "stale-org@example.com", "password": "supersecret123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _created_days_ago(db, tournament_id, days):
    db.get(Tournament, tournament_id).created_at = datetime.now(UTC) - timedelta(days=days)
    db.commit()


def _tournament(client, headers, name, days_ago, status="published"):
    created = client.post("/api/tournaments", headers=headers, json={
        "name": name, "format": "Modern", "starts_on": str(date.today() - timedelta(days=days_ago)),
        "capacity": 16, "entry_fee_cents": 1500, "currency": "EUR", "status": status,
        "pay_at_event": True, "decklist_required": False,
    })
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_published_tournaments_never_started_are_cancelled_days_after_their_date(client, db_session):
    org = _organizer(client)
    stale = _tournament(client, org, "Mai iniziato", STALE_AFTER_DAYS + 2)
    paid = client.post(f"/api/tournaments/{stale}/walk-in", headers=org, json={
        "email": "stale-player@example.com", "display_name": "Ha pagato", "mark_paid": True,
    })
    assert paid.status_code == 201, paid.text
    recent = _tournament(client, org, "Di ieri", 1)                      # c'è ancora tempo per avviarlo
    draft = _tournament(client, org, "Bozza vecchia", 30, status="draft")  # non è pubblica
    running = _tournament(client, org, "Avviato", 30)
    db_session.get(Tournament, running).status = TournamentStatus.RUNNING
    db_session.commit()
    for tid in (stale, recent, draft, running):
        _created_days_ago(db_session, tid, 60)

    assert anyio.run(cancel_stale_tournaments, db_session) == 1
    db_session.expire_all()
    status = {tid: db_session.get(Tournament, tid).status for tid in (stale, recent, draft, running)}
    assert status == {
        stale: TournamentStatus.CANCELLED, recent: TournamentStatus.PUBLISHED, draft: TournamentStatus.DRAFT,
        running: TournamentStatus.RUNNING,
    }

    # Pagato al banco: il rimborso lo decide l'admin, e sa perché.
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == paid.json()["id"]))
    assert (payment.status, payment.refund_reason) == (PaymentStatus.REFUND_REQUESTED, "Torneo mai iniziato")
    player = db_session.scalar(select(User).where(User.email == "stale-player@example.com"))
    notices = db_session.scalars(select(Notification).where(Notification.user_id == player.id)).all()
    assert [(n.kind, n.detail) for n in notices if n.kind == "cancelled"] == [("cancelled", "requested")]

    assert anyio.run(cancel_stale_tournaments, db_session) == 0     # una volta sola
    # Annullato, esce dalla ricerca come gli altri tornei annullati.
    names = {t["name"] for t in client.get("/api/tournaments").json()}
    assert "Mai iniziato" not in names and "Di ieri" in names


def test_a_tournament_entered_after_its_date_can_be_played(client, db_session):
    """Un torneo di carta riportato sul sito: il giro dei dieci minuti lo
    annullava mentre ci si iscrivevano i giocatori, e le liste nascevano chiuse."""
    org = _organizer(client)
    created = client.post("/api/tournaments", headers=org, json={
        "name": "Riportato dopo", "format": "Modern", "starts_on": str(date.today() - timedelta(days=7)),
        "start_time": "20:00", "capacity": 16, "entry_fee_cents": 800, "currency": "EUR", "status": "published",
        "pay_at_event": True, "decklist_required": True,
    }).json()
    tid = created["id"]
    assert (created["decklist_locks_at"], created["decklist_locked"]) == (None, False)

    assert anyio.run(cancel_stale_tournaments, db_session) == 0
    added = client.post(f"/api/tournaments/{tid}/import", headers=org, json={
        "csv_text": "nome;email\nPrimo;primo@example.com\nSecondo;secondo@example.com", "mark_paid": True,
    })
    assert (added.status_code, added.json()["added"]) == (200, 2), added.text

    client.post("/api/auth/register", json={
        "email": "terzo@example.com", "display_name": "Terzo", "password": "supersecret123", "role": "player",
    })
    login = client.post("/api/auth/login", json={"email": "terzo@example.com", "password": "supersecret123"})
    player = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.post(f"/api/tournaments/{tid}/registrations", headers=player, json={}).status_code == 201
    deck = {"raw_text": "4 Lightning Bolt\n56 Mountain", "archetype": "Burn"}
    assert client.post(f"/api/tournaments/{tid}/decklist", headers=player, json=deck).status_code == 200
    for row in client.get(f"/api/tournaments/{tid}/registrations", headers=org).json():
        assert client.post(f"/api/tournaments/{tid}/registrations/{row['id']}/decklist",
                           headers=org, json=deck).status_code == 200

    # Lasciato lì, dopo tre giorni è un torneo mai avviato come gli altri.
    _created_days_ago(db_session, tid, STALE_AFTER_DAYS + 1)
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is False
    assert anyio.run(cancel_stale_tournaments, db_session) == 1


def test_a_tournament_entered_after_its_date_starts_and_closes_the_lists(client):
    org = _organizer(client)
    tid = _tournament(client, org, "Avviato dopo", 7)
    for n in range(2):
        assert client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                           json={"display_name": f"Ospite {n}"}).status_code == 201
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is True
