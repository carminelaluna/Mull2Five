"""
test_organizer_accounts.py — Sul sito vero si nasce giocatori; a organizzatore abilita un admin.
"""
import pytest

from backend.app.core.config import get_settings
from backend.app.models import User, UserRole
from backend.app.security import signup_role


def _login(client, email, role="player"):
    client.post("/api/auth/register", json={
        "email": email, "display_name": email.split("@")[0], "password": "supersecret123", "role": role,
    })
    token = client.post("/api/auth/login", json={"email": email, "password": "supersecret123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _admin(client, db_session):
    headers = _login(client, "org-admin@example.com")
    db_session.query(User).filter_by(email="org-admin@example.com").one().role = UserRole.ADMIN
    db_session.commit()
    return headers


@pytest.mark.parametrize("env", ["production", "prod", ""])
def test_the_real_site_only_creates_players(client, monkeypatch, env):
    monkeypatch.setattr(get_settings(), "app_env", env)
    assert signup_role("organizer") == UserRole.PLAYER
    headers = _login(client, "furbo@example.com", role="organizer")
    assert client.get("/api/auth/me", headers=headers).json()["role"] == "player"
    assert client.get("/api/organizations/mine", headers=headers).status_code == 403


@pytest.mark.parametrize("env", ["staging", "development", "test"])
def test_copies_can_choose_the_role(monkeypatch, env):
    monkeypatch.setattr(get_settings(), "app_env", env)
    assert signup_role("organizer") == UserRole.ORGANIZER
    assert signup_role("admin") == UserRole.PLAYER


def test_an_admin_enables_an_organizer(client, db_session):
    admin = _admin(client, db_session)
    player = _login(client, "negozio@example.com")
    assert client.get("/api/organizations/mine", headers=player).status_code == 403

    enabled = client.post("/api/admin/organizers", headers=admin, json={"email": "Negozio@Example.com"})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["role"] == "organizer"
    assert client.get("/api/organizations/mine", headers=player).status_code != 403

    again = client.post("/api/admin/organizers", headers=admin, json={"email": "negozio@example.com"})
    assert again.status_code == 409
    # Un admin resta admin.
    assert client.post("/api/admin/organizers", headers=admin,
                       json={"email": "org-admin@example.com"}).status_code == 409
    assert client.post("/api/admin/organizers", headers=admin,
                       json={"email": "nessuno@example.com"}).status_code == 404


def test_only_an_admin_can(client):
    organizer = _login(client, "altro-org@example.com", role="organizer")
    _login(client, "amico@example.com")
    assert client.post("/api/admin/organizers", headers=organizer,
                       json={"email": "amico@example.com"}).status_code == 403


def test_answers_to_a_logged_in_account_are_never_cached(client):
    """Sullo stesso computer può entrare un altro account: niente deve restargli."""
    headers = _login(client, "cache@example.com")
    assert client.get("/api/tournaments/mine", headers=headers).headers["cache-control"] == "no-store"
    assert "cache-control" not in client.get("/api/tournaments").headers
