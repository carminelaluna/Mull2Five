"""
test_stale_tournaments.py — I tornei pubblicati che nessuno ha mai avviato.

Un torneo pubblicato e mai partito restava "in calendario" per sempre: la
ricerca non lo trovava né in programma né fra i conclusi, e il negozio lo
contava fra i passati. Ora, tre giorni dopo la sua data, il giro dei dieci minuti lo annulla come "Elimina" del back-office:
quote da restituire e un avviso a ogni iscritto. Le bozze e i tornei avviati no.
"""
from datetime import date, timedelta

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
