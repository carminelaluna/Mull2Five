"""
test_mail_recipients.py — A chi il sito scrive per email.

Chi organizza può iscrivere chiunque scrivendone l'indirizzo: a chi non l'ha
mai confermato non parte niente, tranne l'invito ad aprire l'account. Le persone e gli
indirizzi sono inventati.
"""
from datetime import UTC, datetime, timedelta

import pytest

from backend.app.core.clock import local_today
from backend.app.models import Notification, User
from backend.app.routers.tournament_announcements import EMAIL_ANNOUNCEMENTS_PER_DAY
from tests.test_notifications import sent  # noqa: F401 — la fixture
from tests.test_tournament_day import _join, _tournament, _user

STRANGERS = "nome;email\n" + "\n".join(f"Tizio {i};tizio{i}@example.com" for i in range(5))


@pytest.fixture
def org(client):
    return _user(client, "posta-org", role="organizer")


@pytest.fixture
def tid(client, org, sent):  # noqa: F811
    """Un torneo con cinque importati e una persona iscritta da sé."""
    tournament = _tournament(client, org, capacity=32, email_notifications_enabled=True)
    done = client.post(f"/api/tournaments/{tournament}/import", headers=org,
                       json={"csv_text": STRANGERS, "dry_run": False})
    assert done.json()["added"] == 5, done.text
    _join(client, tournament, _user(client, "posta-vera"))
    sent.clear()
    return tournament


def _announce(client, tid, org, **fields):
    return client.post(f"/api/tournaments/{tid}/announcements", headers=org,
                       json={"title": "Pausa", "body": "Dieci minuti", "send_email": True, **fields})


def _to(messages):
    return sorted(message["To"] for message in messages)


def test_an_announcement_is_emailed_only_to_opened_accounts(client, org, tid, sent, db_session):  # noqa: F811
    audience = client.get(f"/api/tournaments/{tid}/announcements/audience", headers=org).json()
    assert (audience["recipients"], audience["emails"], audience["email_status"]) == (6, 1, "ok")
    assert _announce(client, tid, org).status_code == 201
    assert _to(sent) == ["posta-vera@example.com"]
    # Nella campanella c'è per tutti: lo trovano il giorno che entrano.
    assert db_session.query(Notification).filter_by(kind="announcement").count() == 6


def test_who_confirmed_without_a_password_is_written_to(client, org, tid, sent, db_session):  # noqa: F811
    """Chi entra solo con Google: l'indirizzo l'ha verificato lui."""
    player = db_session.query(User).filter_by(email="tizio0@example.com").one()
    player.email_confirmed_at = datetime.now(UTC)
    db_session.commit()
    _announce(client, tid, org)
    assert _to(sent) == ["posta-vera@example.com", "tizio0@example.com"]


def test_the_other_emails_follow_the_same_rule(client, org, tid, sent):  # noqa: F811
    """Cambiare data a raffica era un altro modo di scrivere a sconosciuti."""
    moved = client.patch(f"/api/tournaments/{tid}", headers=org,
                         json={"starts_on": str(local_today() + timedelta(days=9))})
    assert moved.status_code == 200, moved.text
    assert _to(sent) == ["posta-vera@example.com"]
    sent.clear()
    assert client.post(f"/api/tournaments/{tid}/start", headers=org).status_code == 200
    assert set(_to(sent)) == {"posta-vera@example.com"}


def test_at_the_desk_the_invitation_is_the_only_email(client, org, tid, sent):  # noqa: F811
    added = client.post(f"/api/tournaments/{tid}/walk-in", headers=org,
                        json={"display_name": "Caio", "email": "caio@example.com", "mark_paid": True})
    assert added.status_code == 201, added.text
    assert [(m["To"], "account" in m["Subject"]) for m in sent] == [("caio@example.com", True)]


def test_announcements_by_email_have_a_daily_limit(client, org, tid, sent):  # noqa: F811
    for _ in range(EMAIL_ANNOUNCEMENTS_PER_DAY):
        assert _announce(client, tid, org).status_code == 201
    stopped = _announce(client, tid, org)
    assert stopped.status_code == 429 and str(EMAIL_ANNOUNCEMENTS_PER_DAY) in stopped.json()["detail"]
    assert len(sent) == EMAIL_ANNOUNCEMENTS_PER_DAY
    audience = client.get(f"/api/tournaments/{tid}/announcements/audience", headers=org).json()
    assert audience["email_status"] == "daily_limit"
    # Vale per la persona, non per il torneo; senza email si scrive ancora.
    other = _tournament(client, org, email_notifications_enabled=True)
    assert _announce(client, other, org).status_code == 429
    assert _announce(client, tid, org, send_email=False).status_code == 201


def test_invitations_at_the_desk_have_an_hourly_limit(client, org, tid, monkeypatch):
    from backend.app.core import limiter as limits
    from backend.app.routers import tournament_desk as desk

    monkeypatch.setattr(desk, "INVITES_PER_HOUR", 1)
    monkeypatch.setattr(limits.limiter, "enabled", True)
    url = f"/api/tournaments/{tid}/walk-in"
    try:
        assert client.post(url, headers=org, json={"display_name": "Uno", "email": "uno@example.com"}).status_code == 201
        assert client.post(url, headers=org, json={"display_name": "Due", "email": "due@example.com"}).status_code == 429
        assert client.post(url, headers=org, json={"display_name": "Tre"}).status_code == 201
        # Chi un account ce l'ha già non riceve nessun invito, e non conta.
        assert client.post(url, headers=org, json={"display_name": "Org", "email": "posta-org@example.com"}).status_code == 201
    finally:
        limits.limiter.reset()
