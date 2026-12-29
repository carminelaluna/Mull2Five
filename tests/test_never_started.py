"""
test_never_started.py — I tornei pubblicati che nessuno ha mai avviato.

Tre giorni dopo la data il giro dei dieci minuti lo cancella, senza scrivere ai
giocatori. Con dei soldi dentro resta fra gli annullati, e nessuno li muove. Le
bozze, i tornei avviati e quelli chiusi a mano no, e nemmeno quelli inseriti a
cose fatte: i tre giorni partono da quando nascono.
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
from backend.app.services.audit import write_audit
from backend.app.services.never_started import (
    CLOSED_BY_SITE,
    REMOVE_AFTER_DAYS,
    remove_never_started,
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


def _warned_yesterday(db):
    """L'avviso parte, e passa un giorno."""
    warn_never_started(db)
    for note in db.scalars(select(Notification).where(Notification.kind == "not_started")):
        note.created_at = datetime.now(UTC) - timedelta(days=1)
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


def _walk_in(client, headers, tid, name, paid=False):
    made = client.post(f"/api/tournaments/{tid}/walk-in", headers=headers, json={
        "email": f"{name.lower()}@example.com", "display_name": name, "mark_paid": paid})
    assert made.status_code in (200, 201), made.text
    return made.json()["id"]


def test_three_days_after_its_date_it_is_deleted_with_its_players(client, db_session, mail):
    """Restava fra i conclusi con zero risultati, e la home lo mostrava come giocato."""
    org = _organizer(client)
    tid = _tournament(client, org, "Mai partito", 0)
    reg = _walk_in(client, org, tid, "Iscritto")
    _age(db_session, tid, REMOVE_AFTER_DAYS - 1)
    assert remove_never_started(db_session) == 0       # c'è ancora un giorno
    _age(db_session, tid, REMOVE_AFTER_DAYS)
    _warned_yesterday(db_session)
    mail.clear()

    assert remove_never_started(db_session) == 1
    db_session.expire_all()
    assert db_session.get(Tournament, tid) is None and db_session.get(Registration, reg) is None
    assert client.get(f"/api/tournaments/{tid}").status_code == 404
    # Lo sa chi lo gestisce, ai giocatori non arriva niente. La pagina non c'è più: nessun link.
    [note] = db_session.scalars(select(Notification).where(Notification.kind == "cancelled")).all()
    assert (note.context, note.url) == ("Mai partito", "")
    assert mail == [] and _bell(db_session, "iscritto@example.com", "cancelled") == []
    assert remove_never_started(db_session) == 0       # una volta sola


@pytest.mark.parametrize("withdrawn", [False, True])
def test_with_money_inside_it_is_cancelled_and_no_money_moves(client, db_session, mail, withdrawn):
    """Le ricevute si tengono, e una serata giocata altrove non si rimborsa da sola:
    anche se chi ha pagato si è ritirato lasciando la quota."""
    org = _organizer(client)
    tid = _tournament(client, org, "Con una quota", 0)
    reg = _walk_in(client, org, tid, "Pagante", paid=True)
    db_session.get(Registration, reg).dropped = withdrawn
    db_session.commit()
    _age(db_session, tid, REMOVE_AFTER_DAYS)
    _warned_yesterday(db_session)
    mail.clear()

    assert remove_never_started(db_session) == 1
    db_session.expire_all()
    assert db_session.get(Tournament, tid).status == TournamentStatus.CANCELLED
    payment = db_session.scalar(select(Payment).where(Payment.registration_id == reg))
    assert (payment.status, payment.refund_requested_at) == (PaymentStatus.PAID, None)
    assert mail == [] and _bell(db_session, "pagante@example.com", "cancelled") == []
    assert _bell(db_session, "stale-org@example.com", "cancelled") == [("Con una quota", "")]
    assert "Con una quota" not in {t["name"] for t in client.get("/api/tournaments").json()}
    # Il rimborso resta una scelta di chi gestisce.
    done = client.post(f"/api/tournaments/{tid}/payments/{payment.id}/refund", headers=org, json={"approve": True})
    assert (done.status_code, done.json()["status"]) == (200, "refunded")
    assert remove_never_started(db_session) == 0


def test_the_others_are_left_alone(client, db_session):
    org = _organizer(client)
    recent = _tournament(client, org, "Di ieri", 1)                        # c'è ancora tempo per avviarlo
    draft = _tournament(client, org, "Bozza vecchia", 0, status="draft")   # non è pubblica
    running = _tournament(client, org, "Avviato", 0)
    closed = _tournament(client, org, "Giocato altrove", 0)                # chiuso a mano da chi gestisce
    _walk_in(client, org, closed, "Altrove")
    assert client.post(f"/api/tournaments/{closed}/close", headers=org).status_code == 200
    for tid in (draft, running, closed):
        _age(db_session, tid, 30)
    db_session.get(Tournament, running).status = TournamentStatus.RUNNING
    db_session.commit()

    assert remove_never_started(db_session) == 0
    db_session.expire_all()
    assert {tid: db_session.get(Tournament, tid).status for tid in (recent, draft, running, closed)} == {
        recent: TournamentStatus.PUBLISHED, draft: TournamentStatus.DRAFT,
        running: TournamentStatus.RUNNING, closed: TournamentStatus.COMPLETED,
    }


def test_those_the_site_had_put_among_the_finished_go_too(client, db_session):
    """Fino al 29/12/2026 il sito li chiudeva: quelli riaperti da chi gestisce restano."""
    org = _organizer(client)
    stuck, reopened = (_tournament(client, org, name, 0) for name in ("Rimasto lì", "Riaperto"))
    for tid in (stuck, reopened):
        tournament = db_session.get(Tournament, tid)
        tournament.status = TournamentStatus.COMPLETED
        write_audit(db_session, tid, tournament.organizer_id, "tournament_closed", CLOSED_BY_SITE)
        _age(db_session, tid, 6)
    assert client.post(f"/api/tournaments/{reopened}/reopen", headers=org).json()["status"] == "running"
    assert client.post(f"/api/tournaments/{reopened}/close", headers=org).status_code == 200

    assert remove_never_started(db_session) == 1
    db_session.expire_all()
    assert db_session.get(Tournament, stuck) is None
    assert db_session.get(Tournament, reopened).status == TournamentStatus.COMPLETED


def test_the_day_before_who_runs_it_is_told_once(client, db_session, mail):
    org = _organizer(client)
    tid = _tournament(client, org, "Domani sparisce", 0)
    later = _tournament(client, org, "C'è tempo", 1)
    _age(db_session, tid, REMOVE_AFTER_DAYS - 1)
    assert remove_never_started(db_session) == 0
    assert warn_never_started(db_session) == 1
    assert _bell(db_session, "stale-org@example.com", "not_started") == [("Domani sparisce", "")]
    [(address, subject, body)] = mail
    assert address == "stale-org@example.com" and "Domani sparisce" in subject
    assert "Chiudilo" in body and "Eliminalo" in body and "Cambia la data" in body and "lo cancella" in body
    assert warn_never_started(db_session) == 0      # il giro passa ogni dieci minuti

    # Ventiquattr'ore dopo sparisce, e non lo si avvisa un'altra volta.
    _age(db_session, tid, REMOVE_AFTER_DAYS)
    _warned_yesterday(db_session)
    assert warn_never_started(db_session) == 0 and remove_never_started(db_session) == 1
    assert db_session.get(Tournament, later).status == TournamentStatus.PUBLISHED


def test_a_date_typed_wrong_does_not_delete_it_without_a_warning(client, db_session, mail):
    """A gennaio si scrive ancora l'anno vecchio: spariva con gli iscritti entro dieci minuti."""
    org = _organizer(client)
    tid = _tournament(client, org, "Anno sbagliato", 0)
    _walk_in(client, org, tid, "Iscritto")
    _created_days_ago(db_session, tid, 20)
    wrong = (local_today() - timedelta(days=300)).isoformat()
    changed = client.patch(f"/api/tournaments/{tid}", headers=org, json={"starts_on": wrong})
    assert changed.status_code == 200, changed.text
    mail.clear()

    assert remove_never_started(db_session) == 0
    assert warn_never_started(db_session) == 1
    assert "lo cancella" in mail[0][2]
    assert remove_never_started(db_session) == 0       # ha un giorno per accorgersene
    _warned_yesterday(db_session)
    assert remove_never_started(db_session) == 1


def test_closed_by_hand_it_can_be_reopened_and_played_or_deleted(client, db_session):
    """Prima non si poteva: "la data è passata, non c'è niente da riaprire"."""
    org = _organizer(client)
    tid = _tournament(client, org, "Chiuso per sbaglio", 0)
    for n in range(4):
        client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                    json={"display_name": f"Ospite {n}", "mark_paid": True})
    _age(db_session, tid, REMOVE_AFTER_DAYS)
    client.post(f"/api/tournaments/{tid}/close", headers=org)
    assert client.post(f"/api/tournaments/{tid}/reopen", headers=org).json()["status"] == "running"
    assert remove_never_started(db_session) == 0      # non sparisce appena riaperto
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

    assert remove_never_started(db_session) == 0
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
    _created_days_ago(db_session, tid, REMOVE_AFTER_DAYS + 1)
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is False
    _warned_yesterday(db_session)
    assert remove_never_started(db_session) == 1


def test_a_tournament_entered_after_its_date_starts_and_closes_the_lists(client):
    org = _organizer(client)
    tid = _tournament(client, org, "Avviato dopo", 7)
    for n in range(2):
        assert client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                           json={"display_name": f"Ospite {n}"}).status_code == 201
    started = client.post(f"/api/tournaments/{tid}/start", headers=org)
    assert started.status_code == 200, started.text
    assert client.get(f"/api/tournaments/{tid}").json()["decklist_locked"] is True
