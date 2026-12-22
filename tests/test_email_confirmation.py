"""
test_email_confirmation.py — L'email della registrazione si conferma col link.

L'account funziona subito; finché l'indirizzo non è confermato, dei tornei il sito
non gli scrive. Persone e indirizzi sono inventati.
"""
import importlib.util
import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.pool import StaticPool

from backend.app.core import limiter as limits
from backend.app.models import Notification, User
from tests.test_google_login import google, google_sign_in  # noqa: F401 — la fixture
from tests.test_notifications import sent  # noqa: F401 — la fixture
from tests.test_tournament_day import _join, _tournament

pytestmark = pytest.mark.usefixtures("email_da_confermare")

PASSWORD = "password-di-prova"


def _signup(client, name, **fields):
    done = client.post("/api/auth/register", json={
        "email": f"{name}@example.com", "display_name": "Compra qui http://truffa.example", "password": PASSWORD, **fields})
    assert done.status_code == 201, done.text
    return {"Authorization": f"Bearer {done.json()['access_token']}"}


def _token(message):
    return re.search(r"token=(\S+)", message.get_content()).group(1)


def _open_link(client, message):
    return client.post("/api/auth/confirm-email", json={"token": _token(message)})


def _confirmed(client, headers):
    return client.get("/api/auth/me", headers=headers).json()["email_confirmed"]


def _bell(client, headers):
    return [n["kind"] for n in client.get("/api/notifications", headers=headers).json()["items"]]


def test_signing_up_sends_the_link_and_opening_it_confirms(client, sent):  # noqa: F811
    me = _signup(client, "conferma-uno")
    assert [m["To"] for m in sent] == ["conferma-uno@example.com"]
    assert not _confirmed(client, me)          # ma dentro ci sta già
    assert _bell(client, me) == ["confirm_email"]
    assert _open_link(client, sent[0]).status_code == 200
    assert _confirmed(client, me)
    assert _bell(client, me) == []
    assert _open_link(client, sent[0]).status_code == 200   # il secondo clic non è un errore


def test_the_name_chosen_at_signup_does_not_reach_an_unconfirmed_address(client, sent):  # noqa: F811
    """Sennò chiunque farebbe scrivere al sito quello che vuole, a chi vuole."""
    _signup(client, "conferma-nome")
    client.post("/api/auth/forgot-password", json={"email": "conferma-nome@example.com"})
    assert len(sent) == 2
    assert not any("truffa" in m.get_content() for m in sent)


def test_the_link_neither_opens_a_session_nor_survives_a_new_address(client, sent, db_session):  # noqa: F811
    _signup(client, "conferma-vecchia")
    token = _token(sent[0])
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    db_session.query(User).filter_by(email="conferma-vecchia@example.com").one().email = "conferma-altra@example.com"
    db_session.commit()
    assert _open_link(client, sent[0]).status_code == 400


def test_tournaments_write_only_after_the_confirmation(client, sent, db_session):  # noqa: F811
    org = _signup(client, "conferma-org", role="organizer")
    player = _signup(client, "conferma-gioca")
    link = sent[-1]
    tid = _tournament(client, org, capacity=16, email_notifications_enabled=True)
    _join(client, tid, player)
    announce = lambda: client.post(f"/api/tournaments/{tid}/announcements", headers=org,  # noqa: E731
                                   json={"title": "Pausa", "body": "Dieci minuti", "send_email": True})
    sent.clear()
    assert announce().status_code == 201
    assert sent == []
    assert {"registered", "announcement"} <= set(_bell(client, player))
    _open_link(client, link)
    assert announce().status_code == 201
    assert [m["To"] for m in sent] == ["conferma-gioca@example.com"]


def test_an_unconfirmed_organizer_does_not_invite_by_email(client, sent):  # noqa: F811
    org = _signup(client, "conferma-banco", role="organizer")
    link = sent[-1]
    url = f"/api/tournaments/{_tournament(client, org, capacity=16)}/walk-in"
    sent.clear()
    stranger = {"display_name": "Caio", "email": "conferma-caio@example.com"}
    assert client.post(url, headers=org, json=stranger).status_code == 409
    assert client.post(url, headers=org, json={"display_name": "Sempronio"}).status_code == 201
    assert sent == []
    _open_link(client, link)
    assert client.post(url, headers=org, json=stranger).status_code == 201


def test_the_other_ways_through_the_mailbox_confirm_too(client, sent):  # noqa: F811
    me = _signup(client, "conferma-reset")
    client.post("/api/auth/forgot-password", json={"email": "conferma-reset@example.com"})
    assert client.post("/api/auth/reset-password",
                       json={"token": _token(sent[-1]), "new_password": "un-altra-password"}).status_code == 200
    login = client.post("/api/auth/login", json={"email": "conferma-reset@example.com", "password": "un-altra-password"})
    assert _confirmed(client, {"Authorization": f"Bearer {login.json()['access_token']}"})

    me = _signup(client, "conferma-errata")    # aveva scritto male l'indirizzo
    client.post("/api/auth/me/email", headers=me, json={"new_email": "conferma-giusta@example.com", "password": PASSWORD})
    assert _open_link(client, sent[-1]).status_code == 200
    assert _confirmed(client, me)


def test_google_with_the_same_address_confirms(client, google, db_session):  # noqa: F811
    _signup(client, "mario")
    google_sign_in(client, google)
    db_session.expire_all()
    assert db_session.query(User).filter_by(email="mario@example.com").one().email_confirmed


def test_the_link_can_be_sent_again_a_few_times_a_day(client, sent, db_session, monkeypatch):  # noqa: F811
    me = _signup(client, "conferma-ancora")
    monkeypatch.setattr("backend.app.routers.auth.CONFIRMATIONS_PER_DAY", 1)
    monkeypatch.setattr(limits.limiter, "enabled", True)
    try:
        assert client.post("/api/auth/me/confirm-email", headers=me).status_code == 200
        assert client.post("/api/auth/me/confirm-email", headers=me).status_code == 429
    finally:
        limits.limiter.reset()
    assert len(sent) == 2
    assert db_session.query(Notification).filter_by(kind="confirm_email").count() == 1
    _open_link(client, sent[-1])
    assert client.post("/api/auth/me/confirm-email", headers=me).status_code == 200
    assert len(sent) == 2    # già confermata: non parte niente


def test_without_a_mail_server_nothing_is_promised(client):
    me = _signup(client, "conferma-spenta")
    assert _bell(client, me) == []
    assert client.post("/api/auth/me/confirm-email", headers=me).status_code == 503


def test_the_migration_keeps_writing_to_who_had_an_account():
    """0023, due volte, su chi aveva una password, solo Google, o niente."""
    path = Path(__file__).resolve().parent.parent / "migrations/versions/0023_email_confirmed.py"
    spec = importlib.util.spec_from_file_location("revision_0023", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    engine = sa.create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE users (id INTEGER PRIMARY KEY, password_hash TEXT, created_at TEXT)"))
        connection.execute(sa.text("CREATE TABLE user_identities (user_id INTEGER)"))
        connection.execute(sa.text("INSERT INTO users VALUES (1, 'x', '2026-10-01'), (2, NULL, '2026-10-02'), "
                                   "(3, NULL, '2026-10-03')"))
        connection.execute(sa.text("INSERT INTO user_identities VALUES (2)"))
        for _ in range(2):
            with Operations.context(MigrationContext.configure(connection)):
                module.upgrade()
        rows = connection.execute(sa.text("SELECT email_confirmed_at FROM users ORDER BY id")).scalars().all()
    assert rows == ["2026-10-01", "2026-10-02", None]
