"""
test_never_started.py — I tornei pubblicati che nessuno ha mai avviato.

Un negozio può raccogliere qui le iscrizioni e fare i turni altrove. Tre giorni
dopo la data il giro dei dieci minuti lo mette fra i conclusi, senza toccare le
quote e senza scrivere ai giocatori; si annulla solo se non c'è nessun iscritto.
Le bozze e i tornei avviati no, e nemmeno quelli inseriti a cose fatte: i tre
giorni partono da quando nascono.
"""
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from backend.app.core.clock import local_today
from backend.app.models import (
    Notification,
    Payment,
    PaymentStatus,
    Registration,
    Tournament,
    TournamentStatus,
    User,
)
from backend.app.services import notifications
from backend.app.services.never_started import (
    CLOSE_AFTER_DAYS,
    close_never_started,
    warn_never_started,
)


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


def _age(db, tournament_id, days):
    """Come se fossero passati `days` giorni dalla sua data."""
    tournament = db.get(Tournament, tournament_id)
    tournament.starts_on = local_today() - timedelta(days=days)
    tournament.created_at = datetime.now(UTC) - timedelta(days=60)
    db.commit()


def _bell(db, email, kind):
    user = db.scalar(select(User).where(User.email == email))
    return [(n.context, n.detail) for n in db.scalars(
        select(Notification).where(Notification.user_id == user.id, Notification.kind == kind))]


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "send_email",
                        lambda to, subject, body, html=None, **kw: sent.append((to, subject, body)) or True)
    return sent


def test_played_elsewhere_it_goes_among_the_finished_and_no_money_moves(client, db_session, mail):
    """Le iscrizioni qui, i turni altrove: si annullava, scriveva a tutti e
    rimborsava una serata che c'era stata."""
    org = _organizer(client)
    played = _tournament(client, org, "Turni altrove", 0)
    paid = client.post(f"/api/tournaments/{played}/walk-in", headers=org, json={
        "email": "stale-player@example.com", "display_name": "Ha pagato", "mark_paid": True,
    })
    client.post(f"/api/tournaments/{played}/walk-in", headers=org, json={
        "email": "stale-desk@example.com", "display_name": "Paga al banco"})
    mail.clear()
    _age(db_session, played, CLOSE_AFTER_DAYS + 1)

    assert close_never_started(db_session) == 1
    db_session.expire_all()
    assert db_session.get(Tournament, played).status == TournamentStatus.COMPLETED
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == paid.json()["id"]))
    assert (payment.status, payment.refund_requested_at) == (PaymentStatus.PAID, None)
    assert mail == [] and _bell(db_session, "stale-player@example.com", "cancelled") == []
    assert _bell(db_session, "stale-org@example.com", "not_started") == [("Turni altrove", "closed")]
    # Nessuno ha vinto: il primo iscritto risultava primo in classifica.
    results = client.get(f"/api/tournaments/{played}/public-results").json()
    assert (results["status"], results["standings"]) == ("completed", [])
    assert close_never_started(db_session) == 0     # una volta sola


def test_only_an_empty_one_is_cancelled(client, db_session):
    org = _organizer(client)
    empty = _tournament(client, org, "Senza nessuno", 0)
    recent = _tournament(client, org, "Di ieri", 1)                        # c'è ancora tempo per avviarlo
    draft = _tournament(client, org, "Bozza vecchia", 0, status="draft")  # non è pubblica
    running = _tournament(client, org, "Avviato", 0)
    for tid in (empty, draft, running):
        _age(db_session, tid, 30)
    db_session.get(Tournament, running).status = TournamentStatus.RUNNING
    db_session.commit()

    assert close_never_started(db_session) == 1
    db_session.expire_all()
    assert {tid: db_session.get(Tournament, tid).status for tid in (empty, recent, draft, running)} == {
        empty: TournamentStatus.CANCELLED, recent: TournamentStatus.PUBLISHED, draft: TournamentStatus.DRAFT,
        running: TournamentStatus.RUNNING,
    }
    assert _bell(db_session, "stale-org@example.com", "cancelled") == [("Senza nessuno", "")]
    names = {t["name"] for t in client.get("/api/tournaments").json()}
    assert "Senza nessuno" not in names and "Di ieri" in names


def test_who_withdrew_leaving_the_fee_still_counts(client, db_session):
    """L'unico iscritto si è ritirato e la quota è rimasta al negozio: annullare
    vorrebbe dire restituirla."""
    org = _organizer(client)
    tid = _tournament(client, org, "Quota rimasta", 0)
    reg = client.post(f"/api/tournaments/{tid}/walk-in", headers=org, json={
        "email": "stale-gone@example.com", "display_name": "Ritirato", "mark_paid": True}).json()["id"]
    db_session.get(Registration, reg).dropped = True
    db_session.commit()
    _age(db_session, tid, CLOSE_AFTER_DAYS + 1)
    close_never_started(db_session)
    db_session.expire_all()
    assert db_session.get(Tournament, tid).status == TournamentStatus.COMPLETED


def test_the_day_before_who_runs_it_is_told_once(client, db_session, mail):
    org = _organizer(client)
    tid = _tournament(client, org, "Domani si chiude", 0)
    later = _tournament(client, org, "C'è tempo", 1)
    _age(db_session, tid, CLOSE_AFTER_DAYS)
    assert close_never_started(db_session) == 0
    assert warn_never_started(db_session) == 1
    assert _bell(db_session, "stale-org@example.com", "not_started") == [("Domani si chiude", "")]
    [(address, subject, body)] = mail
    assert address == "stale-org@example.com" and "Domani si chiude" in subject
    assert "Eliminalo" in body and "Cambia la data" in body
    assert warn_never_started(db_session) == 0      # il giro passa ogni dieci minuti

    # Ventiquattr'ore dopo si chiude, e non lo si avvisa un'altra volta.
    _age(db_session, tid, CLOSE_AFTER_DAYS + 1)
    assert warn_never_started(db_session) == 0 and close_never_started(db_session) == 1
    assert db_session.get(Tournament, later).status == TournamentStatus.PUBLISHED


def test_closed_by_mistake_it_can_be_reopened_and_played_or_deleted(client, db_session):
    """Prima non si poteva: "la data è passata, non c'è niente da riaprire"."""
    org = _organizer(client)
    tid = _tournament(client, org, "Chiuso per sbaglio", 0)
    for n in range(4):
        client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                    json={"display_name": f"Ospite {n}", "mark_paid": True})
    _age(db_session, tid, CLOSE_AFTER_DAYS + 1)
    close_never_started(db_session)
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=org).json()["status"] == "running"
    assert close_never_started(db_session) == 0      # non si richiude da solo
    made = client.post(f"/api/tournaments/{tid}/rounds", headers=org)
    assert made.status_code in (200, 201), made.text
    assert len(made.json()["pairings"]) == 2
    deleted = client.delete(f"/api/tournaments/{tid}", headers=org)
    assert (deleted.status_code, deleted.json()["refund_requested"]) == (200, 4)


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

    assert close_never_started(db_session) == 0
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
    _created_days_ago(db_session, tid, CLOSE_AFTER_DAYS + 1)
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is False
    assert close_never_started(db_session) == 1


def test_a_tournament_entered_after_its_date_starts_and_closes_the_lists(client):
    org = _organizer(client)
    tid = _tournament(client, org, "Avviato dopo", 7)
    for n in range(2):
        assert client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                           json={"display_name": f"Ospite {n}"}).status_code == 201
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is True
