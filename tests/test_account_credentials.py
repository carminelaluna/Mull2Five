"""
test_account_credentials.py — Password ed email si cambiano da dentro l'account.

La password si cambia dicendo quella di adesso, e gli altri dispositivi escono.
L'email no: la registrazione non la verifica, il cambio sì. Si chiede con la
password, arriva un link alla casella nuova e solo quel clic la cambia; alla
vecchia arriva un avviso.
"""
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from backend.app.models import User
from backend.app.routers import auth as auth_router

PASSWORD = "supersecret123"


def _account(client, email):
    client.post("/api/auth/register", json={
        "email": email, "display_name": "Giocatore", "password": PASSWORD, "role": "player",
    })
    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_router, "send_email", lambda to, subject, body, **kw: sent.append((to, subject, body)))
    return sent


def _link_token(body: str) -> str:
    url = next(word for word in body.split() if "confirm-email.html" in word)
    return parse_qs(urlparse(url).query)["token"][0]


def test_change_password_needs_the_current_one_and_logs_out_other_devices(client):
    other_device = _account(client, "pw-change@example.com")
    here = {"Authorization": other_device["Authorization"]}

    wrong = client.post("/api/auth/me/password", headers=here,
                        json={"current_password": "sbagliata1", "new_password": "nuovissima123"})
    assert wrong.status_code == 400
    assert wrong.json()["detail"] == "La password attuale non è corretta"

    changed = client.post("/api/auth/me/password", headers=here,
                          json={"current_password": PASSWORD, "new_password": "nuovissima123"})
    assert changed.status_code == 200, changed.text
    # Il vecchio token non vale più, quello restituito sì.
    assert client.get("/api/auth/me", headers=other_device).status_code == 401
    fresh = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=fresh).status_code == 200
    # Si entra con la nuova, non con la vecchia.
    assert client.post("/api/auth/login", json={"email": "pw-change@example.com", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login",
                       json={"email": "pw-change@example.com", "password": "nuovissima123"}).status_code == 200


def test_change_password_is_refused_without_a_password_or_for_a_managed_profile(client, db_session):
    headers = _account(client, "only-google@example.com")
    db_session.scalar(select(User).where(User.email == "only-google@example.com")).password_hash = None
    db_session.commit()
    body = {"current_password": "", "new_password": "nuovissima123"}
    assert client.post("/api/auth/me/password", headers=headers, json=body).status_code == 409
    assert client.post("/api/auth/me/email", headers=headers,
                       json={"new_email": "altra@example.com", "password": ""}).status_code == 409

    parent = _account(client, "parent-pw@example.com")
    acting = {**parent, "X-Act-As": "1"}
    assert client.post("/api/auth/me/password", headers=acting, json=body).status_code in (400, 403)


def test_too_many_wrong_passwords_say_how_long_and_how_to_get_in(client, outbox):
    email = "sbadato@example.com"
    headers = _account(client, email)
    wrong = {"email": email, "password": "non-la-ricordo"}
    assert [client.post("/api/auth/login", json=wrong).status_code for _ in range(5)] == [401] * 5

    # Il blocco ferma anche la password giusta, e dice i minuti veri e le altre strade.
    stopped = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert stopped.status_code == 429
    assert stopped.json()["errors"][0]["params"] == {"n": "30"}
    assert "tra 30 minuti" in stopped.json()["detail"] and "Google" in stopped.json()["detail"]
    inside = client.post("/api/auth/me/password", headers=headers,
                         json={"current_password": PASSWORD, "new_password": "un-altra-password"})
    assert inside.status_code == 429 and "Google" not in inside.json()["detail"]

    # Una password nuova dal link toglie il blocco.
    client.post("/api/auth/forgot-password", json={"email": email})
    token = outbox[-1][2].split("reset-password.html?token=")[1].split()[0]
    assert client.post("/api/auth/reset-password",
                       json={"token": token, "new_password": "un-altra-password"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": "un-altra-password"}).status_code == 200


def test_email_changes_only_after_the_link_in_the_new_mailbox(client, outbox):
    headers = _account(client, "old-address@example.com")

    asked = client.post("/api/auth/me/email", headers=headers,
                        json={"new_email": "New-Address@Example.com", "password": PASSWORD})
    assert asked.status_code == 200, asked.text
    # Finché non si apre il link, resta quella di prima.
    assert client.get("/api/auth/me", headers=headers).json()["email"] == "old-address@example.com"
    (to, _, body), = outbox
    assert to == "new-address@example.com"
    token = _link_token(body)

    confirmed = client.post("/api/auth/confirm-email", json={"token": token})
    assert confirmed.status_code == 200, confirmed.text
    assert client.get("/api/auth/me", headers=headers).json()["email"] == "new-address@example.com"
    assert outbox[-1][0] == "old-address@example.com"          # l'avviso alla casella di prima
    assert client.post("/api/auth/login",
                       json={"email": "new-address@example.com", "password": PASSWORD}).status_code == 200
    # Il link vale una volta sola.
    assert client.post("/api/auth/confirm-email", json={"token": token}).status_code == 400


def test_email_change_checks_password_and_addresses(client, outbox):
    headers = _account(client, "taken-check@example.com")
    _account(client, "already-mine@example.com")

    def ask(email, password=PASSWORD):
        return client.post("/api/auth/me/email", headers=headers, json={"new_email": email, "password": password})

    assert ask("libera@example.com", "sbagliata1").status_code == 400
    assert ask("taken-check@example.com").status_code == 400
    assert ask("already-mine@example.com").status_code == 409
    assert outbox == []

    # Presa da un altro fra la richiesta e il clic: il link non la ruba.
    assert ask("contesa@example.com").status_code == 200
    token = _link_token(outbox[-1][2])
    _account(client, "contesa@example.com")
    assert client.post("/api/auth/confirm-email", json={"token": token}).status_code == 409
    assert client.post("/api/auth/confirm-email", json={"token": "non-un-token"}).status_code == 400


def test_a_confirmation_link_does_not_open_a_session(client, outbox):
    headers = _account(client, "no-session@example.com")
    client.post("/api/auth/me/email", headers=headers, json={"new_email": "x-session@example.com", "password": PASSWORD})
    token = _link_token(outbox[-1][2])
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
